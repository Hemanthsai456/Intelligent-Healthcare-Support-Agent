"""IHSA 2.0 Phase 6: PostgreSQL job queue (idempotency, SKIP LOCKED claims, retries, dead-letter, stale leases)
and the document-analysis handler's retry path."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text, update

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.documents.storage import StorageError
from app.jobs import queue
from app.jobs.worker import Worker, run_job_now
from app.models import BackgroundJob, DocumentProcessingJob, UploadedDocument, User, WorkerHeartbeat
from tests.conftest import PROVIDER_A
from tests.doc_helpers import PA_LINES, text_pdf

pytestmark = pytest.mark.postgres


@pytest.fixture
def clean_queue(database):
    with get_session_factory()() as db:
        db.execute(delete(BackgroundJob))
        db.execute(delete(WorkerHeartbeat))
        db.commit()
    yield


def _enqueue(key=None, max_attempts=3, payload=None):
    with get_session_factory()() as db:
        job_id = queue.enqueue(db, "document_analysis", payload or {"processing_job_id": str(uuid4())},
                               key or f"test:{uuid4()}", max_attempts)
        db.commit()
        return job_id


def _job(job_id) -> BackgroundJob:
    with get_session_factory()() as db:
        return db.get(BackgroundJob, job_id)


def test_enqueue_is_idempotent(clean_queue):
    first = _enqueue("same-key")
    assert _enqueue("same-key") == first
    with get_session_factory()() as db:
        assert db.scalar(select(text("count(*)")).select_from(BackgroundJob)) == 1


def test_two_workers_never_claim_the_same_job(clean_queue):
    _enqueue()
    factory = get_session_factory()
    with factory() as a, factory() as b:
        # Worker A holds the row lock inside an open transaction; worker B must skip it, not wait.
        row = a.execute(text("SELECT id FROM background_jobs WHERE status = 'QUEUED' FOR UPDATE SKIP LOCKED")).first()
        assert row is not None
        assert queue.claim(b, "worker-b") is None
        a.rollback()
        assert queue.claim(b, "worker-b") is not None


def test_failed_attempts_back_off_then_dead_letter(clean_queue):
    job_id = _enqueue(max_attempts=2)
    with get_session_factory()() as db:
        claimed = queue.claim(db, "w")
        assert claimed.attempt == 1 and not claimed.final_attempt
        assert queue.fail(db, job_id, "BOOM", "x", retry_base_seconds=30) == "QUEUED"
    job = _job(job_id)
    assert job.status == "QUEUED" and job.last_error_code == "BOOM" and job.locked_at is None
    assert job.run_after > datetime.now(UTC) + timedelta(seconds=25)  # backoff: not claimable yet
    with get_session_factory()() as db:
        assert queue.claim(db, "w") is None
        db.execute(update(BackgroundJob).where(BackgroundJob.id == job_id).values(run_after=datetime.now(UTC)))
        db.commit()
        claimed = queue.claim(db, "w")
        assert claimed.attempt == 2 and claimed.final_attempt
        assert queue.fail(db, job_id, "BOOM", "x", retry_base_seconds=30) == "DEAD"
    job = _job(job_id)
    assert job.status == "DEAD" and job.finished_at is not None


def test_non_retryable_failure_goes_straight_to_dead(clean_queue):
    job_id = _enqueue(max_attempts=3)
    with get_session_factory()() as db:
        queue.claim(db, "w")
        assert queue.fail(db, job_id, "BAD", "x", retry_base_seconds=1, retryable=False) == "DEAD"


def test_stale_running_jobs_are_reaped(clean_queue):
    retry, dead = _enqueue(max_attempts=3), _enqueue(max_attempts=1)
    with get_session_factory()() as db:
        queue.claim(db, "w", retry)
        queue.claim(db, "w", dead)
        db.execute(update(BackgroundJob).values(locked_at=datetime.now(UTC) - timedelta(hours=1)))
        db.commit()
        reaped = {job_id: status for job_id, _, _, status in queue.reap_stale(db, lease_seconds=60)}
    assert reaped == {retry: "QUEUED", dead: "DEAD"}
    assert _job(retry).last_error_code == "LEASE_EXPIRED"


# --- the document-analysis handler, through the worker ------------------------------------------------


def _document_job():
    """An uploaded document (stored for real) and a QUEUED processing job plus its background job."""
    from app.documents.storage import get_storage

    storage = get_storage()
    key = storage.new_key()
    data = text_pdf(PA_LINES + [f"Reference: {uuid4()}"])
    storage.save(key, data)
    with get_session_factory()() as db:
        owner = db.scalars(select(User).where(User.email == PROVIDER_A)).one()
        import hashlib

        doc = UploadedDocument(owner_user_id=owner.id, original_filename="queue.pdf", storage_key=key,
                               mime_type="application/pdf", size_bytes=len(data), page_count=1,
                               content_sha256=hashlib.sha256(data).hexdigest(),
                               expires_at=datetime.now(UTC) + timedelta(days=1))
        db.add(doc)
        db.flush()
        pj = DocumentProcessingJob(uploaded_document_id=doc.id, requested_by_user_id=owner.id, status="QUEUED")
        db.add(pj)
        db.flush()
        bg = queue.enqueue(db, "document_analysis", {"processing_job_id": str(pj.id)}, f"document_analysis:{pj.id}",
                           2)
        db.commit()
        return pj.id, bg


def _status(model, job_id):
    with get_session_factory()() as db:
        return db.get(model, job_id).status


def test_worker_runs_a_document_job(clean_queue, knowledge):
    pj, bg = _document_job()
    worker = Worker(get_settings(), worker_id="test-worker")
    assert worker.run_once() is True
    assert _status(BackgroundJob, bg) == "SUCCEEDED"
    assert _status(DocumentProcessingJob, pj) in ("COMPLETED", "COMPLETED_WITH_WARNINGS")
    assert worker.run_once() is False  # nothing left
    with get_session_factory()() as db:
        beat = db.get(WorkerHeartbeat, "test-worker")
        assert beat.jobs_succeeded == 1 and beat.mode == "worker"


class _FlakyStorage:
    def __init__(self, failures: int):
        from app.documents.storage import get_storage

        self.inner, self.failures = get_storage(), failures

    def read(self, key):
        if self.failures:
            self.failures -= 1
            raise StorageError("OSError")
        return self.inner.read(key)


def test_transient_storage_error_is_retried(clean_queue, knowledge):
    pj, bg = _document_job()
    worker = Worker(get_settings().model_copy(update={"job_retry_base_seconds": 1}), worker_id="w")
    storage = _FlakyStorage(failures=1)
    assert worker.run_once(context={"storage": storage})
    job = _job(bg)
    assert job.status == "QUEUED" and job.attempts == 1 and job.last_error_code == "STORAGE_UNAVAILABLE"
    assert _status(DocumentProcessingJob, pj) == "QUEUED"  # back in line, not failed
    with get_session_factory()() as db:
        db.execute(update(BackgroundJob).where(BackgroundJob.id == bg).values(run_after=datetime.now(UTC)))
        db.commit()
    assert worker.run_once(context={"storage": storage})
    assert _status(BackgroundJob, bg) == "SUCCEEDED"
    assert _status(DocumentProcessingJob, pj) in ("COMPLETED", "COMPLETED_WITH_WARNINGS")


def test_last_attempt_fails_the_document_job_honestly(clean_queue, knowledge):
    pj, bg = _document_job()
    worker = Worker(get_settings(), worker_id="w")
    storage = _FlakyStorage(failures=5)
    with get_session_factory()() as db:
        db.execute(update(BackgroundJob).where(BackgroundJob.id == bg).values(attempts=1))  # one attempt left
        db.commit()
    assert worker.run_once(context={"storage": storage})
    assert _status(BackgroundJob, bg) == "SUCCEEDED"  # the handler recorded the failure on the document job
    with get_session_factory()() as db:
        job = db.get(DocumentProcessingJob, pj)
        assert job.status == "FAILED" and job.error_code == "INTERNAL_ERROR"


def test_dead_letter_closes_a_stuck_document_job(clean_queue, knowledge):
    pj, bg = _document_job()
    with get_session_factory()() as db:  # a worker took it and then disappeared on its final attempt
        db.execute(update(BackgroundJob).where(BackgroundJob.id == bg).values(
            status="RUNNING", attempts=2, locked_by="gone", locked_at=datetime.now(UTC) - timedelta(hours=1)))
        db.execute(update(DocumentProcessingJob).where(DocumentProcessingJob.id == pj).values(status="RUNNING"))
        db.commit()
    Worker(get_settings(), worker_id="w").reap()
    assert _status(BackgroundJob, bg) == "DEAD"
    with get_session_factory()() as db:
        job = db.get(DocumentProcessingJob, pj)
        assert job.status == "FAILED" and "several attempts" in job.error_detail


def test_in_process_runner_runs_its_job_and_drains_others(clean_queue, knowledge):
    first, first_bg = _document_job()
    other, other_bg = _document_job()
    run_job_now(first_bg)
    assert _status(BackgroundJob, first_bg) == "SUCCEEDED" and _status(BackgroundJob, other_bg) == "SUCCEEDED"
    assert _status(DocumentProcessingJob, other) in ("COMPLETED", "COMPLETED_WITH_WARNINGS")

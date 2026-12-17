"""Queue operations on background_jobs. All state lives in PostgreSQL; there is no other service.

- enqueue: idempotent per idempotency_key (a second enqueue returns the existing job).
- claim: SELECT ... FOR UPDATE SKIP LOCKED, so concurrent workers never take the same job.
- fail: retry with exponential backoff (base * 2^(attempt-1)); after max_attempts the job is DEAD.
- reap_stale: a RUNNING job whose lease expired (its worker stopped) is retried or marked DEAD.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import BackgroundJob


@dataclass(frozen=True)
class ClaimedJob:
    id: UUID
    kind: str
    payload: dict[str, Any]
    attempt: int
    max_attempts: int

    @property
    def final_attempt(self) -> bool:
        return self.attempt >= self.max_attempts


def enqueue(db: Session, kind: str, payload: dict[str, Any], idempotency_key: str, max_attempts: int) -> UUID:
    """Adds the job to the caller's transaction; returns the id of the new or the existing job."""
    new_id = db.scalar(
        insert(BackgroundJob)
        .values(kind=kind, payload=payload, idempotency_key=idempotency_key, max_attempts=max_attempts)
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
        .returning(BackgroundJob.id)
    )
    if new_id is not None:
        return new_id
    return db.scalars(select(BackgroundJob.id).where(BackgroundJob.idempotency_key == idempotency_key)).one()


_CLAIM = text(
    """
    UPDATE background_jobs
       SET status = 'RUNNING', locked_by = :worker, locked_at = now(), attempts = attempts + 1,
           started_at = coalesce(started_at, now())
     WHERE id = (
        SELECT id FROM background_jobs
         WHERE status = 'QUEUED' AND run_after <= now() AND (CAST(:only AS uuid) IS NULL OR id = CAST(:only AS uuid))
         ORDER BY run_after, created_at
         FOR UPDATE SKIP LOCKED
         LIMIT 1)
    RETURNING id, kind, payload, attempts, max_attempts
    """
)


def claim(db: Session, worker_id: str, only: UUID | None = None) -> ClaimedJob | None:
    row = db.execute(_CLAIM, {"worker": worker_id, "only": str(only) if only else None}).one_or_none()
    db.commit()
    if row is None:
        return None
    return ClaimedJob(row.id, row.kind, dict(row.payload or {}), row.attempts, row.max_attempts)


def complete(db: Session, job_id: UUID) -> None:
    job = db.get(BackgroundJob, job_id)
    if job is None or job.status != "RUNNING":
        return
    job.status, job.locked_by, job.locked_at, job.finished_at = "SUCCEEDED", None, None, datetime.now(UTC)
    job.last_error_code = job.last_error_detail = None
    db.commit()


def fail(db: Session, job_id: UUID, code: str, detail: str, *, retry_base_seconds: int,
         retryable: bool = True) -> str:
    """Records a failed attempt. Returns the new status: QUEUED (will retry) or DEAD."""
    job = db.get(BackgroundJob, job_id)
    if job is None or job.status != "RUNNING":
        return job.status if job else "DEAD"
    job.last_error_code, job.last_error_detail = code[:50], detail[:200]
    job.locked_by = job.locked_at = None
    if retryable and job.attempts < job.max_attempts:
        job.status = "QUEUED"
        job.run_after = datetime.now(UTC) + timedelta(seconds=retry_base_seconds * 2 ** (job.attempts - 1))
    else:
        job.status, job.finished_at = "DEAD", datetime.now(UTC)
    db.commit()
    return job.status


_STALE = text(
    """
    UPDATE background_jobs
       SET status = CASE WHEN attempts < max_attempts THEN 'QUEUED' ELSE 'DEAD' END,
           finished_at = CASE WHEN attempts < max_attempts THEN NULL ELSE now() END,
           last_error_code = 'LEASE_EXPIRED',
           last_error_detail = 'The worker running this job stopped before it finished.',
           locked_by = NULL, locked_at = NULL, run_after = now()
     WHERE status = 'RUNNING' AND locked_at < now() - make_interval(secs => :lease)
    RETURNING id, kind, payload, status
    """
)


def reap_stale(db: Session, lease_seconds: int) -> list[tuple[UUID, str, dict[str, Any], str]]:
    rows = db.execute(_STALE, {"lease": lease_seconds}).all()
    db.commit()
    return [(r.id, r.kind, dict(r.payload or {}), r.status) for r in rows]

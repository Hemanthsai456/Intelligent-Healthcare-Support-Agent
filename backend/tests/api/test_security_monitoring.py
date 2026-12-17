"""IHSA 2.0 Phase 6 end to end: upload scanning and quarantine, worker mode, metrics, the operations report,
health probes, denial alerts and the hash-chained audit log."""

from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.documents.scanning import EICAR
from app.jobs.worker import Worker
from app.models import AuditLog, BackgroundJob, DocumentProcessingJob, UploadedDocument, User
from app.services import audit_integrity
from tests.conftest import ADMIN_A, MEMBER_A, MEMBER_B, PROVIDER_A
from tests.doc_helpers import PA_LINES, png, text_pdf
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres


@pytest.fixture
def configure(app):
    def apply(**overrides):
        base = {"document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000, **overrides}
        app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=base)

    apply()
    return apply


def _upload(client, auth, who, data, name="file.png", mime="image/png"):
    return client.post("/api/v1/documents", files={"file": (name, data, mime)}, headers=auth(who))


def _infected_png() -> bytes:
    return png(120, 60) + EICAR  # a valid image with the anti-virus test string appended


def test_flagged_upload_is_quarantined_and_blocked(client, auth, configure, knowledge):
    configure(malware_scanner="eicar-test")
    r = _upload(client, auth, PROVIDER_A, _infected_png())
    body = assert_error(r, 422, "FILE_QUARANTINED")
    doc_id = body["details"][0]["issue"]
    with get_session_factory()() as db:
        doc = db.get(UploadedDocument, doc_id)
        assert doc.scan_status == "QUARANTINED" and doc.storage_key.startswith("quarantine/")
        assert doc.scan_engine == "eicar-test" and doc.scan_signature == "Eicar-Test-Signature"
    event = latest_audit("DOCUMENT_QUARANTINED", doc_id)
    assert event.outcome == "DENIED" and event.reason_code == "MALWARE_DETECTED"

    listed = {d["document_id"]: d for d in client.get("/api/v1/documents", headers=auth(PROVIDER_A)).json()["items"]}
    assert listed[doc_id]["scan_status"] == "QUARANTINED"
    assert_error(client.post(f"/api/v1/documents/{doc_id}/analyze", headers=auth(PROVIDER_A)), 409,
                 "DOCUMENT_QUARANTINED")
    assert_error(client.get(f"/api/v1/documents/{doc_id}/text", headers=auth(PROVIDER_A)), 409,
                 "DOCUMENT_QUARANTINED")
    # Uploading the same file again is refused the same way, and nothing new is stored.
    assert_error(_upload(client, auth, PROVIDER_A, _infected_png()), 422, "FILE_QUARANTINED")


def test_clean_upload_records_the_scan(client, auth, configure, knowledge):
    configure(malware_scanner="eicar-test")
    r = _upload(client, auth, PROVIDER_A, text_pdf(PA_LINES + [str(uuid4())]), "ok.pdf", "application/pdf")
    assert r.status_code == 201 and r.json()["scan_status"] == "CLEAN" and r.json()["scan_engine"] == "eicar-test"


def test_without_a_scanner_uploads_are_marked_not_scanned(client, auth, configure, knowledge):
    r = _upload(client, auth, MEMBER_A, png(130, 70))
    assert r.status_code == 201 and r.json()["scan_status"] == "NOT_SCANNED" and r.json()["scan_engine"] is None


def test_unreachable_scanner_blocks_uploads_when_required(client, auth, configure, knowledge):
    configure(malware_scanner="clamav", clamav_port=1, clamav_timeout_seconds=0.5, malware_scan_required=True)
    with get_session_factory()() as db:
        before = db.scalar(select(text("count(*)")).select_from(UploadedDocument))
    assert_error(_upload(client, auth, MEMBER_A, png(140, 70)), 503, "SCAN_UNAVAILABLE")
    with get_session_factory()() as db:
        assert db.scalar(select(text("count(*)")).select_from(UploadedDocument)) == before
    assert latest_audit("DOCUMENT_UPLOAD_REJECTED").reason_code == "SCAN_UNAVAILABLE"

    configure(malware_scanner="clamav", clamav_port=1, clamav_timeout_seconds=0.5, malware_scan_required=False)
    r = _upload(client, auth, MEMBER_A, png(141, 70))
    assert r.status_code == 201 and r.json()["scan_status"] == "NOT_SCANNED" and r.json()["scan_engine"] == "clamav"


def test_worker_mode_leaves_the_job_for_the_worker(client, auth, configure, knowledge):
    configure(job_runner="worker")
    doc = _upload(client, auth, PROVIDER_A, text_pdf(PA_LINES + [str(uuid4())]), "w.pdf", "application/pdf").json()
    r = client.post(f"/api/v1/documents/{doc['document_id']}/analyze", headers=auth(PROVIDER_A))
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    with get_session_factory()() as db:
        assert db.get(DocumentProcessingJob, job_id).status == "QUEUED"
        bg = db.scalars(select(BackgroundJob).where(BackgroundJob.idempotency_key == f"document_analysis:{job_id}")
                        ).one()
        assert bg.status == "QUEUED" and bg.payload == {"processing_job_id": job_id}
    assert Worker(get_settings(), worker_id="api-test-worker").run_once(bg.id)
    with get_session_factory()() as db:
        assert db.get(DocumentProcessingJob, job_id).status in ("COMPLETED", "COMPLETED_WITH_WARNINGS")


def test_metrics_endpoint(client, auth, knowledge):
    client.get("/api/v1/health")
    r = client.get("/api/v1/metrics", headers=auth(ADMIN_A))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    body = r.text
    assert 'ihsa_http_requests_total{method="GET",route="/health",status="200"}' in body  # router-relative template
    for name in ("ihsa_background_jobs{", "ihsa_uploaded_documents{", "ihsa_security_alerts_active{",
                 "# TYPE ihsa_http_request_duration_seconds histogram"):
        assert name in body
    assert "@example.test" not in body
    assert client.get("/api/v1/metrics", headers=auth(MEMBER_A)).status_code == 403
    assert client.get("/api/v1/metrics").status_code == 401


def test_operations_report(client, auth, knowledge):
    r = client.get("/api/v1/admin/operations", headers=auth(ADMIN_A))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"queue", "workers", "documents", "assistant", "http", "audit_chain", "alerts"}
    assert body["audit_chain"]["ok"] is True and body["audit_chain"]["events_checked"] > 0
    assert any(a["kind"] == "MALWARE_SCAN_NOT_ACTIVE" for a in body["alerts"])
    assert client.get("/api/v1/admin/operations", headers=auth(PROVIDER_A)).status_code == 403


def test_health_probes(client):
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200, ready.text
    assert ready.json()["checks"] == {"database": "ok", "schema_version": "ok", "document_storage": "ok"}


def test_repeated_denials_raise_one_alert(client, auth, knowledge):
    threshold = get_settings().alert_denials_threshold
    for _ in range(threshold + 2):  # MEMBER_B probing MEMBER_A's claim: each lookup is a recorded denial
        assert client.get("/api/v1/claims/SYN-CLM-2026-000101", headers=auth(MEMBER_B)).status_code == 404
    window = get_settings().alert_denials_window_minutes
    with get_session_factory()() as db:  # earlier tests may already have pushed this account over the line
        member_b = db.scalar(select(User.id).where(User.email == MEMBER_B))
        raised = db.scalars(select(AuditLog).where(
            AuditLog.action == "SECURITY_ALERT_RAISED", AuditLog.resource_ref == str(member_b),
            AuditLog.occurred_at >= text(f"now() - interval '{window} minutes'"))).all()
    assert len(raised) == 1, "exactly one alert when the threshold is crossed, not one per later denial"
    assert raised[0].reason_code == "REPEATED_ACCESS_DENIED" and raised[0].event_metadata["denial_count"] == threshold
    ops = client.get("/api/v1/admin/operations", headers=auth(ADMIN_A)).json()
    assert any(a["kind"] == "REPEATED_ACCESS_DENIED" for a in ops["alerts"])


def test_audit_chain_detects_edits_and_deletions(database):
    with get_session_factory()() as db:
        assert audit_integrity.verify(db).ok
        db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only"))
        last = db.scalar(text("SELECT max(chain_position) FROM audit_logs"))
        db.execute(text("UPDATE audit_logs SET action = 'EDITED' WHERE chain_position = :p"), {"p": last - 1})
        report = audit_integrity.verify(db)
        assert not report.ok and any("edited" in p for p in report.problems)
        db.rollback()

        db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only"))
        db.execute(text("DELETE FROM audit_logs WHERE chain_position = :p"), {"p": last - 1})
        report = audit_integrity.verify(db)
        assert not report.ok and any("deleted" in p for p in report.problems)
        db.rollback()

        db.execute(text("SET LOCAL ihsa.allow_audit_purge = 'on'"))  # the retention purge removes the oldest
        db.execute(text("DELETE FROM audit_logs WHERE chain_position <= 2"))
        report = audit_integrity.verify(db)
        assert report.ok and report.starts_after_purge and report.first_position == 3
        db.rollback()


def test_application_cannot_choose_chain_values(database):
    with get_session_factory()() as db:
        db.add(AuditLog(action="TEST_EVENT", outcome="SUCCESS", chain_position=1, prev_hash="0" * 64,
                        entry_hash="f" * 64))
        db.commit()
        event = db.scalars(select(AuditLog).where(AuditLog.action == "TEST_EVENT").order_by(AuditLog.id.desc())).first()
        assert event.chain_position > 1 and event.entry_hash != "f" * 64
        assert audit_integrity.verify(db).ok

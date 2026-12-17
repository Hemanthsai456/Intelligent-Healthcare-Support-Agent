"""Operations monitoring (IHSA 2.0 Phase 6): figures read from the database at request time, shared by every
process, plus this process's in-memory request timings. Counts, enums, timings and identifiers only; no
question text, document content, file names or e-mail addresses."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.metrics import HTTP_LATENCY, gauge_lines
from app.services import audit_integrity, security_alerts

WINDOW = timedelta(hours=24)
WORKER_STALE_SECONDS = 60


def _rows(db: Session, sql: str, **params: Any) -> list[Any]:
    return list(db.execute(text(sql), params).all())


def _queue(db: Session) -> dict[str, Any]:
    by_status = {r.status: r.n for r in _rows(db, "SELECT status, count(*) AS n FROM background_jobs GROUP BY status")}
    oldest = db.scalar(text("SELECT extract(epoch FROM now() - min(created_at)) FROM background_jobs "
                            "WHERE status = 'QUEUED'"))
    dead = _rows(db, """SELECT id, kind, attempts, last_error_code, finished_at FROM background_jobs
                        WHERE status = 'DEAD' ORDER BY finished_at DESC NULLS LAST LIMIT 10""")
    retrying = db.scalar(text("SELECT count(*) FROM background_jobs WHERE status = 'QUEUED' AND attempts > 0")) or 0
    return {
        "counts": {s: by_status.get(s, 0) for s in ("QUEUED", "RUNNING", "SUCCEEDED", "DEAD")},
        "retrying": retrying,
        "oldest_queued_seconds": round(float(oldest), 1) if oldest is not None else None,
        "dead_jobs": [{"job_id": str(r.id), "kind": r.kind, "attempts": r.attempts, "error_code": r.last_error_code,
                       "finished_at": r.finished_at} for r in dead],
    }


def _workers(db: Session) -> list[dict[str, Any]]:
    rows = _rows(db, """SELECT worker_id, mode, last_seen_at, jobs_succeeded, jobs_failed,
                               extract(epoch FROM now() - last_seen_at) AS age
                          FROM worker_heartbeats ORDER BY last_seen_at DESC LIMIT 10""")
    return [{"worker_id": r.worker_id, "mode": r.mode, "last_seen_at": r.last_seen_at,
             "seconds_since_seen": round(float(r.age), 1), "jobs_succeeded": r.jobs_succeeded,
             "jobs_failed": r.jobs_failed} for r in rows]


def _documents(db: Session, since: datetime) -> dict[str, Any]:
    scans = {r.scan_status: r.n for r in _rows(
        db, "SELECT scan_status, count(*) AS n FROM uploaded_documents WHERE deleted_at IS NULL GROUP BY scan_status")}
    jobs = {r.status: r.n for r in _rows(
        db, "SELECT status, count(*) AS n FROM document_processing_jobs WHERE created_at >= :since GROUP BY status",
        since=since)}
    timing = db.execute(text(
        """SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM completed_at - started_at)) AS p50,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM completed_at - started_at)) AS p95,
                  coalesce(sum(pages_ocr), 0) AS ocr_pages
             FROM document_processing_jobs
            WHERE created_at >= :since AND started_at IS NOT NULL AND completed_at IS NOT NULL"""),
        {"since": since}).one()
    quarantined = _rows(db, """SELECT d.id, d.scan_engine, d.scan_signature, d.created_at, u.role
                                 FROM uploaded_documents d JOIN users u ON u.id = d.owner_user_id
                                WHERE d.scan_status = 'QUARANTINED' AND d.deleted_at IS NULL
                                ORDER BY d.created_at DESC LIMIT 10""")
    return {
        "scan_status": {s: scans.get(s, 0) for s in ("CLEAN", "NOT_SCANNED", "QUARANTINED")},
        "analysis_jobs_24h": jobs,
        "analysis_seconds_p50": round(float(timing.p50), 2) if timing.p50 is not None else None,
        "analysis_seconds_p95": round(float(timing.p95), 2) if timing.p95 is not None else None,
        "ocr_pages_24h": int(timing.ocr_pages),
        "quarantined": [{"document_id": str(r.id), "engine": r.scan_engine, "signature": r.scan_signature,
                         "uploaded_at": r.created_at, "owner_role": r.role} for r in quarantined],
    }


def _assistant(db: Session, since: datetime) -> dict[str, Any]:
    row = db.execute(text(
        """SELECT count(*) AS answers,
                  count(*) FILTER (WHERE evidence_status IN ('INSUFFICIENT', 'CONFLICTING')) AS unsupported,
                  count(*) FILTER (WHERE escalation_offered) AS escalations,
                  percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
             FROM conversation_messages
            WHERE sender = 'ASSISTANT' AND created_at >= :since"""), {"since": since}).one()
    by_evidence = {r.evidence_status or "NONE": r.n for r in _rows(
        db, """SELECT evidence_status, count(*) AS n FROM conversation_messages
               WHERE sender = 'ASSISTANT' AND created_at >= :since GROUP BY evidence_status""", since=since)}
    tools = {r.result_status: r.n for r in _rows(
        db, "SELECT result_status, count(*) AS n FROM tool_invocations WHERE created_at >= :since GROUP BY 1",
        since=since)}
    answers = int(row.answers)
    return {
        "answers_24h": answers,
        "by_evidence_status": by_evidence,
        # Questions the documents could not support (the assistant said so instead of answering). Whether an
        # answer that *was* given is truly supported can't be measured live; see the evaluation reports.
        "insufficient_or_conflicting_24h": int(row.unsupported),
        "insufficient_or_conflicting_rate": round(row.unsupported / answers, 3) if answers else None,
        "escalations_24h": int(row.escalations),
        "latency_ms_p50": round(float(row.p50)) if row.p50 is not None else None,
        "latency_ms_p95": round(float(row.p95)) if row.p95 is not None else None,
        "tool_results_24h": tools,
        "tool_failures_24h": sum(n for s, n in tools.items() if s not in ("SUCCEEDED", "CONFIRMATION_REQUIRED")),
    }


def _http() -> list[dict[str, Any]]:
    out = []
    for key in HTTP_LATENCY.keys():
        _, total, n = HTTP_LATENCY.snapshot(route=key[0])
        out.append({"route": key[0], "requests": n, "mean_ms": round(total / n * 1000, 1) if n else None,
                    "p95_ms_upper_bound": (lambda b: None if b is None else round(b * 1000))(
                        HTTP_LATENCY.quantile(0.95, key))})
    return sorted(out, key=lambda r: -int(r["requests"] or 0))[:15]


def _alerts(settings: Settings, queue: dict[str, Any], workers: list[dict[str, Any]], docs: dict[str, Any],
            chain: audit_integrity.ChainReport, security: list[security_alerts.SecurityAlert]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []

    def add(kind: str, severity: str, message: str, **extra: Any) -> None:
        alerts.append({"kind": kind, "severity": severity, "message": message, **extra})

    if not chain.ok:
        add("AUDIT_CHAIN_BROKEN", "critical", f"The audit chain check found {len(chain.problems)} problem(s).")
    for a in security:
        add(a.kind, "high", f"{a.count} events within {settings.alert_denials_window_minutes} minutes.",
            subject=a.subject, count=a.count, last_at=a.last_at)
    if queue["counts"]["DEAD"]:
        add("DEAD_LETTER_JOBS", "high", f"{queue['counts']['DEAD']} background job(s) failed every attempt.")
    oldest = queue["oldest_queued_seconds"]
    if oldest is not None and oldest > settings.alert_queue_stalled_minutes * 60:
        add("QUEUE_STALLED", "high", f"A job has waited {round(oldest / 60)} minutes to start.")
    live = [w for w in workers if w["mode"] == "worker" and w["seconds_since_seen"] < WORKER_STALE_SECONDS]
    if settings.job_runner == "worker" and not live:
        add("WORKER_MISSING", "high", "JOB_RUNNER=worker but no worker process has reported in the last minute.")
    if docs["scan_status"]["QUARANTINED"]:
        add("UPLOADS_QUARANTINED", "medium", f"{docs['scan_status']['QUARANTINED']} upload(s) held in quarantine.")
    if settings.malware_scanner != "clamav":
        add("MALWARE_SCAN_NOT_ACTIVE", "info",
            "Uploads are not scanned by an anti-virus engine (MALWARE_SCANNER="
            f"{settings.malware_scanner}); they are stored as NOT_SCANNED.")
    return alerts


def operations(db: Session, settings: Settings) -> dict[str, Any]:
    now = datetime.now(UTC)
    since = now - WINDOW
    queue, workers, docs = _queue(db), _workers(db), _documents(db, since)
    chain = audit_integrity.verify(db)
    security = security_alerts.active_alerts(db, settings, now)
    return {
        "generated_at": now,
        "job_runner": settings.job_runner,
        "malware_scanner": settings.malware_scanner,
        "queue": queue,
        "workers": workers,
        "documents": docs,
        "assistant": _assistant(db, since),
        "http": _http(),
        "audit_chain": {"ok": chain.ok, "events_checked": chain.events_checked, "first_position": chain.first_position,
                        "last_position": chain.last_position, "head_hash": chain.head_hash,
                        "starts_after_purge": chain.starts_after_purge, "problems": chain.problems},
        "alerts": _alerts(settings, queue, workers, docs, chain, security),
    }


def prometheus_lines(db: Session, settings: Settings) -> list[str]:
    """Database-derived gauges appended to the in-process metrics on GET /metrics. The audit chain is not
    verified on every scrape (it reads the whole table); the dashboard and the CLI do that."""
    since = datetime.now(UTC) - WINDOW
    queue = _queue(db)
    docs = _documents(db, since)
    assistant = _assistant(db, since)
    workers = _workers(db)
    security = security_alerts.active_alerts(db, settings)
    lines: list[str] = []
    lines += gauge_lines("ihsa_background_jobs", "Background jobs by status.",
                         [({"status": s}, n) for s, n in queue["counts"].items()])
    lines += gauge_lines("ihsa_background_job_oldest_queued_seconds", "Age of the oldest queued job (0 if none).",
                         [({}, queue["oldest_queued_seconds"] or 0)])
    lines += gauge_lines("ihsa_worker_seconds_since_seen", "Seconds since each worker last reported.",
                         [({"worker_id": w["worker_id"], "mode": w["mode"]}, w["seconds_since_seen"]) for w in workers])
    lines += gauge_lines("ihsa_uploaded_documents", "Stored uploads by malware-scan status.",
                         [({"scan_status": s}, n) for s, n in docs["scan_status"].items()])
    lines += gauge_lines("ihsa_document_analysis_jobs_24h", "Document analysis jobs created in the last 24 h.",
                         [({"status": s}, n) for s, n in docs["analysis_jobs_24h"].items()])
    lines += gauge_lines("ihsa_document_analysis_seconds_24h", "Document analysis duration, last 24 h.",
                         [({"quantile": q}, v) for q, v in (("0.5", docs["analysis_seconds_p50"]),
                                                             ("0.95", docs["analysis_seconds_p95"])) if v is not None])
    lines += gauge_lines("ihsa_document_ocr_pages_24h", "Pages read by OCR in the last 24 h.",
                         [({}, docs["ocr_pages_24h"])])
    lines += gauge_lines("ihsa_assistant_answers_24h", "Assistant answers in the last 24 h by evidence status.",
                         [({"evidence_status": s}, n) for s, n in assistant["by_evidence_status"].items()])
    lines += gauge_lines("ihsa_assistant_escalations_24h", "Answers that offered a person, last 24 h.",
                         [({}, assistant["escalations_24h"])])
    lines += gauge_lines("ihsa_tool_failures_24h", "Tool executions that did not succeed, last 24 h.",
                         [({}, assistant["tool_failures_24h"])])
    lines += gauge_lines("ihsa_security_alerts_active", "Accounts over the denial / login-failure threshold.",
                         [({"kind": k}, sum(a.kind == k for a in security))
                          for k in ("REPEATED_ACCESS_DENIED", "REPEATED_LOGIN_FAILURES")])
    return lines

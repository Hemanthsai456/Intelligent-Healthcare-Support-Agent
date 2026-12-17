"""Background job worker (IHSA 2.0 Phase 6).

Run as a separate process:  python -m app.jobs.worker            (polls until stopped with Ctrl+C / SIGTERM)
                            python -m app.jobs.worker --once     (runs at most one job, for scripts and tests)
With JOB_RUNNER=in_process the API runs `run_job_now` after the request instead, through the same queue
(claim, retry, dead-letter), so both modes behave the same apart from which process does the work."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.metrics import JOB_DURATION, JOB_RUNS
from app.db.session import get_session_factory
from app.jobs import queue
from app.jobs.errors import RetryableJobError
from app.jobs.handlers import HANDLERS

logger = logging.getLogger("app.worker")

_HEARTBEAT = text(
    """
    INSERT INTO worker_heartbeats (worker_id, mode, started_at, last_seen_at, jobs_succeeded, jobs_failed)
    VALUES (:w, :mode, now(), now(), :ok, :failed)
    ON CONFLICT (worker_id) DO UPDATE SET last_seen_at = now(), mode = EXCLUDED.mode,
        jobs_succeeded = worker_heartbeats.jobs_succeeded + EXCLUDED.jobs_succeeded,
        jobs_failed = worker_heartbeats.jobs_failed + EXCLUDED.jobs_failed
    """
)


class Worker:
    def __init__(self, settings: Settings | None = None, *, mode: str = "worker", worker_id: str | None = None) -> None:
        self.settings = settings or get_settings()
        self.mode = mode
        self.worker_id = worker_id or f"{socket.gethostname()[:40]}:{os.getpid()}:{mode}"
        self.lease_seconds = 2 * self.settings.job_timeout_seconds + 30

    def heartbeat(self, ok: int = 0, failed: int = 0) -> None:
        with get_session_factory()() as db:
            db.execute(_HEARTBEAT, {"w": self.worker_id, "mode": self.mode, "ok": ok, "failed": failed})
            db.commit()

    def reap(self) -> None:
        with get_session_factory()() as db:
            for job_id, kind, payload, status in queue.reap_stale(db, self.lease_seconds):
                logger.warning("background_job_lease_expired", extra={"job_id": str(job_id), "kind": kind,
                                                                      "result_status": status})
                if status == "DEAD" and kind in HANDLERS:
                    HANDLERS[kind].on_dead(payload)

    def run_once(self, only: UUID | None = None, context: dict[str, Any] | None = None) -> bool:
        """Claims and runs at most one job. Returns True if a job was run."""
        self.reap()
        with get_session_factory()() as db:
            job = queue.claim(db, self.worker_id, only)
        if job is None:
            return False
        handler = HANDLERS.get(job.kind)
        started = time.perf_counter()
        outcome = "succeeded"
        try:
            if handler is None:
                raise RuntimeError("unknown job kind")
            handler.run(job.payload, job.final_attempt, **(context or {}))
        except Exception as exc:  # noqa: BLE001 - every failure is recorded on the job
            retryable = isinstance(exc, RetryableJobError) or handler is not None
            code = exc.code if isinstance(exc, RetryableJobError) else type(exc).__name__.upper()[:50]
            detail = exc.detail if isinstance(exc, RetryableJobError) else "The job failed unexpectedly."
            with get_session_factory()() as db:
                status = queue.fail(db, job.id, code, detail, retry_base_seconds=self.settings.job_retry_base_seconds,
                                    retryable=retryable)
            outcome = "retry" if status == "QUEUED" else "dead"
            logger.warning("background_job_failed", extra={"job_id": str(job.id), "kind": job.kind, "attempt":
                                                           job.attempt, "error_type": code, "result_status": status})
            if status == "DEAD" and handler is not None:
                handler.on_dead(job.payload)
        else:
            with get_session_factory()() as db:
                queue.complete(db, job.id)
        elapsed = time.perf_counter() - started
        JOB_RUNS.inc(kind=job.kind, outcome=outcome)
        JOB_DURATION.observe(elapsed, kind=job.kind)
        logger.info("background_job_attempt", extra={"job_id": str(job.id), "kind": job.kind, "attempt": job.attempt,
                                                     "result_status": outcome, "latency_ms": round(elapsed * 1000, 1)})
        self.heartbeat(ok=int(outcome == "succeeded"), failed=int(outcome != "succeeded"))
        return True

    def run_forever(self, stop: threading.Event) -> None:
        logger.info("worker_started", extra={"worker_id": self.worker_id})
        self.heartbeat()
        last_beat = time.monotonic()
        while not stop.is_set():
            try:
                ran = self.run_once()
            except Exception as exc:  # noqa: BLE001 - e.g. the database is briefly unavailable: wait, retry
                logger.error("worker_loop_error", extra={"error_type": type(exc).__name__})
                ran = False
            if time.monotonic() - last_beat > 15:
                try:
                    self.heartbeat()
                except Exception:  # noqa: BLE001, S110 - heartbeat is best effort
                    pass
                last_beat = time.monotonic()
            if not ran:
                stop.wait(self.settings.worker_poll_seconds)
        logger.info("worker_stopped", extra={"worker_id": self.worker_id})


def run_job_now(job_id: UUID, *, drain: int = 5, **context: Any) -> None:
    """JOB_RUNNER=in_process: run this queued job in the API process, including its retries (waiting out the
    backoff), then up to `drain` other due jobs (e.g. ones requeued after an earlier process stopped).
    There is no polling loop in this mode, so a job is only picked up when some request triggers this."""
    worker = Worker(context.get("settings"), mode="in_process",
                    worker_id=f"{socket.gethostname()[:40]}:{os.getpid()}:api")
    try:
        while worker.run_once(job_id, context):
            with get_session_factory()() as db:
                row = db.execute(text("SELECT status, run_after FROM background_jobs WHERE id = :id"),
                                 {"id": job_id}).one_or_none()
            if row is None or row.status != "QUEUED":
                break
            delay = (row.run_after - datetime.now(UTC)).total_seconds()
            time.sleep(max(0.0, min(delay, worker.settings.job_retry_base_seconds * 8)))
        for _ in range(drain):
            if not worker.run_once(context=context):
                break
    except Exception as exc:  # noqa: BLE001 - BackgroundTasks must never raise; the job stays queued/reaped
        logger.error("in_process_job_error", extra={"error_type": type(exc).__name__})


def main() -> None:
    parser = argparse.ArgumentParser(description="IHSA background job worker")
    parser.add_argument("--once", action="store_true", help="run at most one job and exit")
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    worker = Worker(settings)
    if args.once:
        worker.run_once()
        return
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    worker.run_forever(stop)


if __name__ == "__main__":
    main()

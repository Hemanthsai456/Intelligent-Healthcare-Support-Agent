"""IHSA 2.0 Phase 6: PostgreSQL-backed background job queue and worker heartbeats.

A job carries identifiers only (never document text or personal data). Workers claim jobs with
SELECT ... FOR UPDATE SKIP LOCKED, so several workers never run the same job. A failed attempt is retried
with exponential backoff; after max_attempts the job is DEAD (the dead-letter state) and stays for review."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import CreatedAt, UUIDPrimaryKey

BACKGROUND_JOB_STATUSES = ("QUEUED", "RUNNING", "SUCCEEDED", "DEAD")
BACKGROUND_JOB_KINDS = ("document_analysis",)


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class BackgroundJob(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "background_jobs"
    __table_args__ = (
        CheckConstraint(f"status IN ({_in(BACKGROUND_JOB_STATUSES)})", name="status_valid"),
        CheckConstraint(f"kind IN ({_in(BACKGROUND_JOB_KINDS)})", name="kind_valid"),
        CheckConstraint("attempts >= 0 AND max_attempts >= 1 AND attempts <= max_attempts", name="attempts_valid"),
        CheckConstraint("(status = 'RUNNING') = (locked_at IS NOT NULL)", name="lock_iff_running"),
        Index("ix_background_jobs_status_run_after", "status", "run_after"),
    )

    kind: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True)
    status: Mapped[str] = mapped_column(Text, server_default=text("'QUEUED'"))
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(server_default=text("3"))
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_by: Mapped[str | None] = mapped_column(String(80))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(50))
    last_error_detail: Mapped[str | None] = mapped_column(String(200))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    mode: Mapped[str] = mapped_column(String(20))  # "worker" (separate process) or "in_process"
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    jobs_succeeded: Mapped[int] = mapped_column(server_default=text("0"))
    jobs_failed: Mapped[int] = mapped_column(server_default=text("0"))

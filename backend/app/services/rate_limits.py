"""Hourly limits for work that costs time or money, counted from rows that are written anyway (audit events).

No extra infrastructure: the count is per account and survives a restart. Two requests at the same instant can both pass
the last free place, so a limit can be exceeded by the number of simultaneous requests, never by more."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import RateLimitedError
from app.models import AuditLog


def enforce_hourly(db: Session, user_id: UUID, action: str, limit: int, message: str) -> None:
    since = datetime.now(UTC) - timedelta(hours=1)
    used = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.actor_user_id == user_id, AuditLog.occurred_at >= since, AuditLog.action == action)) or 0
    if used >= limit:
        db.rollback()
        raise RateLimitedError(message, headers={"Retry-After": "600"})

"""Security alerts computed from the audit log (IHSA 2.0 Phase 6).

- REPEATED_ACCESS_DENIED: one account was denied access ALERT_DENIALS_THRESHOLD times or more within
  ALERT_DENIALS_WINDOW_MINUTES (e.g. probing other people's claim numbers).
- REPEATED_LOGIN_FAILURES: the same e-mail (hashed) failed to sign in that often within the window.
The moment an account crosses the threshold a SECURITY_ALERT_RAISED audit event and a WARNING log line are
written once; the operations dashboard lists the alerts active in the current window. Nothing is blocked
automatically here (login lockout already exists); a person decides what to do."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings

logger = logging.getLogger("app.security")


@dataclass(frozen=True)
class SecurityAlert:
    kind: str
    subject: str  # a user id or an e-mail hash: never an e-mail address
    count: int
    first_at: datetime
    last_at: datetime


_DENIALS = text(
    """
    SELECT 'REPEATED_ACCESS_DENIED' AS kind, actor_user_id::text AS subject, count(*) AS n,
           min(occurred_at) AS first_at, max(occurred_at) AS last_at
      FROM audit_logs
     WHERE outcome = 'DENIED' AND actor_user_id IS NOT NULL AND occurred_at >= :since
       AND action <> 'DOCUMENT_QUARANTINED'
     GROUP BY actor_user_id HAVING count(*) >= :threshold
    UNION ALL
    SELECT 'REPEATED_LOGIN_FAILURES', metadata->>'email_hash', count(*), min(occurred_at), max(occurred_at)
      FROM audit_logs
     WHERE action = 'AUTH_LOGIN_FAILED' AND occurred_at >= :since AND metadata ? 'email_hash'
     GROUP BY metadata->>'email_hash' HAVING count(*) >= :threshold
     ORDER BY 3 DESC
    """
)


def active_alerts(db: Session, settings: Settings, now: datetime | None = None) -> list[SecurityAlert]:
    since = (now or datetime.now(UTC)) - timedelta(minutes=settings.alert_denials_window_minutes)
    rows = db.execute(_DENIALS, {"since": since, "threshold": settings.alert_denials_threshold}).all()
    return [SecurityAlert(r.kind, r.subject, r.n, r.first_at, r.last_at) for r in rows]


def check_after_denial(session: Session, actor_user_id: UUID) -> int | None:
    """Called after a DENIED event is written. Returns the count when this event crossed the threshold."""
    settings = get_settings()
    since = datetime.now(UTC) - timedelta(minutes=settings.alert_denials_window_minutes)
    count = session.scalar(
        text("SELECT count(*) FROM audit_logs WHERE outcome = 'DENIED' AND actor_user_id = :u "
             "AND occurred_at >= :since AND action <> 'DOCUMENT_QUARANTINED'"),
        {"u": actor_user_id, "since": since},
    ) or 0
    if count != settings.alert_denials_threshold:
        return None
    logger.warning("security_alert", extra={"alert": "REPEATED_ACCESS_DENIED", "actor_user_id": str(actor_user_id),
                                            "denial_count": count,
                                            "window_minutes": settings.alert_denials_window_minutes})
    return count

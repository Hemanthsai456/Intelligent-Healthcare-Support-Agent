"""Audit event recording (FR-031, doc 09 §5).

Events are written in their own short transaction so that a denial is recorded even though the
request itself fails. Audit is mandatory: if an event cannot be stored, the request fails with a
500 instead of returning data without a trace (fail closed).
"""

from __future__ import annotations

import logging
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.metrics import ACCESS_DENIED
from app.core.request_context import current_request_id
from app.db.session import get_side_session_factory
from app.models import AuditLog
from app.models.enums import AuditOutcome

logger = logging.getLogger(__name__)

# Only these metadata keys may be stored; content fields (messages, documents, values) never are.
ALLOWED_METADATA_KEYS = frozenset({
    "email_hash", "ip_hash", "route", "required_permissions", "result_count", "status_filter", "benefit_category",
    # Phase 4 (chat / knowledge): identifiers, enums and counts only, never text.
    "intent", "answer_type", "evidence_status", "latency_ms", "document_ids", "chunk_count", "failed_count",
    "citation_check",
    # Phase 5 (tools, cases): names, enums and public references only.
    "tool_name", "result_status", "requested_by", "category", "escalation_reason", "procedure_code",
    "idempotent_replay",
    # Phase 6 (documents, readiness): types, sizes, enums and counts only, never document content.
    "mime_type", "size_bytes", "declared_purpose", "job_status", "document_type", "readiness_status",
    "satisfied_count", "missing_count", "unreadable_count", "manual_review_count", "document_count",
    # Phase 7 (case workflow): status values only; notes are never audited.
    "from_status", "to_status",
    # Phase 8 (feedback): the rating only, never the comment.
    "rating",
    # IHSA 2.0 Phase 3 (document AI): counts, enums and field names only, never values or document content.
    "review_count", "quality_status", "decision", "item_type", "field_name",
    # IHSA 2.0 Phase 4 (evidence-linked readiness): counts and codes only.
    "contradiction_count", "requirement_code",
    # IHSA 2.0 Phase 5 (search and version comparison): versions, counts and enums only, never query text.
    "from_version", "to_version", "changed_section_count", "affected_requirement_count", "rewritten",
    # IHSA 2.0 Phase 6 (security and monitoring): scan verdicts and alert counts only.
    "scan_result", "denial_count", "window_minutes",
    # IHSA 2.0 Phase 9 (handoff summary, similar cases): counts only, never summary text.
    "statement_count", "candidate_count", "shown_count",
    # IHSA 2.0 Phase 10 (explanations, download links, PII helper): counts, kinds and expiry only, never text.
    "search_count", "step_count", "finding_count", "expires_in_seconds", "pii_kinds", "pii_count",
    # IHSA 2.0 Phase 12 (voice input): audio size, length and language only, never the audio or the words.
    "audio_ms", "language", "speech_engine",
    # Denial Explanation Assistant, Phase 2: types, statuses and counts only, never a value or a quote.
    "notice_type", "classification_status", "correction_count", "conflict_count",
    # Denial evidence (Phase 3): categories, statuses and counts; never text.
    "assessment_status", "evidence_count", "reason_categories",
    # Denial explanations (Phase 4): statuses, languages, counts and the topic name; never a question or an answer.
    "generation_method", "validation_status", "explanation_status", "question_topic", "problem_count",
    # Human review (Phase 6): the kind of evidence check and counts; never a value, a reason or an explanation.
    "evidence_check", "requested_count",
})


class AuditActor(Protocol):
    @property
    def user_id(self) -> UUID: ...

    @property
    def role(self) -> str: ...


class AuditWriteError(AppError):
    status_code = 500
    code = "INTERNAL_ERROR"
    message = "An unexpected error occurred."


class AuditService:
    @staticmethod
    def build(
        action: str,
        outcome: AuditOutcome,
        *,
        actor: AuditActor | None = None,
        resource_type: str | None = None,
        resource_ref: str | None = None,
        reason_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        metadata = metadata or {}
        unknown = set(metadata) - ALLOWED_METADATA_KEYS
        if unknown:
            raise ValueError(f"audit metadata keys not allowlisted: {sorted(unknown)}")
        if outcome is AuditOutcome.DENIED:
            ACCESS_DENIED.inc(reason=(reason_code or action)[:50])
        return AuditLog(
            request_id=current_request_id(),
            actor_user_id=actor.user_id if actor else None,
            actor_role=actor.role if actor else None,
            action=action,
            resource_type=resource_type,
            resource_ref=resource_ref[:80] if resource_ref else None,
            outcome=outcome.value,
            reason_code=reason_code,
            event_metadata=metadata,
        )

    def add_to_transaction(self, session, action: str, outcome: AuditOutcome, **kwargs: Any) -> None:
        """Adds the event to the caller's transaction: it commits (or rolls back) together with the
        business write it describes, so an audit row can never claim a write that did not happen."""
        session.add(self.build(action, outcome, **kwargs))

    def record(
        self,
        action: str,
        outcome: AuditOutcome,
        *,
        actor: AuditActor | None = None,
        resource_type: str | None = None,
        resource_ref: str | None = None,
        reason_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        event = self.build(action, outcome, actor=actor, resource_type=resource_type, resource_ref=resource_ref,
                           reason_code=reason_code, metadata=metadata)
        try:
            with get_side_session_factory()() as session, session.begin():
                session.add(event)
        except SQLAlchemyError as exc:
            logger.error("audit_write_failed", extra={"action": action, "error_type": type(exc).__name__})
            raise AuditWriteError() from None
        if outcome is AuditOutcome.DENIED and actor is not None:
            self._maybe_alert(actor)

    def _maybe_alert(self, actor: AuditActor) -> None:
        """IHSA 2.0 Phase 6: one SECURITY_ALERT_RAISED event when an account crosses the denial threshold."""
        from app.services.security_alerts import check_after_denial  # local: avoids an import cycle

        try:
            with get_side_session_factory()() as session, session.begin():
                count = check_after_denial(session, actor.user_id)
                if count is not None:
                    session.add(self.build("SECURITY_ALERT_RAISED", AuditOutcome.SUCCESS, actor=actor,
                                           resource_type="user", resource_ref=str(actor.user_id),
                                           reason_code="REPEATED_ACCESS_DENIED",
                                           metadata={"denial_count": count,
                                                     "window_minutes": get_settings().alert_denials_window_minutes}))
        except SQLAlchemyError as exc:  # alerting must never break the request that was denied
            logger.error("security_alert_failed", extra={"error_type": type(exc).__name__})


def get_audit_service() -> AuditService:
    return AuditService()

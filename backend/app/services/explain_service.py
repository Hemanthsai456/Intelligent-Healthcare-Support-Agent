"""IHSA 2.0 Phase 10: explanations of stored results. Access follows the result being explained: an answer
only to the person who asked, a checklist item to whoever may open the checklist."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.authz.dependencies import Principal
from app.core.exceptions import NotFoundError
from app.explain import answers, readiness
from app.models import AuthorizationChecklist, ConversationMessage, ConversationSession, PaRequirement
from app.models.enums import AuditOutcome
from app.schemas.explain import AnswerExplanation, ItemExplanation
from app.services import readiness_service
from app.services.audit_service import AuditService


def explain_answer(db: Session, audit: AuditService, principal: Principal, message_id: UUID) -> AnswerExplanation:
    msg = db.scalar(select(ConversationMessage).options(selectinload(ConversationMessage.citations))
                    .where(ConversationMessage.id == message_id))
    session = db.get(ConversationSession, msg.session_id) if msg else None
    if msg is None or msg.sender != "ASSISTANT" or session is None or session.user_id != principal.user_id:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="conversation_message",
                     resource_ref=str(message_id), reason_code="NOT_EXISTS" if msg is None else "NOT_OWNER")
        raise NotFoundError()
    question = db.scalar(
        select(ConversationMessage.content)
        .where(ConversationMessage.session_id == msg.session_id, ConversationMessage.sender == "USER",
               ConversationMessage.created_at <= msg.created_at)
        .order_by(ConversationMessage.created_at.desc()).limit(1))
    explanation = answers.build(msg, question)
    audit.record("ANSWER_EXPLANATION_VIEWED", AuditOutcome.SUCCESS, actor=principal,
                 resource_type="conversation_message", resource_ref=str(message_id),
                 metadata={"search_count": len(explanation.searches), "step_count": len(explanation.steps)})
    return explanation


def explain_item(db: Session, audit: AuditService, principal: Principal, checklist_id: UUID,
                 requirement_code: str) -> ItemExplanation:
    detail = readiness_service.get_checklist(db, audit, principal, checklist_id)  # access checks and audit
    item = next((i for i in detail.items if i.requirement_code == requirement_code), None)
    if item is None:
        raise NotFoundError()
    checklist = db.get(AuthorizationChecklist, checklist_id)
    requirement = db.scalar(select(PaRequirement).where(
        PaRequirement.requirement_set_id == checklist.requirement_set_id,
        PaRequirement.requirement_code == requirement_code)) if checklist else None
    explanation = readiness.build(db, detail, item, dict(requirement.rule_params or {}) if requirement else {})
    audit.record("CHECKLIST_ITEM_EXPLANATION_VIEWED", AuditOutcome.SUCCESS, actor=principal,
                 resource_type="authorization_checklist", resource_ref=str(checklist_id),
                 metadata={"requirement_code": requirement_code, "finding_count": len(explanation.findings)})
    return explanation

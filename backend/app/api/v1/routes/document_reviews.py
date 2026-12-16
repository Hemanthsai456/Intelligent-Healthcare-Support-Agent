"""Document review queue (IHSA 2.0 Phase 3): values the pipeline isn't sure about, for the support agent
assigned to a case that links the document. Decisions are stored next to the AI value, never over it."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.db.session import get_db
from app.schemas.common import ErrorResponse
from app.schemas.document import ReviewDecisionRequest, ReviewQueue, ReviewQueueItem
from app.services import document_review_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(prefix="/document-reviews", tags=["document reviews"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Reviewer = Annotated[Principal, Depends(require_any_permission(Permission.DOCUMENTS_REVIEW_CASE_LINKED))]
_ERRORS: dict[int | str, dict[str, Any]] = {s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 422, 429, 500)}


@router.get("", response_model=ReviewQueue, responses=_ERRORS,
            summary="Review items on documents linked to my assigned cases")
def review_queue(db: Db, principal: Reviewer,
                 status: Annotated[Literal["OPEN", "RESOLVED"], Query()] = "OPEN") -> ReviewQueue:
    return document_review_service.queue(db, principal, status)


@router.post("/{item_id}/decision", response_model=ReviewQueueItem, responses=_ERRORS,
             summary="Confirm, correct or reject a value; stored next to the AI value")
def decide(item_id: UUID, body: ReviewDecisionRequest, db: Db, audit: Audit, principal: Reviewer) -> ReviewQueueItem:
    return document_review_service.decide(db, audit, principal, item_id, body)

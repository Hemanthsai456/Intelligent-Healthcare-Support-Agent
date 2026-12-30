"""Human review of denial notices (Denial Explanation Assistant, Phase 6): the queue, and what the agent assigned to
the case records. Taking, escalating and resolving a case are changes to the support case (PATCH /support-cases)."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.documents.storage import FileStorage, get_storage
from app.schemas.common import ErrorResponse
from app.schemas.denial_review import (
    DenialReview,
    FieldReviewRequest,
    HumanExplanationRequest,
    InformationRequestBody,
    ReviewQueue,
)
from app.services import denial_review_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(tags=["denial reviews"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Staff = Annotated[Principal, Depends(require_any_permission(
    Permission.CASES_READ_QUEUE, Permission.CASES_READ_ASSIGNED, Permission.CASES_READ_METADATA_ALL))]
Reader = Annotated[Principal, Depends(require_any_permission(
    Permission.DOCUMENTS_READ_OWN, Permission.DOCUMENTS_READ_CASE_LINKED))]
Reviewer = Annotated[Principal, Depends(require_any_permission(Permission.DOCUMENTS_REVIEW_CASE_LINKED))]
_ERRORS: dict[int | str, dict[str, Any]] = {s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 422, 429, 500)}


@router.get("/denial-reviews", response_model=ReviewQueue, responses=_ERRORS,
            summary="Denial notices waiting for a person, oldest first")
def review_queue(db: Db, principal: Staff, scope: Annotated[Literal["queue", "assigned", "all"], Query()],
                 limit: Annotated[int, Query(ge=1, le=50)] = 20,
                 offset: Annotated[int, Query(ge=0, le=10000)] = 0) -> ReviewQueue:
    return denial_review_service.queue(db, principal, scope, limit, offset)


@router.get("/denials/{denial_id}/review", response_model=DenialReview, responses=_ERRORS,
            summary="What people found about this notice: findings, requests and human-written explanations")
def get_review(denial_id: UUID, db: Db, audit: Audit, principal: Reader) -> DenialReview:
    return denial_review_service.get(db, audit, principal, denial_id)


@router.post("/denials/{denial_id}/review/fields", response_model=DenialReview, status_code=201, responses=_ERRORS,
             summary="Confirm, correct or mark as absent one detail; stored beside the extracted value")
def review_field(denial_id: UUID, body: FieldReviewRequest, db: Db, audit: Audit, principal: Reviewer,
                 settings: Annotated[Settings, Depends(get_settings)],
                 storage: Annotated[FileStorage, Depends(get_storage)]) -> DenialReview:
    return denial_review_service.record_finding(db, audit, settings, storage, principal, denial_id, body)


@router.post("/denials/{denial_id}/review/information-request", response_model=DenialReview, status_code=201,
             responses=_ERRORS, summary="Ask the customer for missing documents or information")
def request_information(denial_id: UUID, body: InformationRequestBody, db: Db, audit: Audit,
                        principal: Reviewer) -> DenialReview:
    return denial_review_service.request_information(db, audit, principal, denial_id, body)


@router.post("/denials/{denial_id}/review/explanation", response_model=DenialReview, status_code=201,
             responses=_ERRORS, summary="Add an explanation written by a person, shown to the customer as such")
def write_explanation(denial_id: UUID, body: HumanExplanationRequest, db: Db, audit: Audit,
                      principal: Reviewer) -> DenialReview:
    return denial_review_service.write_explanation(db, audit, principal, denial_id, body)

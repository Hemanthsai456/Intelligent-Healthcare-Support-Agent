"""Appeals against a denied claim: the member or the clinic files, another claims processor decides."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.db.session import get_db
from app.models.enums import AppealStatus
from app.schemas.appeal import (
    APPEAL_NUMBER_PATTERN,
    CLAIM_NUMBER_PATTERN,
    AppealDecisionRequest,
    AppealDetail,
    AppealPage,
    AppealReplyRequest,
    FileAppealRequest,
    MyAppeals,
    WithdrawAppealRequest,
)
from app.schemas.common import ErrorResponse
from app.services import appeal_service as service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(tags=["appeals"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Filer = Annotated[Principal, Depends(require_any_permission(Permission.APPEALS_FILE))]
Decider = Annotated[Principal, Depends(require_any_permission(Permission.APPEALS_DECIDE))]
AppealNumber = Annotated[str, Path(pattern=APPEAL_NUMBER_PATTERN)]
_ERRORS = {s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 422)}


@router.post("/appeals", response_model=AppealDetail, status_code=201, responses=_ERRORS,
             summary="Appeal a denied claim of mine, or of my organization, with documents")
def file_appeal(body: FileAppealRequest, db: Db, audit: Audit, principal: Filer) -> AppealDetail:
    return service.file(db, audit, principal, body)


@router.get("/appeals", response_model=MyAppeals, responses=_ERRORS,
            summary="Appeals on my claims, or my organization's claims, newest first")
def list_my_appeals(db: Db, audit: Audit, principal: Filer,
                    claim_number: Annotated[str | None, Query(pattern=CLAIM_NUMBER_PATTERN)] = None) -> MyAppeals:
    return service.list_mine(db, audit, principal, claim_number)


@router.post("/appeals/{appeal_number}/information", response_model=AppealDetail, responses=_ERRORS,
             summary="Send the information or documents the insurer asked for")
def provide_information(appeal_number: AppealNumber, body: AppealReplyRequest, db: Db, audit: Audit,
                        principal: Filer) -> AppealDetail:
    return service.provide_information(db, audit, principal, appeal_number, body)


@router.post("/appeals/{appeal_number}/withdraw", response_model=AppealDetail, responses=_ERRORS,
             summary="Withdraw an appeal that has no decision yet")
def withdraw(appeal_number: AppealNumber, body: WithdrawAppealRequest, db: Db, audit: Audit,
             principal: Filer) -> AppealDetail:
    return service.withdraw(db, audit, principal, appeal_number, body)


@router.get("/appeal-reviews", response_model=AppealPage, responses=_ERRORS,
            summary="The insurer's appeal queue, oldest first")
def list_reviews(db: Db, audit: Audit, principal: Decider,
                 status: Annotated[list[AppealStatus] | None, Query()] = None) -> AppealPage:
    return service.list_reviews(db, audit, principal, [s.value for s in status] if status else None)


@router.get("/appeal-reviews/{appeal_number}", response_model=AppealDetail, responses=_ERRORS,
            summary="One appeal with its documents and the denied claim")
def get_review(appeal_number: AppealNumber, db: Db, audit: Audit, principal: Decider) -> AppealDetail:
    return service.get_review(db, audit, principal, appeal_number)


@router.post("/appeal-reviews/{appeal_number}/decision", response_model=AppealDetail, responses=_ERRORS,
             summary="Start, ask, overturn (pays the claim) or uphold; never by the person who denied the claim")
def decide(appeal_number: AppealNumber, body: AppealDecisionRequest, db: Db, audit: Audit,
           principal: Decider) -> AppealDetail:
    return service.decide(db, audit, principal, appeal_number, body)

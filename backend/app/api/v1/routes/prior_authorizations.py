"""Prior authorization: providers request, claims processors decide, members follow the result."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.v1.pdf import PDF_RESPONSE, UtcOffset, pdf_response
from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.db.session import get_db
from app.models.enums import AuthorizationStatus
from app.schemas.common import ErrorResponse
from app.schemas.prior_authorization import (
    AUTH_NUMBER_PATTERN,
    AuthorizationDecisionRequest,
    AuthorizationDetail,
    AuthorizationPage,
    AuthorizationReplyRequest,
    CancelAuthorizationRequest,
    MemberAuthorizations,
    SubmitAuthorizationRequest,
)
from app.services import prior_authorization_service as service
from app.services import records_pdf_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(tags=["prior authorizations"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Requester = Annotated[Principal, Depends(require_any_permission(Permission.AUTHORIZATIONS_REQUEST))]
Decider = Annotated[Principal, Depends(require_any_permission(Permission.AUTHORIZATIONS_DECIDE))]
OwnReader = Annotated[Principal, Depends(require_any_permission(Permission.AUTHORIZATIONS_READ_OWN))]
AuthNumber = Annotated[str, Path(pattern=AUTH_NUMBER_PATTERN)]
Statuses = Annotated[list[AuthorizationStatus] | None, Query()]
_ERRORS = {s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 422)}


@router.post("/provider/authorizations", response_model=AuthorizationDetail, status_code=201, responses=_ERRORS,
             summary="Request prior authorization, with documents")
def submit(body: SubmitAuthorizationRequest, db: Db, audit: Audit, principal: Requester) -> AuthorizationDetail:
    return service.submit(db, audit, principal, body)


@router.get("/provider/authorizations", response_model=AuthorizationPage, responses=_ERRORS,
            summary="Requests of my organization, newest first")
def list_requested(db: Db, audit: Audit, principal: Requester, status: Statuses = None) -> AuthorizationPage:
    return service.list_requests(db, audit, principal, [s.value for s in status] if status else None)


@router.get("/provider/authorizations/{auth_number}", response_model=AuthorizationDetail, responses=_ERRORS,
            summary="One request of my organization")
def get_requested(auth_number: AuthNumber, db: Db, audit: Audit, principal: Requester) -> AuthorizationDetail:
    return service.get_request(db, audit, principal, auth_number)


@router.get("/provider/authorizations/{auth_number}/record.pdf", response_class=Response,
            responses={**_ERRORS, **PDF_RESPONSE},
            summary="One request my organization sent, as a PDF to read or print")
def download_request(auth_number: AuthNumber, db: Db, audit: Audit, principal: Requester,
                     utc_offset: UtcOffset = 0) -> Response:
    return pdf_response(*records_pdf_service.build_staff_authorization(db, audit, principal, auth_number, utc_offset))


@router.post("/provider/authorizations/{auth_number}/information", response_model=AuthorizationDetail,
             responses=_ERRORS, summary="Send the information or documents the insurer asked for")
def provide_information(auth_number: AuthNumber, body: AuthorizationReplyRequest, db: Db, audit: Audit,
                        principal: Requester) -> AuthorizationDetail:
    return service.provide_information(db, audit, principal, auth_number, body)


@router.post("/provider/authorizations/{auth_number}/cancel", response_model=AuthorizationDetail, responses=_ERRORS,
             summary="Cancel a request that has no decision yet")
def cancel(auth_number: AuthNumber, body: CancelAuthorizationRequest, db: Db, audit: Audit,
           principal: Requester) -> AuthorizationDetail:
    return service.cancel(db, audit, principal, auth_number, body)


@router.get("/authorization-reviews", response_model=AuthorizationPage, responses=_ERRORS,
            summary="The insurer's review queue: urgent first, then oldest first")
def list_reviews(db: Db, audit: Audit, principal: Decider, status: Statuses = None) -> AuthorizationPage:
    return service.list_requests(db, audit, principal, [s.value for s in status] if status else None)


@router.get("/authorization-reviews/{auth_number}", response_model=AuthorizationDetail, responses=_ERRORS,
            summary="One request with its documents and the facts a reviewer needs")
def get_review(auth_number: AuthNumber, db: Db, audit: Audit, principal: Decider) -> AuthorizationDetail:
    return service.get_request(db, audit, principal, auth_number)


@router.get("/authorization-reviews/{auth_number}/record.pdf", response_class=Response,
            responses={**_ERRORS, **PDF_RESPONSE},
            summary="One request as a PDF to read or print (the insurer's staff)")
def download_review(auth_number: AuthNumber, db: Db, audit: Audit, principal: Decider,
                    utc_offset: UtcOffset = 0) -> Response:
    return pdf_response(*records_pdf_service.build_staff_authorization(db, audit, principal, auth_number, utc_offset))


@router.post("/authorization-reviews/{auth_number}/decision", response_model=AuthorizationDetail, responses=_ERRORS,
             summary="Start, ask for information, approve or deny (always a person's decision)")
def decide(auth_number: AuthNumber, body: AuthorizationDecisionRequest, db: Db, audit: Audit,
           principal: Decider) -> AuthorizationDetail:
    return service.decide(db, audit, principal, auth_number, body)


@router.get("/my-authorizations", response_model=MemberAuthorizations, responses=_ERRORS,
            summary="Prior authorization requests about me, newest first (members)")
def list_mine(db: Db, audit: Audit, principal: OwnReader) -> MemberAuthorizations:
    return service.list_for_member(db, audit, principal)


@router.get("/my-authorizations/{auth_number}/record.pdf", response_class=Response,
            responses={**_ERRORS, **PDF_RESPONSE},
            summary="One prior authorization about me, as a PDF to read or print (members)")
def download_mine(auth_number: AuthNumber, db: Db, audit: Audit, principal: OwnReader,
                  utc_offset: UtcOffset = 0) -> Response:
    return pdf_response(*records_pdf_service.build_authorization(db, audit, principal, auth_number, utc_offset))

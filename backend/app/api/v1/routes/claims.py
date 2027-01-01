from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.v1.pdf import PDF_RESPONSE, UtcOffset, pdf_response
from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.db.session import get_db
from app.models.enums import ClaimStatus
from app.schemas.claim import ClaimDetail, ClaimPage
from app.schemas.claim_operations import ClaimHistory
from app.schemas.common import CLAIM_NUMBER_PATTERN, ErrorResponse
from app.services import claim_operations_service, claim_service, records_pdf_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(prefix="/claims", tags=["claims"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
_ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


@router.get("", response_model=ClaimPage, summary="List my claims (members)", responses=_ERRORS)
def list_claims(
    db: Db,
    audit: Audit,
    principal: Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_READ_OWN))],
    status: Annotated[list[ClaimStatus] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> ClaimPage:
    statuses = [s.value for s in status] if status else None
    return claim_service.list_claims(db, audit, principal, statuses=statuses, limit=limit, cursor=cursor)


@router.get(
    "/records.pdf",
    response_class=Response,
    summary="All my records as a PDF to read or print (members)",
    responses={**_ERRORS, **PDF_RESPONSE},
)
def download_records(
    db: Db,
    audit: Audit,
    principal: Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_READ_OWN))],
    utc_offset: UtcOffset = 0,
) -> Response:
    return pdf_response(*records_pdf_service.build(db, audit, principal, utc_offset))


@router.get(
    "/{claim_number}",
    response_model=ClaimDetail,
    summary="Get one claim the caller is permitted to see",
    responses={**_ERRORS, 404: {"model": ErrorResponse, "description": "Not found or not permitted"}},
)
def get_claim(
    db: Db,
    audit: Audit,
    principal: Annotated[Principal, Depends(require_any_permission(
        Permission.CLAIMS_READ_OWN, Permission.CLAIMS_READ_CASE_LINKED))],
    claim_number: Annotated[str, Path(pattern=CLAIM_NUMBER_PATTERN, examples=["SYN-CLM-2026-000101"])],
) -> ClaimDetail:
    return claim_service.get_claim(db, audit, principal, claim_number)


@router.get(
    "/{claim_number}/history",
    response_model=ClaimHistory,
    summary="What happened to one of my claims, and the amounts once it is paid (members)",
    responses={**_ERRORS, 404: {"model": ErrorResponse, "description": "Not found or not permitted"}},
)
def get_claim_history(
    db: Db,
    audit: Audit,
    principal: Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_READ_OWN))],
    claim_number: Annotated[str, Path(pattern=CLAIM_NUMBER_PATTERN)],
) -> ClaimHistory:
    return claim_operations_service.member_history(db, audit, principal, claim_number)


@router.get(
    "/{claim_number}/record.pdf",
    response_class=Response,
    summary="One of my claims with its appeals, as a PDF to read or print (members)",
    responses={**_ERRORS, **PDF_RESPONSE, 404: {"model": ErrorResponse, "description": "Not found or not permitted"}},
)
def download_claim(
    db: Db,
    audit: Audit,
    principal: Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_READ_OWN))],
    claim_number: Annotated[str, Path(pattern=CLAIM_NUMBER_PATTERN)],
    utc_offset: UtcOffset = 0,
) -> Response:
    return pdf_response(*records_pdf_service.build_claim(db, audit, principal, claim_number, utc_offset))

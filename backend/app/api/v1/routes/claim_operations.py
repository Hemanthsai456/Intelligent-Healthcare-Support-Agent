"""Claim operations: providers and members submit claims, answer questions, correct and cancel; claims processors work
the insurer's queue."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.api.v1.pdf import PDF_RESPONSE, UtcOffset, pdf_response
from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.documents.ocr import OcrEngine, get_ocr_engine
from app.documents.storage import FileStorage, get_storage
from app.models.enums import ClaimStatus
from app.schemas.claim_operations import (
    BillReading,
    BillReadingRequest,
    CancelClaimRequest,
    ClaimDecisionRequest,
    ClaimHistory,
    CorrectClaimRequest,
    EligibilityRequest,
    EligibilityResult,
    MemberClaimRequest,
    ProvideInformationRequest,
    StaffClaimDetail,
    StaffClaimPage,
    SubmitClaimRequest,
)
from app.schemas.common import CLAIM_NUMBER_PATTERN, ErrorResponse
from app.services import bill_service, records_pdf_service
from app.services import claim_operations_service as service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(tags=["claim operations"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Submitter = Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_SUBMIT))]
MemberSubmitter = Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_SUBMIT_OWN))]
Processor = Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_PROCESS))]
ClaimNumber = Annotated[str, Path(pattern=CLAIM_NUMBER_PATTERN)]
Statuses = Annotated[list[ClaimStatus] | None, Query()]
_ERRORS = {s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 422)}


@router.post("/provider/eligibility", response_model=EligibilityResult, responses=_ERRORS,
             summary="Check a member's coverage on a service date")
def check_eligibility(body: EligibilityRequest, db: Db, audit: Audit, principal: Submitter) -> EligibilityResult:
    return service.check_eligibility(db, audit, principal, body)


@router.post("/provider/bill-reading", response_model=BillReading, responses=_ERRORS,
             summary="Read a bill I uploaded, to fill in the claim form; nothing is saved or sent")
def read_bill(body: BillReadingRequest, db: Db, audit: Audit, principal: Submitter,
              settings: Annotated[Settings, Depends(get_settings)],
              storage: Annotated[FileStorage, Depends(get_storage)],
              ocr: Annotated[OcrEngine, Depends(get_ocr_engine)]) -> BillReading:
    return bill_service.read_bill(db, audit, settings, storage, ocr, principal, body.document_id)


@router.post("/provider/claims", response_model=StaffClaimDetail, status_code=201, responses=_ERRORS,
             summary="Submit a claim to the insurer")
def submit_claim(body: SubmitClaimRequest, db: Db, audit: Audit, principal: Submitter) -> StaffClaimDetail:
    return service.submit_claim(db, audit, principal, body)


@router.get("/provider/claims", response_model=StaffClaimPage, responses=_ERRORS,
            summary="Claims my organization submitted, newest first")
def list_submitted(db: Db, audit: Audit, principal: Submitter, status: Statuses = None) -> StaffClaimPage:
    return service.list_claims(db, audit, principal, [s.value for s in status] if status else None)


@router.get("/provider/claims/{claim_number}", response_model=StaffClaimDetail, responses=_ERRORS,
            summary="One claim my organization submitted")
def get_submitted(claim_number: ClaimNumber, db: Db, audit: Audit, principal: Submitter) -> StaffClaimDetail:
    return service.get_claim(db, audit, principal, claim_number)


@router.get("/provider/claims/{claim_number}/record.pdf", response_class=Response,
            responses={**_ERRORS, **PDF_RESPONSE},
            summary="One claim my organization submitted, as a PDF to read or print")
def download_submitted(claim_number: ClaimNumber, db: Db, audit: Audit, principal: Submitter,
                       utc_offset: UtcOffset = 0) -> Response:
    return pdf_response(*records_pdf_service.build_staff_claim(db, audit, principal, claim_number, utc_offset))


@router.post("/provider/claims/{claim_number}/information", response_model=StaffClaimDetail, responses=_ERRORS,
             summary="Send the information the insurer asked for")
def provide_information(claim_number: ClaimNumber, body: ProvideInformationRequest, db: Db, audit: Audit,
                        principal: Submitter) -> StaffClaimDetail:
    return service.provide_information(db, audit, principal, claim_number, body)


@router.post("/provider/claims/{claim_number}/correction", response_model=StaffClaimDetail, responses=_ERRORS,
             summary="Correct a claim that isn't decided yet")
def correct_submitted(claim_number: ClaimNumber, body: CorrectClaimRequest, db: Db, audit: Audit,
                      principal: Submitter) -> StaffClaimDetail:
    return service.correct(db, audit, principal, claim_number, body)


@router.post("/provider/claims/{claim_number}/cancellation", response_model=StaffClaimDetail, responses=_ERRORS,
             summary="Cancel a claim that isn't decided yet")
def cancel_submitted(claim_number: ClaimNumber, body: CancelClaimRequest, db: Db, audit: Audit,
                     principal: Submitter) -> StaffClaimDetail:
    return service.cancel(db, audit, principal, claim_number, body)


@router.get("/member/eligibility", response_model=EligibilityResult, responses=_ERRORS,
            summary="My coverage, services and approvals on a date")
def my_eligibility(service_date: date, db: Db, audit: Audit, principal: MemberSubmitter) -> EligibilityResult:
    return service.member_eligibility(db, audit, principal, service_date)


@router.post("/member/claims", response_model=ClaimHistory, status_code=201, responses=_ERRORS,
             summary="Send the insurer a bill I paid")
def submit_own(body: MemberClaimRequest, db: Db, audit: Audit, principal: MemberSubmitter) -> ClaimHistory:
    return service.submit_member_claim(db, audit, principal, body)


@router.post("/member/claims/{claim_number}/information", response_model=ClaimHistory, responses=_ERRORS,
             summary="Send the information the insurer asked me for")
def provide_own_information(claim_number: ClaimNumber, body: ProvideInformationRequest, db: Db, audit: Audit,
                            principal: MemberSubmitter) -> ClaimHistory:
    return service.provide_information(db, audit, principal, claim_number, body)


@router.post("/member/claims/{claim_number}/correction", response_model=ClaimHistory, responses=_ERRORS,
             summary="Correct a claim I sent that isn't decided yet")
def correct_own(claim_number: ClaimNumber, body: CorrectClaimRequest, db: Db, audit: Audit,
                principal: MemberSubmitter) -> ClaimHistory:
    return service.correct(db, audit, principal, claim_number, body)


@router.post("/member/claims/{claim_number}/cancellation", response_model=ClaimHistory, responses=_ERRORS,
             summary="Cancel a claim I sent that isn't decided yet")
def cancel_own(claim_number: ClaimNumber, body: CancelClaimRequest, db: Db, audit: Audit,
               principal: MemberSubmitter) -> ClaimHistory:
    return service.cancel(db, audit, principal, claim_number, body)


@router.get("/claim-processing", response_model=StaffClaimPage, responses=_ERRORS,
            summary="The insurer's claim queue, oldest first")
def list_queue(db: Db, audit: Audit, principal: Processor, status: Statuses = None) -> StaffClaimPage:
    return service.list_claims(db, audit, principal, [s.value for s in status] if status else None)


@router.get("/claim-processing/{claim_number}", response_model=StaffClaimDetail, responses=_ERRORS,
            summary="One claim with the facts a processor needs")
def get_for_processing(claim_number: ClaimNumber, db: Db, audit: Audit, principal: Processor) -> StaffClaimDetail:
    return service.get_claim(db, audit, principal, claim_number)


@router.get("/claim-processing/{claim_number}/record.pdf", response_class=Response,
            responses={**_ERRORS, **PDF_RESPONSE},
            summary="One claim as a PDF to read or print (the insurer's staff)")
def download_for_processing(claim_number: ClaimNumber, db: Db, audit: Audit, principal: Processor,
                            utc_offset: UtcOffset = 0) -> Response:
    return pdf_response(*records_pdf_service.build_staff_claim(db, audit, principal, claim_number, utc_offset))


@router.post("/claim-processing/{claim_number}/decision", response_model=StaffClaimDetail, responses=_ERRORS,
             summary="Start, ask for information, pay or deny (always a person's decision)")
def decide(claim_number: ClaimNumber, body: ClaimDecisionRequest, db: Db, audit: Audit,
           principal: Processor) -> StaffClaimDetail:
    return service.decide(db, audit, principal, claim_number, body)

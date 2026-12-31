"""HL7 FHIR R4 endpoints: standard names, JSON as application/fhir+json, and errors as OperationOutcome."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.session import get_db
from app.fhir.resources import capability_statement
from app.services import fhir_service as service
from app.services.audit_service import AuditService, get_audit_service


class FhirResponse(JSONResponse):
    media_type = "application/fhir+json"


class UnknownSearchError(AppError):
    status_code = 400
    code = "SEARCH_NOT_SUPPORTED"
    message = "This search isn't supported."


router = APIRouter(prefix="/fhir", tags=["fhir"], default_response_class=FhirResponse)

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Reader = Annotated[Principal, Depends(require_any_permission(
    Permission.CLAIMS_READ_OWN, Permission.CLAIMS_SUBMIT, Permission.CLAIMS_PROCESS))]
Self = Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_READ_OWN))]
Clinic = Annotated[Principal, Depends(require_any_permission(Permission.CLAIMS_SUBMIT))]
Key = Annotated[str, Path(pattern=r"^[A-Za-z0-9\-.]{1,64}$")]
FhirBody = Annotated[dict[str, Any], Body(description="A FHIR R4 Claim")]
Count = Annotated[int, Query(alias="_count", ge=1, le=100)]
Offset = Annotated[int, Query(alias="_offset", ge=0, le=1_000_000)]
RecordId = Annotated[str | None, Query(alias="_id", max_length=64)]
Patient = Annotated[str | None, Query(description="Patient/SYN-M-000001, or only the number", max_length=100)]


def _base(request: Request) -> str:
    return str(request.url).split("/fhir/", 1)[0] + "/fhir"


def _search(request: Request, *, record_id: str | None, patient: str | None, count: int, offset: int,
            use: str | None = None, with_responses: bool = False) -> service.Search:
    """An unknown parameter is refused: ignoring it would return more than the caller asked for."""
    known = {"_id", "patient", "_count", "_offset"} | ({"use", "_revinclude"} if request.url.path.endswith("/Claim")
                                                       else set())
    unknown = sorted(set(request.query_params) - known)
    if unknown or len(request.query_params) != len(request.query_params.multi_items()):
        raise UnknownSearchError(details=[{"field": name[:60], "issue": "not supported"} for name in unknown])
    return service.Search(
        base=_base(request), self_url=str(request.url), record_id=record_id, use=use, count=count, offset=offset,
        next_url=str(request.url.include_query_params(_offset=offset + count)), with_responses=with_responses,
        patient=patient.removeprefix("Patient/") if patient else None)


@router.get("/metadata", summary="What this FHIR server can do")
def metadata(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, Any]:
    return capability_statement(_base(request), settings.app_version)


@router.get("/Patient/{key}", summary="A member, without personal details")
def read_patient(key: Key, db: Db, audit: Audit, principal: Reader) -> dict[str, Any]:
    return service.read_member(db, audit, principal, "Patient", key)


@router.get("/Patient/{key}/$everything", summary="All my own records in one Bundle")
def everything(key: Key, request: Request, db: Db, audit: Audit, principal: Self) -> dict[str, Any]:
    return service.everything(db, audit, principal, key, _base(request), str(request.url))


@router.get("/Coverage/{key}", summary="A member's coverage")
def read_coverage(key: Key, db: Db, audit: Audit, principal: Reader) -> dict[str, Any]:
    return service.read_member(db, audit, principal, "Coverage", key)


@router.get("/Organization/{key}", summary="A clinic or the insurer")
def read_organization(key: UUID, db: Db, audit: Audit, principal: Reader) -> dict[str, Any]:
    return service.read_organization(db, audit, principal, key)


@router.get("/Claim", summary="Claims and prior authorization requests")
def search_claims(request: Request, db: Db, audit: Audit, principal: Reader, record_id: RecordId = None,
                  patient: Patient = None, use: Literal["claim", "preauthorization"] | None = None,
                  revinclude: Annotated[Literal["ClaimResponse:request"] | None, Query(alias="_revinclude")] = None,
                  count: Count = 20, offset: Offset = 0) -> dict[str, Any]:
    return service.search(db, audit, principal, "Claim", _search(
        request, record_id=record_id, patient=patient, use=use, count=count, offset=offset,
        with_responses=revinclude is not None))


@router.post("/Claim", status_code=201, summary="Send the insurer a claim from the clinic's own system")
def create_claim(body: FhirBody, request: Request, response: Response, db: Db, audit: Audit,
                 principal: Clinic) -> dict[str, Any]:
    created = service.create_claim(db, audit, principal, body)
    response.headers["Location"] = f"{_base(request)}/Claim/{created['id']}"
    return created


@router.post("/Claim/$validate", summary="Check a claim file without sending it")
def validate_claim(body: FhirBody, db: Db, audit: Audit, principal: Clinic) -> dict[str, Any]:
    return service.validate_claim(db, audit, principal, body)


@router.get("/Claim/{key}", summary="One claim or prior authorization request")
def read_claim(key: Key, db: Db, audit: Audit, principal: Reader) -> dict[str, Any]:
    return service.read_record(db, audit, principal, "Claim", key)


@router.get("/ClaimResponse", summary="Where claims and requests stand")
def search_responses(request: Request, db: Db, audit: Audit, principal: Reader, record_id: RecordId = None,
                     patient: Patient = None, count: Count = 20, offset: Offset = 0) -> dict[str, Any]:
    return service.search(db, audit, principal, "ClaimResponse", _search(
        request, record_id=record_id, patient=patient, count=count, offset=offset))


@router.get("/ClaimResponse/{key}", summary="Where one claim or request stands")
def read_response(key: Key, db: Db, audit: Audit, principal: Reader) -> dict[str, Any]:
    return service.read_record(db, audit, principal, "ClaimResponse", key)


@router.get("/ExplanationOfBenefit", summary="Decided claims with their amounts")
def search_benefits(request: Request, db: Db, audit: Audit, principal: Reader, record_id: RecordId = None,
                    patient: Patient = None, count: Count = 20, offset: Offset = 0) -> dict[str, Any]:
    return service.search(db, audit, principal, "ExplanationOfBenefit", _search(
        request, record_id=record_id, patient=patient, count=count, offset=offset))


@router.get("/ExplanationOfBenefit/{key}", summary="One decided claim with its amounts")
def read_benefit(key: Key, db: Db, audit: Audit, principal: Reader) -> dict[str, Any]:
    return service.read_record(db, audit, principal, "ExplanationOfBenefit", key)

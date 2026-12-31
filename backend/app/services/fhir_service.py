"""Who may read which records as FHIR, and a clinic's claim sent as FHIR.

A member reads everything about themselves, a clinic its own claims and requests, and the insurer all of them. Anything
else looks like it doesn't exist. Sending a claim goes through the same function as the form on the screen.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import Select, false, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.authz.dependencies import Principal
from app.core.exceptions import AppError, NotFoundError
from app.fhir import resources as fhir
from app.fhir.claim_import import ReadClaim, read_claim
from app.fhir.resources import Record, Resource
from app.models import Claim, ClaimEvent, Member, Organization, PriorAuthorization, PriorAuthorizationEvent
from app.models.enums import AuditOutcome, ClaimStatus, OrgType, Role
from app.services import claim_operations_service
from app.services.audit_service import AuditService

ClaimKind = Literal["Claim", "ClaimResponse", "ExplanationOfBenefit"]
_DECIDED = (ClaimStatus.PROCESSED_PAID, ClaimStatus.PROCESSED_DENIED)
_SHARED_NOTES = ("INFORMATION_REQUESTED", "APPROVED", "DENIED")  # the insurer's messages, which both sides may read


class InvalidFhirClaimError(AppError):
    status_code = 422
    code = "FHIR_CLAIM_NOT_ACCEPTED"
    message = "The file can't be used as a claim."


@dataclass(frozen=True)
class Search:
    base: str
    self_url: str
    next_url: str
    record_id: str | None
    patient: str | None
    use: str | None
    count: int
    offset: int
    with_responses: bool = False


# --- who may read what ---

def _own(query: Select, model: type[Claim] | type[PriorAuthorization], principal: Principal) -> Select:
    if principal.role == Role.CLAIMS_PROCESSOR:
        return query
    if principal.role == Role.PROVIDER and principal.organization_id is not None:
        return query.where(model.provider_organization_id == principal.organization_id)
    if principal.role == Role.MEMBER and principal.member_id is not None:
        return query.where(model.member_id == principal.member_id)
    return query.where(false())


def _claims(principal: Principal, *, decided: bool = False) -> Select:
    query = _own(select(Claim), Claim, principal)
    return query.where(Claim.status.in_(_DECIDED)) if decided else query


def _requests(principal: Principal) -> Select:
    return _own(select(PriorAuthorization), PriorAuthorization, principal)


def _refuse(audit: AuditService, principal: Principal, kind: str, key: str) -> NotFoundError:
    audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type=f"fhir_{kind.lower()}",
                 resource_ref=key[:60], reason_code="NOT_FOUND_OR_NOT_PERMITTED")
    return NotFoundError()


def _viewed(audit: AuditService, principal: Principal, kind: str, key: str | None, **facts: Any) -> None:
    audit.record("FHIR_READ", AuditOutcome.SUCCESS, actor=principal, resource_type=f"fhir_{kind.lower()}",
                 resource_ref=key, metadata=facts or None)


def _insurer(db: Session) -> Organization:
    row = db.scalars(select(Organization).where(Organization.org_type == OrgType.INSURER.value)
                     .order_by(Organization.created_at)).first()
    if row is None:
        raise NotFoundError("No insurer is set up.")
    return row


# --- one resource ---

def read_member(db: Session, audit: AuditService, principal: Principal, kind: str, number: str) -> Resource:
    query = select(Member).options(joinedload(Member.plan)).where(Member.member_number == number)
    if principal.role != Role.CLAIMS_PROCESSOR:  # a clinic: only people it has sent a claim or a request for
        query = query.where(or_(
            Member.id == principal.member_id,
            *([] if principal.role != Role.PROVIDER else [
                Member.id.in_(_claims(principal).with_only_columns(Claim.member_id)),
                Member.id.in_(_requests(principal).with_only_columns(PriorAuthorization.member_id))])))
    member = db.scalars(query).first()
    if member is None:
        raise _refuse(audit, principal, kind, number)
    _viewed(audit, principal, kind, number)
    return fhir.patient(member) if kind == "Patient" else fhir.coverage(member, _insurer(db))


def read_organization(db: Session, audit: AuditService, principal: Principal, key: UUID) -> Resource:
    row = db.get(Organization, key)
    if row is None or row.org_type == OrgType.SUPPORT_CENTER:
        raise _refuse(audit, principal, "Organization", str(key))
    return fhir.organization(row)


def read_record(db: Session, audit: AuditService, principal: Principal, kind: ClaimKind, number: str) -> Resource:
    rows = _find(db, principal, kind, number=number, limit=1)[0]
    if not rows:
        raise _refuse(audit, principal, kind, number)
    _viewed(audit, principal, kind, number)
    return _build(db, kind, rows)[0]


# --- many ---

def _find(db: Session, principal: Principal, kind: ClaimKind, *, number: str | None = None, patient: str | None = None,
          use: str | None = None, limit: int | None = None, offset: int = 0) -> tuple[list[Record], int]:
    """Claims first, then authorization requests, each newest first; and how many there are on all pages."""
    claims, requests = _claims(principal, decided=kind == "ExplanationOfBenefit"), _requests(principal)
    if number is not None:
        claims = claims.where(Claim.claim_number == number)
        requests = requests.where(PriorAuthorization.auth_number == number)
    if patient is not None:
        who = select(Member.id).where(Member.member_number == patient)
        claims = claims.where(Claim.member_id.in_(who))
        requests = requests.where(PriorAuthorization.member_id.in_(who))
    if use == "preauthorization":
        claims = claims.where(false())
    if use == "claim" or kind == "ExplanationOfBenefit":
        requests = requests.where(false())
    first = db.scalar(select(func.count()).select_from(claims.subquery())) or 0
    second = db.scalar(select(func.count()).select_from(requests.subquery())) or 0
    rows: list[Record] = list(db.scalars(
        claims.options(joinedload(Claim.member), joinedload(Claim.provider_organization))
        .order_by(Claim.submission_date.desc(), Claim.claim_number.desc()).offset(offset).limit(limit)))
    left = None if limit is None else limit - len(rows)
    if left is None or left > 0:
        rows += db.scalars(
            requests.options(joinedload(PriorAuthorization.member),
                             joinedload(PriorAuthorization.provider_organization))
            .order_by(PriorAuthorization.created_at.desc(), PriorAuthorization.auth_number.desc())
            .offset(max(0, offset - first)).limit(left))
    return rows, first + second


def _notes(db: Session, rows: list[Record]) -> dict[UUID, list[str]]:
    notes: dict[UUID, list[str]] = defaultdict(list)
    for event, column, ids in (
            (ClaimEvent, ClaimEvent.claim_id, [r.id for r in rows if isinstance(r, Claim)]),
            (PriorAuthorizationEvent, PriorAuthorizationEvent.authorization_id,
             [r.id for r in rows if isinstance(r, PriorAuthorization)])):
        if ids:
            for key, note in db.execute(select(column, event.note).where(
                    column.in_(ids), event.event_type.in_(_SHARED_NOTES), event.note.is_not(None))
                    .order_by(event.created_at)):
                notes[key].append(note or "")
    return notes


def _build(db: Session, kind: ClaimKind, rows: list[Record]) -> list[Resource]:
    if not rows:
        return []
    insurer = _insurer(db)
    if kind == "Claim":
        return [fhir.claim(r, insurer) for r in rows]
    notes = _notes(db, rows)
    if kind == "ClaimResponse":
        return [fhir.claim_response(r, insurer, notes[r.id]) for r in rows]
    return [fhir.explanation_of_benefit(r, insurer, notes[r.id]) for r in rows if isinstance(r, Claim)]


def search(db: Session, audit: AuditService, principal: Principal, kind: ClaimKind, query: Search) -> Resource:
    rows, total = _find(db, principal, kind, number=query.record_id, patient=query.patient, use=query.use,
                        limit=query.count, offset=query.offset)
    entries = [(r, "match") for r in _build(db, kind, rows)]
    if query.with_responses:
        entries += [(r, "include") for r in _build(db, "ClaimResponse", rows)]
    links = {"self": query.self_url}
    if rows and query.offset + len(rows) < total:
        links["next"] = query.next_url
    _viewed(audit, principal, kind, None, result_count=len(rows))
    return fhir.bundle(query.base, entries, total=total, links=links)


def everything(db: Session, audit: AuditService, principal: Principal, number: str, base: str,
               self_url: str) -> Resource:
    """All of the signed-in member's own records in one file."""
    member = db.scalars(select(Member).options(joinedload(Member.plan)).where(
        Member.member_number == number, Member.id == principal.member_id)).first()
    if member is None:
        raise _refuse(audit, principal, "Patient", number)
    insurer = _insurer(db)
    rows, _ = _find(db, principal, "Claim")
    decided = [r for r in rows if isinstance(r, Claim) and r.status in _DECIDED]
    clinics = {r.provider_organization.id: r.provider_organization for r in rows if r.provider_organization}
    found = [fhir.patient(member), fhir.coverage(member, insurer), fhir.organization(insurer),
             *(fhir.organization(c) for c in clinics.values()), *_build(db, "Claim", rows),
             *_build(db, "ClaimResponse", rows), *_build(db, "ExplanationOfBenefit", list(decided))]
    audit.record("FHIR_EXPORT", AuditOutcome.SUCCESS, actor=principal, resource_type="fhir_patient",
                 resource_ref=number, metadata={"result_count": len(found)})
    return fhir.bundle(base, [(r, "match") for r in found], total=len(found), links={"self": self_url})


# --- a claim from a clinic's system ---

def _errors(read: ReadClaim) -> list[Resource]:
    return [i for i in read.issues if i["severity"] == "error"]


def validate_claim(db: Session, audit: AuditService, principal: Principal, body: Resource) -> Resource:
    """Says what sending this file would do. Nothing is saved, so a problem is an answer here, not an error."""
    read = read_claim(body, principal.organization_id)
    issues = list(read.issues)
    if read.request is not None:
        wanted = read.request
        try:
            problem = claim_operations_service.preview_claim(db, audit, principal, wanted)
            issues.insert(0, fhir.issue("information", "informational", f"{wanted.service_name} on "
                                        f"{wanted.service_date}, {wanted.billed_amount:.2f} USD, for member "
                                        f"{wanted.member_number}."))
            if problem:
                issues.append(fhir.issue("warning", "business-rule", f"{problem} You can still send it; the insurer "
                                         "decides.", "Claim.insurance"))
        except NotFoundError:
            issues.append(fhir.issue("error", "not-found", "No member has this number.", "Claim.patient"))
        except AppError as exc:
            issues.append(fhir.issue("error", "business-rule", exc.message, "Claim", exc.code))
    return fhir.outcome(issues)


def create_claim(db: Session, audit: AuditService, principal: Principal, body: Resource) -> Resource:
    read = read_claim(body, principal.organization_id)
    if read.request is None:
        raise InvalidFhirClaimError(details=[{"field": i["expression"][0], "issue": i["details"]["text"]}
                                             for i in _errors(read)])
    created = claim_operations_service.submit_claim(db, audit, principal, read.request)
    return _build(db, "Claim", _find(db, principal, "Claim", number=created.claim_number, limit=1)[0])[0]

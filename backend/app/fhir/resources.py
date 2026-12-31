"""IHSA records as FHIR R4 resources. Pure functions: whoever calls them has already checked access.

Only what the records hold is written. There is no name, gender or birth date for a member, no diagnosis and no
procedure code, so nothing here claims to meet a national profile such as US Core or CARIN Blue Button.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from app.models import Claim, Member, Organization, PriorAuthorization
from app.models.enums import AuthorizationStatus, ClaimStatus, OrgType, Role
from app.schemas.common import utc_iso

FHIR_VERSION = "4.0.1"
IHSA = "https://ihsa.example.test/fhir"  # a reserved, fictional address: only a namespace, nothing answers there
MEMBER_SYSTEM = f"{IHSA}/member-number"
CLAIM_SYSTEM = f"{IHSA}/claim-number"
AUTHORIZATION_SYSTEM = f"{IHSA}/authorization-number"
HL7 = "http://terminology.hl7.org/CodeSystem"
CARIN_ADJUDICATION = "http://hl7.org/fhir/us/carin-bb/CodeSystem/C4BBAdjudication"

Resource = dict[str, Any]
Record = Claim | PriorAuthorization

_OUTCOME = {ClaimStatus.RECEIVED: "queued", ClaimStatus.UNDER_PROCESSING: "queued",
            ClaimStatus.PENDING_INFORMATION: "partial", AuthorizationStatus.SUBMITTED: "queued",
            AuthorizationStatus.IN_REVIEW: "queued", AuthorizationStatus.PENDING_INFORMATION: "partial"}


def _concept(system: str, code: str, text: str | None = None) -> Resource:
    return {"coding": [{"system": system, "code": code}], **({"text": text} if text else {})}


def _money(amount: Decimal) -> Resource:
    return {"value": float(amount), "currency": "USD"}  # at most ten digits, which a JSON number holds exactly


def _meta(updated: datetime | None = None) -> Resource:
    test_data = {"system": f"{HL7}/v3-ActReason", "code": "HTEST", "display": "test health data"}
    return {**({"lastUpdated": utc_iso(updated)} if updated else {}), "tag": [test_data]}


def _reference(kind: str, key: object, display: str | None = None) -> Resource:
    return {"reference": f"{kind}/{key}", **({"display": display} if display else {})}


def number(record: Record) -> str:
    return record.claim_number if isinstance(record, Claim) else record.auth_number


def organization(row: Organization) -> Resource:
    kind = "pay" if row.org_type == OrgType.INSURER else "prov"
    return {"resourceType": "Organization", "id": str(row.id), "meta": _meta(row.created_at), "active": True,
            "type": [_concept(f"{HL7}/organization-type", kind)], "name": row.name}


def patient(member: Member) -> Resource:
    return {"resourceType": "Patient", "id": member.member_number, "meta": _meta(member.updated_at),
            "identifier": [{"system": MEMBER_SYSTEM, "value": member.member_number}]}


def coverage(member: Member, insurer: Organization) -> Resource:
    period = {"start": member.coverage_start.isoformat()}
    if member.coverage_end:
        period["end"] = member.coverage_end.isoformat()
    return {"resourceType": "Coverage", "id": member.member_number, "meta": _meta(member.updated_at),
            "status": "active", "subscriberId": member.member_number,
            "beneficiary": _reference("Patient", member.member_number),
            "relationship": _concept(f"{HL7}/subscriber-relationship", "self"), "period": period,
            "payor": [_reference("Organization", insurer.id, insurer.name)],
            "class": [{"type": _concept(f"{HL7}/coverage-class", "plan"), "value": member.plan.plan_code,
                       "name": member.plan.plan_name}]}


def _common(record: Record, insurer: Organization) -> Resource:
    """What a claim, its response and the explanation of benefits all repeat."""
    is_claim = isinstance(record, Claim)
    return {"meta": _meta(record.last_status_change_at),
            "status": "cancelled" if record.status == "CANCELLED" else "active",
            "type": _concept(f"{HL7}/claim-type", "professional"),
            "use": "claim" if is_claim else "preauthorization",
            "patient": _reference("Patient", record.member.member_number),
            "insurer": _reference("Organization", insurer.id, insurer.name)}


def _provider(record: Record) -> Resource:
    clinic = record.provider_organization
    if clinic is not None:
        return _reference("Organization", clinic.id, clinic.name)
    return {"display": (record.provider_name if isinstance(record, Claim) else None) or "Not recorded"}


def _created(record: Record) -> str:
    return (record.submission_date if isinstance(record, Claim) else record.created_at.astimezone(UTC).date()
            ).isoformat()


def _coverage_of(record: Record) -> Resource:
    return _reference("Coverage", record.member.member_number)


def _items(record: Record) -> list[Resource]:
    if not record.service_name:
        return []  # older demo claims don't say which service it was
    item: Resource = {"sequence": 1, "productOrService": {"text": record.service_name},
                      "servicedDate": record.service_date.isoformat()}
    if isinstance(record, Claim) and record.billed_amount is not None:
        item["net"] = _money(record.billed_amount)
    return [item]


def claim(record: Record, insurer: Organization) -> Resource:
    is_claim = isinstance(record, Claim)
    urgent = isinstance(record, PriorAuthorization) and record.urgency == "URGENT"
    insurance: Resource = {"sequence": 1, "focal": True, "coverage": _coverage_of(record)}
    out: Resource = {
        "resourceType": "Claim", "id": number(record), **_common(record, insurer), "created": _created(record),
        "identifier": [{"system": CLAIM_SYSTEM if is_claim else AUTHORIZATION_SYSTEM, "value": number(record)}],
        "provider": _provider(record),
        "priority": _concept(f"{HL7}/processpriority", "stat" if urgent else "normal"), "insurance": [insurance]}
    if isinstance(record, Claim):
        if record.prior_auth_number:
            insurance["preAuthRef"] = [record.prior_auth_number]
        if record.filed_by == Role.MEMBER:
            out["payee"] = {"type": _concept(f"{HL7}/payeetype", "subscriber")}  # they paid the bill themselves
        if record.billed_amount is not None:
            out["total"] = _money(record.billed_amount)
    if items := _items(record):
        out["item"] = items
    return out


def _totals(record: Claim) -> list[Resource]:
    rows = [(f"{HL7}/adjudication", "submitted", record.billed_amount),
            (f"{HL7}/adjudication", "eligible", record.allowed_amount),
            (f"{HL7}/adjudication", "benefit", record.plan_paid_amount),
            (CARIN_ADJUDICATION, "memberliability", record.member_responsibility)]
    return [{"category": _concept(system, code), "amount": _money(amount)}
            for system, code, amount in rows if amount is not None]


def _decision(record: Record, notes: list[str]) -> Resource:
    out: Resource = {"outcome": _OUTCOME.get(record.status, "complete")}  # type: ignore[call-overload]
    if record.status_description:
        out["disposition"] = record.status_description
    if isinstance(record, Claim) and record.allowed_amount is not None:
        out["total"] = _totals(record)
    if notes:
        out["processNote"] = [{"number": n, "type": "display", "text": note} for n, note in enumerate(notes, start=1)]
    return out


def claim_response(record: Record, insurer: Organization, notes: list[str]) -> Resource:
    """Where the claim or request stands. `notes` are the insurer's own messages, never the clinic's or the member's."""
    out: Resource = {"resourceType": "ClaimResponse", "id": number(record), **_common(record, insurer),
                     "created": record.last_status_change_at.astimezone(UTC).date().isoformat(),
                     "request": _reference("Claim", number(record)), **_decision(record, notes)}
    if isinstance(record, PriorAuthorization):
        if record.valid_from and record.valid_to:
            out["preAuthRef"] = record.auth_number
            out["preAuthPeriod"] = _period(record.valid_from, record.valid_to)
    elif record.plan_paid_amount is not None:
        out["payment"] = {"type": _concept(f"{HL7}/ex-paymenttype", "complete"),
                          "amount": _money(record.plan_paid_amount)}
    return out


def _period(start: date, end: date) -> Resource:
    return {"start": start.isoformat(), "end": end.isoformat()}


def explanation_of_benefit(record: Claim, insurer: Organization, notes: list[str]) -> Resource:
    """The member's view of a decided claim, in one resource."""
    out: Resource = {
        "resourceType": "ExplanationOfBenefit", "id": record.claim_number, **_common(record, insurer),
        "identifier": [{"system": CLAIM_SYSTEM, "value": record.claim_number}],
        "created": record.last_status_change_at.astimezone(UTC).date().isoformat(), "provider": _provider(record),
        "claim": _reference("Claim", record.claim_number),
        "claimResponse": _reference("ClaimResponse", record.claim_number), **_decision(record, notes),
        "insurance": [{"focal": True, "coverage": _coverage_of(record),
                       **({"preAuthRef": [record.prior_auth_number]} if record.prior_auth_number else {})}]}
    if items := _items(record):
        out["item"] = items
    return out


def bundle(base: str, entries: list[tuple[Resource, str]], *, total: int, links: dict[str, str]) -> Resource:
    """`entries` pairs each resource with `match` or `include`; `total` counts the matches on every page."""
    out: Resource = {"resourceType": "Bundle", "type": "searchset", "timestamp": utc_iso(datetime.now(UTC)),
                     "total": total, "link": [{"relation": k, "url": v} for k, v in links.items()]}
    if entries:
        out["entry"] = [{"fullUrl": f"{base}/{r['resourceType']}/{r['id']}", "resource": r, "search": {"mode": mode}}
                        for r, mode in entries]
    return out


def issue(severity: str, code: str, text: str, expression: str | None = None, own_code: str | None = None) -> Resource:
    details: Resource = {"text": text}
    if own_code:
        details["coding"] = [{"system": f"{IHSA}/error-code", "code": own_code}]
    return {"severity": severity, "code": code, "details": details, **({"expression": [expression]} if expression
                                                                      else {})}


def outcome(issues: list[Resource]) -> Resource:
    return {"resourceType": "OperationOutcome", "issue": issues}


def capability_statement(base: str, version: str) -> Resource:
    def kind(name: str, *, search: list[tuple[str, str]] | None = None, create: bool = False,
             operation: str | None = None) -> Resource:
        actions = ["read", *(["search-type"] if search else []), *(["create"] if create else [])]
        out: Resource = {"type": name, "interaction": [{"code": a} for a in actions]}
        if search:
            out["searchParam"] = [{"name": n, "type": t} for n, t in search]
        if operation:
            out["operation"] = [{"name": operation, "definition": _OPERATIONS[operation]}]
        return out

    by_patient = [("_id", "token"), ("patient", "reference")]
    claims = kind("Claim", search=[*by_patient, ("use", "token")], create=True, operation="validate")
    claims["searchRevInclude"] = ["ClaimResponse:request"]
    return {
        "resourceType": "CapabilityStatement", "status": "active", "date": "2027-01-01", "kind": "instance",
        "experimental": True, "fhirVersion": FHIR_VERSION, "format": ["application/fhir+json"],
        "software": {"name": "IHSA prototype", "version": version},
        "implementation": {"description": "Student prototype with test data and a simulated insurer. Not a real "
                                          "insurance service.", "url": base},
        "rest": [{"mode": "server",
                  "security": {"cors": True, "description": "Send the bearer token from the application's own sign-in. "
                                                            "SMART on FHIR is not supported."},
                  "resource": [kind("Patient", operation="everything"), kind("Coverage"), kind("Organization"), claims,
                               kind("ClaimResponse", search=by_patient),
                               kind("ExplanationOfBenefit", search=by_patient)]}]}


_OPERATIONS = {"everything": "http://hl7.org/fhir/OperationDefinition/Patient-everything",
               "validate": "http://hl7.org/fhir/OperationDefinition/Resource-validate"}

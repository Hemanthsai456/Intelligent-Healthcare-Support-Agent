"""Reads a FHIR R4 Claim into the same request a clinic fills in by hand.

The file is untrusted. What would change the meaning of the claim is refused, and what IHSA has no place for is named in
a warning, so nothing gets lost without a word.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.fhir.resources import MEMBER_SYSTEM, Resource, issue
from app.schemas.claim_operations import MEMBER_NUMBER_PATTERN, SubmitClaimRequest

_USED = {"resourceType", "status", "type", "use", "patient", "created", "insurer", "provider", "priority", "insurance",
         "item", "total", "id", "meta", "text", "language"}
_USED_ITEM = {"id", "sequence", "productOrService", "servicedDate", "net", "unitPrice"}
_USED_INSURANCE = {"id", "sequence", "focal", "coverage", "preAuthRef"}
_REQUIRED = ("status", "type", "use", "patient", "created", "provider", "priority", "insurance")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_REFERENCE = re.compile(r"(?:^|/)([A-Z][A-Za-z]+)/([A-Za-z0-9\-.]{1,64})$")
_NAMES = {"member_number": "Claim.patient", "service_date": "Claim.item[0].servicedDate",
          "service_name": "Claim.item[0].productOrService", "billed_amount": "Claim.total",
          "prior_auth_number": "Claim.insurance[0].preAuthRef"}


@dataclass
class ReadClaim:
    request: SubmitClaimRequest | None = None
    issues: list[Resource] = field(default_factory=list)

    def refuse(self, code: str, text: str, where: str) -> None:
        self.issues.append(issue("error", code, text, where))

    def warn(self, text: str, where: str) -> None:
        self.issues.append(issue("warning", "not-supported", text, where))


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _target(reference: Any, kind: str) -> str | None:
    """The id in `Patient/123` or in a full address that ends like that."""
    text = _obj(reference).get("reference")
    found = _REFERENCE.search(text) if isinstance(text, str) else None
    return found.group(2) if found and found.group(1) == kind else None


def _has_modifier(body: Any) -> bool:
    """FHIR says a reader must not process a resource with modifiers it doesn't know, wherever they are."""
    todo = [body]
    while todo:
        value = todo.pop()
        if isinstance(value, dict):
            if "modifierExtension" in value or "implicitRules" in value:
                return True
            todo.extend(value.values())
        elif isinstance(value, list):
            todo.extend(value)
    return False


def _member(read: ReadClaim, claim: Resource) -> str | None:
    who = _obj(claim.get("patient"))
    found = _target(who, "Patient")
    identifier = _obj(who.get("identifier"))
    if found is None and identifier.get("system") == MEMBER_SYSTEM:
        found = identifier.get("value")
    if not isinstance(found, str) or not re.fullmatch(MEMBER_NUMBER_PATTERN, found):
        read.refuse("value", "The patient must be a member number, such as Patient/SYN-M-000001.", "Claim.patient")
        return None
    return found


def _amount(read: ReadClaim, value: Any, where: str) -> Decimal | None:
    if value is None:
        return None
    money = _obj(value)
    number = money.get("value")
    if isinstance(number, bool) or not isinstance(number, int | float):
        read.refuse("value", "The amount must be a number.", where)
        return None
    if money.get("currency") != "USD":
        read.refuse("not-supported", "The amount must be in USD.", where)
        return None
    return Decimal(str(number))


def _unknown(read: ReadClaim, part: Resource, used: set[str], where: str) -> None:
    for name in sorted(set(part) - used):
        read.warn(f'"{name[:60]}" has no place in IHSA and isn\'t taken over.', where)


def _insurance(read: ReadClaim, claim: Resource, member: str | None) -> str | None:
    rows = _list(claim.get("insurance"))
    if len(rows) != 1:
        read.refuse("not-supported", "Exactly one insurance is supported.", "Claim.insurance")
        return None
    row, where = _obj(rows[0]), "Claim.insurance[0]"
    _unknown(read, row, _USED_INSURANCE, where)
    covered = _target(row.get("coverage"), "Coverage")
    if covered and member and covered != member:
        read.refuse("value", "The coverage belongs to another member.", f"{where}.coverage")
    numbers = _list(row.get("preAuthRef"))
    if len(numbers) > 1:
        read.refuse("not-supported", "Only one prior authorization number is supported.", f"{where}.preAuthRef")
        return None
    return numbers[0] if numbers else None


def _service(read: ReadClaim, claim: Resource) -> tuple[Any, Any, Decimal | None]:
    """The service, its date and the billed amount of the only item."""
    rows, where = _list(claim.get("item")), "Claim.item[0]"
    if len(rows) != 1:
        read.refuse("not-supported", "Send one claim for each service: exactly one item is supported.", "Claim.item")
        return None, None, None
    item = _obj(rows[0])
    _unknown(read, item, _USED_ITEM, where)
    service = _obj(item.get("productOrService"))
    codings = [_obj(c) for c in _list(service.get("coding"))]
    name = service.get("text") or next((c["display"] for c in codings if c.get("display")), None)
    if name is None:
        read.refuse("required", "The service needs a name, as text or as the display of its code.",
                    f"{where}.productOrService")
    if any(c.get("code") for c in codings):
        read.warn("IHSA keeps the name of the service, not its code.", f"{where}.productOrService")
    day = None
    text = item.get("servicedDate")
    if isinstance(text, str) and _DATE.fullmatch(text):
        try:
            day = date.fromisoformat(text)
        except ValueError:
            pass
    if day is None:
        read.refuse("required", "The service needs one full date, such as 2026-12-10.", f"{where}.servicedDate")
    line = _amount(read, item.get("net"), f"{where}.net")
    if line is None:
        line = _amount(read, item.get("unitPrice"), f"{where}.unitPrice")
    total = _amount(read, claim.get("total"), "Claim.total")
    if total is not None and line is not None and total != line:
        read.refuse("value", "The total and the amount of the item are different.", "Claim.total")
    amount = total if total is not None else line
    if amount is None and claim.get("total") is None and item.get("net") is None and item.get("unitPrice") is None:
        read.refuse("required", "The claim needs an amount.", "Claim.total")
    return name, day, amount


def read_claim(body: Resource, organization_id: UUID | None) -> ReadClaim:
    read = ReadClaim()
    if body.get("resourceType") != "Claim":
        read.refuse("invalid", "This isn't a FHIR Claim.", "resourceType")
        return read
    if _has_modifier(body):
        read.refuse("not-supported", "The file has rules or modifiers that IHSA doesn't know, so it can't be read "
                    "safely.", "Claim")
        return read
    missing = [name for name in _REQUIRED if not body.get(name)]
    for name in missing:
        read.refuse("required", f'"{name}" is required.', f"Claim.{name}")
    if missing:
        return read
    if body["status"] != "active":
        read.refuse("not-supported", "Only an active claim can be sent.", "Claim.status")
    if body["use"] != "claim":
        read.refuse("not-supported", "Only claims can be sent this way. Request a prior authorization in IHSA: it "
                    "needs a document.", "Claim.use")
    kinds = [_obj(c).get("code") for c in _list(_obj(body["type"]).get("coding"))]
    if "professional" not in kinds:
        read.warn("IHSA has no claim types and treats this as a professional claim.", "Claim.type")
    clinic = _target(body["provider"], "Organization")
    if clinic is not None and clinic != str(organization_id):
        read.refuse("value", "The provider is another organization. You can only send your own clinic's claims.",
                    "Claim.provider")
    _unknown(read, body, _USED, "Claim")
    member = _member(read, body)
    authorization = _insurance(read, body, member)
    name, day, amount = _service(read, body)
    if any(i["severity"] == "error" for i in read.issues):
        return read
    try:
        read.request = SubmitClaimRequest.model_validate({
            "member_number": member, "service_date": day, "service_name": name, "billed_amount": amount,
            "prior_auth_number": authorization})
    except ValidationError as exc:
        for error in exc.errors():
            place = _NAMES.get(str(error["loc"][0]) if error["loc"] else "", "Claim")
            read.refuse("value", "This value isn't accepted.", place)
    return read

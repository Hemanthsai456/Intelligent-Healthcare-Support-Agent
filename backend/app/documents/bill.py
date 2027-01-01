"""The facts of a claim, read from a clinic's bill so that a person doesn't have to type them.

Only what the page says counts. A fact that is missing, or printed with two different values, is left empty: the
person who sends the claim fills it in. Labels may stand before their value or, as in a table, on the line above."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.documents.fields import _DAY, _parse_date

_MEMBER = re.compile(r"(?<![A-Z0-9-])SYN-M-\d{6}(?![A-Z0-9-])", re.I)
_AUTHORIZATION = re.compile(r"(?<![A-Z0-9-])SYN-AUTH-\d{4}-\d{4,6}(?![A-Z0-9-])", re.I)
_DATE_LABELS = ("date of service", "service date", "visit date", "date of visit")
# In this order: the total of a bill counts before a line that only says "amount".
_TOTAL_LABELS = ("total charges", "total amount", "total billed", "billed amount", "amount billed", "total", "billed",
                 "amount")
_AMOUNT = (r"(?:USD[ ]?)?\$?[ ]?(?P<value>\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+(?:\.\d{2})?)"
           r"(?!\d|[.,]\d)(?![ ]*(?:EUR|GBP|INR|Rs|€|£|₹))")
_MAX_AMOUNT = Decimal("99999999.99")
_SERVICE_LINE = re.compile(
    r"^[ \t]*(?:service|service provided|description of service)[ \t]*[:\-–][ \t]*(?P<value>\S[^\n]*)$", re.I | re.M)


@dataclass(frozen=True)
class BillFacts:
    member_number: str | None
    service_date: date | None
    billed_amount: Decimal | None
    prior_auth_number: str | None


def _only[T](values: set[T]) -> T | None:
    return next(iter(values)) if len(values) == 1 else None


def _labelled(labels: tuple[str, ...], value: str, text: str) -> list[str]:
    """What follows the first of the labels that has a value of the right form."""
    for label in labels:
        words = r"\s+".join(label.split())
        found = re.findall(rf"(?<![A-Za-z]){words}[ \t]*(?:\(USD\))?[ \t]*[:\-–]?\s*{value}", text, re.I)
        if found:
            return found
    return []


def read(text: str) -> BillFacts:
    days = {_parse_date(raw) for raw in _labelled(_DATE_LABELS, rf"(?P<value>{_DAY})", text)}
    amounts = {Decimal(raw.replace(",", "")) for raw in _labelled(_TOTAL_LABELS, _AMOUNT, text)}
    amount = _only(amounts)
    return BillFacts(
        member_number=_only({m.upper() for m in _MEMBER.findall(text)}),
        service_date=_only(days),
        billed_amount=amount if amount is not None and 0 < amount <= _MAX_AMOUNT else None,
        prior_auth_number=_only({m.upper() for m in _AUTHORIZATION.findall(text)}),
    )


def find_service(text: str, plan_services: list[str]) -> str | None:
    """The plan's service that the bill names first (the longer name when two start together), else the bill's own
    words behind the label "Service:"."""
    found = []
    for name in plan_services:
        words = r"\s+".join(map(re.escape, name.split()))
        m = re.search(rf"(?<!\w){words}(?!\w)", text, re.I)
        if m:
            found.append((m.start(), -len(name), name))
    if found:
        return min(found)[2]
    line = _SERVICE_LINE.search(text)
    value = line.group("value").strip() if line else ""
    return value if 2 <= len(value) <= 150 else None

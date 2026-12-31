"""Claim questions that pick claims by status or visit date (IHSA 2.0 Phase 8).

"Which of my claims got denied?", "Did the claim for my May 9 visit get paid?" and "Has my June claim been
paid?" name no claim number. The assistant lists the caller's own claims with the claim tool and keeps the
ones that match what the question says. The filter is a plain rule over the verified tool records: it never
guesses a claim, and when nothing matches it says so.

A date in the question selects the claim; the status words then describe what the caller wants to know
("did it get paid?"), so they do not filter. Without a date, status words filter ("which were denied?").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

_MONTHS = {name: i for i, names in enumerate(
    (("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"),
     ("july", "jul"), ("august", "aug"), ("september", "sept", "sep"), ("october", "oct"), ("november", "nov"),
     ("december", "dec")), start=1) for name in names}
_MONTH = r"(?P<month>" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?"
_DAY = r"(?P<day>[12]?\d|3[01])(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s+(?P<year>20\d\d))?"
_DATE_PATTERNS = (
    re.compile(rf"\b{_MONTH}\s+{_DAY}\b{_YEAR}", re.I),                         # May 9, May 9th 2026
    re.compile(rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}\b{_YEAR}", re.I),               # 9 May, 9th of May
    re.compile(r"\b(?P<year>20\d\d)-(?P<month>\d\d)-(?P<day>\d\d)\b"),           # 2026-05-09
    re.compile(r"\b(?P<month>1[0-2]|0?[1-9])/(?P<day>3[01]|[12]\d|0?[1-9])(?:/(?P<year>20\d\d))?\b"),  # 05/09
)
# A month on its own: "my June claim", "the visit in August", "claims from March".
_MONTH_NAME = "(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?"
_MONTH_ONLY = re.compile(
    rf"\b(?:in|from|during|for|of|my|the|last)\s+{_MONTH_NAME}(?!\s*\d)\b|"
    rf"\b{_MONTH_NAME}\s+(?:claim|visit|appointment|bill)s?\b",
    re.I,
)
# Status words, as a member says them. Order matters: "not paid" must not count as paid.
_STATUS_WORDS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(denied|rejected|declined|turned\s+down|refused|not\s+(been\s+)?paid)\b|n't\s+(been\s+)?paid\b",
                re.I),
     "PROCESSED_DENIED"),
    (re.compile(r"\b(paid|payment\s+(was\s+)?(issued|made|sent))\b", re.I), "PROCESSED_PAID"),
    (re.compile(r"\b(pending|on\s+hold|waiting\s+(on|for)\s+(something|information|documents?|me)|"
                r"need(s|ed)?\s+(something|more\s+information|information|documents?)\s+from\s+me|"
                r"(missing|requested)\s+information)\b", re.I), "PENDING_INFORMATION"),
    (re.compile(r"\b(under\s+processing|being\s+processed|in\s+process(ing)?|still\s+processing)\b", re.I),
     "UNDER_PROCESSING"),
    (re.compile(r"\bcancell?ed\s+claims?\b|\bclaims?\b[^.?!]{0,40}\bcancell?ed\b", re.I), "CANCELLED"),
    (re.compile(r"\b(received|arrived|just\s+submitted)\b", re.I), "RECEIVED"),
)
_WHICH = re.compile(r"\b(which|what|any|list|show|do\s+i\s+have|are\s+there|how\s+many)\b", re.I)


@dataclass(frozen=True)
class ClaimFilter:
    statuses: frozenset[str] = field(default_factory=frozenset)
    month: int | None = None
    day: int | None = None
    year: int | None = None

    @property
    def by_date(self) -> bool:
        return self.month is not None

    def matches(self, claim: dict) -> bool:
        if self.by_date:
            served = claim.get("service_date")
            served = date.fromisoformat(served) if isinstance(served, str) else served
            if served is None or served.month != self.month:
                return False
            if self.day is not None and served.day != self.day:
                return False
            if self.year is not None and served.year != self.year:
                return False
            return True
        return claim.get("status") in self.statuses

    def describe(self, labels: dict[str, str]) -> str:
        if self.by_date:
            month = date(2000, self.month or 1, 1).strftime("%B")
            when = f"{month} {self.day}" if self.day else f"in {month}"
            if self.year:
                when += f" {self.year}" if self.day else f", {self.year}"
            return f"for a visit {'on ' if self.day else ''}{when}"
        names = sorted(labels.get(s, s) for s in self.statuses)
        return "with the status " + " or ".join(names)


def _month(value: str) -> int | None:
    value = value.lower().rstrip(".")
    return int(value) if value.isdigit() else _MONTHS.get(value)


def parse(question: str) -> ClaimFilter | None:
    """The claim filter a question asks for, or None when it asks for no particular claims."""
    for pattern in _DATE_PATTERNS:
        m = pattern.search(question)
        if m:
            month = _month(m.group("month"))
            day = int(m.group("day"))
            if month and 1 <= day <= 31:
                year = int(m.group("year")) if m.group("year") else None
                return ClaimFilter(month=month, day=day, year=year)
    m = _MONTH_ONLY.search(question)
    if m:
        name = next(g for g in m.groups() if g)
        # "may" is also a verb: only a capitalised "May" counts on its own.
        if name.lower() != "may" or "May" in m.group(0):
            return ClaimFilter(month=_month(name))
    if not _WHICH.search(question):
        return None
    statuses = {status for pattern, status in _STATUS_WORDS if pattern.search(question)}
    if "PROCESSED_DENIED" in statuses:
        statuses.discard("PROCESSED_PAID")  # "not paid" is a denial, not a payment
    return ClaimFilter(statuses=frozenset(statuses)) if statuses else None


def mentions_status_or_date(question: str) -> bool:
    """Routing helper: the question picks claims by status or visit date."""
    if any(p.search(question) for p in _DATE_PATTERNS) or _MONTH_ONLY.search(question):
        return True
    return any(p.search(question) for p, _ in _STATUS_WORDS)

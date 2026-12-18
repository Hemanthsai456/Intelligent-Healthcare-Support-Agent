"""IHSA 2.0 Phase 10: rule-based detection and masking of potential personal information (PII).

A helper, not a guarantee. It finds common, well-formed patterns (emails, phone numbers, SSNs, payment card
numbers, dates of birth near a cue, member and record numbers, street addresses, and names after a cue such as
"my name is" or "Patient:"). It misses names and details written without such cues, unusual formats and
misspellings, and it can flag things that aren't personal (a clinic's phone number). Measured on synthetic text
only: see data/evaluation/pii and docs/ihsa-2.0/phase-10-explainability-storage-pii-ci.md.

Where it is used:
- chat: SSNs and payment card numbers are masked before the message is stored, searched or sent to a model
  (the assistant never needs them) and the person is told why;
- answer feedback comments: every detected kind is masked before storing;
- knowledge-gap topics shown to admins: masked before the topic words are picked.
Audit rows record only the kinds and counts found, never the values.

Presidio was considered (roadmap); it was not added because it needs a large spaCy language model in the image,
and its named-entity recognizer has not been validated here. The interface below would let it be swapped in."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

KINDS = ("EMAIL", "PHONE", "SSN", "PAYMENT_CARD", "DATE_OF_BIRTH", "MEMBER_ID", "MEDICAL_RECORD_NUMBER",
         "STREET_ADDRESS", "PERSON_NAME")
NEVER_NEEDED_IN_CHAT = frozenset({"SSN", "PAYMENT_CARD"})


@dataclass(frozen=True)
class Finding:
    kind: str
    start: int
    end: int
    text: str
    rule: str


_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE = re.compile(
    r"(?<![\w-])(?:"
    r"(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}"  # US: (555) 123-4567, 555-123-4567, +1 555 ...
    r"|\+91[\s-]?\d{5}[\s-]?\d{5}"  # India: +91 98765 43210
    r"|\+\d{2,3}[\s-]?\d{2,4}(?:[\s-]?\d{2,4}){2,3}"  # other international with a + prefix
    r")(?![\w-])"
)
_PHONE_CUE = re.compile(r"\b(?:phone|mobile|cell|call me(?: at)?|tel|contact number)\b[:#]?\s*(\d{10})\b", re.I)
_SSN = re.compile(r"(?<![\w-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\w-])")
_SSN_CUE = re.compile(r"\b(?:ssn|social security(?: number| no\.?)?)\b[:#]?\s*(\d{9}|\d{3}\s\d{2}\s\d{4})\b", re.I)
_CARD = re.compile(r"(?<![\w-])(?:\d[ -]?){12,18}\d(?![\w-])")
_DATE = (r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|"
         r"(?:\d{1,2}\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?"
         r"\s+\d{4}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{4})")
_DOB_CUE = r"\b(?:dob|d\.o\.b\.?|date of birth|birth ?date|born(?: on)?)\b[\s:#-]{0,4}(?:is\s+)?"
_DOB = re.compile(_DOB_CUE + r"(" + _DATE + r")", re.I)
_MEMBER = re.compile(r"\bSYN-M-\d{6}\b|\b(?:member|subscriber|policy)\s*(?:id|number|no\.?)\s*[:#]?\s*"
                     r"([A-Z0-9][A-Z0-9-]{5,19})\b", re.I)
_MRN = re.compile(r"\b(?:MRN|medical record (?:number|no\.?))\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{4,19})\b", re.I)
_STREET = re.compile(
    r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Boulevard|Blvd|Court|Ct|Way|Place|Pl|Terrace|Circle|Cir)\b\.?"
)
_NAME_WORD = r"[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?"
_NAME = re.compile(
    r"(?:\b(?:my name is|this is|i am|i'm)\s+|"
    r"\b(?:name|patient(?: name)?|member name|full name|insured|subscriber name)\s*:\s*|"
    r"\b(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)"
    r"(" + _NAME_WORD + r"(?:\s+" + _NAME_WORD + r"){0,2})",
    re.I,
)
# Words a cue can be followed by that are not names ("I am Looking", "Name: Unknown").
_NOT_NAMES = frozenset({
    "looking", "trying", "asking", "calling", "writing", "not", "unable", "the", "a", "an", "still", "very", "so",
    "unknown", "none", "n/a", "here", "sure", "sorry", "worried", "confused", "waiting", "new", "going", "having",
    "member", "provider", "patient", "please", "just", "also", "really", "currently", "available", "pending",
})


def _luhn(digits: str) -> bool:
    total, double = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if double:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        double = not double
    return total % 10 == 0


def _group(m: re.Match[str], kind: str, rule: str) -> Finding:
    i = 1 if m.lastindex else 0
    return Finding(kind, m.start(i), m.end(i), m.group(i), rule)


def _names(text: str) -> Iterable[Finding]:
    for m in _NAME.finditer(text):
        words = m.group(1).split()
        # The cue match is case-insensitive, but the name itself must be capitalized as written.
        kept = []
        for w in words:
            if w.lower() in _NOT_NAMES or not w[0].isupper():
                break
            kept.append(w)
        if not kept:
            continue
        start = m.start(1)
        end = start + len(" ".join(kept))
        yield Finding("PERSON_NAME", start, end, text[start:end], "name-after-cue")


def detect(text: str) -> list[Finding]:
    """Non-overlapping findings, left to right. When two overlap, the longer (then the more specific) wins."""
    found: list[Finding] = []
    found += [_group(m, "EMAIL", "email") for m in _EMAIL.finditer(text)]
    found += [_group(m, "SSN", "ssn-dashed") for m in _SSN.finditer(text)]
    found += [_group(m, "SSN", "ssn-after-cue") for m in _SSN_CUE.finditer(text)]
    for m in _CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits) and len(set(digits)) > 1:
            found.append(Finding("PAYMENT_CARD", m.start(), m.end(), m.group(0), "card-luhn"))
    found += [_group(m, "PHONE", "phone-format") for m in _PHONE.finditer(text)]
    found += [_group(m, "PHONE", "phone-after-cue") for m in _PHONE_CUE.finditer(text)]
    found += [_group(m, "DATE_OF_BIRTH", "date-after-dob-cue") for m in _DOB.finditer(text)]
    for m in _MEMBER.finditer(text):
        found.append(_group(m, "MEMBER_ID", "member-id") if m.group(1) else
                     Finding("MEMBER_ID", m.start(), m.end(), m.group(0), "synthetic-member-id"))
    found += [_group(m, "MEDICAL_RECORD_NUMBER", "mrn-after-cue") for m in _MRN.finditer(text)]
    found += [_group(m, "STREET_ADDRESS", "street-address") for m in _STREET.finditer(text)]
    found += list(_names(text))
    priority = {k: i for i, k in enumerate(("SSN", "PAYMENT_CARD", "EMAIL", "MEMBER_ID", "MEDICAL_RECORD_NUMBER",
                                             "DATE_OF_BIRTH", "PHONE", "STREET_ADDRESS", "PERSON_NAME"))}
    chosen: list[Finding] = []
    for f in sorted(found, key=lambda f: (-(f.end - f.start), priority[f.kind], f.start)):
        if all(f.end <= c.start or f.start >= c.end for c in chosen):
            chosen.append(f)
    return sorted(chosen, key=lambda f: f.start)


def mask(text: str, kinds: Iterable[str] | None = None) -> tuple[str, list[Finding]]:
    """Replaces each finding (of the given kinds; all when None) with [KIND]. Returns the text and the findings."""
    wanted = set(kinds) if kinds is not None else set(KINDS)
    findings = [f for f in detect(text) if f.kind in wanted]
    out, last = [], 0
    for f in findings:
        out += [text[last:f.start], f"[{f.kind}]"]
        last = f.end
    out.append(text[last:])
    return "".join(out), findings


def summary(findings: Iterable[Finding]) -> dict[str, int]:
    """Kinds and counts only, for audit rows and metrics; never the values."""
    return dict(sorted(Counter(f.kind for f in findings).items()))

"""Document classification with a confidence score and the signals used (IHSA 2.0 Phase 3).

A transparent scoring model, not a trained one: each category has a title pattern (strong evidence), the
labels its forms usually carry, and a few distinctive keywords. The score is the weighted sum of what was
found; confidence combines how much evidence the best category has with how far it is ahead of the
runner-up. Below MIN_CONFIDENCE the document stays UNRECOGNIZED, so readiness rules send it to a person
instead of trusting a guess. Document text is read in memory only; only the type, confidence and the
names of the signals are stored.

The four Phase 6 types keep their exact title rule (a title match alone is decisive), so documents that
were classified before are classified the same way now."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.documents.extraction import PageText

MIN_CONFIDENCE = 0.5
CLASSIFIER_VERSION = "2.1"


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    title: re.Pattern[str]
    labels: tuple[str, ...] = ()  # form labels such as "Prescriber name:"
    keywords: tuple[str, ...] = ()  # distinctive words anywhere on the first pages


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.I)


CATEGORIES: tuple[Category, ...] = (
    Category("PA_REQUEST_FORM", "Prior authorization request form",
             _rx(r"\bprior\s+authori[sz]ation\s+request\b"),
             ("procedure code", "ordering provider", "requested service date", "supporting rationale"),
             ("prior authorization", "procedure code")),
    # Phase 11: a heading that is just "Referral" is a referral too, and "Referring cardiologist:" is a
    # referring-provider label (final_v2 E-03); "Clinical Summary" is a clinical note (final_v2 E-04).
    Category("REFERRAL_LETTER", "Referral letter", _rx(r"(?m)\breferral\s+letter\b|^[ \t]*referral[ \t]*$"),
             ("referring", "referral date", "referred service", "reason for referral"), ("referral", "referred")),
    Category("CLINICAL_NOTE_SUMMARY", "Clinical note",
             _rx(r"\bclinical\s+(note(\s+summary)?|summary)\b|\bprogress\s+note\b"),
             ("note date", "author", "assessment", "plan", "visit date", "clinician", "summary"),
             ("clinical note", "progress note", "assessment")),
    Category("CLAIM_SUPPORT_LETTER", "Claim support letter", _rx(r"\bclaim\s+support\s+letter\b"),
             ("claim number", "letter date"), ("claim number",)),
    Category("ITEMIZED_BILL", "Itemized bill", _rx(r"\bitemi[sz]ed\s+(bill|statement|invoice)\b"),
             ("amount", "service date", "total", "amount due", "provider"),
             ("itemized", "amount due", "balance", "charges", "invoice")),
    Category("PRESCRIPTION", "Prescription", _rx(r"\bprescription\b|\brx\b"),
             ("prescriber", "medication", "dosage", "refills", "quantity"), ("prescriber", "refills", "dispense")),
    Category("LAB_REPORT", "Lab report", _rx(r"\b(laboratory|lab)\s+(report|results?)\b"),
             ("specimen", "collection date", "reference range", "result"),
             ("specimen", "reference range", "collected")),
    Category("DISCHARGE_SUMMARY", "Discharge summary", _rx(r"\bdischarge\s+summary\b"),
             ("admission date", "discharge date", "discharge diagnosis", "attending"),
             ("discharge", "admission", "attending")),
    Category("MEDICAL_REPORT", "Medical report", _rx(r"\b(medical|imaging|radiology|consultation)\s+report\b"),
             ("findings", "impression", "examination", "date of exam"), ("findings", "impression")),
    Category("INSURANCE_FORM", "Insurance form",
             _rx(r"\b(insurance|reimbursement|claim)\s+form\b|\bmember\s+reimbursement\b"),
             ("policy number", "group number", "subscriber", "signature"),
             ("reimbursement", "policy number", "group number")),
)
BY_KEY = {c.key: c for c in CATEGORIES}
DOCUMENT_TYPES = tuple(c.key for c in CATEGORIES) + ("UNRECOGNIZED",)

# Phase 6 types: a title match alone decides (the rule they were classified with before).
_DECISIVE_TITLES = {"PA_REQUEST_FORM", "REFERRAL_LETTER", "CLINICAL_NOTE_SUMMARY", "CLAIM_SUPPORT_LETTER"}
_TITLE, _LABEL, _KEYWORD = 3.0, 1.0, 0.5
_ENOUGH = 4.0  # evidence at which a clear winner is fully confident
_MIN_UNTITLED = 2.0  # without a title, at least two labels (or a label and two keywords) are needed


@dataclass
class Classification:
    document_type: str
    confidence: float
    signals: list[str] = field(default_factory=list)
    runner_up: str | None = None

    def as_dict(self) -> dict:
        return {"document_type": self.document_type, "confidence": self.confidence, "signals": self.signals,
                "runner_up": self.runner_up, "version": CLASSIFIER_VERSION}


def _score(category: Category, head: str, body: str) -> tuple[float, list[str]]:
    score, signals = 0.0, []
    if category.title.search(head):
        score += _TITLE
        signals.append(f"title: {category.label.lower()}")
    for label in category.labels:
        if re.search(rf"^[ \t]*{re.escape(label)}\b[^\n]{{0,30}}[:\-–]", body, re.I | re.M):
            score += _LABEL
            signals.append(f"label: {label}")
    for word in category.keywords:
        if re.search(rf"\b{re.escape(word)}\b", body, re.I):
            score += _KEYWORD
            signals.append(f"keyword: {word}")
    return score, signals


def classify(pages: list[PageText]) -> Classification:
    readable = [p for p in pages if p.text.strip()]
    if not readable:
        return Classification("UNRECOGNIZED", 0.0, ["no readable text"])
    head = "\n".join(readable[0].text.splitlines()[:5])
    body = "\n".join(p.text for p in readable[:3])

    titled = [c.key for c in CATEGORIES if c.key in _DECISIVE_TITLES and c.title.search(head)]
    if len(titled) == 1:
        _, signals = _score(BY_KEY[titled[0]], head, body)
        return Classification(titled[0], 0.95, signals)
    if len(titled) > 1:  # e.g. "Referral Letter and Prior Authorization Request": a person decides
        return Classification("UNRECOGNIZED", 0.0, [f"conflicting titles: {', '.join(titled)}"],
                              runner_up=titled[0])

    scored = sorted(((*_score(c, head, body), c.key) for c in CATEGORIES), key=lambda s: s[0], reverse=True)
    (best, signals, key), (second, _, second_key) = scored[0], scored[1]
    if best <= 0:
        return Classification("UNRECOGNIZED", 0.0, ["no title, label or keyword of a known type"])
    has_title = any(sig.startswith("title:") for sig in signals)
    strength = min(best / _ENOUGH, 1.0)
    margin = (best - second) / best
    confidence = round(min(0.99, 0.6 * strength + 0.4 * margin), 2)
    runner = second_key if second > 0 else None
    if not has_title and best < _MIN_UNTITLED:
        confidence = min(confidence, round(best / _MIN_UNTITLED * MIN_CONFIDENCE, 2) - 0.01)
    if confidence < MIN_CONFIDENCE:
        detail = f"best guess {BY_KEY[key].label.lower()} ({confidence:.2f}) is below {MIN_CONFIDENCE:.2f}"
        return Classification("UNRECOGNIZED", confidence, [detail, *signals], runner_up=key)
    return Classification(key, confidence, signals, runner_up=runner)

"""Document-type classification, field extraction and deterministic field validation
(doc 07 §5.2 steps 4–7, §5.3–5.4; schema version 1.0).

Extraction reads labeled lines ("Member number: SYN-M-000001") from the document's own text, so every
raw value is an exact span of a known page (grounded by construction). Instructions inside a document
are just text here: nothing in it can change which fields exist, how they validate, or anything else.

A field that isn't found is ABSENT only when every page could be read. If some page couldn't be read
(OCR missing/failed/low quality), the field is ILLEGIBLE: unreadable is never reported as missing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from app.documents.extraction import PageText

SCHEMA_VERSION = "2.0"
PIPELINE_VERSION = "10.0.0"  # 10: denial notices (app.documents.denial)

PATTERN, PROCEDURE, DATE, TEXT, DURATION, AMOUNT = "pattern", "procedure", "date", "text", "duration", "amount"

# How a value was found (IHSA 2.0 Phase 3 provenance) and the starting confidence for that engine. The
# field confidence is a documented heuristic (engine x OCR word confidence x validation), not a
# calibrated probability; it decides what goes to the review queue.
LABEL_RULE, PATTERN_RULE, LLM_GROUNDED = "LABEL_RULE", "PATTERN_RULE", "LLM_GROUNDED"
LABEL_MEANING = "LABEL_MEANING"  # IHSA 2.0 Phase 13: label matched to the field by meaning (app.documents.similarity)
# IHSA 2.0 Phase 14: the only labelled line left with the shape of the only field of that shape still missing.
VALUE_SHAPE = "VALUE_SHAPE"
_ENGINE_BASE = {LABEL_RULE: 0.95, PATTERN_RULE: 0.8, LLM_GROUNDED: 0.7, LABEL_MEANING: 0.7, VALUE_SHAPE: 0.6}
_STATUS_FACTOR = {"VALID": 1.0, "LOW_CONFIDENCE": 0.8, "INVALID_FORMAT": 0.5, "INCONSISTENT": 0.3, "ILLEGIBLE": 0.3}


@dataclass(frozen=True)
class FieldSpec:
    name: str
    labels: tuple[str, ...]
    kind: str
    pattern: str | None = None
    max_len: int = 200
    search_whole_text: bool = False  # distinctive patterns may be found without a label
    # IHSA 2.0 Phase 8: when no listed label matches, a short "label: value" line whose label contains one of
    # these words and whose value has this field's format (e.g. a duration) is used, with lower confidence.
    # Forms word the same field differently ("Medical therapy tried: 5 months").
    label_keywords: tuple[str, ...] = ()
    # IHSA 2.0 Phase 11: the keyword fallback now covers dates, codes and text too. A label that also has one of
    # these words belongs to another field ("Requested service date" is not the request date). A person field
    # only takes a value shaped like a name; a non-person text field never takes one.
    label_excludes: tuple[str, ...] = ()
    person: bool | None = None
    # Denial notices: sentence patterns (group "value") tried only when no label matched, e.g. "services provided
    # on December 12, 2026".
    sentences: tuple[str, ...] = ()


# A written-out or numeric day, and an appeal period, inside a sentence that may wrap over lines.
_DAY = (r"(?:[A-Z][a-z]{2,8}\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Z][a-z]{2,8}\s+\d{4}|\d{4}-\d{2}-\d{2}|"
        r"\d{1,2}/\d{1,2}/\d{4})")
_WINDOW = (r"(?:[Ww]ithin\s+)?\d{1,3}\s+(?:calendar\s+|business\s+)?(?:days?|weeks?|months?)"
           r"(?:\s+(?:of|from|after)\s+(?:[^\s.,;]+\s+){0,6}?(?:notice|letter|decision|denial|determination|receipt)\b)?")

_MEMBER = FieldSpec("member_number", ("member number", "member id", "member no"), PATTERN, r"SYN-M-\d{6}",
                    search_whole_text=True)

SCHEMAS: dict[str, tuple[FieldSpec, ...]] = {
    "PA_REQUEST_FORM": (
        _MEMBER,
        FieldSpec("procedure_code", ("procedure code",), PROCEDURE, r"SYN-PROC-[A-Z0-9-]+", search_whole_text=True),
        FieldSpec("procedure_description", ("procedure description", "requested service", "service requested"),
                  TEXT, max_len=200, label_keywords=("procedure", "exam", "service", "requested"),
                  label_excludes=("code", "date", "npi", "provider", "physician"), person=False),
        FieldSpec("requested_service_date", ("requested service date", "date of service"), DATE,
                  label_keywords=("service", "surgery", "planned", "proposed")),
        FieldSpec("ordering_provider_name", ("ordering provider name", "ordering provider"), TEXT, max_len=120,
                  label_keywords=("ordering", "requesting", "physician", "provider", "doctor"),
                  label_excludes=("npi", "referring"), person=True),
        FieldSpec("ordering_provider_npi", ("ordering provider npi", "provider npi", "npi"), PATTERN, r"\d{10}",
                  label_keywords=("npi",)),
        FieldSpec("facility_name", ("facility name", "facility"), TEXT, max_len=150),
        FieldSpec("conservative_therapy_duration", ("conservative therapy duration", "conservative therapy"),
                  DURATION, label_keywords=("therapy", "treatment", "care", "management")),
        FieldSpec("supporting_rationale", ("supporting rationale", "rationale"), TEXT, max_len=500,
                  label_keywords=("justification", "reason", "rationale"), person=False),
        FieldSpec("request_date", ("request date", "date of request"), DATE,
                  label_keywords=("request", "submitted", "form"), label_excludes=("service", "surgery")),
    ),
    "REFERRAL_LETTER": (
        _MEMBER,
        FieldSpec("referring_provider_name", ("referring provider name", "referring provider"), TEXT, max_len=120,
                  label_keywords=("referring",), person=True),
        FieldSpec("referral_date", ("referral date", "date of referral"), DATE),
        FieldSpec("referred_service", ("referred service", "referred for"), TEXT, max_len=200,
                  label_keywords=("reason", "referred"), label_excludes=("date",), person=False),
    ),
    "CLINICAL_NOTE_SUMMARY": (
        _MEMBER,
        FieldSpec("note_date", ("note date", "date of note"), DATE, label_keywords=("visit", "note")),
        FieldSpec("author_name", ("author name", "author"), TEXT, max_len=120,
                  label_keywords=("clinician", "physician", "provider", "author"), person=True),
    ),
    "CLAIM_SUPPORT_LETTER": (
        _MEMBER,
        FieldSpec("claim_number", ("claim number",), PATTERN, r"SYN-CLM-\d{4}-\d{6}", search_whole_text=True),
        FieldSpec("letter_date", ("letter date", "date of letter"), DATE),
    ),
    "ITEMIZED_BILL": (
        _MEMBER,
        FieldSpec("claim_number", ("claim number",), PATTERN, r"SYN-CLM-\d{4}-\d{6}", search_whole_text=True),
        FieldSpec("provider_name", ("billing provider", "provider name", "provider"), TEXT, max_len=150),
        FieldSpec("service_date", ("service date", "date of service"), DATE),
        FieldSpec("total_amount", ("total amount", "amount due", "total charges", "total", "amount"), AMOUNT),
    ),
    "PRESCRIPTION": (
        _MEMBER,
        FieldSpec("prescriber_name", ("prescriber name", "prescriber", "prescribing provider"), TEXT, max_len=120,
                  label_keywords=("prescriber", "prescribing"), person=True),
        FieldSpec("prescription_date", ("prescription date", "date written", "date"), DATE),
        FieldSpec("medication", ("medication", "drug"), TEXT, max_len=150),
    ),
    "LAB_REPORT": (
        _MEMBER,
        FieldSpec("collection_date", ("collection date", "date collected", "specimen collected"), DATE),
        FieldSpec("ordering_provider_name", ("ordering provider", "ordered by"), TEXT, max_len=120,
                  label_keywords=("ordering", "physician", "ordered"), person=True),
        FieldSpec("report_date", ("report date", "date reported"), DATE),
    ),
    "DISCHARGE_SUMMARY": (
        _MEMBER,
        FieldSpec("admission_date", ("admission date", "date of admission", "admitted"), DATE,
                  label_keywords=("admitted", "admission", "admit")),
        FieldSpec("discharge_date", ("discharge date", "date of discharge", "discharged"), DATE,
                  label_keywords=("discharged", "discharge")),
        FieldSpec("attending_name", ("attending physician", "attending provider", "attending"), TEXT, max_len=120),
    ),
    "MEDICAL_REPORT": (
        _MEMBER,
        FieldSpec("report_date", ("report date", "date of exam", "exam date", "date of service"), DATE),
        FieldSpec("author_name", ("reporting physician", "radiologist", "physician", "author"), TEXT, max_len=120),
    ),
    "INSURANCE_FORM": (
        _MEMBER,
        FieldSpec("claim_number", ("claim number",), PATTERN, r"SYN-CLM-\d{4}-\d{6}", search_whole_text=True),
        FieldSpec("signature_date", ("date signed", "signature date", "date"), DATE),
    ),
    # Denial Explanation Assistant, Phase 2. Reasons, codes and instructions are prose and can repeat, so they are
    # collected by app.documents.denial. Values here come from a label or an explicit sentence only: no field of a
    # notice is found by elimination or by similarity, because a guessed date could be taken for an appeal deadline.
    "DENIAL_NOTICE": (
        FieldSpec("member_name", ("member name", "member", "insured name", "insured", "subscriber name", "subscriber"),
                  TEXT, max_len=120),
        FieldSpec("patient_name", ("patient name", "patient"), TEXT, max_len=120),
        _MEMBER,
        FieldSpec("claim_number", ("claim number", "claim no", "claim no.", "claim reference number", "claim reference",
                                   "claim id"), PATTERN, r"SYN-CLM-\d{4}-\d{6}", search_whole_text=True),
        FieldSpec("authorization_number",
                  ("prior authorization number", "prior authorization reference", "authorization number",
                   "authorization no", "authorization reference number", "authorization reference", "authorization id",
                   "authorization request number", "auth number"), PATTERN, r"(?=.*\d)[A-Za-z0-9][A-Za-z0-9/-]{3,39}"),
        FieldSpec("plan_name", ("plan name", "health plan", "plan"), TEXT, max_len=150),
        FieldSpec("plan_identifier", ("plan identifier", "plan code", "plan id", "plan number"), PATTERN,
                  r"SYN-PLAN-[A-Z0-9-]+", search_whole_text=True),
        FieldSpec("insurer_name", ("insurer name", "insurer", "insurance company", "insurance provider", "payer",
                                   "plan administrator"), TEXT, max_len=150),
        FieldSpec("provider_name", ("provider name", "provider", "rendering provider", "requesting provider",
                                    "ordering provider", "facility"), TEXT, max_len=150),
        FieldSpec("notice_date", ("notice date", "date of notice", "date of this notice", "letter date",
                                  "date of letter", "date"), DATE),
        FieldSpec("date_of_service", ("date of service", "dates of service", "service date", "requested service date",
                                      "requested date of service"), DATE,
                  sentences=(rf"\b(?i:service|treatment|procedure|visit|care)s?\s+(?:\w+\s+){{0,3}}?on\s+(?P<value>{_DAY})",)),
        FieldSpec("requested_service", ("requested service", "service requested", "requested treatment",
                                        "treatment requested", "requested procedure", "procedure description",
                                        "service description", "treatment", "procedure", "service"), TEXT, max_len=300),
        FieldSpec("medication", ("medication requested", "requested medication", "medication name", "medication",
                                 "drug name", "drug"), TEXT, max_len=200),
        FieldSpec("procedure_code", ("procedure code", "service code", "cpt/hcpcs code", "cpt code", "hcpcs code",
                                     "billing code"), PATTERN, r"(?=.*\d|SYN-)[A-Z0-9][A-Z0-9-]{3,39}"),
        FieldSpec("denial_status", ("claim status", "request status", "decision", "determination", "status", "outcome"),
                  TEXT, max_len=150,
                  sentences=(r"\b(?P<value>(?i:has|have)\s+been\s+denied|(?:was|were|is|are)\s+(?:denied|not\s+approved|"
                             r"not\s+covered)|unable\s+to\s+(?:approve|cover|authori[sz]e|pay))\b",)),
        FieldSpec("policy_reference", ("policy reference", "medical policy", "coverage policy", "policy number",
                                       "policy", "guideline"), TEXT, max_len=200),
        FieldSpec("policy_section", ("policy section", "relevant section", "plan section", "section"), TEXT,
                  max_len=200),
        FieldSpec("benefit_reference", ("benefit reference", "benefit section", "benefit category", "benefit"), TEXT,
                  max_len=200),
        FieldSpec("authorization_requirement", ("authorization requirement reference", "authorization requirement",
                                                "prior authorization requirement"), TEXT, max_len=200),
        FieldSpec("appeal_deadline", ("appeal deadline", "deadline to appeal", "appeal by", "last day to appeal",
                                      "review deadline", "deadline for appeal"), DATE,
                  sentences=(rf"\b(?i:appeals?|review|reconsideration)\b[^.]{{0,160}}?\b(?:by|before|no\s+later\s+than|"
                             rf"on\s+or\s+before)\s+(?P<value>{_DAY})",)),
        # A period such as "within 180 days of the date of this notice" is quoted, never turned into a date.
        FieldSpec("appeal_window", ("appeal period", "time to appeal"), TEXT, max_len=200,
                  sentences=(rf"\b(?i:appeals?|review|reconsideration)\b[^.]{{0,160}}?(?P<value>{_WINDOW})",
                             rf"(?P<value>{_WINDOW})[^.]{{0,120}}?\b(?i:appeal|review|reconsideration)\b",
                             rf"(?i:appeal\s+deadline)\s*:\s*(?P<value>{_WINDOW})")),
    ),
    "UNRECOGNIZED": (),
}
# Types whose values may only come from their labels or explicit sentences (see the DENIAL_NOTICE note).
NO_GUESSING = {"UNRECOGNIZED", "DENIAL_NOTICE"}

_AMOUNT = re.compile(r"(?<![\d.])\$?\s?(\d{1,3}(?:,\d{3})*|\d+)(\.\d{2})?(?![\d.])")
_DURATION = re.compile(r"\b\d+(?:\.\d+)?\s*(?:weeks?|wks?|days?|months?)\b", re.I)
_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%d %B %Y", "%d %b %Y")


@dataclass
class FieldResult:
    field_name: str
    raw_value: str | None
    normalized_value: str | None
    validation_status: str
    validation_message: str | None
    source_page: int | None
    extraction_method: str | None
    confidence: float | None
    engine: str | None = None
    span_start: int | None = None  # character offsets of raw_value in the page text (not stored text)
    span_end: int | None = None
    field_confidence: float | None = None


def classify(pages: list[PageText]) -> str:
    """The document type only; see app.documents.classifier for the confidence and signals."""
    from app.documents.classifier import classify as classify_document

    return classify_document(pages).document_type


def _label_regex(labels: tuple[str, ...]) -> re.Pattern[str]:
    alts = "|".join(r"\s+".join(map(re.escape, label.split())) for label in sorted(labels, key=len, reverse=True))
    return re.compile(rf"^[ \t]*(?:{alts})[ \t]*(?:\([^)\n]*\))?[ \t]*[:\-–][ \t]*(?P<value>[^\n]*)$", re.I | re.M)


@dataclass
class _Hit:
    raw: str
    page: PageText
    engine: str = LABEL_RULE
    start: int | None = None
    end: int | None = None


def _find(spec: FieldSpec, pages: list[PageText]) -> tuple[list[_Hit], bool]:
    """Returns the hits and whether a label was present without a value."""
    rx = _label_regex(spec.labels)
    hits: list[_Hit] = []
    empty_label = False
    for page in pages:
        for m in rx.finditer(page.text):
            value = m.group("value").strip()
            if value:
                start = m.start("value") + (len(m.group("value")) - len(m.group("value").lstrip()))
                hits.append(_Hit(value, page, LABEL_RULE, start, start + len(value)))
            else:
                empty_label = True
    if not hits and spec.label_keywords:
        hits = _keyword_hits(spec, pages)
    if not hits and spec.sentences:
        hits = _sentence_hits(spec, pages)
    if not hits and spec.search_whole_text and spec.pattern:
        token = re.compile(rf"(?<![A-Za-z0-9-]){spec.pattern}(?![A-Za-z0-9-])")
        for page in pages:
            hits.extend(_Hit(m.group(0), page, PATTERN_RULE, m.start(), m.end()) for m in token.finditer(page.text))
    return hits, empty_label


# IHSA 2.0 Phase 14: a label may end in a short note in brackets, as in "Physician identifier (NPI): ...".
_LABELED_LINE = re.compile(
    r"^[ \t]*(?P<label>[A-Za-z][A-Za-z /'.-]{2,60}?(?:[ \t]*\([A-Za-z0-9 ./'-]{1,20}\))?)[ \t]*[:\-–][ \t]*"
    r"(?P<value>[^\n]+)$", re.M)
_MAX_LABEL_WORDS = 6


# A person's name as forms write it: "Dr. Omar Haddad", "Jamie Lin, PT", "Dr. Leah Stone (synthetic)".
_PERSON = re.compile(
    r"(?:(?:Dr|Mr|Ms|Mrs)\.?\s+)?[A-Z][a-z'-]+(?:\s+[A-Z]\.)?(?:\s+[A-Z][A-Za-z'-]+)+"
    r"(?:,\s*[A-Z]{1,5})?(?:\s*\([^)\n]{1,20}\))?"
)


def _next_line_hits(spec: FieldSpec, pages: list[PageText]) -> list[_Hit]:
    """Denial notices often print a small table, which reads as the label on one line and its value on the next.
    The next line must have the field's format and must not be a label itself."""
    alts = "|".join(r"\s+".join(map(re.escape, label.split())) for label in spec.labels)
    rx = re.compile(rf"^[ \t]*(?:{alts})[ \t]*:?[ \t]*\n(?P<value>[^\n]+)$", re.I | re.M)
    every_label = [_label_regex(s.labels) for s in SCHEMAS["DENIAL_NOTICE"]]
    known = {label for s in SCHEMAS["DENIAL_NOTICE"] for label in s.labels}
    hits = []
    for page in pages:
        for m in rx.finditer(page.text):
            value = m.group("value").strip()
            if (not value or value.endswith(":") or value.rstrip(":").lower() in known
                    or any(label.match(value) for label in every_label)):
                continue
            if spec.kind in (PATTERN, DATE) and format_check(spec, value, set())[1]:
                continue
            start = m.start("value") + len(m.group("value")) - len(m.group("value").lstrip())
            hits.append(_Hit(value, page, LABEL_RULE, start, start + len(value)))
    return hits


def _sentence_hits(spec: FieldSpec, pages: list[PageText]) -> list[_Hit]:
    hits: list[_Hit] = []
    for pattern in spec.sentences:
        rx = re.compile(pattern)
        for page in pages:
            hits.extend(_Hit(m.group("value"), page, PATTERN_RULE, m.start("value"), m.end("value"))
                        for m in rx.finditer(page.text))
        if hits:
            break
    return hits


def _keyword_value(spec: FieldSpec, value: str) -> tuple[int, int] | None:
    """Where in a labeled line's value the field's value is, if the value has the field's format."""
    value_format = {DURATION: _DURATION, AMOUNT: _AMOUNT}.get(spec.kind)
    if spec.kind in (PATTERN, PROCEDURE) and spec.pattern:
        value_format = re.compile(rf"(?<![A-Za-z0-9-]){spec.pattern}(?![A-Za-z0-9-])")
    if value_format is not None:
        found = value_format.search(value)
        return found.span() if found else None
    stripped = value.strip()
    if spec.kind == DATE:
        return (0, len(stripped)) if _parse_date(stripped) else None
    if not re.search(r"[A-Za-z]", stripped) or len(stripped) > spec.max_len or _parse_date(stripped):
        return None
    is_person = bool(_PERSON.fullmatch(stripped))
    if spec.person is not None and is_person != spec.person:
        return None
    return 0, len(stripped)


def _keyword_hits(spec: FieldSpec, pages: list[PageText]) -> list[_Hit]:
    """Labeled lines whose label names the field by a keyword and whose value has the field's format. Only
    the formatted part of the value is taken (e.g. "5 months" from "5 months of optimized medication").
    Phase 8 used this for durations only; Phase 11 extends it to every kind of field (see FieldSpec)."""
    words = re.compile(r"\b(" + "|".join(map(re.escape, spec.label_keywords)) + r")\b", re.I)
    excludes = (re.compile(r"\b(" + "|".join(map(re.escape, spec.label_excludes)) + r")\b", re.I)
                if spec.label_excludes else None)
    hits: list[_Hit] = []
    for page in pages:
        for m in _LABELED_LINE.finditer(page.text):
            label = m.group("label")
            if len(label.split()) > _MAX_LABEL_WORDS or not words.search(label):
                continue
            if excludes is not None and excludes.search(label):
                continue
            value = m.group("value")
            lead = len(value) - len(value.lstrip())
            span = _keyword_value(spec, value.lstrip())
            if span:
                start = m.start("value") + lead + span[0]
                raw = value.lstrip()[span[0]:span[1]]
                hits.append(_Hit(raw, page, PATTERN_RULE, start, start + len(raw)))
    return hits


def _parse_date(raw: str) -> date | None:
    value = re.sub(r"\s+", " ", raw.strip().rstrip("."))
    for fmt in _DATE_FORMATS:  # numeric dates are read as MM/DD/YYYY (US convention, documented)
        try:
            parsed = datetime.strptime(value, fmt).date()  # noqa: DTZ007 - calendar date, no time zone
        except ValueError:
            continue
        return parsed if 1900 <= parsed.year <= 2100 else None
    return None


def dates_in(text: str) -> list[str]:
    """Every date printed in the text, in the forms the extraction knows."""
    return re.findall(_DAY, text)


def format_check(spec: FieldSpec, raw: str, active_codes: set[str]) -> tuple[str | None, str | None]:
    """(normalized_value, None) when the format is acceptable, else (None, message)."""
    value = raw.strip()
    if spec.kind in (PATTERN, PROCEDURE):
        token = value.upper() if spec.kind == PROCEDURE else value
        if not re.fullmatch(spec.pattern or "", token):
            return None, "Value doesn't match the expected format"
        if spec.kind == PROCEDURE and token not in active_codes:
            return None, "Not a configured procedure code"
        return token, None
    if spec.kind == DATE:
        parsed = _parse_date(value)
        return (parsed.isoformat(), None) if parsed else (None, "Not a valid date (expected e.g. 2026-11-04)")
    if spec.kind == AMOUNT:
        m = _AMOUNT.search(value)
        if not m:
            return None, "No amount was found"
        return f"{m.group(1).replace(',', '')}{m.group(2) or '.00'}", None
    if spec.kind == DURATION:
        m = _DURATION.search(value)
        return (m.group(0), None) if m else (None, "No duration with a unit (days/weeks/months) was found")
    if len(value) > spec.max_len:
        return None, f"Longer than {spec.max_len} characters"
    return value, None


def ocr_signal(raw: str, page: PageText) -> tuple[float | None, bool]:
    """(mean word confidence 0–1, any word below the illegibility threshold) for OCR'd values."""
    if page.method != "OCR":
        return None, False
    tokens = [t.lower() for t in raw.split()]
    confs = [page.word_confidence[t] for t in tokens if t in page.word_confidence]
    illegible = any(t in page.low_confidence_words for t in tokens)
    return (round(sum(confs) / len(confs) / 100, 3) if confs else None), illegible


def missing_specs(doc_type: str, pages: list[PageText]) -> list[FieldSpec]:
    """Fields the deterministic extractor finds nothing for (candidates for LLM-assisted extraction)."""
    return [s for s in SCHEMAS[doc_type] if not _find(s, pages)[0]]


_DEFAULT = object()


def _meaning_hits(doc_type: str, pages: list[PageText], found: dict[str, list[_Hit]], matcher) -> dict[str, _Hit]:
    """IHSA 2.0 Phase 13: fields no rule found, taken from labelled lines no rule used, by what the label means.

    A line goes to a field only if (1) that field is the label's best match among all of this type's fields,
    including fields already found (so "Ordering provider name" can't feed the NPI), (2) the similarity is at
    least MIN_LABEL_SIMILARITY and leads the next field by MIN_LABEL_MARGIN, and (3) the value has the field's
    shape (a date, a name, a 10-digit number...).
    Each line feeds one field, each field takes one line, best matches first."""
    from app.documents.similarity import MIN_LABEL_MARGIN, MIN_LABEL_SIMILARITY

    specs = [s for s in SCHEMAS[doc_type] if s.name != "member_number"]
    missing = {s.name for s in specs if not found.get(s.name)}
    if not missing:
        return {}
    used = [(h.page.page_number, h.start) for hits in found.values() for h in hits if h.start is not None]
    lines = []
    for page in pages:
        for m in _LABELED_LINE.finditer(page.text):
            if len(m.group("label").split()) > _MAX_LABEL_WORDS:
                continue
            if any(n == page.page_number and m.start() <= at <= m.end() for n, at in used):
                continue
            lines.append((page, m))
    if not lines:
        return {}
    names = [s.name for s in specs]
    scores = matcher.scores(doc_type, names, [m.group("label") for _, m in lines])
    candidates = []
    for (page, m), row in zip(lines, scores, strict=True):
        order = sorted(range(len(names)), key=lambda j: row[j], reverse=True)
        best, lead = order[0], row[order[0]] - (row[order[1]] if len(order) > 1 else 0.0)
        spec = specs[best]
        if spec.name not in missing or row[best] < MIN_LABEL_SIMILARITY or lead < MIN_LABEL_MARGIN:
            continue
        value = m.group("value")
        lead = len(value) - len(value.lstrip())
        span = _keyword_value(spec, value.lstrip())
        if span:
            start = m.start("value") + lead + span[0]
            raw = value.lstrip()[span[0]:span[1]]
            candidates.append((row[best], spec.name, _Hit(raw, page, LABEL_MEANING, start, start + len(raw))))
    chosen: dict[str, _Hit] = {}
    taken: set[tuple[int, int | None]] = set()
    for _, name, hit in sorted(candidates, key=lambda c: c[0], reverse=True):
        if name in chosen or (hit.page.page_number, hit.start) in taken:
            continue
        chosen[name] = hit
        taken.add((hit.page.page_number, hit.start))
    return chosen


# Labels of contact and account details, whose values can look like a date or a 10-digit identifier.
_SHAPE_EXCLUDED_LABEL = re.compile(r"\b(phone|telephone|tel|fax|mobile|zip|postal|account|tax|ein|license|policy)\b",
                                   re.I)
_DATE_LINE = re.compile(r"^[ \t]*(?P<value>[^\n:]{6,40}?)[ \t]*$", re.M)


def _shape(spec: FieldSpec) -> str | None:
    """The value shape a field can be recognised by on its own, or None (free text, amounts)."""
    if spec.kind == DATE:
        return DATE
    if spec.kind == DURATION:
        return DURATION
    if spec.kind == PATTERN and spec.pattern:
        return f"pattern:{spec.pattern}"
    if spec.kind == TEXT and spec.person:
        return "person"
    return None


def _has_shape(shape: str, value: str) -> tuple[int, int] | None:
    stripped = value.strip()
    if shape == DATE:
        return (0, len(stripped)) if _parse_date(stripped) else None
    if shape == DURATION:
        found = _DURATION.search(stripped)
        return found.span() if found else None
    if shape == "person":
        return (0, len(stripped)) if _PERSON.fullmatch(stripped) else None
    return (0, len(stripped)) if re.fullmatch(shape.removeprefix("pattern:"), stripped) else None


def _shape_hits(doc_type: str, pages: list[PageText], found: dict[str, list[_Hit]]) -> dict[str, _Hit]:
    """IHSA 2.0 Phase 14: fields still missing after the rules and the meaning step, found by elimination.

    When exactly one field of a shape (a date, a person's name, a duration, a 10-digit identifier...) is
    missing, and exactly one labelled line that no other field used has a value of that shape, that value is
    taken ("Surgeon identifier: 6620193847" on a request form whose only 10-digit field is the NPI). For date
    fields a line that is only a date counts too (a letter's date). Contact and account labels are skipped.
    Two candidates, or two missing fields of one shape, mean nothing is taken: a person decides."""
    specs = [s for s in SCHEMAS[doc_type] if _shape(s)]
    missing: dict[str, list[FieldSpec]] = {}
    for s in specs:
        if not found.get(s.name):
            missing.setdefault(_shape(s) or "", []).append(s)
    wanted = {shape: group[0] for shape, group in missing.items() if len(group) == 1}
    if not wanted:
        return {}
    used = [(h.page.page_number, h.start) for hits in found.values() for h in hits if h.start is not None]
    found_values = {h.raw.strip().lower() for hits in found.values() for h in hits}
    candidates: dict[str, list[_Hit]] = {shape: [] for shape in wanted}
    for page in pages:
        lines = [(m.start("value"), m.group("value"), m.start(), m.end(), m.group("label"))
                 for m in _LABELED_LINE.finditer(page.text)]
        lines += [(m.start("value"), m.group("value"), m.start(), m.end(), None)
                  for m in _DATE_LINE.finditer(page.text)]
        for at, value, line_start, line_end, label in lines:
            if any(n == page.page_number and line_start <= u <= line_end for n, u in used):
                continue
            if label is not None and (len(label.split()) > _MAX_LABEL_WORDS or _SHAPE_EXCLUDED_LABEL.search(label)):
                continue
            if value.strip().lower() in found_values:
                continue
            lead = len(value) - len(value.lstrip())
            for shape in wanted:
                if label is None and shape != DATE:
                    continue
                span = _has_shape(shape, value)
                if span:
                    start = at + lead + span[0]
                    raw = value.lstrip()[span[0]:span[1]]
                    candidates[shape].append(_Hit(raw, page, VALUE_SHAPE, start, start + len(raw)))
    chosen: dict[str, _Hit] = {}
    for shape, hits in candidates.items():
        if len({(h.page.page_number, h.start) for h in hits}) == 1:
            chosen[wanted[shape].name] = hits[0]
    taken = [(h.page.page_number, h.start) for h in chosen.values()]
    return {name: h for name, h in chosen.items() if taken.count((h.page.page_number, h.start)) == 1}


def extract_fields(
    doc_type: str,
    pages: list[PageText],
    active_codes: set[str],
    low_confidence: float,
    llm_spans: dict[str, tuple[str, int]] | None = None,
    label_matcher=_DEFAULT,
) -> list[FieldResult]:
    """llm_spans: grounded (value, page) pairs from llm_extraction, used only where no label matched.
    label_matcher: matches unfamiliar labels by meaning (default: the local embedding model; None = rules only)."""
    unreadable = [p.page_number for p in pages if not p.readable]
    by_number = {p.page_number: p for p in pages}
    results: list[FieldResult] = []
    found = {spec.name: _find(spec, pages) for spec in SCHEMAS[doc_type]}
    if doc_type == "DENIAL_NOTICE":
        for spec in SCHEMAS[doc_type]:
            hits, _ = found[spec.name]
            if not any(h.engine == LABEL_RULE for h in hits):
                below = _next_line_hits(spec, pages)
                found[spec.name] = (below or hits, False) if below or hits else found[spec.name]
    if label_matcher is _DEFAULT:
        from app.documents.similarity import get_label_matcher

        label_matcher = get_label_matcher()
    by_meaning: dict[str, _Hit] = {}
    if label_matcher is not None and doc_type not in NO_GUESSING:
        try:
            by_meaning = _meaning_hits(doc_type, pages, {k: v[0] for k, v in found.items()}, label_matcher)
        except Exception:  # the embedding model failing must not fail extraction: keep the rule results
            by_meaning = {}
    by_shape: dict[str, _Hit] = {}
    if doc_type not in NO_GUESSING:
        so_far = {k: (v[0] or ([by_meaning[k]] if k in by_meaning else [])) for k, v in found.items()}
        by_shape = _shape_hits(doc_type, pages, so_far)
    for spec in SCHEMAS[doc_type]:
        hits, empty_label = found[spec.name]
        if not hits and spec.name in by_meaning:
            hits = [by_meaning[spec.name]]
        if not hits and spec.name in by_shape:
            hits = [by_shape[spec.name]]
        if not hits and llm_spans and spec.name in llm_spans:
            raw, page_number = llm_spans[spec.name]
            if page_number in by_number:
                at = by_number[page_number].text.find(raw)
                hits = [_Hit(raw, by_number[page_number], LLM_GROUNDED, at if at >= 0 else None,
                             at + len(raw) if at >= 0 else None)]
        if not hits:
            if unreadable:
                pages_txt = ", ".join(map(str, unreadable))
                results.append(FieldResult(spec.name, None, None, "ILLEGIBLE",
                                           f"Not found on readable pages; page(s) {pages_txt} could not be fully read",
                                           None, None, None))
            else:
                msg = "Label present but no value" if empty_label else "Not found in document"
                results.append(FieldResult(spec.name, None, None, "ABSENT", msg, None, None, None))
            continue

        first = hits[0]
        before = len(results)
        normalized, problem = format_check(spec, first.raw, active_codes)
        distinct = {(format_check(spec, h.raw, active_codes)[0] or h.raw.strip().lower()) for h in hits}
        if doc_type == "DENIAL_NOTICE":
            distinct = _distinct_wordings(spec, distinct)
        confidence, illegible = ocr_signal(first.raw, first.page)
        method = first.page.method
        if len(distinct) > 1:
            shown = "; ".join(sorted({h.raw.strip() for h in hits}))[:250]
            results.append(FieldResult(spec.name, first.raw, None, "INCONSISTENT",
                                       f"Conflicting values in document: {shown}", first.page.page_number, method,
                                       confidence))
        elif illegible or (problem and first.page.method == "OCR" and first.page.status != "OK"):
            results.append(FieldResult(spec.name, first.raw, None, "ILLEGIBLE",
                                       "Text was read with low OCR confidence", first.page.page_number, method,
                                       confidence))
        elif problem:
            results.append(FieldResult(spec.name, first.raw, None, "INVALID_FORMAT", problem,
                                       first.page.page_number, method, confidence))
        elif confidence is not None and confidence < low_confidence:
            results.append(FieldResult(spec.name, first.raw, normalized, "LOW_CONFIDENCE",
                                       f"OCR confidence {confidence:.2f} is below {low_confidence:.2f}; please check",
                                       first.page.page_number, method, confidence))
        else:
            results.append(FieldResult(spec.name, first.raw, normalized, "VALID", None, first.page.page_number,
                                       method, confidence))
        for r in results[before:]:
            r.engine, r.span_start, r.span_end = first.engine, first.start, first.end
            r.field_confidence = field_confidence(first.engine, r.validation_status, confidence, method)
    return results


def _distinct_wordings(spec: FieldSpec, values: set[str]) -> set[str]:
    """For a notice's text fields, a shorter form of the same wording isn't a second value."""
    if spec.kind != TEXT:
        return values
    from app.documents.denial import same_text

    kept: list[str] = []
    for value in sorted(values, key=len, reverse=True):
        if not any(same_text(value, other) for other in kept):
            kept.append(value)
    return set(kept)


def all_values(doc_type: str, field_name: str, pages: list[PageText]) -> list[tuple[str, int, int | None, int | None]]:
    """Every (value, page, start, end) a document gives for one field: what a person needs to settle a conflict."""
    spec = next(s for s in SCHEMAS[doc_type] if s.name == field_name)
    hits = _find(spec, pages)[0]
    if doc_type == "DENIAL_NOTICE" and not any(h.engine == LABEL_RULE for h in hits):
        hits = _next_line_hits(spec, pages) or hits
    return [(h.raw, h.page.page_number, h.start, h.end) for h in hits]


def field_confidence(engine: str, status: str, ocr_confidence: float | None, method: str | None) -> float:
    """Heuristic confidence that the stored value is the document's value for this field (see module notes)."""
    score = _ENGINE_BASE.get(engine, 0.7) * _STATUS_FACTOR.get(status, 0.5)
    if method == "OCR":
        score *= ocr_confidence if ocr_confidence is not None else 0.8
    return round(max(0.0, min(score, 1.0)), 3)

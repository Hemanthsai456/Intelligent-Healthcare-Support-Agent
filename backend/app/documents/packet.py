"""Evidence links, packet consistency and next steps for a readiness checklist (IHSA 2.0 Phase 4).

Pure functions over the readiness rules' inputs and outputs: no database, no model, no document text.

- links(): which document, page and extracted value each checklist item rests on, with the value's
  character offsets in the page text, and the role it plays (supports the item, conflicts, unreadable…).
- consistency(): the same fact stated differently across the packet (member number, procedure code,
  requested service date, ordering provider) and dates in an impossible order. Contradictions are only
  flagged and listed with every value and where it is; nothing is resolved automatically.
- next_step(): one concrete, deterministic sentence per item that isn't satisfied, built from the
  requirement's own source phrase and the evidence found ("Upload a referral letter from the referring
  provider."). Never advice about care, coverage or the outcome of a request."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from uuid import UUID

from app.documents import fields as field_rules
from app.documents import readiness_rules as rules
from app.documents.classifier import BY_KEY

SUPPORTS, CONFLICTS, UNREADABLE, NOT_MATCHING, DOCUMENT, UNCLASSIFIED = (
    "SUPPORTS", "CONFLICTS", "UNREADABLE", "NOT_MATCHING", "DOCUMENT", "UNCLASSIFIED")
LINK_ROLES = (SUPPORTS, CONFLICTS, UNREADABLE, NOT_MATCHING, DOCUMENT, UNCLASSIFIED)

# Facts that must be the same in every document of one request packet.
CONSISTENCY_FIELDS = ("member_number", "procedure_code", "requested_service_date", "ordering_provider_npi")
# (earlier, later): the first date can't be after the second.
DATE_ORDER = (("referral_date", "request_date"), ("request_date", "requested_service_date"),
              ("admission_date", "discharge_date"), ("collection_date", "report_date"))


@dataclass(frozen=True)
class Link:
    document_id: UUID
    filename: str
    role: str
    page: int | None = None
    field_id: UUID | None = None
    field_name: str | None = None
    quote: str | None = None  # the extracted value exactly as it appears on the page
    span_start: int | None = None
    span_end: int | None = None
    basis: str | None = None  # why this document counts, for document-level links
    validation_status: str | None = None  # of the linked value


@dataclass(frozen=True)
class Statement:
    value: str
    document_id: UUID
    filename: str
    page: int | None

    def where(self) -> str:
        return f"{self.filename} p.{self.page}" if self.page else self.filename


@dataclass
class Contradiction:
    kind: str  # VALUES_DIFFER | DATE_ORDER | PROCEDURE_MISMATCH
    field_name: str
    statements: list[Statement] = field(default_factory=list)
    detail: str = ""

    def as_dict(self) -> dict:
        d = asdict(self)
        d["statements"] = [{**asdict(s), "document_id": str(s.document_id)} for s in self.statements]
        return d


def _label(name: str) -> str:
    return re.sub(r"\bnpi\b", "NPI", name.replace("_", " "))


def _role(e: rules.FieldEvidence, result: rules.ItemResult, disagree: bool) -> str:
    if e.validation_status in ("INCONSISTENT", "INVALID_FORMAT"):
        return CONFLICTS
    if e.validation_status in ("ILLEGIBLE", "LOW_CONFIDENCE"):
        return UNREADABLE
    if result.item_status == rules.MANUAL and disagree:
        return CONFLICTS
    if result.item_status == rules.MANUAL and "match the required format" in result.explanation:
        return NOT_MATCHING
    return SUPPORTS


def _field_link(e: rules.FieldEvidence, role: str) -> Link:
    return Link(e.document_id, e.filename, role, e.source_page, e.field_id, e.field_name, e.raw_value,
                e.span_start, e.span_end, validation_status=e.validation_status)


def links(req: rules.Requirement, result: rules.ItemResult, docs: list[rules.DocumentEvidence]) -> list[Link]:
    """The evidence an item rests on. Field items link the values the rule used; document-type items link
    the documents of that type (or, when none was recognised, the unclassified ones a person must check)."""
    if req.rule_type == "DOCUMENT_TYPE_PRESENT":
        wanted = str(req.rule_params.get("document_type", ""))
        label = BY_KEY[wanted].label if wanted in BY_KEY else _label(wanted.lower())
        if result.item_status == rules.SATISFIED:
            return [Link(d.document_id, d.filename, DOCUMENT, 1, basis=f"Classified as {label.lower()}")
                    for d in docs if d.detected_type == wanted]
        if result.item_status == rules.MANUAL:
            return [Link(d.document_id, d.filename, UNCLASSIFIED, 1, basis="Document type couldn't be recognised")
                    for d in docs if d.detected_type == "UNRECOGNIZED"]
        return []
    by_field: dict[str, set[str]] = {}
    for e in result.evidence:
        if e.validation_status == "VALID" and e.normalized_value is not None:
            by_field.setdefault(e.field_name, set()).add(e.normalized_value)
    out, seen = [], set()
    for e in result.evidence:
        if e.field_id in seen:
            continue
        seen.add(e.field_id)
        out.append(_field_link(e, _role(e, result, len(by_field.get(e.field_name, ())) > 1)))
    return out


def _valid(docs: list[rules.DocumentEvidence], name: str) -> list[Statement]:
    out = []
    for d in docs:
        f = d.fields.get(name)
        if f is not None and f.validation_status == "VALID" and f.normalized_value:
            out.append(Statement(f.normalized_value, d.document_id, d.filename, f.source_page))
    return out


def consistency(docs: list[rules.DocumentEvidence], procedure_code: str | None = None) -> list[Contradiction]:
    found: list[Contradiction] = []
    for name in CONSISTENCY_FIELDS:
        stated = _valid(docs, name)
        if len({s.value for s in stated}) > 1:
            listed = "; ".join(f"'{s.value}' in {s.where()}" for s in stated)
            found.append(Contradiction("VALUES_DIFFER", name, stated, f"{_label(name)} differs: {listed}"))
    for d in docs:  # one document stating two different values for the same field
        for f in d.fields.values():
            if f.validation_status == "INCONSISTENT" and f.field_name not in {c.field_name for c in found}:
                found.append(Contradiction("VALUES_DIFFER", f.field_name, [],
                                           f"{_label(f.field_name)} has different values within {d.filename}"))
    if procedure_code:
        other = [s for s in _valid(docs, "procedure_code") if s.value != procedure_code]
        if other:
            listed = "; ".join(f"'{s.value}' in {s.where()}" for s in other)
            found.append(Contradiction("PROCEDURE_MISMATCH", "procedure_code", other,
                                       f"The checklist is for {procedure_code}, but the packet states {listed}"))
    for first, second in DATE_ORDER:
        for a in _valid(docs, first):
            for b in _valid(docs, second):
                try:
                    if date.fromisoformat(a.value) > date.fromisoformat(b.value):
                        found.append(Contradiction(
                            "DATE_ORDER", first, [a, b],
                            f"{_label(first)} {a.value} ({a.where()}) is after {_label(second)} {b.value} "
                            f"({b.where()})"))
                except ValueError:
                    continue
    return found


def _schema_home(name: str) -> str:
    homes = [BY_KEY[t].label.lower() for t, specs in field_rules.SCHEMAS.items()
             if t in BY_KEY and any(s.name == name for s in specs)]
    if not homes:
        return "the request form"
    return "the " + homes[0]


def _a(phrase: str) -> str:
    phrase = phrase.strip().rstrip(".")
    phrase = re.sub(r"^(A|An|The)\b", lambda m: m.group(1).lower(), phrase)
    return phrase if re.match(r"^(a|an|the)\b", phrase) else f"a {phrase[0].lower()}{phrase[1:]}"


def next_step(req: rules.Requirement, source_phrase: str, result: rules.ItemResult,
              item_links: list[Link]) -> str | None:
    status, params = result.item_status, req.rule_params
    if status == rules.SATISFIED:
        return None
    if not req.source_verified:
        return "A reviewer must confirm this item, because its requirement source couldn't be shown."
    if req.rule_type == "MANUAL_ONLY":
        return f"A support reviewer checks this item by hand: {source_phrase.strip().rstrip('.').lower()}."
    if req.rule_type == "DOCUMENT_TYPE_PRESENT":
        if status == rules.MISSING:
            return f"Upload {_a(source_phrase)}."
        files = ", ".join(sorted({lk.filename for lk in item_links})) or "the uploaded documents"
        wanted = BY_KEY.get(str(params.get("document_type")))
        title = f" such as \"{wanted.label}\"" if wanted else ""
        return (f"Give the document a clear title{title}, or ask a reviewer to confirm whether {files} is "
                f"{_a(source_phrase)}.")
    names = [n for n in (params.get("field"), params.get("reference_field")) if n]
    if status == rules.MISSING:
        found = {lk.field_name for lk in item_links if lk.role == SUPPORTS}
        absent = [n for n in names if n not in found] or names
        missing = " and the ".join(_label(str(n)) for n in absent)
        return f"Add the {missing} to {_schema_home(str(absent[0]))} and upload it again."
    if status == rules.UNREADABLE:
        bad = next((lk for lk in item_links if lk.role == UNREADABLE), None)
        where = (bad.filename + (f" (page {bad.page})" if bad.page else "")) if bad else "the document"
        return f"Upload a clearer copy of {where} so the {_label(str(names[0]))} can be read."
    conflicts = [lk for lk in item_links if lk.role == CONFLICTS]
    bad_format = next((lk for lk in conflicts if lk.validation_status == "INVALID_FORMAT"), None)
    if bad_format:
        return (f"The {_label(str(bad_format.field_name))} '{bad_format.quote}' in {bad_format.filename}"
                + (f" p.{bad_format.page}" if bad_format.page else "")
                + " isn't in a valid format; correct it and upload the document again.")
    within = next((lk for lk in conflicts if lk.validation_status == "INCONSISTENT"), None)
    if within:
        return (f"{within.filename}" + (f" p.{within.page}" if within.page else "")
                + f" gives more than one {_label(str(within.field_name))}; correct it so it states one value and "
                "upload it again.")
    if conflicts:
        listed = " or ".join(f"'{lk.quote}' in {lk.filename}" + (f" p.{lk.page}" if lk.page else "")
                             for lk in conflicts if lk.quote) or "the values found"
        return (f"Check which {_label(str(conflicts[0].field_name or names[0]))} is correct ({listed}), "
                "correct the wrong document and upload it again.")
    mismatch = next((lk for lk in item_links if lk.role == NOT_MATCHING), None)
    if mismatch:
        return (f"Check the {_label(str(mismatch.field_name))} '{mismatch.quote}' in {mismatch.filename}"
                + (f" p.{mismatch.page}" if mismatch.page else "") + "; it doesn't match the required format.")
    if req.rule_type == "DATE_WITHIN_DAYS":
        return (f"The {_label(str(params.get('field')))} is outside the {params.get('max_days_before')}-day window "
                f"before the {_label(str(params.get('reference_field')))}; a reviewer checks it, or upload a "
                "newer one.")
    return "A support reviewer checks this item."

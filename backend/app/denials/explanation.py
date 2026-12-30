"""What can be said about a denial, as single facts with a basis and sources (Phase 4).

`build` reads the notice (Phase 2) and its evidence package (Phase 3) and decides, by fixed rules, which statements may
be made. Nothing else ever becomes part of an explanation: a language model may only reword some of these facts
(app.denials.explanation_writer), and the wording in each language comes from fixed text. A quote is always the
original wording, never translated.

The basis tells what a statement rests on:
- NOTICE: the notice says so;               - POLICY: a plan document says so;
- RECORD: the member's own claim record;    - INFERRED: worked out from several sources, never the insurer's words;
- UNAVAILABLE: not found or not readable;   - NEEDS_VERIFICATION: uncertain, conflicting or typed in by the customer;
- GUIDANCE: a general safe step or a limit of this service, not a fact about the case."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

from app.denials import reasons as rules
from app.denials.explanation_text import LABELS, TEXT
from app.denials.policy_search import APPLICABLE, OUT_OF_PERIOD
from app.schemas.denial import DenialDetail, DenialField, Source
from app.schemas.denial_evidence import EvidenceItem, EvidencePackage, ReasonOut

VERSION = "denial-explanation-1"  # part of what makes a stored explanation current
NOTICE, POLICY, RECORD, INFERRED = "NOTICE", "POLICY", "RECORD", "INFERRED"
UNAVAILABLE, VERIFY, GUIDANCE = "UNAVAILABLE", "NEEDS_VERIFICATION", "GUIDANCE"
BASES = (NOTICE, POLICY, RECORD, INFERRED, UNAVAILABLE, VERIFY, GUIDANCE)
SKIPPED = " … "  # stands for text left out of a quote
SECTION_KEYS = ("happened", "why", "means", "missing", "next", "important")
READY, LIMITED, NEEDS_REVIEW = "READY", "LIMITED", "NEEDS_REVIEW"
POLICY_KINDS = frozenset({"POLICY", "BENEFIT", "AUTHORIZATION_REQUIREMENT", "REASON_CODE_GUIDE"})

# Only these may be reworded by a language model. Limits, warnings, dates, values and conflicts never are.
_REWORDABLE = ("happened_", "why_", "short_", "step_", "code_listed", "policy_rule", "means_several")
_FIXED = {"step_medicine", "step_person", "why_unclear", "short_unclear", "happened_other"}
_MAX_POLICY_QUOTES = 2
_MAX_QUOTES = 6


@dataclass(frozen=True)
class SourceRef:
    """A place a statement can point to: an item of the evidence package (E…) or a passage of the notice (N…)."""

    source_id: str
    kind: str
    title: str
    text: str
    document_id: str | None
    page: int | None
    section: str | None = None
    version: str | None = None
    policy_identifier: str | None = None
    document_type: str | None = None
    applicability: str | None = None
    traceability: str = "PAGE"


@dataclass(frozen=True)
class Fact:
    fact_id: str
    section: str
    key: str
    basis: str
    params: dict[str, str] = field(default_factory=dict)  # a value starting with @ is a label, translated
    sources: tuple[str, ...] = ()
    quote: str | None = None
    reason_id: str | None = None

    @property
    def rewordable(self) -> bool:
        return self.key.startswith(_REWORDABLE) and self.key not in _FIXED


@dataclass
class Context:
    facts: list[Fact]
    sources: dict[str, SourceRef]
    status: str
    escalation: list[str]
    missing: list[str]  # names only, for the hand-off to a person
    rule_keys: list[str]
    codes: list[str]

    def section(self, name: str) -> list[Fact]:
        return [f for f in self.facts if f.section == name]


@dataclass(frozen=True)
class Sentence:
    fact_id: str
    section: str
    key: str
    basis: str
    text: str
    sources: tuple[str, ...]
    quote: str | None
    reason_id: str | None
    wording: str = "FIXED"


# --- wording ----------------------------------------------------------------------------------------------


def values(fact: Fact, language: str) -> dict[str, str]:
    return {k: LABELS[v[1:]][language] if v.startswith("@") else v for k, v in fact.params.items()}


def sentence(fact: Fact, language: str) -> Sentence:
    """A value is filled in after the wording is chosen, so braces inside a value stay plain text."""
    text = TEXT[fact.key][language]
    for name, value in values(fact, language).items():
        text = text.replace("{" + name + "}", value)
    return Sentence(fact.fact_id, fact.section, fact.key, fact.basis, text, fact.sources, fact.quote, fact.reason_id)


def render(facts: list[Fact], language: str) -> list[Sentence]:
    return [sentence(f, language) for f in facts if not (f.key == "translation_note" and language == "en")]


# --- building ---------------------------------------------------------------------------------------------


class _Builder:
    def __init__(self, detail: DenialDetail, package: EvidencePackage) -> None:
        self.detail, self.package = detail, package
        self.fields = {f.field_name: f for f in detail.fields}
        self.sources: dict[str, SourceRef] = {e.evidence_id: package_source(e) for e in package.evidence}
        self.facts: list[Fact] = []

    def notice_source(self, source: Source | None, text: str) -> tuple[str, ...]:
        """One entry per passage; the package already holds the reasons."""
        if source is None:
            return ()
        for s in self.sources.values():
            if (s.kind, s.document_id, s.page, s.text) == ("DENIAL_NOTICE", str(source.document_id), source.page, text):
                return (s.source_id,)
        number = f"N{sum(i.startswith('N') for i in self.sources) + 1}"
        self.sources[number] = SourceRef(number, "DENIAL_NOTICE", source.filename, text, str(source.document_id),
                                         source.page, traceability="PAGE" if source.page else "SECTION_ONLY")
        return (number,)

    def add(self, section: str, key: str, basis: str, sources: tuple[str, ...] = (), *, quote: str | None = None,
            reason_id: str | None = None, **params: str) -> None:
        if any((f.section, f.key, f.params, f.quote, f.reason_id) == (section, key, params, quote, reason_id)
               for f in self.facts):
            return
        self.facts.append(Fact(f"F{len(self.facts) + 1}", section, key, basis, params, sources, quote, reason_id))

    def usable(self, name: str) -> DenialField | None:
        """A single value the notice states clearly, or one the customer entered."""
        f = self.fields.get(name)
        if f is None or f.issue == "CONFLICTING_VALUES":
            return None
        return f if f.correction or (f.status == "SATISFIED" and f.extracted_value) else None

    def value(self, section: str, name: str) -> None:
        f = self.usable(name)
        if f is None:
            return
        if f.correction:
            self.add(section, "field_entered", VERIFY, label=f"@{name}", v=f.correction.value)
        elif f.extracted_value:
            self.add(section, "field_stated", NOTICE, self.notice_source(f.source, f.extracted_value),
                     label=f"@{name}", v=f.extracted_value)


def package_source(e: EvidenceItem) -> SourceRef:
    return SourceRef(e.evidence_id, e.kind, e.source_title, e.text,
                     str(e.source_document_id) if e.source_document_id else None, e.page_number, e.section, e.version,
                     e.policy_identifier, e.document_type, e.applicability_status, e.traceability)


def exact_quote(statement: str | None, text: str) -> str:
    """The statement as the source prints it. A list item is found together with the sentence that introduces it; when
    other items stand between the two, "…" says so, and the quote is never shown as if it were one piece."""
    plain, wanted = " ".join(text.split()), " ".join((statement or text).split())
    plain = re.sub(r"(?<=: )[-*•] ", "", plain)  # the first item stands right after the sentence
    lead, colon, item = wanted.partition(": ")
    if wanted in plain or not colon or f"{lead}:" not in plain or item not in plain:
        return statement or text
    return f"{lead}:{SKIPPED}{item}"


def reason_rules(reason: ReasonOut) -> tuple[list[str], bool]:
    """(the rules the wording states, whether they come only from the meaning of the code)."""
    if "REASON_UNREADABLE" in reason.notes or reason.primary_category == rules.UNCLEAR:
        return ["unclear"], False
    found = rules.classify_reason(reason.original_reason, code_meaning=reason.code_meaning).matches
    keys = list(dict.fromkeys(m.rule for m in found))
    return keys or ["unclear"], bool(found) and all(m.basis == rules.INFERRED for m in found)


def _happened(b: _Builder) -> None:
    kind = b.detail.notice_type or ""
    decision = b.usable("denial_status")
    where = b.notice_source(decision.source, decision.extracted_value or "") if decision else ()
    where = where or tuple(e.evidence_id for e in b.package.evidence if e.kind == "DENIAL_NOTICE")[:1]
    if f"happened_{kind}" in TEXT and where:
        b.add("happened", f"happened_{kind}", NOTICE, where)
    else:
        b.add("happened", "happened_other", VERIFY)
    for name in ("requested_service", "medication", "claim_number", "authorization_number", "date_of_service",
                 "notice_date", "insurer_name"):
        b.value("happened", name)


def _policy(b: _Builder, reason: ReasonOut) -> None:
    items = {e.evidence_id: e for e in b.package.evidence}
    ids = list(dict.fromkeys(i for a in b.package.evidence_assessment.reasons if a.reason_id == reason.reason_id
                             for i in a.evidence_ids))
    chosen = [items[i] for i in ids if i in items]
    against = [e for e in chosen if e.relation == "CONTRADICTS"]
    best: dict[Any, EvidenceItem] = {}  # the first passage of each document; they are already in order
    for e in chosen:
        if e.relation == "STATES_MATCHING_RULE":
            best.setdefault(e.source_document_id, e)
    stating = list(best.values())
    for e in [*against[:1], *stating[:_MAX_POLICY_QUOTES]]:
        quote = exact_quote(e.matching_statement, e.text)
        if e.relation == "CONTRADICTS":
            key, basis = "policy_contradicts", VERIFY
        elif e.applicability_status == APPLICABLE:
            key, basis = "policy_rule", POLICY
        elif e.applicability_status in OUT_OF_PERIOD:
            key, basis = "policy_outdated", VERIFY
        else:
            key, basis = "policy_uncertain", VERIFY
        b.add("why", key, basis, (e.evidence_id,), quote=quote, reason_id=reason.reason_id)
    if not against and not stating:
        b.add("why", "policy_none", UNAVAILABLE, reason_id=reason.reason_id)


def _why(b: _Builder) -> list[str]:
    reasons = b.package.classification.reasons
    notice = {r: e.evidence_id for e in b.package.evidence if e.kind == "DENIAL_NOTICE" for r in e.reason_ids}
    all_rules: list[str] = []
    for reason in reasons:
        where = (notice[reason.reason_id],) if reason.reason_id in notice else ()
        keys, from_code = reason_rules(reason)
        all_rules += keys
        if reason.entered_by_owner:
            b.add("why", "reason_entered", VERIFY, quote=reason.original_reason, reason_id=reason.reason_id)
        for n, key in enumerate(keys[:2]):
            basis = (VERIFY if key == "unclear" or reason.entered_by_owner else INFERRED if from_code else NOTICE)
            b.add("why", f"why_{key}", basis, where, reason_id=reason.reason_id,
                  quote=reason.original_reason if n == 0 and not reason.entered_by_owner else None)
        if reason.code:
            guide = next((e.evidence_id for e in b.package.evidence
                          if e.kind == "REASON_CODE_GUIDE" and reason.reason_id in e.reason_ids), None)
            if guide and reason.code_meaning:
                b.add("why", "code_listed", POLICY, (guide, *where), quote=reason.code_meaning, code=reason.code,
                      reason_id=reason.reason_id)
                if from_code:
                    b.add("why", "reason_from_code", INFERRED, (guide, *where), reason_id=reason.reason_id)
            else:
                b.add("why", "code_unknown", UNAVAILABLE, where, code=reason.code, reason_id=reason.reason_id)
        if keys != ["unclear"]:
            _policy(b, reason)
    if not reasons:
        b.add("why", "reason_unreadable" if b.detail.unreadable_pages else "reason_missing", UNAVAILABLE)
        all_rules.append("unclear")
    return list(dict.fromkeys(all_rules))


def _means(b: _Builder) -> None:
    b.add("means", "means_recorded", GUIDANCE)
    if len(b.package.classification.reasons) > 1:
        b.add("means", "means_several", NOTICE, tuple(e.evidence_id for e in b.package.evidence
                                                      if e.kind == "DENIAL_NOTICE"))
    record = next((e for e in b.package.evidence if e.kind == "CLAIM_RECORD"), None)
    differs = any(c.type == "CLAIM_STATUS_DIFFERS" for c in b.package.evidence_assessment.conflicts)
    if record and not differs:
        b.add("means", "means_claim_record", RECORD, (record.evidence_id,))
    if b.detail.statements.appeal_instructions:
        q = b.detail.statements.appeal_instructions[0]
        b.add("means", "means_not_final", NOTICE, b.notice_source(q.source, q.quote))
    b.add("means", "means_payment", GUIDANCE)


_NEEDS = {"plan_identifier": "need_plan", "date_of_service": "need_date", "named_policy_document": "need_named_policy",
          "applicable_policy_document": "need_policy", "applicable_policy_version": "need_version",
          "missing_document_name": "need_document_name"}


def _missing(b: _Builder) -> list[str]:
    names: list[str] = []
    for key, quotes in (("doc_missing", b.detail.statements.missing_documents),
                        ("info_requested", b.detail.statements.information_requests)):
        for q in quotes[:_MAX_QUOTES]:
            b.add("missing", key, VERIFY if q.issue else NOTICE, b.notice_source(q.source, q.quote), quote=q.quote)
    for f in b.detail.fields:
        if f.issue == "CONFLICTING_VALUES":
            where = tuple(i for v in f.conflicting_values for i in b.notice_source(v.source, v.value))
            b.add("missing", "field_conflict", VERIFY, where, label=f"@{f.field_name}")
        elif f.correction or not f.issue or (not f.required and (f.issue == "ABSENT" or (
                f.issue == "UNREADABLE" and not f.extracted_value))):
            continue  # an unreadable page is named once below, not once for every detail it might hold
        else:
            key = {"ABSENT": "field_absent", "UNREADABLE": "field_unreadable"}.get(f.issue, "field_check")
            b.add("missing", key, UNAVAILABLE if key != "field_check" else VERIFY, label=f"@{f.field_name}")
        names.append(f.field_name)
    if b.detail.unreadable_pages:
        b.add("missing", "pages_unreadable", UNAVAILABLE, v=", ".join(map(str, b.detail.unreadable_pages)))
        names.append("unreadable_pages")
    for need in b.package.evidence_assessment.missing_information:
        if need in _NEEDS:
            b.add("missing", _NEEDS[need], UNAVAILABLE)
            names.append(need)
    for c in b.package.evidence_assessment.conflicts:
        if c.type != "NOTICE_VALUES_CONFLICT":  # those are listed field by field above
            service_date = b.fields.get("date_of_service")
            entered = c.type == "SERVICE_DATE_DIFFERS" and service_date is not None and service_date.correction
            key = "conflict_entered_date" if entered else f"conflict_{c.type}"
            b.add("missing", key, VERIFY, tuple(i for i in c.evidence_ids if i in b.sources),
                  reason_id=c.reason_id)
    if not b.facts or all(f.section != "missing" for f in b.facts):
        b.add("missing", "nothing_missing", GUIDANCE)
    return list(dict.fromkeys(names))


def _next(b: _Builder, rule_keys: list[str]) -> None:
    for key in rule_keys[:4]:
        b.add("next", f"step_{key}", GUIDANCE)
    if b.usable("medication") or b.detail.notice_type == "MEDICATION_DENIAL":
        b.add("next", "step_medicine", GUIDANCE)
    if b.detail.unreadable_pages or any(f.issue == "UNREADABLE" for f in b.detail.fields):
        b.add("next", "step_clear_copy", GUIDANCE)
    s = b.detail.statements
    for q in s.appeal_instructions[:_MAX_QUOTES]:
        b.add("next", "appeal_quote", NOTICE, b.notice_source(q.source, q.quote), quote=q.quote)
    if not s.appeal_instructions:
        b.add("next", "appeal_none", UNAVAILABLE)
    b.add("next", "appeal_no_promise", GUIDANCE)
    for q in s.contact[:2]:
        b.add("next", "contact_quote", NOTICE, b.notice_source(q.source, q.quote), quote=q.quote)
    if not s.contact:
        b.add("next", "contact_none", UNAVAILABLE)
    b.add("next", "step_keep", GUIDANCE)
    b.add("next", "step_person", GUIDANCE)


def _deadline(b: _Builder) -> bool:
    """Only a date the notice itself states is given as a deadline. Returns whether one is uncertain."""
    date, window = b.fields.get("appeal_deadline"), b.fields.get("appeal_window")
    stated = b.usable("appeal_deadline")
    if stated and stated.correction:
        b.add("important", "deadline_entered", VERIFY, v=stated.correction.value)
        return False
    if stated and stated.extracted_value:
        b.add("important", "deadline_stated", NOTICE, b.notice_source(stated.source, stated.extracted_value),
              v=stated.extracted_value)
        return False
    if date is not None and date.issue == "UNREADABLE" and not date.extracted_value:
        b.add("important", "deadline_unreadable", UNAVAILABLE)
        return False
    if date is not None and date.issue not in (None, "ABSENT"):
        b.add("important", "deadline_uncertain", VERIFY)
        return True
    if window is not None and window.status == "SATISFIED" and window.extracted_value and not window.correction:
        b.add("important", "deadline_window", NOTICE, b.notice_source(window.source, window.extracted_value),
              quote=window.extracted_value)
        return False
    b.add("important", "deadline_none", UNAVAILABLE)
    return False


def _escalation(b: _Builder, rule_keys: list[str], deadline_uncertain: bool) -> list[str]:
    p, a = b.package, b.package.evidence_assessment
    statuses = {r.status for r in a.reasons}
    no_rule = {r.reason_id for r in p.classification.reasons} and any(
        f.key == "policy_none" for f in b.facts)
    found = [
        ("REASON_MISSING", not p.classification.reasons),
        ("REASON_UNCLEAR", bool(p.classification.reasons) and (
            "unclear" in rule_keys or p.classification.classification_status == "NEEDS_MANUAL_REVIEW")),
        ("EVIDENCE_CONFLICTS", bool(a.conflicts)),
        ("DOCUMENT_UNREADABLE", bool(b.detail.unreadable_pages) or any(
            f.required and f.issue == "UNREADABLE" and not f.correction for f in b.detail.fields)),
        ("POLICY_NOT_IDENTIFIED", bool(no_rule) or p.applicability.named_policy_status == "NOT_FOUND"),
        ("POLICY_OUT_OF_DATE", "OUTDATED_EVIDENCE" in statuses),
        ("POLICY_VERSION_UNCERTAIN", "POLICY_VERSION_UNCERTAIN" in p.review_reasons),
        ("MEMBER_OR_PLAN_DIFFERS", bool({"MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT", "PLAN_DIFFERS_FROM_ACCOUNT",
                                         "PLAN_NOT_RECOGNISED"} & set(p.review_reasons))),
        ("DEADLINE_UNCERTAIN", deadline_uncertain),
        ("SEARCH_INCOMPLETE", p.retrieval_mode != "HYBRID")]
    out = [name for name, yes in found if yes]
    return out or (["EVIDENCE_NEEDS_REVIEW"] if p.requires_human_review else [])


def _policy_found(b: _Builder) -> None:
    by_reason: dict[str, bool] = {r.reason_id: False for r in b.package.classification.reasons}
    where: list[str] = []
    for f in b.facts:
        if f.key == "policy_rule" and f.reason_id:
            by_reason[f.reason_id] = True
            where += f.sources
    if by_reason and all(by_reason.values()):
        b.add("important", "policy_found_yes", POLICY, tuple(dict.fromkeys(where)))
    elif any(by_reason.values()):
        b.add("important", "policy_found_partly", UNAVAILABLE)
    else:
        b.add("important", "policy_found_no", UNAVAILABLE)


def build(detail: DenialDetail, package: EvidencePackage) -> Context:
    b = _Builder(detail, package)
    _happened(b)
    rule_keys = _why(b)
    _means(b)
    missing = _missing(b)
    _next(b, rule_keys)
    uncertain = _deadline(b)
    escalation = _escalation(b, rule_keys, uncertain)
    b.add("important", "review_yes" if escalation else "review_no", GUIDANCE)
    _policy_found(b)
    if not package.details_confirmed:
        b.add("important", "not_confirmed", GUIDANCE)
    if "MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT" in package.review_reasons:
        b.add("important", "member_differs", VERIFY)
    if {"PLAN_DIFFERS_FROM_ACCOUNT", "PLAN_NOT_RECOGNISED"} & set(package.review_reasons):
        b.add("important", "plan_differs", VERIFY)
    if package.retrieval_mode != "HYBRID":
        b.add("important", "search_limited", GUIDANCE)
    b.add("important", "translation_note", GUIDANCE)
    _summary(b, package)
    a = package.evidence_assessment
    serious = {"REASON_MISSING", "REASON_UNCLEAR", "EVIDENCE_CONFLICTS", "DOCUMENT_UNREADABLE",
               "MEMBER_OR_PLAN_DIFFERS"} & set(escalation)
    status = NEEDS_REVIEW if serious else READY if a.status == "SUFFICIENT_EVIDENCE" and not escalation else LIMITED
    codes = list(dict.fromkeys(r.code for r in package.classification.reasons if r.code))
    return Context(b.facts, b.sources, status, escalation, missing, rule_keys, codes)


def _summary(b: _Builder, package: EvidencePackage) -> None:
    """The shortest version: the first reason or two, in one sentence each."""
    notes = [f for f in b.facts if f.section == "why" and f.key.startswith("why_")]
    for f in notes[:2]:
        b.add("summary", f.key.replace("why_", "short_"), f.basis, f.sources, reason_id=f.reason_id)
    if not notes:
        b.add("summary", "short_unclear", UNAVAILABLE)


def as_section(fact: Fact, section: str, number: int) -> Fact:
    return replace(fact, fact_id=f"A{number}", section=section)


def source_dict(s: SourceRef) -> dict[str, Any]:
    return dict(s.__dict__)

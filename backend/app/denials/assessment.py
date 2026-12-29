"""What a retrieved passage says about a stated denial reason, and whether the evidence is enough (Phase 3).

A passage counts only when one of its sentences states the rule the reason relies on, about the denied service (or
the missing document), in a document that applied on the relevant date. Similar text that doesn't is "related", never
support. "Sufficient" means the notice and an applicable document say matching things. It doesn't mean the denial is
right, and nothing here decides that."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.denials import reasons as r
from app.denials.policy_search import APPLICABLE, OUT_OF_PERIOD, OVERLAPPING, UNCERTAIN, Passage
from app.rag.policy_chunking import statements

SUFFICIENT, PARTIAL, INSUFFICIENT = "SUFFICIENT_EVIDENCE", "PARTIAL_EVIDENCE", "INSUFFICIENT_EVIDENCE"
CONFLICTING, OUTDATED = "CONFLICTING_EVIDENCE", "OUTDATED_EVIDENCE"
POLICY_NOT_FOUND, MANUAL_REVIEW = "POLICY_NOT_FOUND", "NEEDS_MANUAL_REVIEW"

STATES_MATCHING_RULE, CONTRADICTS, RELATED = "STATES_MATCHING_RULE", "CONTRADICTS", "RELATED"

DOCUMENT_TYPES: dict[str, tuple[str, ...]] = {
    r.DOCUMENTATION: ("CLAIMS_POLICY", "COVERAGE_POLICY", "PA_REQUIREMENTS", "PROCESS_MANUAL"),
    r.AUTHORIZATION: ("AUTHORIZATION_POLICY", "PA_REQUIREMENTS", "COVERAGE_POLICY", "BENEFIT_GUIDE"),
    r.ELIGIBILITY: ("CLAIMS_POLICY",),
    r.COVERAGE: ("COVERAGE_POLICY", "BENEFIT_GUIDE"),
    r.SUBMISSION: ("CLAIMS_POLICY", "PROCESS_MANUAL"),
    r.DUPLICATE: ("CLAIMS_POLICY",),
    r.CODING: ("CLAIMS_POLICY",),
    r.POLICY: ("COVERAGE_POLICY", "PA_REQUIREMENTS"),
    r.OTHER: ("CLAIMS_POLICY",),
}
# Documents written per service: a statement in them says nothing about another service.
_PER_SERVICE = {"COVERAGE_POLICY", "PA_REQUIREMENTS", "AUTHORIZATION_POLICY", "BENEFIT_GUIDE"}

_WORD = re.compile(r"[a-z0-9]+")
_CODE = re.compile(r"\bSYN-[A-Z0-9-]+", re.I)  # compared as a whole, never word by word
_COMMON = frozenset("""a an and the of for with without or to in on at by from per your this that service
services treatment treatments procedure procedures therapy therapies session sessions visit visits outpatient
inpatient care test testing exam request requested medication medications drug drugs tablet tablets capsule
capsules mg ml mcg daily dose surgery surgical continued additional extended facility office medical plan item
items equipment study contrast""".split())
_MODALITIES = frozenset({"mri", "ct", "pet", "xray", "ultrasound"})
_SPELLINGS = ((re.compile(r"\bmagnetic resonance imaging\b", re.I), "mri"),
              (re.compile(r"\bx[- ]?rays?\b", re.I), "xray"),
              (re.compile(r"\b(?:computed tomography|cat scan)\b", re.I), "ct"),
              (re.compile(r"\b(?:physiotherapy|pt)\b", re.I), "physical therapy"))
_DOCUMENT_KINDS = {
    "itemized bill": r"itemi[sz]ed\s+bills?", "proof of payment": r"proof\s+of\s+payment|receipts?",
    "referral": r"referrals?(\s+letter)?", "therapy notes": r"therapy\s+notes?|conservative\s+therapy",
    "clinical records": r"(clinical|medical|office|progress|chart)\s+(\w+\s+)?"
                        r"(records?|notes?|documentation|information)",
    "treatment plan": r"treatment\s+plan", "report": r"(operative|lab\w*|imaging|pathology|test)\s+(reports?|results?)",
    "prescriber letter": r"letter\s+(from|of)\b", "order": r"provider'?s\s+order",
}
_FORM_PARTS = {"signature": r"sign(ed|ature)", "member number": r"member\s+(number|id\w*)",
               "provider identifier": r"(provider|npi|tax)\s*(number|id\w*)|\bnpi\b", "form": r"form"}
_NETWORK = re.compile(r"\bout[- ]of[- ]network\b", re.I)
_CONDITIONAL = re.compile(r"\b(only|unless|if|when|until|except)\b", re.I)


def _tokens(text: str) -> list[str]:
    text = _CODE.sub(" ", text)
    for pattern, plain in _SPELLINGS:
        text = pattern.sub(plain, text)
    return [w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
            for w in _WORD.findall(text.lower())]


def service_words(service: str) -> set[str]:
    """The words that tell this service from another one ("lumbar", "mri"), not "outpatient" or "visit"."""
    return {w for w in _tokens(service) if w not in _COMMON and not w.isdigit() and len(w) > 1}


def about_service(service: str | None, codes: list[str], text: str) -> bool:
    if any(re.search(rf"(?<![\w-]){re.escape(c)}(?![\w-])", text, re.I) for c in codes):
        return True
    wanted = service_words(service or "")
    if not wanted:
        # "Office visit" has only general words, so it counts only when it is printed whole
        phrase = " ".join(_tokens(service or ""))
        return bool(phrase) and f" {phrase} " in f" {' '.join(_tokens(text))} "
    present = set(_tokens(text))
    kinds = wanted & _MODALITIES
    if kinds and not kinds <= present:
        return False  # an X-ray of the lumbar spine isn't an MRI of it
    if kinds and not (present & (wanted - kinds)):
        # "MRI (outpatient)" covers a lumbar MRI, but "brain MRI" is another service
        return not any(w not in _COMMON for w in _near(text, kinds))
    return len(wanted & present) * 2 >= len(wanted)


def _other_scan(service: str | None, heading: str) -> bool:
    """A section headed "Coverage criteria for MRI" isn't about physical therapy, even if it mentions some."""
    named = set(_tokens(heading)) & _MODALITIES
    return bool(named) and not named & set(_tokens(service or ""))


def _near(text: str, kinds: set[str]) -> set[str]:
    """Body parts or qualifiers printed right before the kind of scan."""
    words = _tokens(text)
    ignore = {"in", "network", "out", "synthetic", "imaging", "advanced", "every", "any", "all", "is", "require"}
    return {words[i - 1] for i, w in enumerate(words) if w in kinds and i > 0} - ignore


def named_kinds(text: str, kinds: dict[str, str]) -> set[str]:
    return {name for name, pattern in kinds.items() if re.search(rf"\b(?:{pattern})\b", text, re.I)}


@dataclass(frozen=True)
class Relation:
    kind: str
    statement: str | None = None


@dataclass
class ReasonContext:
    rule: r.Rule
    text: str  # the reason as printed
    service: str | None
    codes: list[str]
    documents: set[str] = field(default_factory=set)  # kinds of document the notice says are missing

    @property
    def needs(self) -> str | None:
        """What has to be known before any document can be matched with this reason."""
        if self.rule.service and not ((self.service or "").strip() or self.codes):
            return "requested_service"
        if self.rule.key == "records_not_received" and not self.documents:
            return "missing_document_name"
        return None


def relation(ctx: ReasonContext, passage: Passage) -> Relation:
    rule = ctx.rule
    heading = passage.heading or ""
    per_service = rule.service or passage.document_type in _PER_SERVICE
    against: str | None = None
    for s in statements(passage.content):
        if per_service and service_words(ctx.service or "") and _other_scan(ctx.service, heading):
            continue
        if per_service and not any(about_service(ctx.service, ctx.codes, t) for t in (s, heading)):
            continue
        if _NETWORK.search(s) and not _NETWORK.search(ctx.text):
            continue  # a rule for out-of-network care isn't about a denial that doesn't mention the network
        if rule.contradicts and rule.contradicts.search(s):
            if not _CONDITIONAL.search(s):  # "covered only when ..." neither states the rule nor denies it
                against = against or s
            continue
        if not rule.supports.search(s) or ctx.needs:
            continue
        if rule.key == "records_not_received" and not ctx.documents & named_kinds(s, _DOCUMENT_KINDS):
            continue
        if rule.key == "claim_form_problem":
            asked = named_kinds(ctx.text, _FORM_PARTS) - {"form"} or {"form"}
            if not asked & named_kinds(s, _FORM_PARTS):
                continue
        return Relation(STATES_MATCHING_RULE, s)
    return Relation(CONTRADICTS, against) if against else Relation(RELATED)


def missing_document_kinds(*texts: str) -> set[str]:
    return {k for t in texts for k in named_kinds(t, _DOCUMENT_KINDS)}


@dataclass
class ReasonAssessment:
    status: str
    chosen: list[tuple[Passage, Relation]] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def assess_reason(ctx: ReasonContext, passages: list[Passage], *, top_k: int, min_relevance: float) -> ReasonAssessment:
    judged = [(p, relation(ctx, p)) for p in passages]
    states = [(p, rel) for p, rel in judged if rel.kind == STATES_MATCHING_RULE]
    applicable = [x for x in states if x[0].applicability == APPLICABLE]
    against = [x for x in judged if x[1].kind == CONTRADICTS and x[0].applicability == APPLICABLE]
    overlapping = [x for x in states if x[0].applicability == OVERLAPPING]
    uncertain = [x for x in states if x[0].applicability in UNCERTAIN]
    old = [x for x in states if x[0].applicability in OUT_OF_PERIOD]
    related = [x for x in judged if x[1].kind == RELATED and x[0].applicability not in OUT_OF_PERIOD
               and (x[0].similarity or 0.0) >= min_relevance]
    out = ReasonAssessment(INSUFFICIENT)
    if ctx.needs:
        out.missing.append(ctx.needs)

    if against:
        out.conflicts.append("DOCUMENT_STATES_THE_OPPOSITE")
    versions = {(p.document_key, p.version): _plain(rel.statement) for p, rel in overlapping}
    if any(key == other and text != text2 for (key, v), text in versions.items()
           for (other, v2), text2 in versions.items() if v != v2):
        out.conflicts.append("POLICY_VERSIONS_OVERLAP")

    if out.conflicts:
        out.status = CONFLICTING
        out.chosen = [*against, *applicable, *overlapping][:top_k]
    elif applicable:
        out.status = SUFFICIENT
        out.chosen = [*applicable, *related[:1]][:top_k]
    elif uncertain:
        out.status = PARTIAL
        out.chosen = uncertain[:top_k]
        out.missing.append("applicable_policy_version")
    elif old:
        out.status = OUTDATED
        out.chosen = old[:top_k]
        out.missing.append("applicable_policy_version")
    else:
        out.chosen = related[: min(2, top_k)]
        if not ctx.needs:
            out.missing.append("applicable_policy_document")
    return out


def _plain(text: str | None) -> str:
    return " ".join((text or "").lower().split())


def overall(statuses: list[str]) -> str:
    """The notice's status from its reasons: a conflict or an unread reason is never averaged away."""
    if not statuses:
        return MANUAL_REVIEW
    for worst in (CONFLICTING, MANUAL_REVIEW):
        if worst in statuses:
            return worst
    if len(set(statuses)) == 1:
        return statuses[0]
    if SUFFICIENT in statuses or PARTIAL in statuses:
        return PARTIAL
    return OUTDATED if OUTDATED in statuses else POLICY_NOT_FOUND

"""Denial evidence workflow: reasons -> plan and date -> records -> hybrid retrieval -> assessment (Phase 3).

It runs only for the notice's owner, and searches with the owner's own access: their role's documents and their plan.
An assigned support agent can read the result, without member records they have no access to. Text from a notice is
only ever a quote or a search text; it can't change what is searched, for whom, or how the result is judged. No
language model takes part, so the result doesn't depend on one being available."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.denials import assessment as judge
from app.denials import policy_search, reasons
from app.documents.denial import NOT_DENIAL, same_text
from app.models import Claim, DenialEvidencePackage, Member, Plan
from app.models.document import TERMINAL_JOB_STATUSES
from app.models.enums import AuditOutcome, ClaimStatus, Role
from app.rag.embeddings import Embedder
from app.rag.retrieval import ROLE_AUDIENCES
from app.repositories import claim_repository
from app.schemas.denial import DenialDetail, DenialQuote
from app.schemas.denial_evidence import (
    ApplicabilityOut,
    AssessmentOut,
    CategoryEvidence,
    ClassificationOut,
    Conflict,
    EvidenceItem,
    EvidencePackage,
    ReasonAssessmentOut,
    ReasonOut,
    RetrievalInfo,
    WorkflowStep,
)
from app.services import claim_service, denial_service, rate_limits
from app.services.audit_service import AuditService

RULES_VERSION = "denial-evidence-3"  # change it when rules change, so older packages stop counting as current
_IDENTIFIER = re.compile(r"\bSYN-(?:POL|PROC)-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.I)
_CODE_ENTRY = r"\*{{0,2}}{code}\*{{0,2}}\s*[:\-–]\s*(?P<meaning>[^\n]{{3,300}})"
_VERSION_WORD = re.compile(r"\b(?:v|version\s*)(\d+(?:\.\d+)*)\b", re.I)
_KIND = {"BENEFIT_GUIDE": "BENEFIT", "PA_REQUIREMENTS": "AUTHORIZATION_REQUIREMENT",
         "AUTHORIZATION_POLICY": "AUTHORIZATION_REQUIREMENT"}
_MEMBER_RECORDS = {"CLAIM_RECORD", "COVERAGE_RECORD"}
_RECORD_CONFLICTS = {"CLAIM_STATUS_DIFFERS", "SERVICE_DATE_DIFFERS", "REASON_CODE_DIFFERS", "COVERAGE_RECORD_DIFFERS"}
# Values that decide which records and policies apply.
_KEY_FIELDS = ("member_number", "claim_number", "date_of_service", "plan_identifier", "requested_service", "medication")


class EvidenceNotReadyError(AppError):
    status_code = 409
    code = "DENIAL_NOT_READY"
    message = "The notice has to be read before evidence can be prepared."


class EvidenceNotPreparedError(NotFoundError):
    code = "EVIDENCE_NOT_PREPARED"
    message = "No evidence has been prepared for this notice yet."


@dataclass
class _Facts:
    """The notice's values as they can be used: a corrected value counts, a conflicting one doesn't."""

    values: dict[str, str]
    corrected: set[str]
    conflicting: set[str]


def _facts(detail: DenialDetail) -> _Facts:
    facts = _Facts({}, set(), set())
    for f in detail.fields:
        if f.issue == "CONFLICTING_VALUES":
            facts.conflicting.add(f.field_name)
        elif f.correction is not None:
            facts.values[f.field_name] = f.correction.value
            facts.corrected.add(f.field_name)
        elif f.status == "SATISFIED" and (f.normalized_value or f.extracted_value):
            facts.values[f.field_name] = f.normalized_value or f.extracted_value or ""
    return facts


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


@dataclass
class _Scope:
    out: ApplicabilityOut
    plan_id: UUID | None
    audiences: list[str]
    documents: list[dict[str, Any]]
    versions: list[policy_search.Version]


@dataclass
class _Work:
    evidence: list[EvidenceItem] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def add(self, item: dict[str, Any]) -> str:
        """The same passage used for two reasons is listed once, for both."""
        for e in self.evidence:
            if (e.source_document_id, e.text, e.kind, e.relation, e.matching_statement) == (
                    item["source_document_id"], item["text"], item["kind"], item["relation"],
                    item.get("matching_statement")):
                e.reason_ids += [r for r in item["reason_ids"] if r not in e.reason_ids]
                return e.evidence_id
        self.evidence.append(EvidenceItem(evidence_id=f"E{len(self.evidence) + 1}", **item))
        return self.evidence[-1].evidence_id


# --- which plan, date and documents apply ------------------------------------------------------------


def _member(db: Session, principal: Principal) -> Member | None:
    return db.get(Member, principal.member_id) if principal.member_id else None


def _plan(db: Session, member: Member | None, facts: _Facts) -> tuple[Plan | None, str]:
    code, name = facts.values.get("plan_identifier"), facts.values.get("plan_name")
    if "plan_identifier" in facts.conflicting:
        return None, "UNKNOWN"
    stated = None
    if code or name:
        query = select(Plan).where(Plan.plan_code == code.upper()) if code else select(Plan).where(
            Plan.plan_name.ilike((name or "").replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")))
        found = db.scalars(query.limit(2)).all()
        stated = found[0] if len(found) == 1 else None
    if member is None:
        return (stated, "CONFIRMED") if stated else (None, "NOT_RECOGNISED" if code else "UNKNOWN")
    if stated is not None:
        return (stated, "CONFIRMED") if stated.id == member.plan_id else (None, "DIFFERS_FROM_ACCOUNT")
    if code:
        return None, "NOT_RECOGNISED"
    number = facts.values.get("member_number")
    if "member_number" in facts.conflicting or (number and number != member.member_number):
        return None, "UNKNOWN"  # the notice may be about somebody else, so this account's plan isn't assumed
    return db.get(Plan, member.plan_id), "FROM_ACCOUNT"


def _relevant_date(detail: DenialDetail, facts: _Facts) -> tuple[date | None, str, bool]:
    """A claim is judged by the date of service only. A request for care that hasn't happened has the date of the
    decision instead."""
    if "date_of_service" in facts.conflicting:
        return None, "CONFLICTING", False
    day = _day(facts.values.get("date_of_service"))
    if day:
        return day, "DATE_OF_SERVICE", "date_of_service" in facts.corrected
    if detail.notice_type in ("PRIOR_AUTHORIZATION_DENIAL", "MEDICATION_DENIAL", "SERVICE_DENIAL"):
        day = _day(facts.values.get("notice_date"))
        if day:
            return day, "NOTICE_DATE", "notice_date" in facts.corrected
    return None, "UNKNOWN", False


def _named_policy(facts: _Facts, reason_texts: list[str],
                  documents: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    printed = facts.values.get("policy_reference")
    identifiers = [i.upper() for t in [printed or "", *reason_texts] for i in _IDENTIFIER.findall(t)
                   if i.upper().startswith("SYN-POL-")]
    named = printed or (identifiers[0] if identifiers else None)
    if named is None:
        return None, []
    if identifiers:
        return named, [d for d in documents if (d["policy_identifier"] or "").upper() == identifiers[0]]
    title = _VERSION_WORD.sub("", named).strip(" ,()-")
    exact = [d for d in documents if d["title"].lower() == title.lower()]
    return named, exact or [d for d in documents if len(title.split()) >= 3 and same_text(d["title"], title)]


def _scope(db: Session, detail: DenialDetail, facts: _Facts, principal: Principal, member: Member | None,
           reason_texts: list[str], work: _Work) -> _Scope:
    plan, plan_status = _plan(db, member, facts)
    # The package is for the customer, so only documents of the owner's role are searched, never internal ones.
    audiences = ROLE_AUDIENCES.get(principal.role, [])
    documents = policy_search.documents_in_scope(db, audiences=audiences, plan_id=plan.id if plan else None)
    versions = policy_search.as_versions(documents)
    day, basis, by_owner = _relevant_date(detail, facts)
    named, found = _named_policy(facts, reason_texts, documents)
    if plan is None:
        work.limitations.append("PLAN_SPECIFIC_DOCUMENTS_NOT_SEARCHED")
        work.missing.append("plan_identifier")
        if plan_status != "UNKNOWN":
            work.review.append("PLAN_" + plan_status)
    if day is None:
        work.missing.append("date_of_service")
        work.review.append("RELEVANT_DATE_UNKNOWN")
    if by_owner:
        work.limitations.append("DATE_ENTERED_BY_OWNER")
    if named and not found:
        work.missing.append("named_policy_document")
        work.review.append("NAMED_POLICY_NOT_FOUND")
    printed_version = _VERSION_WORD.search(named or "")
    if found and printed_version and day:
        in_force = [d["version"] for d in found for v in versions if v.document_id == d["id"]
                    and policy_search.applicability(v, versions, day) == policy_search.APPLICABLE]
        if in_force and printed_version.group(1) not in in_force:
            work.conflicts.append(Conflict(type="NAMED_POLICY_VERSION_DIFFERS", detail=(
                f"The notice names version {printed_version.group(1)}, but version {in_force[0]} applied on {day}.")))
    out = ApplicabilityOut(
        plan_code=plan.plan_code if plan else None, plan_status=cast(Any, plan_status), relevant_date=day,
        date_basis=cast(Any, basis), date_entered_by_owner=by_owner, named_policy=named,
        named_policy_status="NOT_NAMED" if named is None else "FOUND" if found else "NOT_FOUND",
        status="CONFIRMED" if plan and day else "UNCERTAIN")
    return _Scope(out, plan.id if plan else None, audiences, documents, versions)


# --- reasons ------------------------------------------------------------------------------------------


def _code_meanings(db: Session, codes: set[str], audiences: list[str], plan_id: UUID | None, day: date | None,
                   versions: list[policy_search.Version]) -> dict[str, tuple[str, dict[str, Any]]]:
    """What an applicable claims guide says a code means. A code no guide lists keeps no meaning."""
    if not codes:
        return {}
    rows = db.execute(text("""
        SELECT d.id, d.document_key, d.title, d.version, d.document_type, d.policy_identifier, d.effective_date,
               d.expiration_date, c.content, c.section_heading, c.page_start
        FROM document_chunks c JOIN knowledge_documents d ON d.id = c.document_id
        WHERE d.ingestion_status = 'INGESTED' AND d.lifecycle_status IN ('ACTIVE', 'SUPERSEDED')
          AND d.document_type IN ('CLAIMS_GUIDE', 'CLAIMS_POLICY') AND d.audience && CAST(:a AS text[])
          AND (d.plan_id IS NULL OR d.plan_id = CAST(:p AS uuid))
        ORDER BY d.document_key, d.version DESC, c.chunk_index"""), {"a": audiences, "p": plan_id}).mappings().all()
    out: dict[str, tuple[str, dict[str, Any]]] = {}
    for row in rows:
        me = policy_search.Version(row["id"], row["document_key"], row["version"], row["effective_date"],
                                   row["expiration_date"])
        if policy_search.applicability(me, versions, day) != policy_search.APPLICABLE:
            continue
        for code in codes - out.keys():
            m = re.search(rf"(?<![A-Za-z0-9-]){_CODE_ENTRY.format(code=re.escape(code))}", row["content"], re.I)
            if m:
                out[code] = (m.group("meaning").strip(), dict(row))
    return out


def _classify(detail: DenialDetail, facts: _Facts, meanings: dict[str, tuple[str, dict[str, Any]]]
              ) -> list[tuple[ReasonOut, reasons.ReasonResult]]:
    quotes: list[DenialQuote] = detail.statements.reasons
    has_missing = bool(detail.statements.missing_documents)
    out = []
    for i, q in enumerate(quotes, start=1):
        meaning = meanings.get(q.code or "", (None,))[0]
        result = reasons.classify_reason(q.quote, readable=q.issue != "UNREADABLE", certain=q.issue != "LOW_CONFIDENCE",
                                         code_meaning=meaning, missing_documents=has_missing)
        out.append((_reason_out(f"R{i}", q.quote, q.code, meaning, result, q.source, False), result))
    typed = facts.values.get(denial_service.REASON_FIELD) if denial_service.REASON_FIELD in facts.corrected else None
    if not quotes and typed:
        result = reasons.classify_reason(typed)
        result.status = reasons.NEEDS_MANUAL_REVIEW  # the insurer's own words were never read
        out.append((_reason_out("R1", typed, None, None, result, None, True), result))
    if not quotes and not typed:
        for i, q in enumerate(detail.statements.unmatched_reason_codes, start=1):  # a code printed without any wording
            meaning = meanings.get(q.code or q.quote, (None,))[0]
            result = reasons.classify_reason(q.quote, code_meaning=meaning)
            out.append((_reason_out(f"R{i}", q.quote, q.code or q.quote, meaning, result, q.source, False), result))
    return out


def _reason_out(reason_id: str, text: str, code: str | None, meaning: str | None, result: reasons.ReasonResult,
                source: Any, by_owner: bool) -> ReasonOut:
    from_code = any(m.basis == reasons.INFERRED for m in result.matches)
    return ReasonOut(
        reason_id=reason_id, original_reason=text, code=code, code_meaning=meaning, entered_by_owner=by_owner,
        primary_category=cast(Any, result.primary), classification_status=cast(Any, result.status),
        secondary_categories=cast(Any, [c for c in result.categories if c != result.primary]),
        category_evidence=[CategoryEvidence(category=cast(Any, m.category), basis=cast(Any, m.basis), words=m.words,
                                            confidence=m.confidence) for m in result.matches],
        notes=[*result.notes, *(["ENTERED_BY_OWNER"] if by_owner else []), *(["WORDS_FROM_CODE_GUIDE"] if from_code
                                                                             else [])], source=source)


def _classification(found: list[tuple[ReasonOut, reasons.ReasonResult]]) -> ClassificationOut:
    out = [r for r, _ in found]
    known = [c for r in out for c in (r.primary_category, *r.secondary_categories) if c != reasons.UNCLEAR]
    ordered = list(dict.fromkeys(known)) or [cast(Any, reasons.UNCLEAR)]
    certain = bool(out) and all(r.classification_status == reasons.CLASSIFIED for r in out)
    return ClassificationOut(primary_category=cast(Any, ordered[0]), secondary_categories=cast(Any, ordered[1:]),
                             classification_status="CLASSIFIED" if certain else "NEEDS_MANUAL_REVIEW", reasons=out)


# --- the member's own records ------------------------------------------------------------------------


def _records(db: Session, audit: AuditService, principal: Principal, member: Member | None, facts: _Facts,
             day: date | None, found: list[tuple[ReasonOut, reasons.ReasonResult]], work: _Work) -> str:
    """The claim and coverage period of the signed-in member, through the claim service's own access check."""
    if member is None:
        work.limitations.append("MEMBER_RECORDS_NOT_AVAILABLE")
        return "not available for this role"
    number = facts.values.get("member_number")
    if "member_number" in facts.conflicting or (number and number != member.member_number):
        work.review.append("MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT")
        work.limitations.append("MEMBER_RECORDS_NOT_AVAILABLE")
        return "skipped: the member number isn't this account's"
    ids = [r.reason_id for r, _ in found]
    checked = []
    claim_number = facts.values.get("claim_number")
    if claim_number:
        try:
            claim = claim_service.get_claim(db, audit, principal, claim_number)
        except NotFoundError:
            claim = None
            work.limitations.append("CLAIM_NOT_FOUND_IN_ACCOUNT")
        if claim is not None:
            checked.append("claim")
            text = f"Claim {claim.claim_number}: status {claim.status}, date of service {claim.service_date}"
            text += f", reason code {claim.status_reason_code}." if claim.status_reason_code else "."
            eid = work.add({"kind": "CLAIM_RECORD", "relation": "RECORD", "reason_ids": list(ids), "text": text,
                            "source_document_id": None, "source_title": "Claim record", "traceability": "RECORD",
                            "plan_code": claim.plan_code})
            if claim.status != ClaimStatus.PROCESSED_DENIED:
                work.conflicts.append(Conflict(type="CLAIM_STATUS_DIFFERS", evidence_ids=[eid], detail=(
                    f"The notice says the claim was denied; the claim record says {claim.status}.")))
            stated = _day(facts.values.get("date_of_service"))
            if stated and stated != claim.service_date:
                work.conflicts.append(Conflict(type="SERVICE_DATE_DIFFERS", evidence_ids=[eid], detail=(
                    f"The notice gives {stated} as the date of service; the claim record gives {claim.service_date}.")))
            codes = {r.code for r, _ in found if r.code}
            if codes and claim.status_reason_code and claim.status_reason_code not in codes:
                work.conflicts.append(Conflict(type="REASON_CODE_DIFFERS", evidence_ids=[eid], detail=(
                    f"The notice gives reason code {', '.join(sorted(codes))}; the claim record gives "
                    f"{claim.status_reason_code}.")))
    inactive = [r.reason_id for r, result in found if any(m.rule == "coverage_not_active" for m in result.matches)]
    if inactive:
        checked.append("coverage period")
        end = f"to {member.coverage_end}" if member.coverage_end else "with no end date"
        eid = work.add({"kind": "COVERAGE_RECORD", "relation": "RECORD", "reason_ids": inactive,
                        "text": f"Coverage from {member.coverage_start} {end}.", "source_document_id": None,
                        "source_title": "Member coverage record", "traceability": "RECORD"})
        if day and member.coverage_start <= day and (member.coverage_end is None or day <= member.coverage_end):
            work.conflicts.append(Conflict(type="COVERAGE_RECORD_DIFFERS", reason_id=inactive[0], evidence_ids=[eid],
                                           detail=f"The coverage record shows active coverage on {day}."))
    return ", ".join(checked) or "nothing to check"


# --- the whole workflow -------------------------------------------------------------------------------


def _passage_item(p: policy_search.Passage, rel: judge.Relation, reason_id: str) -> dict[str, Any]:
    return {
        "kind": _KIND.get(p.document_type, "POLICY"), "relation": rel.kind, "reason_ids": [reason_id],
        "text": p.content, "matching_statement": rel.statement, "source_document_id": p.document_id,
        "source_title": p.title,
        "document_type": p.document_type, "policy_identifier": p.policy_identifier, "plan_code": p.plan_code,
        "version": p.version, "effective_date": p.effective_date, "expiration_date": p.expiration_date,
        "section": p.heading, "page_number": p.page_start,
        "traceability": "PAGE" if p.page_start is not None else "SECTION_ONLY", "applicability_status": p.applicability,
        "retrieval": RetrievalInfo(
            method=cast(Any, p.method), score=round(p.score, 5), dense_rank=p.dense_rank, keyword_rank=p.keyword_rank,
            exact_rank=p.exact_rank, exact_terms=list(p.exact_terms),
            similarity=round(p.similarity, 3) if p.similarity is not None else None)}


def passage_evidence(evidence_id: str, passage: policy_search.Passage, statement: str) -> EvidenceItem:
    """A passage found for a follow-up question, in the same form as the package's own."""
    item = _passage_item(passage, judge.Relation(kind="RELATED", statement=statement), "")
    return EvidenceItem(evidence_id=evidence_id, **{**item, "reason_ids": []})


def search_scope(db: Session, principal: Principal, package: EvidencePackage) -> tuple[UUID | None, list[str]]:
    """The plan and audiences the package was built with; a question can't widen them."""
    code = package.applicability.plan_code
    plan_id = db.scalar(select(Plan.id).where(Plan.plan_code == code)) if code else None
    return plan_id, ROLE_AUDIENCES.get(principal.role, [])


def reason_query(rule: reasons.Rule, text: str, service: str | None) -> str:
    """The search text: the insurer's words, the denied service and the rule's topic. Names, member numbers and claim
    numbers aren't part of it."""
    return " ".join(x for x in (text, service, rule.topic) if x)


def _build(db: Session, audit: AuditService, settings: Settings, embedder: Embedder, principal: Principal,
           detail: DenialDetail) -> EvidencePackage:
    work, facts, member = _Work(), _facts(detail), _member(db, principal)
    quotes = [q.quote for q in detail.statements.reasons]
    scope = _scope(db, detail, facts, principal, member, quotes, work)
    day = scope.out.relevant_date
    codes = {q.code or q.quote for q in detail.statements.unmatched_reason_codes} | {
        q.code for q in detail.statements.reasons if q.code}
    meanings = _code_meanings(db, codes, scope.audiences, scope.plan_id, day, scope.versions)
    found = _classify(detail, facts, meanings)
    classification = _classification(found)
    for r, _ in found:
        if r.source is not None:
            work.add({"kind": "DENIAL_NOTICE", "relation": "STATED_IN_NOTICE", "reason_ids": [r.reason_id],
                      "text": r.original_reason, "source_document_id": r.source.document_id,
                      "source_title": r.source.filename, "page_number": r.source.page,
                      "traceability": "PAGE" if r.source.page else "SECTION_ONLY"})
        if r.code_meaning:
            row = meanings[r.code or ""][1]
            eid = work.add({"kind": "REASON_CODE_GUIDE", "relation": "RELATED", "reason_ids": [r.reason_id],
                            "text": f"{r.code}: {r.code_meaning}", "source_document_id": row["id"],
                            "source_title": row["title"], "document_type": row["document_type"],
                            "version": row["version"], "effective_date": row["effective_date"],
                            "section": row["section_heading"], "page_number": row["page_start"],
                            "traceability": "PAGE" if row["page_start"] else "SECTION_ONLY",
                            "applicability_status": policy_search.APPLICABLE})
            if "CODE_MEANING_DIFFERS" in r.notes:
                work.conflicts.append(Conflict(type="REASON_CODE_MEANING_DIFFERS", reason_id=r.reason_id,
                                               evidence_ids=[eid], detail=(
                    f"The notice's wording and the listed meaning of {r.code} describe different problems.")))
        elif r.code:
            work.limitations.append("REASON_CODE_NOT_LISTED")
    record_note = _records(db, audit, principal, member, facts, day, found, work)
    for name in sorted(facts.conflicting & set(_KEY_FIELDS)):
        work.conflicts.append(Conflict(type="NOTICE_VALUES_CONFLICT", detail=(
            f"The {name.replace('_', ' ')} has different values in the documents.")))

    service = facts.values.get("requested_service") or facts.values.get("medication")
    exact = list(dict.fromkeys(i.upper() for t in [facts.values.get("procedure_code") or "",
                                                   facts.values.get("policy_reference") or "", *quotes]
                               for i in _IDENTIFIER.findall(t)))
    procedure_codes = [i for i in exact if i.startswith("SYN-PROC-")]
    missing_kinds = judge.missing_document_kinds(*(q.quote for q in detail.statements.missing_documents))
    mode, searched = policy_search.HYBRID, 0
    assessed: list[ReasonAssessmentOut] = []
    for r, result in found:
        if result.primary == reasons.UNCLEAR:
            assessed.append(ReasonAssessmentOut(reason_id=r.reason_id, category="UNCLEAR", status="NEEDS_MANUAL_REVIEW",
                                                evidence_ids=[], missing_information=["readable_denial_reason"]))
            continue
        for match in {m.category: m for m in reversed(result.matches)}.values():
            rule = reasons.RULE[match.rule]
            text = r.code_meaning if match.basis == reasons.INFERRED and r.code_meaning else r.original_reason
            ctx = judge.ReasonContext(rule, text, service, procedure_codes,
                                      judge.missing_document_kinds(text) or missing_kinds)
            hits = policy_search.search(
                db, embedder, query=reason_query(rule, text, service), exact_terms=exact,
                document_types=judge.DOCUMENT_TYPES[match.category], audiences=scope.audiences, plan_id=scope.plan_id,
                versions=scope.versions, day=day, candidates=settings.evidence_candidates)
            mode = hits.mode if hits.mode == policy_search.KEYWORD_ONLY else mode
            searched += len(hits.passages)
            a = judge.assess_reason(ctx, hits.passages, top_k=settings.evidence_top_k,
                                    min_relevance=settings.rag_min_relevance)
            ids = [work.add(_passage_item(p, rel, r.reason_id)) for p, rel in a.chosen]
            status = a.status
            if status == judge.INSUFFICIENT and scope.out.named_policy_status == "NOT_FOUND":
                status = judge.POLICY_NOT_FOUND
            for kind in a.conflicts:
                detail_text = ("An applicable plan document says the opposite of the stated reason."
                               if kind == "DOCUMENT_STATES_THE_OPPOSITE" else
                               "Two versions of the same policy claim this date and say different things.")
                work.conflicts.append(Conflict(type=cast(Any, kind), reason_id=r.reason_id, detail=detail_text,
                                               evidence_ids=ids))
            assessed.append(ReasonAssessmentOut(reason_id=r.reason_id, category=cast(Any, match.category),
                                                status=cast(Any, status), evidence_ids=ids,
                                                missing_information=a.missing))
    status = judge.CONFLICTING if work.conflicts else judge.overall([a.status for a in assessed])
    if not found:
        work.missing.append("denial_reason")
    if classification.classification_status == reasons.NEEDS_MANUAL_REVIEW:
        work.review.append("REASON_NEEDS_REVIEW")
        status = judge.MANUAL_REVIEW if status == judge.SUFFICIENT else status
    if work.conflicts:
        work.review.append("CONFLICTING_EVIDENCE")
    if status == judge.OUTDATED:
        work.review.append("OUTDATED_EVIDENCE")
    if mode == policy_search.KEYWORD_ONLY:
        work.review.append("SEARCH_INCOMPLETE")
        work.limitations.append("MEANING_SEARCH_UNAVAILABLE")
    if any("applicable_policy_version" in a.missing_information for a in assessed):
        work.review.append("POLICY_VERSION_UNCERTAIN")
    if any(e.traceability == "SECTION_ONLY" for e in work.evidence):
        work.limitations.append("SOME_SOURCES_HAVE_NO_PAGE_NUMBERS")
    if not detail.confirmed_at:
        work.limitations.append("DETAILS_NOT_CONFIRMED_BY_OWNER")
    missing = [*work.missing, *(m for a in assessed for m in a.missing_information)]
    return EvidencePackage(
        package_id=uuid4(), denial_id=detail.denial_id, denial_document_id=detail.document_id,
        analysis_job_id=detail.processing_history[0].job_id, created_at=datetime.now(UTC), is_current=True,
        details_confirmed=detail.confirmed_at is not None, classification=classification, applicability=scope.out,
        evidence_assessment=AssessmentOut(status=cast(Any, status), reasons=assessed, conflicts=work.conflicts,
                                          missing_information=list(dict.fromkeys(missing))),
        evidence=work.evidence, requires_human_review=bool(work.review),
        review_reasons=list(dict.fromkeys(work.review)),
        limitations=list(dict.fromkeys(work.limitations)), retrieval_mode=cast(Any, mode),
        workflow=[
            WorkflowStep(step="CLASSIFY_REASONS", result=f"{len(found)} reasons"),
            WorkflowStep(step="IDENTIFY_PLAN_AND_DATE", result=f"{scope.out.plan_status}, {scope.out.date_basis}"),
            WorkflowStep(step="CHECK_RECORDS", result=record_note),
            WorkflowStep(step="RETRIEVE_AND_RANK", result=f"{searched} passages ranked, {mode}"),
            WorkflowStep(step="ASSESS", result=status)])


def _inputs_hash(db: Session, principal_role: str, member: Member | None, detail: DenialDetail) -> str:
    """Everything the result depends on: the notice with its corrections, the member's records and the documents."""
    facts = _facts(detail)
    claim = None
    if member is not None and facts.values.get("claim_number"):
        claim = claim_repository.get_for_member(db, facts.values["claim_number"], member.id)
    audiences = ROLE_AUDIENCES.get(principal_role, [])
    plans: set[UUID | None] = {member.plan_id} if member else {None, *db.scalars(select(Plan.id))}
    documents = sorted({(str(d["id"]), d["content_sha256"], d["chunking_config"] or "", str(d["effective_date"]),
                         str(d["expiration_date"])) for p in plans
                        for d in policy_search.documents_in_scope(db, audiences=audiences, plan_id=p)})
    state = {
        "rules": RULES_VERSION, "job": str(detail.processing_history[0].job_id), "type": detail.notice_type,
        "values": facts.values, "conflicting": sorted(facts.conflicting), "confirmed": detail.confirmed_at is not None,
        "claim": [claim.status, str(claim.service_date), claim.status_reason_code] if claim else None,
        "member": [str(member.plan_id), str(member.coverage_start), str(member.coverage_end)] if member else None,
        "documents": documents}
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _ready(detail: DenialDetail) -> bool:
    return bool(detail.processing_history and detail.processing_history[0].status in TERMINAL_JOB_STATUSES
                and detail.processing_history[0].status != "FAILED" and detail.classification
                and detail.classification.status != NOT_DENIAL)


def _latest(db: Session, denial_id: UUID) -> DenialEvidencePackage | None:
    return db.scalars(select(DenialEvidencePackage).where(DenialEvidencePackage.denial_id == denial_id)
                      .order_by(DenialEvidencePackage.created_at.desc()).limit(1)).first()


def prepare(db: Session, audit: AuditService, settings: Settings, embedder: Embedder, principal: Principal,
            denial_id: UUID) -> tuple[EvidencePackage, bool]:
    """Returns (package, newly built). Nothing is built again while nothing it depends on has changed."""
    notice, detail = denial_service.load_detail(db, audit, principal, denial_id, edit=True)
    if not _ready(detail):
        db.rollback()
        raise EvidenceNotReadyError()
    inputs = _inputs_hash(db, principal.role, _member(db, principal), detail)
    row = _latest(db, notice.id)
    if row is not None and row.inputs_hash == inputs and row.package["retrieval_mode"] == policy_search.HYBRID:
        db.rollback()
        return EvidencePackage.model_validate(row.package), False
    rate_limits.enforce_hourly(db, principal.user_id, "DENIAL_EVIDENCE_PREPARED", settings.evidence_builds_per_hour,
                               "Too many notices were prepared. Please try again later.")
    package = _build(db, audit, settings, embedder, principal, detail)
    db.add(DenialEvidencePackage(
        id=package.package_id, denial_id=notice.id, job_id=package.analysis_job_id, created_at=package.created_at,
        assessment_status=package.evidence_assessment.status, requires_human_review=package.requires_human_review,
        inputs_hash=inputs, package=package.model_dump(mode="json"), created_by_user_id=principal.user_id))
    audit.add_to_transaction(
        db, "DENIAL_EVIDENCE_PREPARED", AuditOutcome.SUCCESS, actor=principal, resource_type="denial_notice",
        resource_ref=str(notice.id),
        metadata={"assessment_status": package.evidence_assessment.status, "evidence_count": len(package.evidence),
                  "conflict_count": len(package.evidence_assessment.conflicts),
                  "reason_categories": [r.primary_category for r in package.classification.reasons]})
    db.commit()
    return package, True


def get(db: Session, audit: AuditService, principal: Principal, denial_id: UUID) -> EvidencePackage:
    notice, detail = denial_service.load_detail(db, audit, principal, denial_id)
    row = _latest(db, notice.id)
    if row is None:
        raise EvidenceNotPreparedError()
    package = EvidencePackage.model_validate(row.package)
    owner = notice.owner_user_id == principal.user_id
    member = db.scalars(select(Member).where(Member.user_id == notice.owner_user_id)).first()
    role = Role.MEMBER if member else Role.PROVIDER
    package.is_current = (_ready(detail) and row.inputs_hash == _inputs_hash(db, role, member, detail)
                          and package.retrieval_mode == policy_search.HYBRID)
    return package if owner else _without_records(db, principal, detail, package)


def _without_records(db: Session, principal: Principal, detail: DenialDetail, package: EvidencePackage
                     ) -> EvidencePackage:
    """An agent sees a claim record only when that claim is linked to one of their cases, as everywhere else."""
    number = _facts(detail).values.get("claim_number")
    allowed: Claim | None = claim_repository.get_for_case_agent(db, number, principal.user_id) if number else None
    hidden_kinds = {"COVERAGE_RECORD"} if allowed else _MEMBER_RECORDS
    hidden = {e.evidence_id for e in package.evidence if e.kind in hidden_kinds}
    if hidden:
        package.evidence = [e for e in package.evidence if e.evidence_id not in hidden]
        package.evidence_assessment.conflicts = [
            c for c in package.evidence_assessment.conflicts
            if not (c.type in _RECORD_CONFLICTS and hidden & set(c.evidence_ids))]
        package.records_withheld = True
    return package


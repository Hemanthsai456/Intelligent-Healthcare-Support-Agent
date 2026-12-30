"""Denial explanations, follow-up questions and hand-off to a person (Denial Explanation Assistant, Phase 4).

The order is always the same: access check (denial_service) -> evidence package (Phase 3) -> facts -> wording ->
checks against the package, the notice and the stored documents -> store -> answer. Access is decided before any
wording exists, from the signed-in account alone; neither a question, a document nor a language model takes part.
Nothing is sent to an insurer, and a support case is only reported when the case service has created it."""

from __future__ import annotations

import logging
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.supervisor import Supervisor
from app.authz.dependencies import Principal
from app.core.config import Settings
from app.core.exceptions import NotFoundError, RateLimitedError
from app.denials import explanation as facts
from app.denials import explanation_checks as checks
from app.denials import explanation_writer as writer
from app.denials import followup, policy_search
from app.denials.explanation_text import SECTIONS
from app.documents.extraction import OK, JobTimeoutError, PdfParseError, extract_pages
from app.documents.ocr import DisabledOcr
from app.documents.storage import FileStorage, StorageError
from app.models import (
    ConversationMessage,
    ConversationSession,
    DenialExplanation,
    DocumentChunk,
    KnowledgeDocument,
    SupportCase,
    UploadedDocument,
)
from app.models.enums import AuditOutcome
from app.privacy import pii
from app.rag import language as languages
from app.rag.embeddings import Embedder
from app.rag.generation import Generator
from app.rag.pipeline import PipelineResult
from app.schemas import denial_explanation as out
from app.schemas.denial import DenialDetail, SupportRequest
from app.schemas.denial_evidence import EvidenceItem, EvidencePackage
from app.services import denial_evidence_service, denial_service, knowledge_service
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)
INTENT = "DENIAL_QUESTION"
RECORD_KIND = "denial_answer"
_HISTORY = 100
_SEARCHED_TYPES = ("COVERAGE_POLICY", "AUTHORIZATION_POLICY", "CLAIMS_POLICY", "BENEFIT_GUIDE", "PA_REQUIREMENTS",
                   "CLAIMS_GUIDE")


class ExplanationNotPreparedError(NotFoundError):
    code = "EXPLANATION_NOT_PREPARED"
    message = "No explanation has been prepared for this notice yet."


# --- are the sources what they were? ---------------------------------------------------------------------


def file_pages(db: Session, settings: Settings, storage: FileStorage, document_id: UUID) -> dict[int, str]:
    """The text layer of a stored file, page by page. Pages that needed OCR are left out: reading them again could give
    slightly different words, so their quotes are compared with the text that was stored."""
    doc = db.get(UploadedDocument, document_id)
    if doc is None or doc.deleted_at is not None or doc.mime_type != "application/pdf":
        return {}
    try:
        pages = extract_pages(storage.read(doc.storage_key), doc.mime_type, settings, DisabledOcr(),
                              time.monotonic() + settings.job_timeout_seconds)
    except (StorageError, PdfParseError, JobTimeoutError):
        return {}
    return {p.page_number: checks.squash(p.text) for p in pages if p.method == "TEXT_LAYER" and p.status == OK}


def _in_policy(db: Session, ref: facts.SourceRef) -> bool:
    """The passage is still in the stored text of that document, on that page."""
    if ref.document_id is None:
        return False
    chunks = db.execute(select(DocumentChunk.content, DocumentChunk.page_start, DocumentChunk.page_end)
                        .where(DocumentChunk.document_id == UUID(ref.document_id))).all()
    parts = [ref.text]
    if ref.kind == "REASON_CODE_GUIDE":  # stored as "code: meaning"; the guide may print it with other punctuation
        parts = [p.strip() for p in ref.text.split(":", 1)]
    for content, start, end in chunks:
        on_page = ref.page is None or start is None or start <= ref.page <= (end or start)
        if on_page and all(checks.squash(p) in checks.squash(content) for p in parts):
            return True
    return False


def _verify_sources(db: Session, settings: Settings, storage: FileStorage, sources: list[facts.SourceRef]
                    ) -> tuple[out.SourceCheck, frozenset[str]]:
    result = {"in_file": 0, "in_stored_text": 0, "from_records": 0, "not_found": 0}
    lost: set[str] = set()
    files: dict[str, dict[int, str]] = {}
    for ref in sources:
        if ref.kind in checks.RECORD_KINDS:
            result["from_records"] += 1
            continue
        if ref.kind == "DENIAL_NOTICE":
            if ref.document_id is None:
                lost.add(ref.source_id)
                result["not_found"] += 1
                continue
            if ref.document_id not in files:
                files[ref.document_id] = file_pages(db, settings, storage, UUID(ref.document_id))
            page = files[ref.document_id].get(ref.page or 0)
            if page is None:
                result["in_stored_text"] += 1
                continue
            found = checks.squash(ref.text) in page
        else:
            found = _in_policy(db, ref)
        result["in_file" if found else "not_found"] += 1
        if not found:
            lost.add(ref.source_id)
    return out.SourceCheck(**result), frozenset(lost)


# --- wording and checks ----------------------------------------------------------------------------------


def _rewriter(settings: Settings, generator: Generator) -> Generator | None:
    """The language model that may reword sentences, or None: the fixed wording is then used as it is."""
    return generator if settings.explanation_rewording else None


def _checked(chosen: list[facts.Fact], lang: str, generator: Generator | None, ctx: facts.Context, detail: DenialDetail,
             package: EvidencePackage, unverified: frozenset[str], *, whole: bool
             ) -> tuple[list[facts.Sentence], checks.Report, writer.Written]:
    written = writer.write(chosen, lang, generator)
    fixed = {s.fact_id: s for s in facts.render(chosen, lang)}
    # A reworded sentence that fails the final checks goes back to its fixed wording instead of being lost.
    sentences = [fixed[s.fact_id] if s.wording != "FIXED" and checks.sentence_problem(s, ctx, detail, package)
                 else s for s in written.sentences]
    kept, report = checks.check(sentences, ctx, detail, package, whole=whole, unverified=unverified)
    return kept, report, written


def _sentence(s: facts.Sentence) -> out.ExplanationSentence:
    return out.ExplanationSentence.model_validate({
        "sentence_id": s.fact_id, "text": s.text, "basis": s.basis, "source_ids": list(s.sources),
        "original_text": s.quote, "wording": s.wording})


def _source(ref: facts.SourceRef) -> out.ExplanationSource:
    opens = (None if ref.document_id is None or ref.kind in checks.RECORD_KINDS
             else "UPLOADED_DOCUMENT" if ref.kind == "DENIAL_NOTICE" else "PLAN_DOCUMENT")
    return out.ExplanationSource.model_validate({
        "source_id": ref.source_id, "kind": ref.kind, "title": ref.title, "document_id": ref.document_id,
        "document_type": ref.document_type or ("DENIAL_NOTICE" if ref.kind == "DENIAL_NOTICE" else None),
        "page_number": ref.page, "section": ref.section, "version": ref.version,
        "policy_identifier": ref.policy_identifier, "applicability_status": ref.applicability,
        "traceability": ref.traceability, "supporting_text": ref.text, "opens_in": opens})


def _sources_of(sentences: list[facts.Sentence], ctx: facts.Context) -> list[out.ExplanationSource]:
    used = {i for s in sentences for i in s.sources}
    return [_source(ref) for i, ref in ctx.sources.items() if i in used]


def _escalation(detail: DenialDetail, package: EvidencePackage, reasons: list[str], missing: list[str],
                source_ids: list[str]) -> out.EscalationInfo:
    return out.EscalationInfo.model_validate({
        "recommended": bool(reasons), "reasons": reasons, "denial_document_id": detail.document_id,
        "evidence_status": package.evidence_assessment.status, "missing_information": missing,
        "source_ids": source_ids, "support_category": denial_service.support_category(reasons),
        "support_case": detail.support_case})


# --- explanations ----------------------------------------------------------------------------------------


def _latest(db: Session, denial_id: UUID, lang: str | None) -> DenialExplanation | None:
    query = select(DenialExplanation).where(DenialExplanation.denial_id == denial_id)
    if lang is not None:
        query = query.where(DenialExplanation.language == lang)
    return db.scalars(query.order_by(DenialExplanation.created_at.desc()).limit(1)).first()


def _stored(row: DenialExplanation, detail: DenialDetail, *, is_current: bool) -> out.DenialExplanation:
    """Read back as written; only what can change afterwards (the support case, whether it is current) is read now."""
    result = out.DenialExplanation.model_validate({**row.content, "is_current": is_current})
    result.escalation.support_case = detail.support_case
    result.human_review = "REQUESTED" if detail.support_case else row.human_review_status  # type: ignore[assignment]
    return result


def _rate_limit(db: Session, settings: Settings, principal: Principal) -> None:
    since = datetime.now(UTC) - timedelta(hours=1)
    recent = db.scalar(select(func.count()).select_from(DenialExplanation).where(
        DenialExplanation.user_id == principal.user_id, DenialExplanation.created_at >= since)) or 0
    if recent >= settings.explanations_per_hour:
        raise RateLimitedError(3600)


def explain(db: Session, audit: AuditService, settings: Settings, embedder: Embedder, generator: Generator,
            storage: FileStorage, principal: Principal, denial_id: UUID, body: out.ExplanationRequest
            ) -> tuple[out.DenialExplanation, bool]:
    """Returns (explanation, newly written). The stored one is returned while nothing it rests on has changed."""
    package, _ = denial_evidence_service.prepare(db, audit, settings, embedder, principal, denial_id)
    notice, detail = denial_service.load_detail(db, audit, principal, denial_id, edit=True)
    row = _latest(db, notice.id, body.language)
    if (row is not None and not body.regenerate and row.package_id == package.package_id
            and row.rules_version == facts.VERSION and row.generation_method != writer.FALLBACK):
        result = _stored(row, detail, is_current=True)
        db.rollback()
        return result, False
    _rate_limit(db, settings, principal)

    ctx = facts.build(detail, package)
    source_check, unverified = _verify_sources(db, settings, storage, list(ctx.sources.values()))
    kept, report, written = _checked(ctx.facts, body.language, _rewriter(settings, generator), ctx, detail, package,
                                     unverified, whole=True)
    reasons, status = list(ctx.escalation), ctx.status
    if report.status == checks.FAILED:
        reasons, status = ["VALIDATION_FAILED", *reasons], facts.NEEDS_REVIEW
    if report.problems:
        kept = _with_removal_notes(kept, body.language, needs_person=bool(reasons))
    result = _explanation(ctx, detail, package, body.language, kept, report, written, source_check, reasons, status)
    db.add(DenialExplanation(
        id=result.explanation_id, denial_id=notice.id, package_id=package.package_id, user_id=principal.user_id,
        language=body.language, rules_version=facts.VERSION, generation_method=written.method, status=status,
        validation_status=report.status, human_review_status="RECOMMENDED" if reasons else "NOT_NEEDED",
        evidence_refs=[s.source_id for s in result.sources], created_at=result.created_at,
        content=result.model_dump(mode="json")))
    audit.add_to_transaction(
        db, "DENIAL_EXPLAINED", AuditOutcome.SUCCESS, actor=principal, resource_type="denial_notice",
        resource_ref=str(notice.id),
        metadata={"language": body.language, "generation_method": written.method, "validation_status": report.status,
                  "explanation_status": status, "problem_count": len(report.problems)})
    db.commit()
    if report.problems:
        logger.warning("denial_explanation_sentences_removed",
                       extra={"problems": sorted({p.code for p in report.problems})})
    return result, True


def _with_removal_notes(kept: list[facts.Sentence], lang: str, *, needs_person: bool) -> list[facts.Sentence]:
    """Says that something was left out, and never leaves "no review needed" standing next to a failed check."""
    notes = [facts.Fact("F900", "important", "removed", facts.GUIDANCE)]
    if needs_person and not any(s.key == "review_yes" for s in kept):
        kept = [s for s in kept if s.key != "review_no"]
        notes.append(facts.Fact("F901", "important", "review_yes", facts.GUIDANCE))
    return [*kept, *facts.render(notes, lang)]


def _explanation(ctx: facts.Context, detail: DenialDetail, package: EvidencePackage, lang: str,
                 kept: list[facts.Sentence], report: checks.Report, written: writer.Written,
                 source_check: out.SourceCheck, reasons: list[str], status: str) -> out.DenialExplanation:
    sources = _sources_of(kept, ctx)
    return out.DenialExplanation.model_validate({
        "explanation_id": uuid4(), "denial_id": detail.denial_id, "denial_document_id": detail.document_id,
        "package_id": package.package_id, "language": lang, "status": status,
        "evidence_status": package.evidence_assessment.status, "generation_method": written.method,
        "validation": {"status": report.status, "sentences_checked": report.checked,
                       "problems": sorted({p.code for p in report.problems}), "sources": source_check},
        "human_review": "REQUESTED" if detail.support_case else "RECOMMENDED" if reasons else "NOT_NEEDED",
        "summary": [_sentence(s) for s in kept if s.section == "summary"],
        "sections": [{"key": key, "title": SECTIONS[key][lang],
                      "sentences": [_sentence(s) for s in kept if s.section == key]} for key in facts.SECTION_KEYS],
        "sources": sources,
        "escalation": _escalation(detail, package, reasons, ctx.missing, [s.source_id for s in sources]),
        "suggested_questions": followup.suggestions(ctx, lang), "is_current": True,
        "created_at": datetime.now(UTC)})


def get(db: Session, audit: AuditService, principal: Principal, denial_id: UUID, lang: str | None
        ) -> out.DenialExplanation:
    """The latest explanation. An assigned support agent reads it without the member records they may not see."""
    notice, detail = denial_service.load_detail(db, audit, principal, denial_id)
    row = _latest(db, notice.id, lang)
    if row is None:
        raise ExplanationNotPreparedError()
    package = denial_evidence_service.get(db, audit, principal, denial_id)
    result = _stored(row, detail, is_current=(package.is_current and package.package_id == row.package_id
                                              and row.rules_version == facts.VERSION))
    if notice.owner_user_id != principal.user_id:
        _withhold_records(result, {e.kind for e in package.evidence})
    return result


def cited_document(db: Session, audit: AuditService, principal: Principal, denial_id: UUID, document_id: UUID
                   ) -> out.CitedDocument:
    """A plan document that this notice's explanation or answers cite, as it is indexed, so a citation can be opened in
    context. Any other document is "not found" here, whether or not it exists."""
    notice, _ = denial_service.load_detail(db, audit, principal, denial_id)
    owner = notice.owner_user_id == principal.user_id
    cited = {str(s["document_id"]) for row in db.scalars(
        select(DenialExplanation).where(DenialExplanation.denial_id == notice.id)) for s in row.content["sources"]
        if s["document_id"] and s["kind"] != "DENIAL_NOTICE"}
    session = _conversation(db, notice.id) if owner else None
    if session is not None and session.expires_at > datetime.now(UTC):
        cited |= {str(s.document_id) for a in _replies(db, session.id) for s in a.sources
                  if s.document_id and s.kind != "DENIAL_NOTICE"}
    doc = db.get(KnowledgeDocument, document_id) if str(document_id) in cited else None
    if doc is None:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="knowledge_document",
                     resource_ref=str(document_id), reason_code="NOT_PERMITTED")
        raise NotFoundError()
    result = out.CitedDocument(
        document_id=doc.id, title=doc.title, version=doc.version, document_type=doc.document_type,
        effective_date=doc.effective_date, expiration_date=doc.expiration_date,
        policy_identifier=doc.policy_identifier, is_latest_version=doc.lifecycle_status == "ACTIVE",
        sections=knowledge_service.sections(doc))
    audit.record("PLAN_DOCUMENT_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="knowledge_document",
                 resource_ref=str(doc.id))
    return result


def _withhold_records(result: out.DenialExplanation, visible_kinds: set[Any]) -> None:
    hidden = {s.source_id for s in result.sources if s.kind in checks.RECORD_KINDS - visible_kinds}
    if not hidden:
        return
    result.sources = [s for s in result.sources if s.source_id not in hidden]
    result.summary = [s for s in result.summary if not hidden & set(s.source_ids)]
    for section in result.sections:
        section.sentences = [s for s in section.sentences if not hidden & set(s.source_ids)]
    result.escalation.source_ids = [i for i in result.escalation.source_ids if i not in hidden]
    result.records_withheld = True


# --- follow-up questions -----------------------------------------------------------------------------------


def _conversation(db: Session, denial_id: UUID) -> ConversationSession | None:
    return db.scalars(select(ConversationSession).where(ConversationSession.denial_id == denial_id)).first()


def _open_conversation(db: Session, settings: Settings, principal: Principal, denial_id: UUID) -> ConversationSession:
    now = datetime.now(UTC)
    session = _conversation(db, denial_id)
    if session is not None and session.expires_at <= now:  # past its retention time: its messages are not used again
        db.delete(session)
        db.flush()
        session = None
    if session is None:
        session = ConversationSession(user_id=principal.user_id, denial_id=denial_id, title="Denial notice",
                                      expires_at=now + timedelta(days=settings.chat_session_retention_days))
        try:
            with db.begin_nested():
                db.add(session)
        except IntegrityError:  # another request created it first
            session = _conversation(db, denial_id)
            if session is None:
                raise
    return session


def _search(db: Session, settings: Settings, embedder: Embedder, principal: Principal, package: EvidencePackage,
            question: str) -> EvidenceItem | None:
    """One more passage from the plan documents, within the same access, plan and date as the evidence package."""
    plan_id, audiences = denial_evidence_service.search_scope(db, principal, package)
    versions = policy_search.as_versions(
        policy_search.documents_in_scope(db, audiences=audiences, plan_id=plan_id))
    result = policy_search.search(
        db, embedder, query=question, exact_terms=[], document_types=_SEARCHED_TYPES, audiences=audiences,
        plan_id=plan_id, versions=versions, day=package.applicability.relevant_date,
        candidates=settings.evidence_candidates)
    found = followup.best_statement(question, result.passages, settings.rag_min_relevance)
    if found is None:
        return None
    return denial_evidence_service.passage_evidence(f"E{len(package.evidence) + 1}", *found)


def _replies(db: Session, session_id: UUID) -> list[out.NoticeAnswer]:
    rows = db.scalars(select(ConversationMessage).where(
        ConversationMessage.session_id == session_id, ConversationMessage.sender == "ASSISTANT")
        .order_by(ConversationMessage.created_at.desc()).limit(_HISTORY)).all()
    return [a for m in reversed(rows) if (a := _stored_answer(m)) is not None]


def _stored_answer(message: ConversationMessage) -> out.NoticeAnswer | None:
    data = next((r["data"] for r in message.records if r["kind"] == RECORD_KIND), None)
    return out.NoticeAnswer.model_validate(data) if data else None


def _asked(db: Session, session_id: UUID, client_id: UUID) -> ConversationMessage | None:
    return db.scalars(select(ConversationMessage).where(
        ConversationMessage.session_id == session_id, ConversationMessage.client_message_id == client_id)).first()


def _reply_to(db: Session, message: ConversationMessage) -> out.NoticeAnswer | None:
    reply = db.scalars(select(ConversationMessage).where(ConversationMessage.reply_to_id == message.id)).first()
    return _stored_answer(reply) if reply else None


def ask(db: Session, audit: AuditService, settings: Settings, embedder: Embedder, generator: Generator,
        storage: FileStorage, principal: Principal, denial_id: UUID, body: out.QuestionRequest) -> out.NoticeAnswer:
    started = time.perf_counter()
    package, _ = denial_evidence_service.prepare(db, audit, settings, embedder, principal, denial_id)
    notice, detail = denial_service.load_detail(db, audit, principal, denial_id, edit=True)
    question, _ = pii.mask(body.message, pii.NEVER_NEEDED_IN_CHAT)
    session = _open_conversation(db, settings, principal, notice.id)
    asked = _asked(db, session.id, body.client_message_id)
    if asked is not None and (earlier := _reply_to(db, asked)) is not None:
        db.rollback()
        return earlier
    now = datetime.now(UTC)
    if asked is None:
        recent = db.scalar(select(func.count()).select_from(ConversationMessage).join(ConversationSession).where(
            ConversationSession.user_id == principal.user_id, ConversationMessage.sender == "USER",
            ConversationMessage.created_at >= now - timedelta(minutes=1))) or 0
        if recent >= settings.chat_rate_limit_per_minute:
            db.rollback()
            raise RateLimitedError(60)
        asked = ConversationMessage(session_id=session.id, sender="USER", content=question,
                                    client_message_id=body.client_message_id, intent=INTENT, created_at=now)
        db.add(asked)
        db.flush()

    lang = followup.asked_language(question) or languages.resolve(body.language, question)
    ctx = facts.build(detail, package)
    state: dict[str, Any] = {}

    def turn() -> PipelineResult:
        def search(text: str) -> EvidenceItem | None:
            return _search(db, settings, embedder, principal, package, text)

        found = followup.answer(question, detail, ctx, search)
        scope = package.model_copy(update={"evidence": [*package.evidence, *found.evidence]})
        cited = replace(ctx, sources={**ctx.sources, **{e.evidence_id: facts.package_source(e)
                                                        for e in found.evidence}})
        wanted = [cited.sources[i] for i in dict.fromkeys(i for f in found.facts for i in f.sources)]
        _, unverified = _verify_sources(db, settings, storage, wanted)
        kept, report, written = _checked(found.facts, lang, _rewriter(settings, generator), cited, detail, scope,
                                         unverified, whole=False)
        answer_type = found.answer_type
        if not kept:
            kept = facts.render([facts.Fact("A1", "answer", "f_not_found", facts.UNAVAILABLE)], lang)
            answer_type = followup.INSUFFICIENT
        state.update(found=found, kept=kept, cited=cited, report=report, written=written, answer_type=answer_type)
        return PipelineResult(
            intent=INTENT, answer_type=answer_type, answer_text="\n".join(_with_quote(s) for s in kept),
            evidence_status={followup.DOCUMENT_GROUNDED: "SUPPORTED",
                             followup.INSUFFICIENT: "INSUFFICIENT"}.get(answer_type, "NOT_APPLICABLE"),
            citation_check="PARTIALLY_REMOVED" if report.problems else "PASSED",
            escalation_reason=denial_service.case_reason(found.escalation, []) if found.escalation else None)

    result = Supervisor(db, settings, embedder, generator).denial_turn(question, turn)
    found, kept, cited = state["found"], state["kept"], state["cited"]
    reply = ConversationMessage(
        session_id=session.id, sender="ASSISTANT", content=result.answer_text[:8000], reply_to_id=asked.id,
        intent=INTENT, answer_type=result.answer_type, evidence_status=result.evidence_status,
        citation_check=result.citation_check, escalation_offered=found.escalation is not None,
        escalation_reason=result.escalation_reason, latency_ms=int((time.perf_counter() - started) * 1000),
        created_at=max(datetime.now(UTC), asked.created_at + timedelta(microseconds=1)))
    db.add(reply)
    db.flush()
    answer = out.NoticeAnswer.model_validate({
        "message_id": reply.id, "question": question, "topic": found.topic, "answer_type": result.answer_type,
        "language": lang, "sentences": [_sentence(s) for s in kept], "sources": _sources_of(kept, cited),
        "generation_method": state["written"].method, "escalation_reason": found.escalation,
        "suggested_questions": followup.suggestions(ctx, lang, found.topic), "created_at": reply.created_at})
    reply.records = [{"kind": RECORD_KIND, "data": answer.model_dump(mode="json")},
                     {"kind": "workflow", "data": result.workflow}]
    session.last_message_at = reply.created_at
    audit.add_to_transaction(
        db, "DENIAL_QUESTION_ANSWERED", AuditOutcome.SUCCESS, actor=principal, resource_type="denial_notice",
        resource_ref=str(notice.id),
        metadata={"question_topic": found.topic, "language": lang, "generation_method": state["written"].method,
                  "validation_status": state["report"].status})
    try:
        db.commit()
    except IntegrityError:  # the same question arrived twice at once; the first one's answer stands
        db.rollback()
        again = _conversation(db, denial_id)
        first = _asked(db, again.id, body.client_message_id) if again else None
        earlier = _reply_to(db, first) if first else None
        if earlier is None:
            raise
        return earlier
    return answer


def _with_quote(s: facts.Sentence) -> str:
    return f'{s.text} "{s.quote}"' if s.quote else s.text


def conversation(db: Session, audit: AuditService, principal: Principal, denial_id: UUID) -> out.NoticeConversation:
    """Only the notice's owner. An agent sees the last messages on the support case, when the customer shared them."""
    notice, _ = denial_service.load_detail(db, audit, principal, denial_id, edit=True)
    session = _conversation(db, notice.id)
    items = [] if session is None or session.expires_at <= datetime.now(UTC) else _replies(db, session.id)
    db.rollback()
    return out.NoticeConversation(items=items)


# --- hand-off to a person ----------------------------------------------------------------------------------

def escalate(db: Session, audit: AuditService, principal: Principal, denial_id: UUID, body: out.EscalationRequest
             ) -> out.EscalationResult:
    """Opens a support case through the existing workflow. "Sent" is only ever said about a case that exists."""
    notice, detail = denial_service.load_detail(db, audit, principal, denial_id, edit=True)
    row = _latest(db, notice.id, None)
    if row is None:
        db.rollback()
        raise ExplanationNotPreparedError()
    info = _stored(row, detail, is_current=False).escalation
    sources = [out.ExplanationSource.model_validate(s) for s in row.content["sources"]]
    reasons = list(dict.fromkeys([*info.reasons, body.reason]))
    session = _conversation(db, notice.id)
    shared = bool(body.include_conversation and session is not None and session.expires_at > datetime.now(UTC)
                  and db.scalar(select(func.count()).select_from(ConversationMessage)
                                .where(ConversationMessage.session_id == session.id)))
    where = "; ".join(f"{s.title}{f', page {s.page_number}' if s.page_number else ''}" for s in sources[:6])
    details = [f"Help requested with a denial notice ({denial_service.words([body.reason])}).",
               f"Points to check: {denial_service.words(info.reasons)}." if info.reasons else "",
               f"Evidence: {denial_service.words([info.evidence_status])}.",
               (f"Missing or unclear: {denial_service.words(info.missing_information[:10])}."
                if info.missing_information else ""),
               f"Sources: {where}." if where else ""]
    note = pii.mask(body.note, pii.NEVER_NEEDED_IN_CHAT)[0] if body.note else None
    link = denial_service.request_support(
        db, audit, principal, denial_id, SupportRequest(note=note, reason=body.reason),
        summary=" ".join(d for d in details if d),
        category=denial_service.support_category(reasons),
        escalation_reason=denial_service.case_reason(body.reason, reasons),
        session_id=session.id if shared and session is not None else None)
    case = db.get(SupportCase, link.case.case_id)
    info.recommended, info.reasons, info.support_case = True, reasons, link.case  # type: ignore[assignment]
    info.support_category = case.category if case else info.support_category
    return out.EscalationResult(case=link.case, already_open=link.already_open, escalation=info,
                                conversation_shared=bool(case and case.related_session_id))

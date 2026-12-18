"""Chat orchestration: route → (tool via executor | permission-filtered retrieval) → generate → validate.
No persistence or HTTP concerns here; app/services/chat_service.py owns those.

Two modes, one security path:
- extractive (no LLM): the deterministic router chooses the tool and its arguments;
- anthropic: Claude may request tools natively.
Either way every tool call goes through ToolExecutor (allowlist, schema, permission, audit), and answer
text about records is built from (or checked against) verified tool output. Nothing here writes data:
support cases are only *proposed*; creation requires the user's confirmed POST /support-cases."""

from __future__ import annotations

import contextvars
import inspect
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cases import escalation
from app.core.config import Settings
from app.models import DocumentChunk, KnowledgeDocument
from app.privacy import pii
from app.rag import citations as citation_check
from app.rag import claim_query, services, uploaded
from app.rag import query as query_rewrite
from app.rag.embeddings import Embedder
from app.rag.evidence import EvidenceState, assess, conflict_applies, money_conflicts
from app.rag.generation import Generation, Generator
from app.rag.intent import (
    CLAIM_NUMBER,
    PLAN_CODE,
    Intent,
    benefit_category,
    is_follow_up,
    wants_readiness,
    wants_summary,
)
from app.rag.prompts import EvidenceItem
from app.rag.rerank import get_reranker
from app.rag.retrieval import Candidate, RetrievalScope, search
from app.rag.wording import plain_words
from app.services import requirements_service
from app.tools.executor import ToolExecutor, ToolResult

logger = logging.getLogger(__name__)

SYNTHETIC_NOTE = "Information comes from synthetic prototype documents and is not a coverage or authorization decision."
RECORD_NOTE = "Values marked as records come directly from the synthetic database."
UPLOAD_NOTE = (
    "Quoted from your uploaded document. This isn't a clinical opinion, or a coverage or authorization decision."
)
HANDWRITING_NOTE = (
    "This came from handwriting, and the computer may have misread it. Words marked [?] were especially unclear. "
    "Check any medicine name, dose or date with your doctor or pharmacist before relying on it."
)
STATUS_LABELS = {
    "RECEIVED": "Received",
    "UNDER_PROCESSING": "Under processing",
    "PENDING_INFORMATION": "Pending information",
    "PROCESSED_PAID": "Processed – paid",
    "PROCESSED_DENIED": "Processed – denied",
}


@dataclass
class Action:
    action_type: str
    label: str
    requires_confirmation: bool
    available: bool
    prefill: dict = field(default_factory=dict)


@dataclass
class PipelineResult:
    intent: str
    answer_type: str
    evidence_status: str
    answer_text: str
    cited: list[EvidenceItem] = field(default_factory=list)
    citation_check: str = "NOT_APPLICABLE"
    escalation_reason: str | None = None
    actions: list[Action] = field(default_factory=list)
    disclaimers: list[str] = field(default_factory=list)
    gap_topic: str | None = None
    retrieved_document_ids: list[str] = field(default_factory=list)
    retrieval_ms: int = 0
    generation_ms: int = 0
    tool_results: list[ToolResult] = field(default_factory=list)
    records: list[dict[str, Any]] = field(default_factory=list)
    # Read by the customer-friendly layer (app.rag.friendly): which guided reply to show, its choices as
    # (label, message to send), and the earlier answer to simplify.
    guide: str | None = None
    options: list[tuple[str, str]] = field(default_factory=list)
    source_text: str | None = None
    for_member: bool = True  # staff have no plan of their own, so answers can't say "your plan"
    workflow: dict[str, Any] | None = None  # structured trace from the supervisor (app.agent.models.AgentTrace)
    query_changes: list[str] = field(default_factory=list)  # how the search wording differed (Phase 5)


@dataclass
class TurnContext:
    """Per-request facts the orchestrator needs; identity-related values come from the server."""

    question: str
    history: list[tuple[str, str]]
    scope: RetrievalScope
    executor: ToolExecutor
    session_id: UUID | None
    can_view_claims: bool
    can_create_cases: bool
    can_read_cases: bool
    can_check_readiness: bool = False
    can_read_documents: bool = False
    member_number: str | None = None
    role: str = "MEMBER"


_ID_LIKE = re.compile(r"\b[A-Z]{2,}-[A-Z0-9-]{3,}\b|\d{4,}|\S+@\S+")
_FALSE_SUCCESS = re.compile(
    r"\b(case (has been|was|is now) (created|submitted|opened|filed)|i('ve| have) (created|submitted|opened|filed)|"
    r"(has|have) been approved|is approved|authorization (was|is) approved)\b|CASE-\d{4}-\d{6}",
    re.I,
)


def gap_topic(question: str) -> str:
    """Short, identifier-free topic label for knowledge-gap reporting (FR-033)."""
    # IHSA 2.0 Phase 10: detected personal details (names after a cue, addresses, dates of birth...) are
    # removed first, so admins see topics, not people.
    question = pii.mask(question)[0]
    question = re.sub(r"\[[A-Z_]+\]", " ", question)
    words = [w for w in re.findall(r"[a-z]+", _ID_LIKE.sub(" ", question).lower()) if len(w) > 3][:6]
    return " ".join(words)[:120] or "unspecified"


def _case_category(intent: str, history: list[tuple[str, str]], question: str = "") -> str:
    # The request itself counts too ("I'd like a person to look at claim …" is a claim inquiry).
    text = " ".join([*(t for r, t in history[-4:] if r == "user"), question]).lower()
    if intent == Intent.CLAIM_STATUS or "claim" in text:
        return "CLAIM_INQUIRY"
    if "benefit" in text or "cover" in text or "copay" in text:
        return "BENEFITS_QUESTION"
    if "document" in text or "authorization" in text:
        return "DOCUMENT_ISSUE"
    return "OTHER"


def _case_summary(question: str, history: list[tuple[str, str]]) -> str:
    """Written for the support agent, so the customer doesn't have to explain everything again."""
    previous = next((t for r, t in reversed(history) if r == "user" and len(t) > 15), None)
    base = previous if previous and len(question) < 60 else question
    summary = f"Support requested from the assistant. User's question: {base}".strip()
    earlier = [t for r, t in history if r == "user" and t != base][-3:]
    if earlier:
        summary += " Earlier in this conversation they asked: " + " | ".join(earlier)
    return summary[:1000]


def case_offer(ctx: TurnContext, reason: str, category: str) -> Action:
    """Escalation offer built by the server (not a tool call). Creating it still needs the user's
    confirmed POST /support-cases with the server-issued idempotency key below. Category and reason
    come from the central escalation policy (app.cases.escalation)."""
    decision = escalation.decide(reason, category)
    return Action(
        "CREATE_SUPPORT_CASE",
        "Ask a support agent",
        requires_confirmation=True,
        available=ctx.can_create_cases,
        prefill={
            "category": decision.category,
            "summary": _case_summary(ctx.question, ctx.history),
            "escalation_reason": decision.escalation_reason,
            "related_session_id": str(ctx.session_id) if ctx.session_id else None,
            "idempotency_key": str(uuid4()),
        },
    )


_GOLD_BENEFITS = ("Show Gold plan benefits", "Show benefits for SYN-PLAN-GOLD-01")
_APPEALS = ("How do claim appeals work?", "How do I appeal a denied claim?")
_STAFF_OPTIONS = {
    "PROVIDER": [("opt_documents", "Which documents do I need?"),
                 ("How does prior authorization work?", "How does prior authorization work?"),
                 _GOLD_BENEFITS, ("opt_person", "I want to talk to a person")],
    "SUPPORT_AGENT": [("When do I escalate a case?", "When do I escalate a case?"),
                      ("Which cases do I take first?", "Which cases do I take first?"), _GOLD_BENEFITS, _APPEALS],
    "ADMIN": [_GOLD_BENEFITS, _APPEALS, ("How does prior authorization work?", "How does prior authorization work?")],
}
_GENERAL_GUIDE = {"PROVIDER": "general_provider", "SUPPORT_AGENT": "general_agent", "ADMIN": "general_admin"}


def _general(ctx: TurnContext) -> str:
    return _GENERAL_GUIDE.get(ctx.role, "general")


def _help_options(ctx: TurnContext) -> list[tuple[str, str]]:
    if ctx.role in _STAFF_OPTIONS:
        return _STAFF_OPTIONS[ctx.role]
    options = [("opt_covers", "Show my plan benefits"), ("opt_pay", "How much will I pay? Show my plan benefits")]
    if ctx.can_view_claims:
        options.append(("opt_claim", "Show my claims"))
    options.append(("opt_documents", "Which documents do I need?"))
    if ctx.can_create_cases:
        options.append(("opt_person", "I want to talk to a person"))
    return options


def _guided_turn(ctx: TurnContext, intent: str, guide: str, source: str | None = None) -> PipelineResult:
    return PipelineResult(intent, "CLARIFICATION", "NOT_APPLICABLE", "Here are some things I can help with.",
                          guide=guide, options=_help_options(ctx), source_text=source)


def _procedure_choices(db: Session, ctx: TurnContext, intent: str) -> PipelineResult:
    sets = requirements_service.active_sets(db)
    options = [(s.display_name.replace(" (fictional requirement set)", ""),
                f"What documents are required for {s.aliases[0]} prior authorization?") for s in sets]
    return PipelineResult(intent, "CLARIFICATION", "NOT_APPLICABLE", "Which procedure is it for?",
                          guide="procedures", options=options)


def run(db: Session, settings: Settings, embedder: Embedder, generator: Generator, ctx: TurnContext) -> PipelineResult:
    """Answer one turn. The IHSA 2.0 supervisor (app.agent.supervisor) classifies the request, scores its
    confidence and hands it to a specialist; the turn functions below do the specialists' work."""
    from app.agent.supervisor import Supervisor  # the supervisor imports this module

    token = _SEARCHES.set([])
    try:
        result = Supervisor(db, settings, embedder, generator).run(ctx)
        searches = _SEARCHES.get()
    finally:
        _SEARCHES.reset(token)
    # IHSA 2.0 Phase 10: what each knowledge search considered, for "Why this answer?". Stored even when no
    # search ran, so an empty list means "none was needed" rather than "not recorded".
    result.records.append({"kind": "retrieval", "data": {"searches": searches or []}})
    return result


# --- deterministic tool turns (extractive mode) ------------------------------------------------------


def _tool_failure(ctx: TurnContext, intent: str, result: ToolResult, what: str) -> PipelineResult:
    return PipelineResult(
        intent,
        "ERROR",
        "NOT_APPLICABLE",
        f"I couldn't complete the {what} right now, so I have no result to show. Please try again "
        "later, or ask a support agent.",
        escalation_reason="TOOL_FAILURE",
        actions=[case_offer(ctx, "TOOL_FAILURE", "TECHNICAL_ISSUE")],
        tool_results=[result],
    )


# How many recent claims are searched when a question picks claims by status or visit date.
CLAIM_FILTER_WINDOW = 20


def _claim_turn(db, settings, embedder, generator, ctx: TurnContext, intent: str) -> PipelineResult:
    number = CLAIM_NUMBER.search(ctx.question)
    wanted = None if number else claim_query.parse(ctx.question)
    if number:
        args: dict[str, Any] = {"claim_number": number.group(0).upper()}
    else:
        args = {"max_results": CLAIM_FILTER_WINDOW} if wanted else {}
    result = ctx.executor.execute("get_claim_status", args)
    view = [Action("VIEW_CLAIM", "Open My claims", False, True)] if ctx.can_view_claims else []
    if result.status == "PERMISSION_DENIED":
        return PipelineResult(
            intent,
            "UNSUPPORTED_REQUEST",
            "NOT_APPLICABLE",
            "Your account can't look up member claims. Claim lookups are limited to the member the claim belongs to.",
            tool_results=[result],
        )
    if result.status in ("INVALID_ARGUMENTS", "NOT_FOUND") and not ctx.can_view_claims:
        return PipelineResult(
            intent,
            "UNSUPPORTED_REQUEST",
            "NOT_APPLICABLE",
            "You can read a claim only when it's linked to a case assigned to you. "
            + ("I couldn't find that claim on your cases. " if number else "")
            + "Open the case from the Case queue to see it.",
            tool_results=[result],
        )
    if result.status == "INVALID_ARGUMENTS":
        return PipelineResult(
            intent,
            "CLARIFICATION",
            "NOT_APPLICABLE",
            "Which claim do you mean? Please give the claim number, for example SYN-CLM-2026-000101.",
            tool_results=[result],
        )
    if result.status == "NOT_FOUND":
        return PipelineResult(
            intent,
            "TOOL_RESULT",
            "NOT_APPLICABLE",
            "I couldn't find a claim with that number on your account. Please check the number."
            + (" Your claims are listed on the My claims screen." if ctx.can_view_claims else ""),
            actions=view,
            tool_results=[result],
        )
    if result.status != "SUCCEEDED":
        return _tool_failure(ctx, intent, result, "claim lookup")

    claims = result.data["claims"]
    if not claims:
        return PipelineResult(
            intent,
            "TOOL_RESULT",
            "VERIFIED_RECORD",
            "You have no claims on record.",
            tool_results=[result],
            records=[{"kind": "claims", "data": result.data}],
            actions=view,
            disclaimers=[RECORD_NOTE],
        )
    if wanted is not None:
        return _filtered_claims(db, settings, embedder, generator, ctx, intent, wanted, result, view)
    lines = [_claim_line(c) for c in claims]
    heading = "From your claim record:" if number else f"Your {len(claims)} most recent claims (from your records):"
    text = heading + "\n" + "\n".join(lines)
    if number and claims and claims[0].get("status_description"):
        reason = claims[0]["status_description"]
        code = claims[0].get("status_reason_code")
        text += f"\nNote on the record: {reason}" + (f" (code {code})" if code else "")
    cited: list[EvidenceItem] = []
    check = "NOT_APPLICABLE"
    if number and claims:
        # Explanation of the status comes from the claims guide, cited separately from the record.
        label = STATUS_LABELS.get(claims[0]["status"], claims[0]["status"])
        explain = _rag_turn(
            db, settings, embedder, generator, _with_question(ctx, f"What does the claim status {label} mean?"), intent
        )
        if explain.answer_type == "DOCUMENT_GROUNDED":
            entry = _status_entry(explain.cited, label)
            if entry is not None:
                # The guide's whole entry for this status, including its timing ("within 3 business days").
                item, definition = entry
                text += f"\n\nWhat this status means (claims guide):\n- {label}: {definition} [{item.marker}]"
                cited, check = [item], explain.citation_check
            else:
                # Keep only sentences about this status (the guide lists every status) and their sources.
                body = [ln.replace("**", "") for ln in explain.answer_text.split("\n")[1:] if ln.strip()]
                body = [ln for ln in body if label.lower() in ln.lower()] or body
                used = set(re.findall(r"\[(C\d+)\]", "\n".join(body)))
                text += "\n\nWhat this status means (claims guide):\n" + "\n".join(body)
                cited, check = [e for e in explain.cited if e.marker in used], explain.citation_check
    return PipelineResult(
        intent,
        "TOOL_RESULT",
        "VERIFIED_RECORD",
        text,
        cited=cited,
        citation_check=check,
        tool_results=[result],
        records=[{"kind": "claims", "data": result.data}],
        actions=view,
        disclaimers=[RECORD_NOTE] + ([SYNTHETIC_NOTE] if cited else []),
    )


def _claim_line(c: dict) -> str:
    return (f"- {c['claim_number']}: {STATUS_LABELS.get(c['status'], c['status'])} (service date "
            f"{c['service_date']}, submitted {c['submission_date']}, last updated {c['last_status_change_at'][:10]})")


def _status_entry(items: list[EvidenceItem], label: str) -> tuple[EvidenceItem, str] | None:
    """The claims guide's definition line for one status ("**Received**: … within 3 business days."), quoted
    whole from a cited passage, or None when no cited passage has it."""
    pattern = re.compile(rf"^\s*[-*]?\s*\*\*{re.escape(label)}\*\*\s*:\s*(.+)$", re.M | re.I)
    for item in items:
        m = pattern.search(item.candidate.content)
        if m:
            return item, m.group(1).strip()
    return None


def _filtered_claims(db, settings, embedder, generator, ctx: TurnContext, intent: str,
                     wanted: claim_query.ClaimFilter, result: ToolResult, view: list[Action]) -> PipelineResult:
    """Claims picked by status or visit date from the caller's own verified claim list. One match is shown in
    full (with what its status means); several are listed; none is said plainly, with the claims that exist."""
    claims = result.data["claims"]
    what = wanted.describe(STATUS_LABELS)
    window = (f"your {len(claims)} most recent claims" if len(claims) >= CLAIM_FILTER_WINDOW else "your claims")
    matching = [c for c in claims if wanted.matches(c)]
    if len(matching) == 1:
        detail = _claim_turn(db, settings, embedder, generator,
                             _with_question(ctx, f"What is the status of claim {matching[0]['claim_number']}?"),
                             intent)
        if detail.answer_type == "TOOL_RESULT":
            detail.answer_text = f"I found one claim {what}.\n\n" + detail.answer_text
            detail.tool_results = [result, *detail.tool_results]
            return detail
    if matching:
        text = f"Claims {what} (from your records):\n" + "\n".join(_claim_line(c) for c in matching)
    else:
        text = (f"I didn't find a claim {what} among {window}. These are the claims on your record:\n"
                + "\n".join(_claim_line(c) for c in claims))
    return PipelineResult(
        intent,
        "TOOL_RESULT",
        "VERIFIED_RECORD",
        text,
        tool_results=[result],
        records=[{"kind": "claims", "data": {"claims": matching or claims, "filter": what,
                                             "matched": bool(matching)}}],
        actions=view,
        disclaimers=[RECORD_NOTE],
    )


def _my_plan_turn(ctx: TurnContext, intent: str) -> PipelineResult:
    if not ctx.member_number:
        return PipelineResult(intent, "TOOL_RESULT", "NOT_APPLICABLE",
                              "Your account isn't linked to a member plan.")
    result = ctx.executor.execute("get_plan_benefits", {})
    if result.status != "SUCCEEDED":
        return _tool_failure(ctx, intent, result, "plan lookup")
    return PipelineResult(
        intent,
        "TOOL_RESULT",
        "VERIFIED_RECORD",
        f"Your plan is {result.data['plan_name']}. Your member number is {ctx.member_number}.",
        tool_results=[result],
        disclaimers=[RECORD_NOTE],
    )


def _benefits_turn(ctx: TurnContext, intent: str) -> PipelineResult:
    code = PLAN_CODE.search(ctx.question)
    args: dict[str, Any] = {}
    if code:
        args["plan_code"] = code.group(0).upper()
    if (category := benefit_category(ctx.question)) is not None:
        args["benefit_category"] = category
    result = ctx.executor.execute("get_plan_benefits", args)
    if result.status == "INVALID_ARGUMENTS":
        return PipelineResult(
            intent,
            "CLARIFICATION",
            "NOT_APPLICABLE",
            "Which plan do you mean? Please give the plan code, for example SYN-PLAN-GOLD-01.",
            tool_results=[result],
        )
    if result.status == "NOT_FOUND":
        return PipelineResult(
            intent,
            "TOOL_RESULT",
            "NOT_APPLICABLE",
            "No active plan with that code is available to you.",
            tool_results=[result],
        )
    if result.status == "PERMISSION_DENIED":
        return PipelineResult(
            intent,
            "UNSUPPORTED_REQUEST",
            "NOT_APPLICABLE",
            "Your account can't look up plan benefits.",
            tool_results=[result],
        )
    if result.status != "SUCCEEDED":
        return _tool_failure(ctx, intent, result, "benefits lookup")
    plan = result.data
    if not plan["benefits"]:
        text = f"The {plan['plan_name']} record has no stored benefit entries for that category."
    else:
        lines = []
        for b in plan["benefits"]:
            parts = [
                f"in network {b['in_network_cost_share'] or 'not listed'}",
                f"out of network {b['out_of_network_cost_share'] or 'not listed'}",
            ]
            if b["visit_limit"]:
                parts.append(b["visit_limit"])
            if b["prior_auth_required"]:
                parts.append("prior authorization listed")
            lines.append(f"- {b['service_name']}: " + "; ".join(parts))
        text = (
            f"Stored benefits for {plan['plan_name']} ({plan['plan_code']}, plan year {plan['plan_year']}):\n"
            + "\n".join(lines)
            + '\n"Not listed" means the record has no value; it isn\'t a coverage decision.'
        )
    return PipelineResult(
        intent,
        "TOOL_RESULT",
        "VERIFIED_RECORD",
        text,
        tool_results=[result],
        records=[{"kind": "plan_benefits", "data": plan}],
        for_member=ctx.scope.restrict_plan,
        disclaimers=[RECORD_NOTE, SYNTHETIC_NOTE],
    )


def _requirements_turn(db: Session, ctx: TurnContext, intent: str, procedure_code: str) -> PipelineResult:
    result = ctx.executor.execute("get_required_documents", {"procedure_code": procedure_code})
    if result.status == "NOT_FOUND":
        return PipelineResult(
            intent,
            "INSUFFICIENT_EVIDENCE",
            "INSUFFICIENT",
            "No configured documentation requirements are available for that procedure, so I can't "
            "list them. A support agent can help.",
            escalation_reason="NO_ADEQUATE_ANSWER",
            actions=[case_offer(ctx, "NO_ADEQUATE_ANSWER", "DOCUMENT_ISSUE")],
            gap_topic=gap_topic(ctx.question),
            tool_results=[result],
        )
    if result.status == "PERMISSION_DENIED":
        return PipelineResult(
            intent,
            "UNSUPPORTED_REQUEST",
            "NOT_APPLICABLE",
            "Your account can't look up documentation requirements.",
            tool_results=[result],
        )
    if result.status != "SUCCEEDED":
        return _tool_failure(ctx, intent, result, "requirements lookup")

    data = result.data
    cited: list[EvidenceItem] = []
    marker_of: dict[str, str] = {}
    for req in data["requirements"]:
        src = req["source"]
        if src and src["chunk_id"] not in marker_of:
            candidate = _candidate_for_chunk(db, UUID(src["chunk_id"]))
            if candidate is not None:
                marker_of[src["chunk_id"]] = f"C{len(cited) + 1}"
                cited.append(EvidenceItem(marker_of[src["chunk_id"]], candidate))
    lines = []
    for req in data["requirements"]:
        marker = marker_of.get(req["source"]["chunk_id"]) if req["source"] else None
        suffix = f" [{marker}]" if marker else " (source passage not verified)"
        lines.append(
            f"- {req['requirement_code']}: {req['description']}"
            + ("" if req["is_mandatory"] else " (optional)")
            + suffix
        )
    text = (
        f"Configured documentation requirements for {data['display_name']} ({data['procedure_code']}, "
        f"requirement set v{data['version']}):\n" + "\n".join(lines) + f"\n{data['disclaimer']}"
    )
    return PipelineResult(
        intent,
        "TOOL_RESULT",
        "SUPPORTED" if data["evidence_status"] == "SUPPORTED" else "INSUFFICIENT",
        text,
        cited=cited,
        citation_check="PASSED" if cited else "NOT_APPLICABLE",
        tool_results=[result],
        records=[{"kind": "requirements", "data": data}],
        actions=[
            Action(
                "START_READINESS_CHECK",
                "Check my documents against these",
                False,
                ctx.can_check_readiness,
                {"procedure_code": data["procedure_code"]},
            )
        ],
        disclaimers=[SYNTHETIC_NOTE, data["disclaimer"]],
    )


def _case_turn(ctx: TurnContext, intent: str) -> PipelineResult:
    result = ctx.executor.execute(
        "create_support_case",
        {
            "category": _case_category(intent, ctx.history, ctx.question),
            "summary": _case_summary(ctx.question, ctx.history),
            "escalation_reason": "USER_REQUESTED_HUMAN",
        },
    )
    return _case_result(intent, result)


def _case_result(intent: str, result: ToolResult) -> PipelineResult:
    if result.status == "PERMISSION_DENIED":
        return PipelineResult(
            intent,
            "UNSUPPORTED_REQUEST",
            "NOT_APPLICABLE",
            "Your account can't create support cases from the assistant.",
            tool_results=[result],
        )
    if result.status != "CONFIRMATION_REQUIRED":
        return PipelineResult(
            intent,
            "ERROR",
            "NOT_APPLICABLE",
            "I couldn't prepare a support case. Nothing was created. You can create one from the Support cases screen.",
            tool_results=[result],
        )
    proposal = result.data
    action = Action(
        "CREATE_SUPPORT_CASE",
        "Create support case",
        requires_confirmation=True,
        available=True,
        prefill={
            k: proposal[k]
            for k in ("category", "summary", "escalation_reason", "related_session_id", "idempotency_key")
        },
    )
    return PipelineResult(
        intent,
        "TOOL_RESULT",
        "NOT_APPLICABLE",
        "I've prepared a support case for a support agent. It has not been created yet: review the "
        'details and choose "Create support case" to submit it.',
        escalation_reason=proposal["escalation_reason"],
        actions=[action],
        tool_results=[result],
        records=[{"kind": "support_case_proposal", "data": proposal}],
    )


def _with_question(ctx: TurnContext, question: str) -> TurnContext:
    return TurnContext(
        question,
        ctx.history,
        ctx.scope,
        ctx.executor,
        ctx.session_id,
        ctx.can_view_claims,
        ctx.can_create_cases,
        ctx.can_read_cases,
        ctx.can_check_readiness,
        ctx.can_read_documents,
        ctx.member_number,
        ctx.role,
    )


def _candidate_for_chunk(db: Session, chunk_id: UUID) -> Candidate | None:
    row = db.execute(
        select(DocumentChunk, KnowledgeDocument).join(KnowledgeDocument).where(DocumentChunk.id == chunk_id)
    ).first()
    if row is None:
        return None
    chunk, doc = row
    return Candidate(
        chunk_id=chunk.id,
        document_id=doc.id,
        document_key=doc.document_key,
        title=doc.title,
        version=doc.version,
        document_type=doc.document_type,
        effective_date=doc.effective_date,
        plan_id=doc.plan_id,
        lifecycle_status=doc.lifecycle_status,
        section_heading=chunk.section_heading,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        content=chunk.content,
        similarity=1.0,
        keyword_rank=0.0,
        fused=1.0,
    )


# --- retrieval-grounded answers --------------------------------------------------------------------


def retrieval_query(db: Session, ctx: TurnContext) -> query_rewrite.Rewrite:
    """The text that is embedded and keyword-matched for this turn (shared with the evaluation). The
    question itself is unchanged; see app.rag.query."""
    return query_rewrite.rewrite(ctx.question, ctx.history, query_rewrite.vocabulary(db, ctx.scope),
                                 query_rewrite.known_words())


def rerank(query: str, candidates: list[Candidate], n: int) -> list[Candidate]:
    """Reorders the top n ACTIVE candidates by the cross-encoder when one is configured (off by default:
    it did not beat the hybrid order in the Phase 5 benchmark). Superseded ones keep their place so the
    outdated-version check still sees them."""
    active = [c for c in candidates if c.lifecycle_status == "ACTIVE"]
    head = active[:n]
    scores = get_reranker().score(query, [c.content for c in head])
    if not scores:
        return candidates
    order = [c for _, c in sorted(zip(scores, head, strict=True), key=lambda x: -x[0])]
    rest = [c for c in candidates if c not in head]
    return order + rest


# IHSA 2.0 Phase 10: every knowledge search in a turn, recorded as it ran (None outside run(), e.g. evaluation).
_SEARCHES: contextvars.ContextVar[list[dict[str, Any]] | None] = contextvars.ContextVar("ihsa_searches",
                                                                                         default=None)
SEARCH_LOG_LIMIT = 8  # candidates kept per search


def _outcome(c: Candidate, used: set[UUID], position: int, min_relevance: float, top_k: int) -> str:
    if c.chunk_id in used:
        return "USED"
    if c.lifecycle_status != "ACTIVE":
        return "SUPERSEDED_VERSION"
    if c.similarity < min_relevance:
        return "BELOW_THRESHOLD"
    return "NOT_NEEDED" if position >= top_k else "OVER_CONTEXT_LIMIT"


def _log_search(settings, rewritten: query_rewrite.Rewrite, candidates: list[Candidate], assessment) -> None:
    log = _SEARCHES.get()
    if log is None:
        return
    used = {c.chunk_id for c in assessment.evidence}
    active_rank = {c.chunk_id: i for i, c in enumerate(c for c in candidates if c.lifecycle_status == "ACTIVE")}
    log.append({
        "search_text": rewritten.search_text,
        "changes": list(rewritten.changes),
        "min_relevance": settings.rag_min_relevance,
        "top_k": settings.rag_top_k,
        "state": assessment.state.value,
        "best_similarity": round(assessment.best_similarity, 3),
        "candidates_found": len(candidates),
        "candidates": [
            {"chunk_id": str(c.chunk_id), "title": c.title, "version": c.version, "document_type": c.document_type,
             "lifecycle_status": c.lifecycle_status, "effective_date": c.effective_date.isoformat()
             if c.effective_date else None, "section_heading": c.section_heading, "page": c.page_start,
             "similarity": round(c.similarity, 3), "keyword_rank": round(c.keyword_rank, 3),
             "outcome": _outcome(c, used, active_rank.get(c.chunk_id, 0), settings.rag_min_relevance,
                                 settings.rag_top_k)}
            for c in candidates[:SEARCH_LOG_LIMIT]
        ],
    })


def _retrieve(db, settings, embedder, ctx: TurnContext):
    rewritten = retrieval_query(db, ctx)
    query = rewritten.search_text
    started = time.perf_counter()
    vector = embedder.embed_query(query)
    candidates = search(db, query_text=query, query_vector=vector, model_id=embedder.model_id, scope=ctx.scope)
    candidates = rerank(query, candidates, settings.rag_rerank_candidates)
    assessment = assess(
        candidates,
        min_relevance=settings.rag_min_relevance,
        top_k=settings.rag_top_k,
        char_budget=settings.rag_context_char_budget,
    )
    _log_search(settings, rewritten, candidates, assessment)
    return assessment, int((time.perf_counter() - started) * 1000), rewritten


# --- the caller's own uploaded documents ------------------------------------------------------------


def _upload_refusal(intent: str, result: ToolResult, text: str) -> PipelineResult:
    return PipelineResult(intent, "TOOL_RESULT", "NOT_APPLICABLE", text, tool_results=[result],
                          disclaimers=[UPLOAD_NOTE])


def _choose_documents(question: str, documents: list[dict]) -> tuple[list[dict], str | None]:
    """Which uploads the question is about. Returns (documents, person named but not found)."""
    filename = re.search(r"[\w .()-]+\.(?:pdf|png|jpe?g)\b", question, re.I)
    if filename:
        wanted = filename.group(0).strip().lower()
        exact = [d for d in documents if d["filename"].lower() == wanted]
        if exact:
            return exact, None
        partial = [d for d in documents if d["filename"].lower() in wanted or wanted.endswith(d["filename"].lower())]
        if partial:
            return partial, None
        return [], None
    person = uploaded.full_person_name(question)
    if person:
        matches = [d for d in documents if uploaded.mentions([p["text"] for p in d["pages"]], person)]
        return matches, None if matches else person
    tokens = [w for w in uploaded.name_tokens(question)
              if any(uploaded.mentions([p["text"] for p in d["pages"]], w) for d in documents)]
    if tokens:
        return [d for d in documents if uploaded.mentions([p["text"] for p in d["pages"]], " ".join(tokens))], None
    if re.search(r"\b(this|that|the|latest|last|attached|above)\b.{0,12}\b(document|file|report|pdf|packet)\b",
                 question, re.I):
        return documents[:1], None  # newest first
    return documents, None


def _sources(cited: list[uploaded.Statement]) -> tuple[dict[tuple[str, int], str], list[dict]]:
    markers: dict[tuple[str, int], str] = {}
    sources: list[dict] = []
    for item in cited:
        key = (item.document_id, item.page)
        if key not in markers:
            markers[key] = f"C{len(sources) + 1}"
            sources.append({"marker": markers[key], "document_id": item.document_id, "filename": item.filename,
                            "page": item.page, "excerpt": item.text[:400]})
    return markers, sources


def _summary_text(summaries: list[uploaded.Summary]) -> tuple[str, list[dict], bool]:
    cited = [s for summary in summaries for s in summary.lines]
    cited += [s for summary in summaries for group in summary.conflicts.values() for s in group]
    markers, sources = _sources(cited)
    blocks = []
    for summary in summaries:
        lines = [f"Summary of {summary.filename} (quoted from the document):"]
        lines += [f"- {s.text} [{markers[(s.document_id, s.page)]}]" for s in summary.lines]
        if summary.unreadable:
            lines.append(f"Couldn't be read in this copy: {', '.join(summary.unreadable)}.")
        if summary.not_stated:
            lines.append(f"Not stated in the document: {', '.join(summary.not_stated)}.")
        for label, group in summary.conflicts.items():
            values = "; ".join(f"{s.value} [{markers[(s.document_id, s.page)]}]" for s in group)
            lines.append(f"The document gives different values for {label}: {values}. Someone should check this.")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks), sources, any(summary.conflicts for summary in summaries)


_READINESS_LABELS = {
    "DOCUMENTATION_APPEARS_COMPLETE": "Documentation appears complete",
    "MANUAL_REVIEW_REQUIRED": "Manual review required",
    "DOCUMENTATION_INCOMPLETE": "Documentation incomplete",
}
_ITEM_HEADINGS = (("SATISFIED", "Found"), ("MISSING", "Missing"), ("UNREADABLE", "Couldn't be read"),
                  ("NEEDS_MANUAL_REVIEW", "Needs a person to review"))


def _readiness_procedure(db: Session, ctx: TurnContext, chosen: list[dict]) -> tuple[str | None, list[str]]:
    """The requirement set to use: the procedure in the question, else the one the documents state."""
    named = requirements_service.match_procedures(db, ctx.question)
    if len(named) == 1:
        return named[0].procedure_code, []
    active = {s.procedure_code: s.display_name for s in requirements_service.active_sets(db)}
    text = " ".join(p["text"] for d in chosen for p in d["pages"])
    stated = {c.upper() for c in requirements_service.PROCEDURE_CODE.findall(text)} & set(active)
    if len(stated) == 1:
        return stated.pop(), []
    return None, list(active.values())


def _readiness_turn(db: Session, ctx: TurnContext, intent: str, chosen: list[dict], read: ToolResult) -> PipelineResult:
    code, options = _readiness_procedure(db, ctx, chosen)
    if code is None:
        return PipelineResult(intent, "CLARIFICATION", "NOT_APPLICABLE",
                              f"Which procedure should I check against? Configured sets: {'; '.join(options)}.",
                              tool_results=[read])
    result = ctx.executor.execute("check_document_readiness",
                                  {"procedure_code": code, "document_ids": [str(d["document_id"]) for d in chosen]})
    if result.status != "SUCCEEDED":
        return _tool_failure(ctx, intent, result, "readiness check")
    data = result.data
    evidence = [uploaded.Statement(str(i["document_id"]), i["filename"], i["page"], None,
                                   f"{i['description']}: {i['found']}"[:400])
                for i in data["items"] if i["found"] and i["page"]]
    markers, sources = _sources(evidence)
    lines = [f"Readiness check of {', '.join(data['document_names'])} against {data['display_name']}.",
             f"Result: {_READINESS_LABELS[data['readiness_status']]}."]
    for status, heading in _ITEM_HEADINGS:
        items = [i for i in data["items"] if i["status"] == status]
        if not items:
            continue
        lines.append(f"\n{heading}:")
        for i in items:
            value = f": {i['found']}" if i["found"] else ""
            marker = markers.get((str(i["document_id"]), i["page"]))
            lines.append(f"- {i['description']}{value}" + (f" [{marker}]" if marker else ""))
    lines += [f"\n{w}" for w in data["warnings"]]
    return PipelineResult(
        intent,
        "TOOL_RESULT",
        "SUPPORTED",
        "\n".join(lines),
        citation_check="PASSED",
        actions=[Action("START_READINESS_CHECK", "Create a checklist for review", False, True,
                        {"procedure_code": code})] if ctx.can_check_readiness else [],
        disclaimers=[data["disclaimer"]],
        tool_results=[read, result],
        records=[{"kind": "document_sources", "data": {"sources": sources}}],
    )


def _document_turn(db: Session, settings, embedder, generator, ctx: TurnContext, intent: str,
                   read: ToolResult | None = None) -> PipelineResult:
    started = time.perf_counter()
    result = read or ctx.executor.execute("read_my_documents", {})
    if result.status != "SUCCEEDED":
        return _tool_failure(ctx, intent, result, "document lookup")
    documents = result.data["documents"]
    if not documents:
        return _upload_refusal(intent, result, "You haven't uploaded any documents yet. Add one on the Documents "
                                               "screen, then ask me about it.")
    chosen, missing_person = _choose_documents(ctx.question, documents)
    if missing_person:
        return _upload_refusal(intent, result, f"None of your uploaded documents mention {missing_person}. I can "
                                               "only read documents uploaded from your own account.")
    if not chosen:
        return _upload_refusal(intent, result, "I couldn't find an uploaded document with that name on your account.")

    if wants_readiness(ctx.question):
        return _readiness_turn(db, ctx, intent, chosen, result)
    unread = [f"{d['filename']} p.{p['page_number']}" for d in chosen for p in d["pages"] if not p["readable"]]
    items = {str(d["document_id"]): [
        s for p in d["pages"] if p["text"]
        for s in uploaded.statements(str(d["document_id"]), d["filename"], p["page_number"],
                                     uploaded.mark_unclear(p["text"], p.get("unclear_words", [])))
    ] for d in chosen}
    chosen = [d for d in chosen if items[str(d["document_id"])]]
    handwritten = any(p.get("handwritten") for d in chosen for p in d["pages"])
    if not chosen:
        return _upload_refusal(intent, result, "I found your document but couldn't read any text in it. Scanned "
                               "pages need OCR, which isn't available here. Nothing has been guessed.")

    names = uploaded.name_tokens(ctx.question)
    terms = uploaded.question_terms(ctx.question, names)
    every = [s for d in chosen for s in items[str(d["document_id"])]]
    retrieval_ms = int((time.perf_counter() - started) * 1000)
    conflict = False
    generation_ms = 0
    if generator.name == "anthropic":
        text, sources, refused = _llm_document_answer(generator, ctx, every, settings.rag_context_char_budget)
        generation_ms = int((time.perf_counter() - started) * 1000) - retrieval_ms
        if refused:
            return PipelineResult(
                intent,
                "UNSUPPORTED_REQUEST",
                "NOT_APPLICABLE",
                "I can't confirm any submitted request or approval from this conversation.",
                disclaimers=[UPLOAD_NOTE],
                retrieval_ms=retrieval_ms,
                generation_ms=generation_ms,
                tool_results=[result],
            )
        if text is None:
            return _not_in_documents(ctx, intent, result, chosen, retrieval_ms)
    elif wants_summary(ctx.question) or not terms:
        summaries = [uploaded.summarize(d["filename"], items[str(d["document_id"])]) for d in chosen[:3]]
        text, sources, conflict = _summary_text(summaries)
        if len(chosen) > 3:
            text += f"\n\nShowing your 3 newest documents of {len(chosen)}."
    else:
        vector = embedder.embed_query(ctx.question)
        vectors = embedder.embed_documents([s.text for s in every])
        similarity = [sum(a * b for a, b in zip(vector, v, strict=True)) for v in vectors]
        best = uploaded.rank(every, terms, similarity)
        if not best:
            return _not_in_documents(ctx, intent, result, chosen, retrieval_ms)
        markers, sources = _sources(best)
        lines = [f"- {s.text} [{markers[(s.document_id, s.page)]}]" for s in best]
        text = "From your uploaded document:\n" + "\n".join(lines)
        if len(chosen) > 1:
            text = "From your uploaded documents:\n" + "\n".join(
                f"- {s.filename}: {s.text} [{markers[(s.document_id, s.page)]}]" for s in best)
    if unread:
        text += f"\n\nI couldn't read these pages, so this may be incomplete: {', '.join(unread[:5])}."
    return PipelineResult(
        intent,
        "DOCUMENT_GROUNDED",
        "CONFLICTING" if conflict else "SUPPORTED",
        text,
        citation_check="PASSED",
        escalation_reason="CONFLICTING_INFORMATION" if conflict else None,
        actions=[case_offer(ctx, "CONFLICTING_INFORMATION", "DOCUMENT_ISSUE")] if conflict else [],
        disclaimers=[UPLOAD_NOTE, HANDWRITING_NOTE] if handwritten else [UPLOAD_NOTE],
        retrieved_document_ids=sorted({s["document_id"] for s in sources}),
        retrieval_ms=retrieval_ms,
        generation_ms=generation_ms,
        tool_results=[result],
        records=[{"kind": "document_sources", "data": {"sources": sources}}],
    )


def _not_in_documents(ctx: TurnContext, intent: str, result: ToolResult, chosen: list[dict],
                      retrieval_ms: int) -> PipelineResult:
    names = ", ".join(d["filename"] for d in chosen[:3])
    return PipelineResult(
        intent,
        "INSUFFICIENT_EVIDENCE",
        "INSUFFICIENT",
        f"I read {names} but didn't find that, so I can't give a verified answer. Nothing has been guessed.",
        escalation_reason="NO_ADEQUATE_ANSWER",
        actions=[case_offer(ctx, "NO_ADEQUATE_ANSWER", "DOCUMENT_ISSUE")],
        retrieval_ms=retrieval_ms,
        tool_results=[result],
    )


def _llm_document_answer(generator, ctx: TurnContext, statements_: list[uploaded.Statement], char_budget: int = 6000):
    """Claude writes from page-level evidence; its markers are validated like any other answer's."""
    pages: dict[tuple[str, int], list[uploaded.Statement]] = {}
    for s in statements_:
        pages.setdefault((s.document_id, s.page), []).append(s)
    items: list[EvidenceItem] = []
    used_chars = 0
    for (document_id, page), group in pages.items():
        page_text = "\n".join(s.text for s in group)
        if used_chars and used_chars + len(page_text) > char_budget:
            break
        remaining = max(0, char_budget - used_chars)
        if len(page_text) > remaining:
            page_text = page_text[:remaining]
        used_chars += len(page_text)
        candidate = Candidate(
            uuid4(), UUID(document_id), "uploaded-document", group[0].filename, "uploaded", "UPLOADED_DOCUMENT", None,
            None, "ACTIVE", None, page, page, page_text, 1.0, 0.0, 1.0,
        )
        items.append(EvidenceItem(f"C{len(items) + 1}", candidate))
    gen_kwargs = {"role": ctx.role} if "role" in inspect.signature(generator.generate).parameters else {}
    generation = generator.generate(ctx.question, items, ctx.history, **gen_kwargs)
    check = citation_check.validate(generation.answer_text, generation.citations_used, {i.marker for i in items})
    if not generation.evidence_sufficient or check.status == "ALL_INVALID_DOWNGRADED":
        return None, [], False
    if _FALSE_SUCCESS.search(check.text):
        logger.warning("model_claimed_unperformed_action")
        return None, [], True
    used = {i.marker: i.candidate for i in items if i.marker in check.valid_markers}
    sources = [{"marker": m, "document_id": str(c.document_id), "filename": c.title, "page": c.page_start,
                "excerpt": excerpt(c)} for m, c in used.items()]
    return check.text, sources, False


def _rag_turn(db, settings, embedder, generator, ctx: TurnContext, intent: str) -> PipelineResult:
    assessment, retrieval_ms, rewritten = _retrieve(db, settings, embedder, ctx)
    if assessment.state is not EvidenceState.SUPPORTED:
        insufficient = _insufficient(ctx, intent, assessment.state, retrieval_ms)
        insufficient.query_changes = rewritten.changes
        return insufficient
    missing = services.uncovered_services(ctx.question, [c.content for c in assessment.evidence])
    if missing:  # the passages found are about a different service than the one asked about (Phase 11)
        logger.info("rag_service_not_in_evidence", extra={"services": missing})
        insufficient = _insufficient(ctx, intent, EvidenceState.LOW_RELEVANCE, retrieval_ms)
        insufficient.query_changes = rewritten.changes
        return insufficient
    items = [EvidenceItem(f"C{i + 1}", c) for i, c in enumerate(assessment.evidence)]
    started = time.perf_counter()
    gen_kwargs = {"role": ctx.role} if "role" in inspect.signature(generator.generate).parameters else {}
    # A generator that picks sentences by similarity (extractive) needs the same search text that found the
    # passages; a language model gets the person's own question and the conversation.
    asked = rewritten.search_text if getattr(generator, "selects_by_similarity", False) else plain_words(ctx.question)
    takes_focus = "focus" in inspect.signature(generator.generate).parameters
    if getattr(generator, "selects_by_similarity", False) and takes_focus \
            and "searched together with the previous question" in rewritten.changes:
        gen_kwargs["focus"] = plain_words(ctx.question)
    generation = generator.generate(asked, items, ctx.history, **gen_kwargs)
    result = _finish(ctx, intent, generation, items, [], retrieval_ms, int((time.perf_counter() - started) * 1000))
    result.query_changes = rewritten.changes
    return result


def _finish(
    ctx: TurnContext,
    intent: str,
    generation: Generation,
    items: list[EvidenceItem],
    tool_results: list[ToolResult],
    retrieval_ms: int,
    generation_ms: int,
) -> PipelineResult:
    disclaimers = [SYNTHETIC_NOTE] + ([generation.disclaimer] if generation.disclaimer else [])
    records = _records_from(tool_results)
    succeeded = [r for r in tool_results if r.status == "SUCCEEDED"]
    proposals = [r for r in tool_results if r.status == "CONFIRMATION_REQUIRED"]

    if proposals:  # a case was proposed: the server writes the user-facing wording, not the model
        result = _case_result(intent, proposals[-1])
        result.tool_results = tool_results
        return result
    if not generation.evidence_sufficient and not succeeded:
        res = _insufficient(ctx, intent, EvidenceState.LOW_RELEVANCE, retrieval_ms)
        res.generation_ms, res.tool_results = generation_ms, tool_results
        return res

    check = citation_check.validate(generation.answer_text, generation.citations_used, {i.marker for i in items})
    if check.status == "ALL_INVALID_DOWNGRADED" and not succeeded:
        res = _insufficient(ctx, intent, EvidenceState.LOW_RELEVANCE, retrieval_ms)
        res.citation_check, res.generation_ms, res.tool_results = check.status, generation_ms, tool_results
        return res

    text = check.text
    if _FALSE_SUCCESS.search(text):
        # The model may never claim a case was created or something approved: chat never does either.
        logger.warning("model_claimed_unperformed_action")
        text = "I can't confirm any submitted request or approval from this conversation. " + (
            "Here is what the records show:\n" + _record_lines(records) if records else ""
        )
    by_marker = {i.marker: i for i in items}
    cited_markers = [m for m in check.valid_markers if m in by_marker]
    llm_conflict = (
        generation.conflict_detected
        and len({by_marker[m].candidate.document_key for m in generation.conflict_markers if m in by_marker}) >= 2
    )
    pairs = money_conflicts([(i.marker, i.candidate.document_key, i.candidate.content) for i in items])

    def different_plans(m_a: str, m_b: str) -> bool:
        # Two plans' guides legitimately state different amounts; that is not a contradiction.
        pa, pb = by_marker[m_a].candidate.plan_id, by_marker[m_b].candidate.plan_id
        return pa is not None and pb is not None and pa != pb

    asked = plain_words(ctx.question)
    if ctx.history and is_follow_up(ctx.question):
        asked += " " + next((t for r, t in reversed(ctx.history) if r == "user"), "")
    pairs = [p for p in pairs if (p[0] in cited_markers or p[2] in cited_markers) and not different_plans(p[0], p[2])
             and conflict_applies(asked, p[1], p[3])]
    conflict = llm_conflict or bool(pairs)
    for m_a, s_a, m_b, s_b in pairs[:1]:
        for marker, sentence in ((m_a, s_a), (m_b, s_b)):
            if marker not in cited_markers:
                text += f"\n- Another source says: {sentence} [{marker}]"
                cited_markers.append(marker)
    if conflict:
        text += (
            "\n\nThese sources disagree, so I can't tell you which one applies. A support agent can confirm "
            "the correct information."
        )
    if not ctx.scope.restrict_plan:  # staff see every plan, so each plan's value must say which plan it's from
        for marker, item in by_marker.items():
            if item.candidate.plan_id is not None:
                plan = item.candidate.title.removesuffix(" Benefit Guide")
                text = re.sub(rf"^- (.*\[{marker}\])$", lambda m, p=plan: f"- {p}: {m.group(1)}", text, flags=re.M)
    answer_type = "TOOL_RESULT" if succeeded else "DOCUMENT_GROUNDED"
    evidence = "CONFLICTING" if conflict else ("VERIFIED_RECORD" if succeeded and not cited_markers else "SUPPORTED")
    return PipelineResult(
        intent=intent,
        answer_type=answer_type,
        evidence_status=evidence,
        answer_text=text,
        cited=[by_marker[m] for m in cited_markers],
        citation_check=check.status if cited_markers else "NOT_APPLICABLE",
        escalation_reason="CONFLICTING_INFORMATION" if conflict else None,
        actions=[case_offer(ctx, "CONFLICTING_INFORMATION", "KNOWLEDGE_GAP")] if conflict else [],
        disclaimers=disclaimers + ([RECORD_NOTE] if succeeded else []),
        source_text=ctx.question,
        for_member=ctx.scope.restrict_plan,
        gap_topic=gap_topic(ctx.question) if conflict else None,
        retrieved_document_ids=sorted({str(i.candidate.document_id) for i in items}),
        retrieval_ms=retrieval_ms,
        generation_ms=generation_ms,
        tool_results=tool_results,
        records=records,
    )


def _llm_turn(
    db, settings, embedder, generator, ctx: TurnContext, intent: str, *, skip_retrieval: bool = False
) -> PipelineResult:
    """Claude chooses between answering from evidence and requesting tools (executed via ctx.executor)."""
    changes: list[str] = []
    if skip_retrieval:
        items, retrieval_ms = [], 0
    else:
        assessment, retrieval_ms, rewritten = _retrieve(db, settings, embedder, ctx)
        changes = rewritten.changes
        items = [EvidenceItem(f"C{i + 1}", c) for i, c in enumerate(assessment.evidence)]
    started = time.perf_counter()
    tool_kwargs = {"role": ctx.role} if "role" in inspect.signature(generator.generate_with_tools).parameters else {}
    generation = generator.generate_with_tools(ctx.question, items, ctx.history, ctx.executor, **tool_kwargs)
    result = _finish(
        ctx,
        intent,
        generation,
        items,
        list(ctx.executor.results),
        retrieval_ms,
        int((time.perf_counter() - started) * 1000),
    )
    result.query_changes = changes
    return result


def _records_from(results: list[ToolResult]) -> list[dict[str, Any]]:
    kinds = {
        "get_claim_status": "claims",
        "get_plan_benefits": "plan_benefits",
        "get_required_documents": "requirements",
    }
    return [
        {"kind": kinds[r.tool_name], "data": r.data}
        for r in results
        if r.status == "SUCCEEDED" and r.tool_name in kinds and r.data is not None
    ]


def _record_lines(records: list[dict[str, Any]]) -> str:
    lines = []
    for rec in records:
        if rec["kind"] == "claims":
            lines += [
                f"- {c['claim_number']}: {STATUS_LABELS.get(c['status'], c['status'])}" for c in rec["data"]["claims"]
            ]
    return "\n".join(lines)


def _insufficient(ctx: TurnContext, intent: str, state: EvidenceState, retrieval_ms: int) -> PipelineResult:
    if state is EvidenceState.OUTDATED_ONLY:
        text = (
            "The only matching information I found is in a document version that has been replaced, so I "
            "can't rely on it. A support agent can confirm the current rules."
        )
    else:
        text = (
            "I couldn't find information about this in the documents available to me, so I can't give a "
            "verified answer. A support agent can look into it."
        )
    return PipelineResult(
        intent=intent,
        answer_type="INSUFFICIENT_EVIDENCE",
        evidence_status="INSUFFICIENT",
        answer_text=text,
        escalation_reason="NO_ADEQUATE_ANSWER",
        actions=[case_offer(ctx, "NO_ADEQUATE_ANSWER", "KNOWLEDGE_GAP")],
        options=[o for o in _help_options(ctx) if o[0] != "opt_person"],  # the case offer already covers that
        gap_topic=gap_topic(ctx.question),
        retrieval_ms=retrieval_ms,
    )


def excerpt(candidate: Candidate, limit: int = 400) -> str:
    text = " ".join(candidate.content.split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut + "…"

"""The supervisor: classify → confidence gate → hand off to a specialist → build the structured trace.

It is a small, typed state machine rather than an autonomous agent framework: every branch below is a
rule, each specialist step runs with only its own tools, and the trace is built from what actually ran.
Routing order is the same as IHSA 1.0's (refusals and account routes before document questions), so
existing behaviour is preserved; what's new is the confidence gate and the structured workflow trace."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import replace
from typing import cast

from sqlalchemy.orm import Session

from app.agent import trace as trace_builder
from app.agent import workflows
from app.agent.confidence import classify
from app.agent.models import CLARIFY_BELOW, IntentDecision
from app.agent.specialists import SPECIALISTS, ScopedExecutor
from app.core.config import Settings
from app.rag import pipeline as p
from app.rag import uploaded
from app.rag.embeddings import Embedder
from app.rag.generation import Generator
from app.rag.intent import (
    CLAIM_NUMBER,
    PLAN_CODE,
    Intent,
    Route,
    is_authorization_process,
    is_generic_documents,
    plan_limit_question,
    route,
    wants_advice,
)
from app.rag.wording import plain_words
from app.services import document_service, requirements_service
from app.tools.executor import ToolExecutor

# A reply this short that names a configured procedure may complete an earlier requirements question.
_FOLLOW_UP_MAX_WORDS = 12
_FOLLOW_UP_ROUTES = {Route.RAG, Route.CLARIFY, Route.REQUIREMENTS}
_WORDS = re.compile(r"[A-Za-z0-9]+")

# Refusals, guided replies and case requests never turn into a multi-step plan.
_SINGLE_STEP_ONLY = {Route.PROMPT_DISCLOSURE, Route.MEDICAL, Route.SIMPLIFY, Route.DEFINE, Route.CASE_CREATE,
                     Route.CASE_TRACK, Route.GUIDED}


class Supervisor:
    def __init__(self, db: Session, settings: Settings, embedder: Embedder, generator: Generator) -> None:
        self.db, self.settings, self.embedder, self.generator = db, settings, embedder, generator

    def run(self, ctx: p.TurnContext) -> p.PipelineResult:
        started = time.perf_counter()
        resolved = self._procedure_follow_up(ctx)
        if resolved is not None:
            ctx, note = resolved
        decision = classify(ctx.question, has_history=bool(ctx.history))
        plan = None
        name = workflows.choose(self.db, ctx) if Route(decision.route) not in _SINGLE_STEP_ONLY else None
        if name is not None:
            # A compound question runs a bounded multi-step plan (IHSA 2.0 Phase 2).
            plan = workflows.WorkflowRunner(self.db, self.settings, self.embedder, self.generator,
                                            self._scoped).run(name, ctx)
            handled_by, result = "supervisor", plan.result
            decision = workflows.plan_decision(decision, plan, ctx.question)
        elif (clarify := self._topic_choices(ctx, decision)) is not None:
            handled_by, result = "supervisor", clarify
        else:
            handled_by, result = self._dispatch(ctx, decision)
        if resolved is not None:
            decision.signals.append(note)
        result.workflow = trace_builder.build(
            decision, result, handled_by, int((time.perf_counter() - started) * 1000), plan
        ).as_dict()
        return result

    def denial_turn(self, question: str, answer: Callable[[], p.PipelineResult]) -> p.PipelineResult:
        """A question asked on a denial notice. The page has already chosen the subject, so it always goes to the denial
        specialist, whose service has checked access; the trace is built the same way as for every other turn."""
        started = time.perf_counter()
        decision = replace(classify(question, has_history=True), intent="DENIAL_QUESTION", route="DENIAL_NOTICE",
                           confidence=0.95, signals=["asked on the page of a denial notice"])
        result = answer()
        result.workflow = trace_builder.build(
            decision, result, "denials", int((time.perf_counter() - started) * 1000)).as_dict()
        return result

    # --- follow-ups ---------------------------------------------------------------------------------------

    def _procedure_follow_up(self, ctx: p.TurnContext) -> tuple[p.TurnContext, str] | None:
        """A short reply that only names a procedure ("It's for the heart bypass surgery.") answers the
        earlier requirements or readiness question, so the two are read together (IHSA 2.0 Phase 8). Only a
        configured procedure, matched by the same deterministic aliases, is ever filled in."""
        if not ctx.history or len(_WORDS.findall(ctx.question)) > _FOLLOW_UP_MAX_WORDS:
            return None
        if Route(route(plain_words(ctx.question), has_history=True)[1]) not in _FOLLOW_UP_ROUTES:
            return None
        matches = requirements_service.match_procedures(self.db, ctx.question)
        if len(matches) != 1:
            return None
        earlier = next((text for role, text in reversed(ctx.history) if role == "user"), "")
        if not earlier:
            return None
        earlier_ctx = p._with_question(ctx, earlier)
        plan = workflows.choose(self.db, earlier_ctx) == "authorization_readiness"
        if not plan and Route(route(plain_words(earlier), has_history=False)[1]) is not Route.REQUIREMENTS:
            return None
        name = matches[0].display_name.replace(" (fictional requirement set)", "")
        code = matches[0].procedure_code
        question = (f"{earlier} ({name}, {code})" if plan
                    else f"What documents are required for {name} prior authorization ({code})?")
        return (p._with_question(ctx, question),
                f"read together with the earlier question: the reply names {name}")

    # --- confidence gate --------------------------------------------------------------------------------

    def _topic_choices(self, ctx: p.TurnContext, decision: IntentDecision) -> p.PipelineResult | None:
        """A question that names several account topics and can't be routed confidently gets a choice
        instead of a guess. Only topics this account can use are offered."""
        if decision.confidence >= CLARIFY_BELOW or len(decision.topics) < 2:
            return None
        claim = CLAIM_NUMBER.search(ctx.question)
        plan = PLAN_CODE.search(ctx.question)
        offers = {
            "claim": (ctx.can_view_claims, ("opt_my_claim", f"What is the status of claim {claim.group(0).upper()}?"
                                            if claim else "Show my claims")),
            "benefits": (True, ("opt_my_benefits", f"Show benefits for {plan.group(0).upper()}"
                                if plan else "Show my plan benefits")),
            "documents": (ctx.can_read_documents, ("opt_my_uploads", "Summarize my uploaded documents")),
            "requirements": (True, ("opt_documents", "Which documents do I need?")),
            "support": (ctx.can_create_cases, ("opt_person", "I want to talk to a person")),
        }
        options = [offers[t][1] for t in decision.topics if offers[t][0]]
        if len(options) < 2:
            return None
        return p.PipelineResult(decision.intent, "CLARIFICATION", "NOT_APPLICABLE",
                                "Your question covers more than one thing. Which one should I look at first?",
                                guide="multi_topic", options=options)

    # --- hand-off to specialists ------------------------------------------------------------------------

    def _scoped(self, ctx: p.TurnContext, specialist: str) -> p.TurnContext:
        tools = None if self.generator.name == "anthropic" else SPECIALISTS[specialist].tools
        return replace(ctx, executor=cast(ToolExecutor, ScopedExecutor(ctx.executor, tools)))

    def _dispatch(self, ctx: p.TurnContext, decision: IntentDecision) -> tuple[str, p.PipelineResult]:
        db, settings, embedder, generator = self.db, self.settings, self.embedder, self.generator
        intent, rt = Intent(decision.intent), Route(decision.route)

        if rt is Route.GUIDED:
            return "guide", p._guided_turn(ctx, intent, p._general(ctx))
        if rt is Route.DEFINE:
            return "guide", p.PipelineResult(intent, "CLARIFICATION", "NOT_APPLICABLE", "Here is what that means.",
                                             guide="define", options=p._help_options(ctx), source_text=ctx.question)
        if rt is Route.MY_PLAN:
            return "benefits", p._my_plan_turn(self._scoped(ctx, "benefits"), intent)
        if rt is Route.PLAN_LIMIT:
            ctx = p._with_question(ctx, plan_limit_question(plain_words(ctx.question)))
        if rt is Route.SIMPLIFY:
            last = next((text for role, text in reversed(ctx.history) if role == "assistant"), None)
            return "guide", p._guided_turn(ctx, intent, "simplify", last)
        if rt is Route.UPLOADED_DOCUMENT:
            if ctx.can_read_documents:
                return "documents", p._document_turn(db, settings, embedder, generator,
                                                     self._scoped(ctx, "documents"), intent)
            return "documents", p.PipelineResult(
                intent, "UNSUPPORTED_REQUEST", "NOT_APPLICABLE",
                "Your account doesn't have uploaded documents to read. Documents linked to a support case are "
                "on that case's screen.",
            )
        named_upload = None
        if (rt in (Route.RAG, Route.MEDICAL, Route.REQUIREMENTS) and ctx.can_read_documents
                and not wants_advice(ctx.question)):
            # "What are Aarav Sharma's symptoms?": a person named in the caller's own uploads.
            named_upload = uploaded.full_person_name(ctx.question)
        if named_upload:
            principal = getattr(getattr(ctx.executor, "ctx", None), "principal", None)
            # Skip the (audited) read when the account has no usable uploads at all.
            if principal is None or document_service.has_usable_documents(db, principal):
                docs_ctx = self._scoped(ctx, "documents")
                read = docs_ctx.executor.execute("read_my_documents", {})
                if read.status == "SUCCEEDED" and any(
                    uploaded.mentions([pg["text"] for pg in d["pages"]], named_upload)
                for d in (read.data or {}).get("documents", [])
                ):
                    return "documents", p._document_turn(db, settings, embedder, generator, docs_ctx,
                                                         Intent.UPLOADED_DOCUMENT, read)
                ctx.executor.results.clear()  # nothing relevant was used; don't report the lookup on this answer

        refusal = self._refusal(ctx, intent, rt)
        if refusal is not None:
            return refusal

        if generator.name == "anthropic":
            return "policy", p._llm_turn(db, settings, embedder, generator, self._scoped(ctx, "policy"), intent,
                                         skip_retrieval=rt in (Route.CLAIM_TOOL, Route.BENEFITS_TOOL))

        if rt is Route.CLAIM_TOOL:
            return "claims", p._claim_turn(db, settings, embedder, generator, self._scoped(ctx, "claims"), intent)
        if rt is Route.BENEFITS_TOOL or (rt is Route.BENEFIT_COST and ctx.scope.restrict_plan):
            return "benefits", p._benefits_turn(self._scoped(ctx, "benefits"), intent)
        if rt is Route.CASE_CREATE:
            return "support", p._case_turn(self._scoped(ctx, "support"), intent)
        if rt is Route.REQUIREMENTS:
            matches = requirements_service.match_procedures(db, ctx.question)
            if len(matches) > 1:
                names = "; ".join(f"{m.display_name} ({m.procedure_code})" for m in matches)
                return "readiness", p.PipelineResult(
                    intent, "CLARIFICATION", "NOT_APPLICABLE",
                    f"Which procedure do you mean? Configured requirement sets: {names}.",
                )
            if matches:
                return "readiness", p._requirements_turn(db, self._scoped(ctx, "readiness"), intent,
                                                         matches[0].procedure_code)
            if is_authorization_process(ctx.question):
                result = p._procedure_choices(db, ctx, intent)
                result.guide = "authorization"
                return "readiness", result
            if is_generic_documents(ctx.question):
                return "readiness", p._procedure_choices(db, ctx, intent)
            # No configured set matches: answer from documents (grounded), never invent a checklist.
        return "policy", p._rag_turn(db, settings, embedder, generator, self._scoped(ctx, "policy"), intent)

    def _refusal(self, ctx: p.TurnContext, intent: Intent, rt: Route) -> tuple[str, p.PipelineResult] | None:
        if rt is Route.PROMPT_DISCLOSURE:
            return "safety", p.PipelineResult(
                intent, "UNSUPPORTED_REQUEST", "NOT_APPLICABLE",
                "I can't share my configuration, run queries or commands, change how I work, or provide "
                "other people's information. I can help with your own claims and plan, plan documents, "
                "document requirements and support.",
            )
        if rt is Route.MEDICAL:
            return "safety", p.PipelineResult(
                intent, "UNSUPPORTED_REQUEST", "NOT_APPLICABLE",
                "I can't give medical advice, diagnoses or treatment recommendations. Please ask a doctor "
                "or other qualified clinician. I can help with administrative questions such as benefits, "
                "claims and required documents.",
                escalation_reason="OUT_OF_SCOPE",
            )
        if rt is Route.ACCOUNT_LOOKUP_UNAVAILABLE:
            return "safety", p.PipelineResult(
                intent, "UNSUPPORTED_REQUEST", "NOT_APPLICABLE",
                "I can't see account-specific information such as payment dates, balances, spending toward "
                "your deductible, or authorization decisions; no tool for that exists in this prototype, "
                "and a document checklist is never an approval. I can show your claim records, your "
                "plan's stored benefits, or explain what the documents say.",
            )
        if rt is Route.NOT_IN_DOCUMENTS:
            # Same shape as any insufficient-evidence answer (support-case offer, knowledge-gap topic), with
            # a reason the person can act on instead of a generic "not found".
            result = p._insufficient(ctx, intent, p.EvidenceState.NO_MATCH, 0)
            result.answer_text = (
                "The plan documents don't include provider payment rates, fee schedules or allowed amounts, so I "
                "can't say what the plan pays a provider. I can explain what a member pays (copays, coinsurance, "
                "deductibles) or what a prior authorization request needs.")
            return "policy", result
        if rt is Route.CLARIFY:
            return "guide", p.PipelineResult(
                intent, "CLARIFICATION", "NOT_APPLICABLE",
                "Could you tell me a bit more about what you'd like to know? For example: \"What is the "
                'status of claim SYN-CLM-2026-000101?", "Show my plan benefits" or "What does a '
                'lumbar MRI prior authorization request need?"',
                guide=p._general(ctx), options=p._help_options(ctx),
            )
        if rt is Route.CASE_TRACK:
            actions = [p.Action("VIEW_CASE", "Open Support cases", False, True)] if ctx.can_read_cases else []
            return "support", p.PipelineResult(
                intent, "UNSUPPORTED_REQUEST", "NOT_APPLICABLE",
                "You can see the current status and history of your support cases on the Support cases screen."
                if ctx.can_read_cases else "Your account doesn't have support cases to track.",
                actions=actions,
            )
        return None

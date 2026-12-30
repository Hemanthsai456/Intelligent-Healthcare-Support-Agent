"""Builds the structured workflow trace from what actually ran in a turn.

Steps come from the executed tool results (in order) and from the cited knowledge passages, never from
model text, so the trace can't claim work that didn't happen. Missing information and next steps are read
from verified records (claim statuses, readiness items) and from the evidence state."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.agent.models import AgentTrace, IntentDecision, StepStatus, StepTrace, level
from app.agent.specialists import TOOL_OWNER

if TYPE_CHECKING:
    from app.agent.workflows import PlanOutcome
    from app.rag.pipeline import PipelineResult

_TOOL_ACTION = {
    "get_claim_status": "Looked up claim records",
    "get_plan_benefits": "Read the plan's stored benefits",
    "get_required_documents": "Loaded the configured documentation requirements",
    "read_my_documents": "Read your uploaded documents",
    "check_document_readiness": "Compared the documents with the requirement checklist",
    "create_support_case": "Prepared a support case (it is created only after you confirm)",
}
_TOOL_STATUS: dict[str, StepStatus] = {
    "SUCCEEDED": "COMPLETED",
    "CONFIRMATION_REQUIRED": "COMPLETED",
    "NOT_FOUND": "NO_RESULT",
    "INVALID_ARGUMENTS": "NEEDS_INPUT",
    "PERMISSION_DENIED": "REFUSED",
}
_ANSWER_STATUS: dict[str, StepStatus] = {
    "CLARIFICATION": "NEEDS_INPUT",
    "UNSUPPORTED_REQUEST": "REFUSED",
    "INSUFFICIENT_EVIDENCE": "NO_RESULT",
    "ERROR": "FAILED",
}
_NO_TOOL_ACTION = {
    "supervisor": "Asked which topic to handle first",
    "guide": "Offered choices or plainer wording",
    "safety": "Declined a request outside what the assistant may do",
    "support": "Pointed to the Support cases screen",
    "readiness": "Asked which procedure the question is about",
    "documents": "Checked whether this account has uploaded documents",
    "benefits": "Checked the account's plan link",
    "claims": "Checked the claim request",
    "denials": "Answered from the denial notice and its evidence",
}
_ACTION_STEP = {
    "CREATE_SUPPORT_CASE": "Ask a support agent; you review the details and confirm before a case is created",
    "VIEW_CLAIM": "Open My claims to see the full claim record",
    "VIEW_CASE": "Open Support cases to follow your case",
    "START_READINESS_CHECK": "Check your uploaded documents against these requirements",
    "UPLOAD_DOCUMENT": "Upload the missing document on the Documents screen",
}


def _uploads(result: PipelineResult) -> list[dict[str, Any]]:
    return next((r["data"]["sources"] for r in result.records if r["kind"] == "document_sources"), [])


def _knowledge_citations(result: PipelineResult) -> list:
    return [i for i in result.cited if i.candidate.document_type != "UPLOADED_DOCUMENT"]


def _retrieval_score(result: PipelineResult) -> float | None:
    # Requirement sources are loaded by id (similarity fixed at 1.0), so only searched passages count.
    scores = [i.candidate.similarity for i in _knowledge_citations(result)
              if not (i.candidate.similarity == 1.0 and i.candidate.keyword_rank == 0.0)]
    return round(max(scores), 3) if scores else None


def _steps(result: PipelineResult, handled_by: str, total_ms: int) -> list[StepTrace]:
    steps: list[StepTrace] = []
    for tool in result.tool_results:
        owner = TOOL_OWNER.get(tool.tool_name, handled_by)
        entry = {"tool_name": tool.tool_name, "result_status": tool.status, "latency_ms": tool.latency_ms}
        status: StepStatus = _TOOL_STATUS.get(tool.status, "FAILED")
        if steps and steps[-1].specialist == owner and steps[-1].tools[-1]["tool_name"] == tool.tool_name:
            steps[-1].tools.append(entry)
            continue
        steps.append(StepTrace(0, owner, _TOOL_ACTION.get(tool.tool_name, tool.tool_name), status, [entry],
                               duration_ms=tool.latency_ms))
    knowledge = _knowledge_citations(result)
    if knowledge or (handled_by == "policy" and not result.tool_results):
        searched = result.retrieval_ms + result.generation_ms
        if knowledge:
            action = f"Searched the plan documents and cited {len(knowledge)} passage(s)"
            status = "COMPLETED"
        else:
            action = "Searched the plan documents; no passage was relevant enough to answer from"
            status = _ANSWER_STATUS.get(result.answer_type, "COMPLETED")
        if result.query_changes:  # IHSA 2.0 Phase 5: show how the search wording differed from the question
            action += "; search wording adjusted: " + ", ".join(result.query_changes[:3])
        policy = StepTrace(0, "policy", action, status, evidence=len(knowledge), duration_ms=searched)
        # The claims and requirements steps explain their records from the documents afterwards.
        steps.append(policy)
    if not steps:
        status = _ANSWER_STATUS.get(result.answer_type, "COMPLETED")
        steps.append(StepTrace(0, handled_by, _NO_TOOL_ACTION.get(handled_by, "Answered"), status,
                               duration_ms=total_ms))
    uploads = _uploads(result)
    for step in steps:
        if step.specialist == "documents" and uploads:
            step.evidence = len(uploads)
    for number, step in enumerate(steps, start=1):
        step.step = number
    return steps


def _missing(result: PipelineResult) -> list[str]:
    missing: list[str] = []
    if result.answer_type == "INSUFFICIENT_EVIDENCE":
        missing.append("No passage in the available documents answers this question.")
    if result.answer_type == "CLARIFICATION":
        missing.append("More detail is needed before anything can be looked up.")
    if result.evidence_status == "CONFLICTING":
        missing.append("The sources disagree, so a person needs to confirm which one applies.")
    for record in result.records:
        if record["kind"] == "claims":
            for claim in record["data"]["claims"]:
                if claim["status"] == "PENDING_INFORMATION":
                    text = (claim.get("status_description") or "").rstrip(".")
                    note = f" ({text})" if text else ""
                    missing.append(f"Claim {claim['claim_number']} is waiting for more information{note}.")
    for tool in result.tool_results:
        if tool.tool_name == "check_document_readiness" and tool.status == "SUCCEEDED":
            labels = {"MISSING": "Missing", "UNREADABLE": "Couldn't be read", "NEEDS_MANUAL_REVIEW": "Needs review"}
            missing += [f"{labels[i['status']]}: {i['description']}" for i in (tool.data or {}).get("items", [])
                        if i["status"] in labels]
    if "I couldn't read these pages" in result.answer_text:
        missing.append("Some pages of your documents couldn't be read.")
    if "(source passage not verified)" in result.answer_text:
        missing.append("Some requirements have no verified source passage.")
    return missing


def _next_steps(result: PipelineResult, missing: list[str]) -> list[str]:
    steps = [_ACTION_STEP[a.action_type] for a in result.actions if a.available and a.action_type in _ACTION_STEP]
    if any(m.startswith(("Missing:", "Couldn't be read:")) for m in missing):
        steps.insert(0, "Upload the missing or unreadable items, then run the check again")
    if result.answer_type == "CLARIFICATION":
        steps.insert(0, "Answer the question or pick one of the choices")
    return list(dict.fromkeys(steps))


def _plan_steps(plan: PlanOutcome) -> list[StepTrace]:
    """A multi-step plan reports its own steps, in the order they ran, including skipped ones."""
    return [StepTrace(number, run.specialist, run.action, run.status,
                      [{"tool_name": t.tool_name, "result_status": t.status, "latency_ms": t.latency_ms}
                       for t in run.tools],
                      evidence=run.evidence, duration_ms=run.duration_ms)
            for number, run in enumerate(plan.steps, start=1)]


def build(decision: IntentDecision, result: PipelineResult, handled_by: str, total_ms: int,
          plan: PlanOutcome | None = None) -> AgentTrace:
    missing = _missing(result)
    if plan is not None and plan.stop_reason and any(run.status == "FAILED" for run in plan.steps):
        missing.append(f"Some steps didn't run: {plan.stop_reason}.")
    knowledge = _knowledge_citations(result)
    uploads = _uploads(result)
    return AgentTrace(
        intent=result.intent,
        route=decision.route,
        confidence=decision.confidence,
        confidence_level=level(decision.confidence),
        signals=decision.signals,
        topics=decision.topics,
        steps=_plan_steps(plan) if plan is not None else _steps(result, handled_by, total_ms),
        evidence_status=result.evidence_status,
        evidence_sources=len(knowledge) + len(uploads),
        retrieval_score=_retrieval_score(result),
        missing_information=missing,
        next_steps=_next_steps(result, missing),
        escalation_recommended=result.escalation_reason is not None,
        escalation_reason=result.escalation_reason,
        duration_ms=total_ms,
        plan=plan.as_dict() if plan is not None else None,
    )

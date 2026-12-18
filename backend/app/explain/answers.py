"""IHSA 2.0 Phase 10: "Why this answer?" built only from what the answer stored when it was produced.

Sources: the supervisor's workflow record (intent, confidence signals, steps), the search log written by
app.rag.pipeline (wording used, passages considered and why each was or wasn't used), the verified records the
tools returned, and the citations. Nothing is re-run, so the explanation can't drift from the answer, and
nothing is inferred that wasn't recorded."""

from __future__ import annotations

from typing import Any

from app.agent.specialists import SPECIALISTS
from app.models import ConversationMessage
from app.schemas.chat import WorkflowStep
from app.schemas.explain import (
    AnswerExplanation,
    CitedSource,
    ConsideredPassage,
    Interpretation,
    RecordUsed,
    SearchExplanation,
)

DECISION_TEXT = {
    "SUPPORTED": "At least one current passage scored at or above the relevance threshold, so the answer was built "
                 "from those passages.",
    "LOW_RELEVANCE": "Something related was found, but nothing scored high enough to answer from, so the assistant "
                     "said it couldn't find this instead of guessing.",
    "NO_MATCH": "Nothing in the documents this account may read came close to the question, so no answer was "
                "composed from them.",
    "OUTDATED_ONLY": "Only a superseded version of a document matched. Old versions are never cited, so the "
                     "assistant said the current documents don't cover this.",
    "CONFLICTING": "The matching passages disagree, so the answer flags the conflict for a person to confirm.",
}
OUTCOME_TEXT = {
    "CITED": "Used and cited in the answer.",
    "USED": "Given to the answer step, but no sentence of the answer needed it.",
    "SUPERSEDED_VERSION": "A superseded version: never used for answers.",
    "BELOW_THRESHOLD": "Scored below the relevance threshold.",
    "NOT_NEEDED": "Relevant enough, but more highly ranked passages already filled the answer's slots.",
    "OVER_CONTEXT_LIMIT": "Relevant enough, but the answer's text budget was already used.",
}
LIMITS = [
    "This explanation is read from what was stored when the answer was produced; nothing was run again.",
    "Routing confidence is a rule-based score for choosing the specialist, not the probability that the answer "
    "is correct.",
    "Similarity scores compare wording and meaning; a high score doesn't prove a passage is right for your case.",
    "The assistant never approves or denies coverage, claims or authorizations.",
]


def _record(msg: ConversationMessage, kind: str) -> list[dict[str, Any]]:
    return [r["data"] for r in msg.records if r["kind"] == kind]


def _interpretation(workflow: dict[str, Any] | None) -> Interpretation | None:
    if not workflow:
        return None
    handled = list(dict.fromkeys(s["specialist"] for s in workflow.get("steps", [])))
    return Interpretation(
        intent=workflow["intent"], route=workflow["route"],
        handled_by=[SPECIALISTS[k].label if k in SPECIALISTS else k for k in handled],
        confidence=workflow["confidence"], confidence_level=workflow["confidence_level"],
        signals=list(workflow.get("signals", [])), topics=list(workflow.get("topics", [])),
    )


def _decision_text(state: str, msg: ConversationMessage) -> str:
    if state == "SUPPORTED" and not msg.citations and msg.answer_type == "INSUFFICIENT_EVIDENCE":
        return ("Passages scored at or above the relevance threshold, but none of their sentences answered the "
                "question, so the assistant said it couldn't find this instead of guessing.")
    return DECISION_TEXT.get(state, state)


def _searches(msg: ConversationMessage) -> list[SearchExplanation]:
    cited = {str(c.chunk_id): c.marker for c in msg.citations if c.chunk_id is not None}
    out = []
    for log in _record(msg, "retrieval"):
        for s in log.get("searches", []):
            passages = []
            for c in s["candidates"]:
                marker = cited.get(c["chunk_id"])
                outcome = "CITED" if marker else c["outcome"]
                passages.append(ConsideredPassage(
                    title=c["title"], version=c["version"], document_type=c["document_type"],
                    lifecycle_status=c["lifecycle_status"], effective_date=c.get("effective_date"),
                    section_heading=c.get("section_heading"), page=c.get("page"), similarity=c["similarity"],
                    keyword_rank=c["keyword_rank"], outcome=outcome, cited_as=marker,
                    outcome_text=OUTCOME_TEXT[outcome],
                ))
            out.append(SearchExplanation(
                question_searched=s["search_text"], wording_changes=list(s.get("changes", [])),
                min_relevance=s["min_relevance"], top_k=s["top_k"], best_similarity=s["best_similarity"],
                decision=s["state"], decision_text=_decision_text(s["state"], msg),
                candidates_found=s["candidates_found"], passages=passages,
            ))
    return out


def _records_used(msg: ConversationMessage) -> list[RecordUsed]:
    used: list[RecordUsed] = []
    seen: set[tuple[str, str]] = set()

    def add(kind, label, detail=None):
        if (kind, label) not in seen:
            seen.add((kind, label))
            used.append(RecordUsed(kind=kind, label=label, detail=detail))

    for data in _record(msg, "claims"):
        for c in data.get("claims", []):
            add("CLAIM", f"Claim {c['claim_number']}", c.get("status"))
    for data in _record(msg, "plan_benefits"):
        add("PLAN_BENEFITS", f"Benefits of plan {data.get('plan_code', '')}".strip(),
            f"{len(data.get('benefits', []))} benefit entries")
    for data in _record(msg, "requirements"):
        add("REQUIREMENTS", f"Requirements for {data.get('procedure_code', '')}".strip(),
            f"{len(data.get('requirements', []))} requirements")
    for data in _record(msg, "document_sources"):
        for d in data.get("sources", []):
            add("UPLOADED_DOCUMENT", d.get("filename") or "Uploaded document",
                f"page {d['page']}" if d.get("page") else None)
    return used


def build(msg: ConversationMessage, question: str | None) -> AnswerExplanation:
    workflow = next(iter(_record(msg, "workflow")), None)
    searched = bool(_record(msg, "retrieval"))
    return AnswerExplanation(
        message_id=msg.id,
        question=question,
        answered_at=msg.created_at,
        answer_type=msg.answer_type,
        evidence_status=msg.evidence_status,
        citation_check=msg.citation_check,
        interpretation=_interpretation(workflow),
        steps=[WorkflowStep(**s) for s in (workflow or {}).get("steps", [])],
        searches=_searches(msg),
        search_recorded=searched,
        records_used=_records_used(msg),
        citations=[CitedSource(marker=c.marker, title=c.document_title, version=c.document_version,
                               section_heading=c.section_heading, page=c.page_start, excerpt=c.excerpt)
                   for c in sorted(msg.citations, key=lambda c: c.retrieval_rank)],
        missing_information=list((workflow or {}).get("missing_information", [])),
        limits=LIMITS,
    )

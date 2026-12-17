"""Routing confidence for the supervisor.

The router is deterministic, so the score describes how clearly the question matched a route, not the
chance an answer is right. It starts from how specific the matched route is and is lowered by signals
that make routing less certain. Values are provisional engineering settings and are documented in
docs/ihsa-2.0/phase-1-agentic-assistant.md; they are not calibrated probabilities."""

from __future__ import annotations

import re

from app.agent.models import IntentDecision
from app.rag.intent import Route, detected_topics, has_identifier, is_follow_up, route
from app.rag.wording import plain_words

# How specific each route is when it matches on its own.
_BASE = {
    Route.PROMPT_DISCLOSURE: 0.95,
    Route.MEDICAL: 0.9,
    Route.CASE_TRACK: 0.95,
    Route.CLAIM_TOOL: 0.85,
    Route.BENEFITS_TOOL: 0.85,
    Route.MY_PLAN: 0.9,
    Route.PLAN_LIMIT: 0.85,
    Route.BENEFIT_COST: 0.85,
    Route.DEFINE: 0.85,
    Route.CASE_CREATE: 0.85,
    Route.ACCOUNT_LOOKUP_UNAVAILABLE: 0.85,
    Route.NOT_IN_DOCUMENTS: 0.85,
    Route.UPLOADED_DOCUMENT: 0.8,
    Route.GUIDED: 0.8,
    Route.SIMPLIFY: 0.8,
    Route.REQUIREMENTS: 0.75,
    Route.RAG: 0.7,
    Route.CLARIFY: 0.2,
}
_ROUTE_TOPIC = {
    Route.CLAIM_TOOL: "claim",
    Route.BENEFITS_TOOL: "benefits",
    Route.UPLOADED_DOCUMENT: "documents",
    Route.REQUIREMENTS: "requirements",
    Route.CASE_CREATE: "support",
}
_WORDS = re.compile(r"[A-Za-z0-9]+")


def classify(question: str, *, has_history: bool) -> IntentDecision:
    words = plain_words(question)
    intent, rt = route(words, has_history=has_history)
    score = _BASE.get(rt, 0.7)
    signals: list[str] = [f"matched the {rt.value.lower().replace('_', ' ')} route"]
    topics = detected_topics(words)

    if has_identifier(question):
        score = min(0.98, score + 0.1)
        signals.append("names a specific claim, plan or case number")
    others = [t for t in topics if t != _ROUTE_TOPIC.get(rt)]
    if rt not in (Route.PROMPT_DISCLOSURE, Route.MEDICAL) and others:
        score -= 0.25 * len(others)
        signals.append("also mentions " + ", ".join(others))
    if has_history and is_follow_up(question):
        score -= 0.1
        signals.append("depends on the earlier conversation")
    if len(_WORDS.findall(question)) <= 3 and rt not in (Route.GUIDED, Route.SIMPLIFY, Route.CLARIFY):
        score -= 0.1
        signals.append("very short question")
    return IntentDecision(intent.value, rt.value, round(max(0.05, min(score, 0.99)), 2), signals, topics)

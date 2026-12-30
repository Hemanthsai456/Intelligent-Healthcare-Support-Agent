"""The specialist components the supervisor can call, and the tools each one may use.

A specialist is a narrow, named piece of the workflow with its own guardrail. It does its work through
the existing turn functions in app.rag.pipeline, which call tools only through the ToolExecutor, so the
allowlist, schema, permission, ownership and audit checks are unchanged. On top of that, each step runs
with a ScopedExecutor that refuses any tool outside the specialist's own list (defence in depth: a bug in
one step can't reach another specialist's tools)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.tools.executor import ToolExecutor, ToolResult

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Specialist:
    key: str
    label: str
    responsibility: str
    guardrail: str
    tools: frozenset[str] = frozenset()


SPECIALISTS: dict[str, Specialist] = {s.key: s for s in (
    Specialist("supervisor", "Supervisor",
               "Classifies the request, scores confidence, plans the steps and assembles the answer.",
               "Can't bypass identity, permissions or the tool layer; asks instead of guessing."),
    Specialist("claims", "Claims specialist",
               "Looks up claim records and explains the allowed status fields.",
               "Reads only claims of the signed-in member, or claims linked to the agent's own cases.",
               frozenset({"get_claim_status"})),
    Specialist("benefits", "Benefits specialist",
               "Reads a plan's stored benefit entries.",
               "Members see only their own plan; values are records, not coverage decisions.",
               frozenset({"get_plan_benefits"})),
    Specialist("policy", "Policy specialist",
               "Finds relevant plan-document passages and cites them.",
               "Answers only from cited passages; flags outdated or conflicting sources."),
    Specialist("documents", "Document specialist",
               "Reads the caller's own uploaded documents and quotes them with file and page.",
               "Owner-only; quotes, never infers; no clinical conclusions.",
               frozenset({"read_my_documents", "check_document_readiness"})),
    Specialist("readiness", "Readiness specialist",
               "Loads documentation requirements and compares documents with them.",
               "Reports documentation readiness only; never predicts approval or denial.",
               frozenset({"get_required_documents", "check_document_readiness"})),
    Specialist("support", "Human support workflow",
               "Prepares a support case and points to case tracking.",
               "Only proposes a case; it is created after the user confirms.",
               frozenset({"create_support_case"})),
    Specialist("denials", "Denial evidence specialist",
               "Sorts the stated denial reasons and gathers the policy text and records that apply to them.",
               "Runs only through the denial services for the notice's owner, also for questions asked on a notice's "
               "own page; quotes with sources, and never says whether a denial is right."),
    Specialist("safety", "Safety guardrail",
               "Declines medical advice, other people's data, configuration disclosure and unavailable lookups.",
               "Never calls tools."),
    Specialist("guide", "Guide",
               "Offers choices, definitions and simpler wording when the customer isn't sure what to ask.",
               "Never calls tools."),
)}

# Which specialist a tool belongs to, for the trace (a document step may hand off to the readiness check).
TOOL_OWNER = {
    "get_claim_status": "claims",
    "get_plan_benefits": "benefits",
    "get_required_documents": "readiness",
    "read_my_documents": "documents",
    "check_document_readiness": "readiness",
    "create_support_case": "support",
}


class ScopedExecutor:
    """A view of the turn's ToolExecutor that only runs the given tools. Results go to the same list,
    so the call budget and the trace cover every step."""

    def __init__(self, inner: ToolExecutor, allowed: frozenset[str] | None) -> None:
        self._inner = inner
        self._allowed = allowed  # None: every registered tool (Claude mode chooses tools itself)

    @property
    def results(self) -> list[ToolResult]:
        return self._inner.results

    def execute(self, name: str, raw_args: Any) -> ToolResult:
        if self._allowed is not None and name not in self._allowed:
            logger.warning("tool_outside_specialist_scope", extra={"tool_name": str(name)[:60]})
            result = ToolResult(str(name)[:60], "INVALID_ARGUMENTS", error="That operation isn't part of this step.")
            self._inner.results.append(result)
            return result
        return self._inner.execute(name, raw_args)

    def __getattr__(self, attr: str) -> Any:
        return getattr(self._inner, attr)

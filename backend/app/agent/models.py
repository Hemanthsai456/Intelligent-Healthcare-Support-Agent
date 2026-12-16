"""Workflow state shared by the supervisor and its specialists.

Everything here is plain data. A trace is built from what actually ran (tool results, cited passages,
records), never from what a model says it did, so it can be shown to the user and stored with the answer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ConfidenceLevel = Literal["HIGH", "MEDIUM", "LOW"]
StepStatus = Literal["COMPLETED", "NO_RESULT", "NEEDS_INPUT", "REFUSED", "FAILED", "SKIPPED"]

# Below this routing confidence a question that names several topics gets a clarifying question
# instead of a guess. Provisional engineering setting; see docs/ihsa-2.0/phase-1-agentic-assistant.md.
CLARIFY_BELOW = 0.5


def level(score: float) -> ConfidenceLevel:
    return "HIGH" if score >= 0.8 else ("MEDIUM" if score >= 0.5 else "LOW")


@dataclass(frozen=True)
class IntentDecision:
    """The supervisor's classification of one request."""

    intent: str
    route: str
    confidence: float  # routing confidence, 0..1 (a documented heuristic, not a calibrated probability)
    signals: list[str]  # human-readable reasons for the score
    topics: list[str]  # every account topic the question mentions (claim, benefits, documents, ...)

    @property
    def level(self) -> ConfidenceLevel:
        return level(self.confidence)


@dataclass
class StepTrace:
    step: int
    specialist: str  # key in app.agent.specialists.SPECIALISTS
    action: str  # what the step did, in plain words
    status: StepStatus
    tools: list[dict[str, Any]] = field(default_factory=list)  # [{"tool_name", "result_status", "latency_ms"}]
    evidence: int = 0  # number of cited sources this step contributed
    duration_ms: int = 0


@dataclass
class AgentTrace:
    """The structured part of an answer: how it was produced and what is still unknown."""

    intent: str
    route: str
    confidence: float
    confidence_level: ConfidenceLevel
    signals: list[str]
    topics: list[str]
    steps: list[StepTrace]
    evidence_status: str
    evidence_sources: int
    retrieval_score: float | None  # best similarity of a cited knowledge passage, when there is one
    missing_information: list[str]
    next_steps: list[str]
    escalation_recommended: bool
    escalation_reason: str | None
    duration_ms: int
    plan: dict[str, Any] | None = None  # multi-step plan template, when one ran (app.agent.workflows)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

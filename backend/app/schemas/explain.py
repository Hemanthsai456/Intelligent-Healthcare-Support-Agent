"""IHSA 2.0 Phase 10: explanations ("Why this answer?", "Why this status?"). Every part is read from what was
stored when the result was produced; nothing is re-run or guessed after the fact."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from app.schemas.chat import WorkflowStep
from app.schemas.common import ApiModel
from app.schemas.readiness import EvidenceLink, ItemReview
from app.schemas.requirements import RequirementSource

PassageOutcome = Literal["CITED", "USED", "SUPERSEDED_VERSION", "BELOW_THRESHOLD", "NOT_NEEDED",
                         "OVER_CONTEXT_LIMIT"]


class Interpretation(ApiModel):
    intent: str
    route: str
    handled_by: list[str]
    confidence: float
    confidence_level: Literal["HIGH", "MEDIUM", "LOW"]
    signals: list[str]
    topics: list[str]


class ConsideredPassage(ApiModel):
    title: str
    version: str
    document_type: str
    lifecycle_status: str
    effective_date: str | None
    section_heading: str | None
    page: int | None
    similarity: float
    keyword_rank: float
    outcome: PassageOutcome
    cited_as: str | None  # citation marker, e.g. "C1", when the answer cites it
    outcome_text: str


class SearchExplanation(ApiModel):
    question_searched: str
    wording_changes: list[str]
    min_relevance: float
    top_k: int
    best_similarity: float
    decision: str  # SUPPORTED, LOW_RELEVANCE, NO_MATCH, OUTDATED_ONLY, CONFLICTING
    decision_text: str
    candidates_found: int
    passages: list[ConsideredPassage]


class RecordUsed(ApiModel):
    kind: Literal["CLAIM", "PLAN_BENEFITS", "REQUIREMENTS", "UPLOADED_DOCUMENT"]
    label: str
    detail: str | None


class CitedSource(ApiModel):
    marker: str
    title: str
    version: str
    section_heading: str | None
    page: int | None
    excerpt: str


class AnswerExplanation(ApiModel):
    message_id: UUID
    question: str | None
    answered_at: datetime
    answer_type: str | None
    evidence_status: str | None
    citation_check: str | None
    interpretation: Interpretation | None
    steps: list[WorkflowStep]
    searches: list[SearchExplanation]
    search_recorded: bool  # False for answers saved before search details were recorded
    records_used: list[RecordUsed]
    citations: list[CitedSource]
    missing_information: list[str]
    limits: list[str]


class DocumentFinding(ApiModel):
    """What the rule found in one checked document."""

    document_id: UUID
    original_filename: str
    detected_document_type: str | None
    field_name: str | None  # None for document-type rules
    found: bool
    validation_status: str | None
    value: str | None
    page: int | None
    note: str


class ItemExplanation(ApiModel):
    checklist_id: UUID
    requirement_code: str
    description: str
    is_mandatory: bool
    rule_type: str
    rule_text: str
    item_status: str
    decision_text: str  # the rule's own explanation, stored when the checklist was created
    status_conditions: dict[str, str]  # status -> when this rule gives it
    findings: list[DocumentFinding]
    links: list[EvidenceLink]
    requirement_source: RequirementSource | None
    next_step: str | None
    review: ItemReview | None
    rules_version: str
    created_at: datetime
    limits: list[str]

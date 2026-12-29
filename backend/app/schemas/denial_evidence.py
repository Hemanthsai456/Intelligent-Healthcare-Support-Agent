"""Evidence package for a denial notice (Denial Explanation Assistant, Phase 3).

This is the contract Phase 4 builds its explanation from. Every quote names its source; a page is null when the source
has none, and `traceability` says so. A status describes the evidence that was found, never whether the denial is
right."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, RequestModel, UtcDatetime
from app.schemas.denial import Source

Category = Literal["DOCUMENTATION", "AUTHORIZATION", "ELIGIBILITY", "COVERAGE_OR_BENEFIT", "SUBMISSION", "DUPLICATE",
                   "CODING_OR_PROCESSING", "POLICY_SPECIFIC", "OTHER", "UNCLEAR"]
ReasonStatus = Literal["CLASSIFIED", "NEEDS_MANUAL_REVIEW"]
AssessmentStatus = Literal["SUFFICIENT_EVIDENCE", "PARTIAL_EVIDENCE", "INSUFFICIENT_EVIDENCE", "CONFLICTING_EVIDENCE",
                           "OUTDATED_EVIDENCE", "POLICY_NOT_FOUND", "NEEDS_MANUAL_REVIEW"]
Applicability = Literal["APPLICABLE", "EXPIRED", "REPLACED", "NOT_YET_EFFECTIVE", "OVERLAPPING_VERSIONS",
                        "EFFECTIVE_DATE_MISSING", "RELEVANT_DATE_UNKNOWN"]
EvidenceKind = Literal["DENIAL_NOTICE", "POLICY", "BENEFIT", "AUTHORIZATION_REQUIREMENT", "REASON_CODE_GUIDE",
                       "CLAIM_RECORD", "COVERAGE_RECORD"]
EvidenceRelation = Literal["STATED_IN_NOTICE", "STATES_MATCHING_RULE", "CONTRADICTS", "RELATED", "RECORD"]
ConflictType = Literal["DOCUMENT_STATES_THE_OPPOSITE", "POLICY_VERSIONS_OVERLAP", "REASON_CODE_MEANING_DIFFERS",
                       "NAMED_POLICY_VERSION_DIFFERS", "CLAIM_STATUS_DIFFERS", "SERVICE_DATE_DIFFERS",
                       "REASON_CODE_DIFFERS", "COVERAGE_RECORD_DIFFERS", "NOTICE_VALUES_CONFLICT"]


class CategoryEvidence(ApiModel):
    category: Category
    basis: Literal["EXPLICIT", "INFERRED"]  # INFERRED: from the listed meaning of the reason code
    words: str  # the words the category rests on, exactly as printed
    confidence: float  # a fixed score per kind of evidence, not a probability


class ReasonOut(ApiModel):
    reason_id: str
    original_reason: str
    code: str | None
    code_meaning: str | None = None  # only when an applicable plan document lists the code
    entered_by_owner: bool = False  # the owner typed it because none could be read; not the insurer's words
    primary_category: Category
    secondary_categories: list[Category]
    classification_status: ReasonStatus
    category_evidence: list[CategoryEvidence]
    notes: list[str]
    source: Source | None


class ClassificationOut(ApiModel):
    primary_category: Category
    secondary_categories: list[Category]
    classification_status: ReasonStatus
    reasons: list[ReasonOut]
    method: Literal["RULES"] = "RULES"  # no language model takes part


class ApplicabilityOut(ApiModel):
    plan_code: str | None
    plan_status: Literal["CONFIRMED", "FROM_ACCOUNT", "UNKNOWN", "NOT_RECOGNISED", "DIFFERS_FROM_ACCOUNT"]
    relevant_date: date | None
    date_basis: Literal["DATE_OF_SERVICE", "NOTICE_DATE", "UNKNOWN", "CONFLICTING"]
    date_entered_by_owner: bool = False
    named_policy: str | None  # as printed in the notice
    named_policy_status: Literal["FOUND", "NOT_FOUND", "NOT_NAMED"]
    status: Literal["CONFIRMED", "UNCERTAIN"]


class RetrievalInfo(ApiModel):
    method: Literal["DENSE", "KEYWORD", "EXACT", "HYBRID"]
    score: float  # reciprocal rank fusion: the sum of 1 / (60 + rank) over the lists below
    dense_rank: int | None
    keyword_rank: int | None
    exact_rank: int | None
    exact_terms: list[str]
    similarity: float | None


class EvidenceItem(ApiModel):
    evidence_id: str
    kind: EvidenceKind
    relation: EvidenceRelation
    reason_ids: list[str]
    text: str
    matching_statement: str | None = None
    source_document_id: UUID | None
    source_title: str
    document_type: str | None = None
    policy_identifier: str | None = None
    plan_code: str | None = None
    version: str | None = None
    effective_date: date | None = None
    expiration_date: date | None = None
    section: str | None = None
    page_number: int | None = None
    traceability: Literal["PAGE", "SECTION_ONLY", "RECORD"]
    applicability_status: Applicability | None = None
    retrieval: RetrievalInfo | None = None


class ReasonAssessmentOut(ApiModel):
    reason_id: str
    category: Category
    status: AssessmentStatus
    evidence_ids: list[str]
    missing_information: list[str]


class Conflict(ApiModel):
    type: ConflictType
    reason_id: str | None = None
    detail: str
    evidence_ids: list[str] = []


class AssessmentOut(ApiModel):
    status: AssessmentStatus
    reasons: list[ReasonAssessmentOut]
    conflicts: list[Conflict]
    missing_information: list[str]


class WorkflowStep(ApiModel):
    step: Literal["CLASSIFY_REASONS", "IDENTIFY_PLAN_AND_DATE", "CHECK_RECORDS", "RETRIEVE_AND_RANK", "ASSESS"]
    result: str


class EvidencePackage(ApiModel):
    package_id: UUID
    denial_id: UUID
    denial_document_id: UUID
    analysis_job_id: UUID
    created_at: UtcDatetime
    is_current: bool  # false when the notice, its details, the records or the policies changed since
    details_confirmed: bool
    classification: ClassificationOut
    applicability: ApplicabilityOut
    evidence_assessment: AssessmentOut
    evidence: list[EvidenceItem]
    requires_human_review: bool
    review_reasons: list[str]
    limitations: list[str]
    retrieval_mode: Literal["HYBRID", "KEYWORD_ONLY"]
    records_withheld: bool = False  # member records are left out for a support agent without access to them
    workflow: list[WorkflowStep]
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class PolicyDocument(ApiModel):
    document_id: UUID
    document_key: str
    title: str
    version: str
    document_type: str
    plan_code: str | None
    policy_identifier: str | None
    effective_date: date | None
    expiration_date: date | None
    lifecycle_status: str
    ingestion_status: str
    ingestion_error_code: str | None
    audience: list[str]
    source_filename: str
    page_count: int | None
    chunk_count: int
    embedding_model: str | None
    chunking_config: str | None
    ingested_at: UtcDatetime | None


class ReindexRequest(RequestModel):
    """Leave `document_key` out to index only what changed; name one to index it again in any case."""

    document_key: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{1,79}$")


class ReindexResult(ApiModel):
    inserted: list[str]
    updated: list[str]
    skipped: list[str]
    failed: dict[str, str]
    superseded: list[str]
    retired: list[str]
    chunks_written: int

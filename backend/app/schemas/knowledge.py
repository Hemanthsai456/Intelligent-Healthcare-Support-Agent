"""Plan documents shown to customers so they can check the assistant's answers."""

from datetime import date
from typing import Literal
from uuid import UUID

from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, UtcDatetime


class PlanDocumentSummary(ApiModel):
    document_id: UUID
    title: str
    version: str
    document_type: str
    effective_date: date | None
    plan_name: str | None
    is_my_plan: bool


class PlanDocumentSection(ApiModel):
    heading: str | None
    page: int | None
    text: str
    chunk_ids: list[UUID]


class PlanDocumentDetail(PlanDocumentSummary):
    sections: list[PlanDocumentSection]
    retrieved_at: UtcDatetime
    data_environment: DataEnvironment = DATA_ENVIRONMENT


# --- IHSA 2.0 Phase 5: filtered search and version comparison ---------------------------------------


class KnowledgeSearchHit(ApiModel):
    document_id: UUID
    title: str
    version: str
    document_type: str
    effective_date: date | None
    in_effect: bool  # the version that applied on the "as of" date
    superseded: bool
    plan_name: str | None
    section_heading: str | None
    page: int | None
    excerpt: str
    relevance: float
    weak_match: bool  # below the threshold the assistant needs before it answers from a passage


class KnowledgeSearchResponse(ApiModel):
    query: str
    search_wording_changes: list[str]
    as_of: date
    document_type: str | None
    hits: list[KnowledgeSearchHit]
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class DocumentVersionInfo(ApiModel):
    document_id: UUID
    version: str
    effective_date: date | None
    lifecycle_status: str


class VersionedDocument(ApiModel):
    document_key: str
    title: str
    versions: list[DocumentVersionInfo]


class StatementChangeOut(ApiModel):
    op: Literal["REMOVED", "ADDED", "REWORDED"]
    before: str | None
    after: str | None


class SectionChangeOut(ApiModel):
    heading: str
    status: Literal["ADDED", "REMOVED", "CHANGED", "UNCHANGED"]
    changes: list[StatementChangeOut]


class RequirementImpactOut(ApiModel):
    requirement_code: str
    procedure_code: str
    description: str
    status: Literal["NEW_IN_VERSION", "IN_CHANGED_SECTION", "UNCHANGED", "NOT_FOUND_IN_NEW_VERSION"]
    section: str | None


class VersionComparison(ApiModel):
    document_key: str
    title: str
    from_version: DocumentVersionInfo
    to_version: DocumentVersionInfo
    sections: list[SectionChangeOut]
    requirements: list[RequirementImpactOut]
    checklists_on_from_version: int
    checklist_items_to_review: int
    note: str = ("A lexical comparison for a person to review. It lists what changed; it does not decide what a "
                 "change means, and it never changes a checklist.")
    data_environment: DataEnvironment = DATA_ENVIRONMENT

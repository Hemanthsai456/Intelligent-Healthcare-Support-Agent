"""Human review of a denial notice (Denial Explanation Assistant, Phase 6).

A reviewer's finding stands beside what was extracted and what the owner entered, never over it. No type here can carry
a decision about the denial: a reviewer explains and corrects what was read, and never changes what the insurer said."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, RequestModel, UtcDatetime
from app.schemas.denial import DenialCase, NoticeType
from app.schemas.denial_evidence import AssessmentStatus, Category
from app.schemas.support_case import CaseStatus

Trigger = Literal["REASON_UNCLEAR", "EXTRACTION_UNRELIABLE", "FIELDS_CONFLICT", "POLICY_NOT_FOUND", "POLICY_CONFLICT",
                  "EVIDENCE_OUTDATED", "CUSTOMER_DISPUTES", "VALIDATION_FAILED", "TRANSLATION_UNCERTAIN",
                  "PERSON_REQUESTED", "DECISION_REQUESTED"]
ExtractionStatus = Literal["NOT_READ", "IN_PROGRESS", "FAILED", "PARTLY_READ", "CONFLICTING_VALUES", "DETAILS_MISSING",
                           "COMPLETE"]
FindingKind = Literal["FIELD_CONFIRMED", "FIELD_CORRECTED", "FIELD_NOT_IN_NOTICE"]
QuoteCheck = Literal["FOUND_ON_PAGE", "NOT_MACHINE_READABLE"]
ValueCheck = Literal["VALUES_IN_SOURCES", "VALUES_CONFIRMED_BY_REVIEWER"]


class Finding(ApiModel):
    entry_id: UUID
    field_name: str
    kind: FindingKind
    original_value: str | None  # what was extracted, as it was when the reviewer looked at it
    reviewed_value: str | None
    reason: str | None
    source_page: int | None
    source_quote: str | None
    evidence_check: QuoteCheck | None
    reviewed_by: str
    reviewed_at: UtcDatetime
    is_current: bool  # false when the document was read again since


class RequestedItem(RequestModel):
    kind: Literal["DOCUMENT", "INFORMATION"]
    description: str = Field(min_length=3, max_length=200)


class InformationRequest(ApiModel):
    entry_id: UUID
    items: list[RequestedItem]
    note: str | None
    requested_by: str
    requested_at: UtcDatetime


class HumanExplanation(ApiModel):
    entry_id: UUID
    language: Literal["en", "te", "hi"]
    text: str
    value_check: ValueCheck
    written_by: str
    written_at: UtcDatetime
    is_current: bool


class OpenPoint(ApiModel):
    field: str  # a field of the notice, or "explanation"
    issue: Literal["NEEDS_REVIEW", "MISSING"]


class DenialReview(ApiModel):
    """Everything people found about a notice, newest first. The owner and the assigned agent see the same findings."""

    denial_id: UUID
    case: DenialCase | None
    case_version: int | None = None  # for the assigned agent, who has to send it with every change
    can_review: bool = False  # the assigned agent, while the case is in progress
    triggers: list[Trigger] = []
    open_points: list[OpenPoint] = []  # what still stands between the case and "resolved"
    findings: list[Finding] = []
    information_requests: list[InformationRequest] = []
    explanations: list[HumanExplanation] = []
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class ReviewQueueRow(ApiModel):
    case_id: UUID
    case_number: str
    case_status: CaseStatus
    denial_id: UUID
    member_reference: str | None  # masked until the case is assigned; null when the owner isn't a member
    notice_type: NoticeType | None
    reason_category: Category | None
    original_reason: str | None
    appeal_deadline: str | None  # only as printed in the notice
    content_withheld: bool  # true until the case is assigned to the reader, and always for an administrator
    extraction_status: ExtractionStatus
    evidence_status: AssessmentStatus | None
    explanation_status: Literal["READY", "LIMITED", "NEEDS_REVIEW"] | None
    triggers: list[Trigger]
    assigned_to: str | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ReviewQueue(ApiModel):
    items: list[ReviewQueueRow]
    total: int
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class _Change(RequestModel):
    case_version: int = Field(ge=1)


class FieldReviewRequest(_Change):
    job_id: UUID  # the reading the reviewer was looking at
    field_name: str = Field(min_length=1, max_length=60)
    kind: FindingKind
    value: str | None = Field(default=None, min_length=1, max_length=1000)
    reason: str | None = Field(default=None, min_length=3, max_length=1000)
    source_page: int | None = Field(default=None, ge=1, le=1000)
    source_quote: str | None = Field(default=None, min_length=2, max_length=1000)

    @model_validator(mode="after")
    def _complete(self) -> "FieldReviewRequest":
        evidence = (self.value, self.source_page, self.source_quote)
        if self.kind == "FIELD_CORRECTED":
            if None in evidence or self.reason is None:
                raise ValueError("A correction needs the value, a reason, and the page and words it rests on")
        elif any(x is not None for x in evidence):
            raise ValueError("Only a correction carries a value and its source")
        if self.kind == "FIELD_NOT_IN_NOTICE" and self.reason is None:
            raise ValueError("Say how you checked that it isn't in the notice")
        return self


class InformationRequestBody(_Change):
    items: list[RequestedItem] = Field(min_length=1, max_length=10)
    note: str | None = Field(default=None, min_length=1, max_length=500)


class HumanExplanationRequest(_Change):
    job_id: UUID
    language: Literal["en", "te", "hi"] = "en"
    text: str = Field(min_length=20, max_length=4000)
    values_confirmed: bool = False  # the reviewer checked the values that no source of this notice contains

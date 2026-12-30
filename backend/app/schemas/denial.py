"""Denial notice schemas (Denial Explanation Assistant, Phase 2: intake and extraction).

A response says what the notice states, with page and position, what couldn't be found or read, and what the owner
corrected. It never explains the denial, and never says whether the denial is right."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, RequestModel, UtcDatetime
from app.schemas.document import JobStage, JobStatus

ChosenType = Literal["MEDICAL_CLAIM", "PRIOR_AUTHORIZATION", "MEDICATION", "TREATMENT_PROCEDURE", "SERVICE_BENEFIT",
                     "NOT_SURE"]
NoticeType = Literal["CLAIM_DENIAL_NOTICE", "PRIOR_AUTHORIZATION_DENIAL", "MEDICATION_DENIAL", "SERVICE_DENIAL",
                     "OTHER_INSURANCE_DOCUMENT", "UNKNOWN_DOCUMENT_TYPE"]
ConfirmableType = Literal["CLAIM_DENIAL_NOTICE", "PRIOR_AUTHORIZATION_DENIAL", "MEDICATION_DENIAL", "SERVICE_DENIAL"]
ClassificationStatus = Literal["DETECTED", "NEEDS_CONFIRMATION", "NOT_DENIAL"]
DenialStatus = Literal["UPLOADED", "PROCESSING", "FAILED", "UNREADABLE", "NOT_A_DENIAL_NOTICE",
                       "AWAITING_CONFIRMATION", "MORE_INFORMATION_REQUIRED", "NEEDS_MANUAL_REVIEW",
                       "DETAILS_CONFIRMED", "SUPPORT_REQUESTED"]
# The four IHSA item statuses, plus why: absent, unreadable, conflicting and unreliable are never the same thing.
ItemStatus = Literal["SATISFIED", "MISSING", "UNREADABLE", "NEEDS_MANUAL_REVIEW"]
Issue = Literal["ABSENT", "UNREADABLE", "CONFLICTING_VALUES", "INVALID_FORMAT", "LOW_CONFIDENCE"]
FieldGroup = Literal["MEMBER_AND_CLAIM", "DENIAL", "POLICY", "REVIEW"]
Method = Literal["TEXT_LAYER", "OCR"]


class Source(ApiModel):
    document_id: UUID
    filename: str
    page: int | None = None
    span_start: int | None = None
    span_end: int | None = None
    method: Method | None = None


class SourcedValue(ApiModel):
    value: str
    source: Source


class Correction(ApiModel):
    """What the owner entered. Not checked with the insurer."""

    value: str
    corrected_at: UtcDatetime
    corrected_by: str


class DenialField(ApiModel):
    field_name: str
    group: FieldGroup
    required: bool
    status: ItemStatus
    issue: Issue | None = None
    message: str | None = None
    extracted_value: str | None = None  # exactly as printed
    normalized_value: str | None = None  # dates as YYYY-MM-DD; codes are never changed
    confidence: float | None = None
    source: Source | None = None
    conflicting_values: list[SourcedValue] = []
    correction: Correction | None = None


class DenialQuote(ApiModel):
    quote: str
    code: str | None = None
    status: ItemStatus
    issue: Issue | None = None
    confidence: float | None = None
    source: Source


class Statements(ApiModel):
    reasons: list[DenialQuote] = []
    unmatched_reason_codes: list[DenialQuote] = []
    missing_documents: list[DenialQuote] = []
    information_requests: list[DenialQuote] = []
    appeal_instructions: list[DenialQuote] = []
    contact: list[DenialQuote] = []


class DenialClassification(ApiModel):
    status: ClassificationStatus
    notice_type: NoticeType
    confidence: float
    evidence: list[str]
    confirmed_notice_type: NoticeType | None = None


class ProcessingRun(ApiModel):
    job_id: UUID
    status: JobStatus
    stage: JobStage | None
    error_code: str | None
    error_detail: str | None
    pages_text_layer: int
    pages_ocr: int
    created_at: UtcDatetime
    completed_at: UtcDatetime | None


class RelatedDocument(ApiModel):
    document_id: UUID
    filename: str
    fully_readable: bool
    compared_field_count: int
    added_at: UtcDatetime


class DenialCase(ApiModel):
    case_id: UUID
    case_number: str
    status: str


class ExplanationState(ApiModel):
    """The latest explanation of a notice, without its text. It may rest on older details: opening it checks that."""

    status: Literal["READY", "LIMITED", "NEEDS_REVIEW"]
    language: Literal["en", "te", "hi"]  # the one written last
    languages: list[Literal["en", "te", "hi"]]  # every one it can be opened in
    human_review: Literal["NOT_NEEDED", "RECOMMENDED"]  # "requested" is what support_case says
    created_at: UtcDatetime


class DenialSummary(ApiModel):
    denial_id: UUID
    document_id: UUID
    original_filename: str
    chosen_type: ChosenType
    notice_type: NoticeType | None
    status: DenialStatus
    stage: JobStage | None
    reference_number: str | None
    notice_date: str | None
    support_case: DenialCase | None
    explanation_state: ExplanationState | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    last_activity_at: UtcDatetime  # the newest of: a change to the notice, reading it, explaining it
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class DenialDetail(DenialSummary):
    error_detail: str | None = None
    classification: DenialClassification | None = None
    confirmed_at: UtcDatetime | None = None
    fields: list[DenialField] = []
    statements: Statements = Statements()
    warnings: list[Literal["MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT", "PAGES_NOT_FULLY_READ",
                           "TYPE_DIFFERS_FROM_SELECTION"]] = []
    unreadable_pages: list[int] = []
    related_documents: list[RelatedDocument] = []
    processing_history: list[ProcessingRun] = []
    can_edit: bool = False


class DenialPage(ApiModel):
    items: list[DenialSummary]
    next_cursor: str | None = None


class CreateDenialRequest(RequestModel):
    document_id: UUID
    denial_type: ChosenType = "NOT_SURE"


class FieldCorrection(RequestModel):
    field_name: str = Field(min_length=1, max_length=60)
    value: str = Field(min_length=1, max_length=1000)


class DetailsRequest(RequestModel):
    """Corrections and the confirmation, for the analysis run the owner was looking at."""

    job_id: UUID
    corrections: list[FieldCorrection] = Field(default_factory=list, max_length=40)
    confirm: bool = False
    notice_type: ConfirmableType | None = None

    @model_validator(mode="after")
    def _one_value_per_field(self) -> "DetailsRequest":
        names = [c.field_name for c in self.corrections]
        if len(names) != len(set(names)):
            raise ValueError("Each field can be corrected once per request")
        if not self.corrections and not self.confirm and self.notice_type is None:
            raise ValueError("Send a correction or a confirmation")
        return self


class ReprocessRequest(RequestModel):
    treat_as_denial: bool = False


class RelatedDocumentRequest(RequestModel):
    document_id: UUID


# Why the requester wants a person. It describes the request; it is never evidence about the denial.
RequestedReason = Literal["REASON_UNCLEAR", "POLICY_NOT_IDENTIFIED", "EVIDENCE_CONFLICTS", "DOCUMENT_UNREADABLE",
                          "CUSTOMER_DISPUTES_REASON", "DECISION_REQUESTED", "PROFESSIONAL_ADVICE", "PERSON_REQUESTED"]


class SupportRequest(RequestModel):
    reason: RequestedReason = "PERSON_REQUESTED"
    note: str | None = Field(default=None, min_length=1, max_length=500)


class CaseLink(ApiModel):
    case: DenialCase
    already_open: bool
    created_at: datetime | None = None

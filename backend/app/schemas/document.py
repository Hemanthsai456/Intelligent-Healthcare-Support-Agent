"""Uploaded-document and processing-job schemas (doc 06 §3.6). Storage keys, hashes and file
contents are never part of any response."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, UtcDatetime

JobStatus = Literal["QUEUED", "RUNNING", "COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED"]
FieldStatus = Literal["VALID", "ABSENT", "ILLEGIBLE", "INVALID_FORMAT", "INCONSISTENT", "LOW_CONFIDENCE"]
DeclaredPurpose = Literal["PA_REQUEST", "SUPPORTING_DOCUMENT", "OTHER", "DENIAL_NOTICE"]
JobStage = Literal["EXTRACTING_TEXT", "OCR", "CLASSIFYING", "EXTRACTING_FIELDS", "VALIDATING_FIELDS", "COMPLETED"]


class PageDetail(ApiModel):
    page_number: int
    method: Literal["TEXT_LAYER", "OCR"] | None
    status: Literal["OK", "EMPTY", "PARTIAL", "LOW_QUALITY", "UNREADABLE"]
    char_count: int
    ocr_confidence: float | None
    warning: str | None


class DocumentField(ApiModel):
    field_id: UUID
    field_name: str
    raw_value: str | None
    normalized_value: str | None
    validation_status: FieldStatus
    validation_message: str | None
    source_page: int | None
    extraction_method: Literal["TEXT_LAYER", "OCR"] | None
    # OCR word confidence (0–1) for OCR'd values; not a calibrated probability. None for text-layer values.
    confidence: float | None
    # IHSA 2.0 Phase 3 provenance: the rule that found the value, its character offsets in the page text
    # and a heuristic confidence (engine × OCR confidence × validation; not a calibrated probability).
    engine: Literal["LABEL_RULE", "PATTERN_RULE", "LLM_GROUNDED", "LABEL_MEANING", "VALUE_SHAPE"] | None = None
    span_start: int | None = None
    span_end: int | None = None
    field_confidence: float | None = None


class QualityCheck(ApiModel):
    code: str
    status: Literal["PASS", "WARN", "FAIL"]
    detail: str


ReviewDecision = Literal["CONFIRMED", "CORRECTED", "REJECTED"]


class ReviewItem(ApiModel):
    """A value a person should check. ai_value is what the pipeline produced and never changes; the
    reviewer's decision sits next to it."""

    item_id: UUID
    document_id: UUID
    item_type: Literal["FIELD", "DOCUMENT_TYPE", "QUALITY"]
    field_name: str
    reason: str
    ai_value: str | None
    ai_confidence: float | None
    source_page: int | None
    status: Literal["OPEN", "RESOLVED"]
    decision: ReviewDecision | None
    reviewer_value: str | None
    reviewer_note: str | None
    reviewed_at: UtcDatetime | None
    created_at: UtcDatetime


class ReviewQueueItem(ReviewItem):
    filename: str
    detected_document_type: str | None
    case_numbers: list[str]


class ReviewQueue(ApiModel):
    items: list[ReviewQueueItem]
    open_count: int


class ReviewDecisionRequest(ApiModel):
    decision: ReviewDecision
    reviewer_value: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _corrected_needs_value(self) -> "ReviewDecisionRequest":
        if self.decision == "CORRECTED" and not (self.reviewer_value or "").strip():
            raise ValueError("A corrected value is required when the decision is CORRECTED")
        return self


class JobSummary(ApiModel):
    job_id: UUID
    status: JobStatus
    stage: JobStage | None = None  # where the run is, or where a failed run stopped
    detected_document_type: str | None
    classification_confidence: float | None = None
    quality_status: Literal["GOOD", "NEEDS_ATTENTION", "POOR"] | None = None
    open_review_items: int = 0
    pages_text_layer: int
    pages_ocr: int
    ocr_mean_confidence: float | None
    warning_count: int
    error_code: str | None
    error_detail: str | None
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None


class JobDetail(JobSummary):
    extraction_schema_version: str | None
    pipeline_version: str | None
    warnings: list[str]
    pages: list[PageDetail]
    fields: list[DocumentField]
    classification_signals: list[str] = []
    quality_checks: list[QualityCheck] = []
    review_items: list[ReviewItem] = []


class DocumentSummary(ApiModel):
    document_id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    page_count: int
    declared_purpose: DeclaredPurpose | None
    created_at: UtcDatetime
    expires_at: UtcDatetime
    latest_job: JobSummary | None
    # IHSA 2.0 Phase 6: upload malware scan. NOT_SCANNED means no scanner was configured or reachable.
    scan_status: Literal["CLEAN", "NOT_SCANNED", "QUARANTINED"] = "NOT_SCANNED"
    scan_engine: str | None = None
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class DocumentDetail(DocumentSummary):
    latest_job: JobDetail | None


class DocumentTextPage(ApiModel):
    page_number: int
    text: str
    readable: bool
    handwritten: bool
    unclear_words: list[str]


class DocumentText(ApiModel):
    """The text read from one document, so its owner can check it. Read on request and never stored."""

    document_id: UUID
    pages: list[DocumentTextPage]
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class DocumentPage(ApiModel):
    items: list[DocumentSummary]
    next_cursor: str | None = None


class AnalyzeResponse(ApiModel):
    job_id: UUID
    status: JobStatus
    created_at: UtcDatetime


class AcceptedType(ApiModel):
    mime_type: str
    extensions: list[str]


class UploadOptions(ApiModel):
    """What this server accepts, so a page never states a limit that isn't the enforced one."""

    accepted_types: list[AcceptedType]
    max_bytes: int
    max_pdf_pages: int
    max_image_megapixels: float
    retention_days: int
    scans_readable: bool  # false: OCR is off or missing here, so a scan or photo can't be read


class DownloadLink(ApiModel):
    """IHSA 2.0 Phase 10: a short-lived link to download one document through the API (never a bucket URL)."""

    document_id: UUID
    url: str
    expires_at: UtcDatetime
    expires_in_seconds: int

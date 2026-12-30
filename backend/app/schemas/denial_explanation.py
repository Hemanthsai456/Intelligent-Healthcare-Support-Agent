"""Denial explanation schemas (Denial Explanation Assistant, Phase 4).

Every sentence says what it rests on and names its sources, and the insurer's own words are kept apart in
`original_text`, always in the original language. A status describes how well the explanation is supported; it never
says whether the denial is right."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, RequestModel, UtcDatetime
from app.schemas.denial import DenialCase, RequestedReason
from app.schemas.denial_evidence import AssessmentStatus
from app.schemas.knowledge import PlanDocumentSection

Language = Literal["en", "te", "hi"]
Basis = Literal["NOTICE", "POLICY", "RECORD", "INFERRED", "UNAVAILABLE", "NEEDS_VERIFICATION", "GUIDANCE"]
SectionKey = Literal["happened", "why", "means", "missing", "next", "important"]
GenerationMethod = Literal["FIXED_TEXT", "LANGUAGE_MODEL_REWORDED", "FIXED_TEXT_MODEL_UNAVAILABLE"]
ExplanationStatus = Literal["READY", "LIMITED", "NEEDS_REVIEW"]
ValidationStatus = Literal["PASSED", "PASSED_WITH_REMOVALS", "FAILED"]
HumanReview = Literal["NOT_NEEDED", "RECOMMENDED", "REQUESTED"]
EscalationReason = Literal[
    "REASON_MISSING", "REASON_UNCLEAR", "EVIDENCE_CONFLICTS", "DOCUMENT_UNREADABLE", "POLICY_NOT_IDENTIFIED",
    "POLICY_OUT_OF_DATE", "POLICY_VERSION_UNCERTAIN", "MEMBER_OR_PLAN_DIFFERS", "DEADLINE_UNCERTAIN",
    "SEARCH_INCOMPLETE", "EVIDENCE_NEEDS_REVIEW", "VALIDATION_FAILED", "CUSTOMER_DISPUTES_REASON",
    "DECISION_REQUESTED", "PROFESSIONAL_ADVICE", "PERSON_REQUESTED"]
AnswerType = Literal["DOCUMENT_GROUNDED", "CLARIFICATION", "INSUFFICIENT_EVIDENCE", "UNSUPPORTED_REQUEST"]


class ExplanationSentence(ApiModel):
    sentence_id: str
    text: str
    basis: Basis
    source_ids: list[str]
    original_text: str | None = None  # quoted as printed, never translated
    wording: Literal["FIXED", "LANGUAGE_MODEL"] = "FIXED"


class ExplanationSection(ApiModel):
    key: SectionKey
    title: str
    sentences: list[ExplanationSentence]


class ExplanationSource(ApiModel):
    source_id: str  # E…: an item of the evidence package; N…: a passage of the notice
    kind: str
    title: str
    document_id: UUID | None
    document_type: str | None
    page_number: int | None  # null when the source has no pages; never guessed
    section: str | None
    version: str | None
    policy_identifier: str | None
    applicability_status: str | None
    traceability: Literal["PAGE", "SECTION_ONLY", "RECORD"]
    supporting_text: str
    # Where the passage can be shown in context: on its page of the upload, or in the indexed plan document
    # (GET /denials/{id}/cited-documents/{document_id}). Null: only this passage.
    opens_in: Literal["UPLOADED_DOCUMENT", "PLAN_DOCUMENT"] | None


class CitedDocument(ApiModel):
    """The indexed text of a plan document this notice's explanation or answers cite."""

    document_id: UUID
    title: str
    version: str
    document_type: str
    effective_date: date | None
    expiration_date: date | None
    policy_identifier: str | None
    is_latest_version: bool
    sections: list[PlanDocumentSection]
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class SourceCheck(ApiModel):
    in_file: int  # found again on the named page of the notice, or in the stored text of the plan document
    in_stored_text: int  # compared with the text OCR read, because the file has no text of its own
    from_records: int  # the member's own claim or coverage record, not a document
    not_found: int


class ValidationOut(ApiModel):
    status: ValidationStatus
    sentences_checked: int
    problems: list[str]  # codes only
    sources: SourceCheck


class EscalationInfo(ApiModel):
    """What a person would get. Nothing is sent until the customer asks for it."""

    recommended: bool
    reasons: list[EscalationReason]
    denial_document_id: UUID
    evidence_status: AssessmentStatus
    missing_information: list[str]
    source_ids: list[str]
    support_category: str
    support_case: DenialCase | None = None  # set only when a case really exists


class DenialExplanation(ApiModel):
    explanation_id: UUID
    denial_id: UUID
    denial_document_id: UUID
    package_id: UUID
    language: Language
    status: ExplanationStatus
    evidence_status: AssessmentStatus
    generation_method: GenerationMethod
    validation: ValidationOut
    human_review: HumanReview
    summary: list[ExplanationSentence]
    sections: list[ExplanationSection]
    sources: list[ExplanationSource]
    escalation: EscalationInfo
    suggested_questions: list[str]
    is_current: bool  # false when the notice, its details, the records or the policies changed since
    records_withheld: bool = False
    created_at: UtcDatetime
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class ExplanationRequest(RequestModel):
    language: Language = "en"
    regenerate: bool = False  # write it again even if nothing changed


class QuestionRequest(RequestModel):
    message: str = Field(min_length=1, max_length=500)
    client_message_id: UUID  # the same id is answered once
    language: Language = "en"


class NoticeAnswer(ApiModel):
    message_id: UUID
    question: str
    topic: str
    answer_type: AnswerType
    language: Language
    sentences: list[ExplanationSentence]
    sources: list[ExplanationSource]
    generation_method: GenerationMethod
    escalation_reason: RequestedReason | None
    suggested_questions: list[str]
    created_at: UtcDatetime
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class NoticeConversation(ApiModel):
    items: list[NoticeAnswer]


class EscalationRequest(RequestModel):
    note: str | None = Field(default=None, min_length=1, max_length=500)
    reason: RequestedReason = "PERSON_REQUESTED"
    include_conversation: bool = True


class EscalationResult(ApiModel):
    case: DenialCase
    already_open: bool  # an open case for this notice was found; nothing new was sent
    conversation_shared: bool
    escalation: EscalationInfo

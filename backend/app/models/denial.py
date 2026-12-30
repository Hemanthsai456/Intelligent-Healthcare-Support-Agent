"""Denial notices (Denial Explanation Assistant, Phase 2).

The uploaded file, its analysis jobs and its single-value fields stay in the existing document tables. These tables
add only what a notice needs on top: the owner's record of the notice, what each analysis run found in its prose, the
owner's corrections, and the documents it was compared with.

What the notice says, what the owner says and what staff decide are never mixed: an extracted value is never edited,
a correction is a new row beside it, and no correction counts as a fact confirmed by the insurer."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.documents.denial import DETECTED, NEEDS_CONFIRMATION, NOT_DENIAL, NOTICE_TYPES, STATEMENT_KINDS
from app.models.document import EXTRACTION_METHODS, _in
from app.models.mixins import CreatedAt, Timestamps, UUIDPrimaryKey

CHOSEN_TYPES = ("MEDICAL_CLAIM", "PRIOR_AUTHORIZATION", "MEDICATION", "TREATMENT_PROCEDURE", "SERVICE_BENEFIT",
                "NOT_SURE")
ANALYSIS_STATUSES = (DETECTED, NEEDS_CONFIRMATION, NOT_DENIAL)
ASSESSMENT_STATUSES = ("SUFFICIENT_EVIDENCE", "PARTIAL_EVIDENCE", "INSUFFICIENT_EVIDENCE", "CONFLICTING_EVIDENCE",
                       "OUTDATED_EVIDENCE", "POLICY_NOT_FOUND", "NEEDS_MANUAL_REVIEW")
EXPLANATION_LANGUAGES = ("en", "te", "hi")
GENERATION_METHODS = ("FIXED_TEXT", "LANGUAGE_MODEL_REWORDED", "FIXED_TEXT_MODEL_UNAVAILABLE")
EXPLANATION_STATUSES = ("READY", "LIMITED", "NEEDS_REVIEW")
VALIDATION_STATUSES = ("PASSED", "PASSED_WITH_REMOVALS", "FAILED")
HUMAN_REVIEW_STATUSES = ("NOT_NEEDED", "RECOMMENDED")  # "requested" is read from the support case itself
REVIEW_KINDS = ("FIELD_CONFIRMED", "FIELD_CORRECTED", "FIELD_NOT_IN_NOTICE", "INFORMATION_REQUESTED", "EXPLANATION")
STATEMENT_STATUSES = ("VALID", "LOW_CONFIDENCE", "ILLEGIBLE", "INCONSISTENT")


class DenialNotice(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "denial_notices"
    __table_args__ = (
        CheckConstraint(f"chosen_type IN ({_in(CHOSEN_TYPES)})", name="chosen_type_valid"),
        CheckConstraint(f"confirmed_notice_type IS NULL OR confirmed_notice_type IN ({_in(NOTICE_TYPES)})",
                        name="confirmed_type_valid"),
        CheckConstraint("(confirmed_at IS NULL) = (confirmed_job_id IS NULL)", name="confirmation_complete"),
        Index("ix_denial_notices_owner_updated", "owner_user_id", text("updated_at DESC")),
    )

    owner_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    uploaded_document_id: Mapped[UUID] = mapped_column(ForeignKey("uploaded_documents.id", ondelete="CASCADE"),
                                                       unique=True)
    chosen_type: Mapped[str] = mapped_column(Text, server_default=text("'NOT_SURE'"))  # the owner's hint only
    # The owner says this is a denial notice although the text didn't show it: read it as one, still unconfirmed.
    owner_says_denial: Mapped[bool] = mapped_column(server_default=text("false"))
    confirmed_notice_type: Mapped[str | None] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The confirmation covers one analysis run; a new run has to be checked again.
    confirmed_job_id: Mapped[UUID | None] = mapped_column(ForeignKey("document_processing_jobs.id",
                                                                     ondelete="CASCADE"))


class DenialAnalysis(CreatedAt, Base):
    """Which kind of notice one analysis run saw, and the names of the evidence (never document text)."""

    __tablename__ = "denial_analyses"
    __table_args__ = (
        CheckConstraint(f"status IN ({_in(ANALYSIS_STATUSES)})", name="status_valid"),
        CheckConstraint(f"notice_type IN ({_in(NOTICE_TYPES)})", name="notice_type_valid"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey("document_processing_jobs.id", ondelete="CASCADE"),
                                         primary_key=True)
    status: Mapped[str] = mapped_column(Text)
    notice_type: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Numeric(4, 3))
    signals: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))


class DenialStatement(UUIDPrimaryKey, Base):
    """One quote from the notice: a reason, a missing document, an instruction, or one side of a conflict."""

    __tablename__ = "denial_statements"
    __table_args__ = (
        CheckConstraint(f"kind IN ({_in(STATEMENT_KINDS)})", name="kind_valid"),
        CheckConstraint(f"validation_status IN ({_in(STATEMENT_STATUSES)})", name="validation_status_valid"),
        CheckConstraint(f"extraction_method IN ({_in(EXTRACTION_METHODS)})", name="method_valid"),
        CheckConstraint("(kind = 'CONFLICTING_VALUE') = (field_name IS NOT NULL)", name="field_iff_conflict"),
        CheckConstraint("source_page >= 1", name="source_page_positive"),
        CheckConstraint("span_start IS NULL OR (span_start >= 0 AND span_end >= span_start)", name="span_valid"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"),
        Index("ix_denial_statements_job_kind", "job_id", "kind", "display_order"),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey("document_processing_jobs.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    display_order: Mapped[int]
    quote: Mapped[str] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(String(40))
    field_name: Mapped[str | None] = mapped_column(String(60))
    source_page: Mapped[int]
    span_start: Mapped[int | None]
    span_end: Mapped[int | None]
    extraction_method: Mapped[str] = mapped_column(Text)
    validation_status: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))  # OCR word confidence; none for a text layer


class DenialCorrection(UUIDPrimaryKey, CreatedAt, Base):
    """What the owner says a value should be. Append-only: the latest row per field and run is shown."""

    __tablename__ = "denial_corrections"
    __table_args__ = (Index("ix_denial_corrections_denial_job", "denial_id", "job_id"),)

    denial_id: Mapped[UUID] = mapped_column(ForeignKey("denial_notices.id", ondelete="CASCADE"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("document_processing_jobs.id", ondelete="CASCADE"))
    field_name: Mapped[str] = mapped_column(String(60))
    extracted_value: Mapped[str | None] = mapped_column(Text)
    corrected_value: Mapped[str] = mapped_column(String(1000))
    corrected_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class DenialRelatedDocument(Base):
    """Another of the owner's documents, compared with the notice. Only the comparable values are kept."""

    __tablename__ = "denial_related_documents"

    denial_id: Mapped[UUID] = mapped_column(ForeignKey("denial_notices.id", ondelete="CASCADE"), primary_key=True)
    uploaded_document_id: Mapped[UUID] = mapped_column(ForeignKey("uploaded_documents.id", ondelete="CASCADE"),
                                                       primary_key=True)
    values: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    fully_readable: Mapped[bool] = mapped_column(server_default=text("true"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class DenialEvidencePackage(UUIDPrimaryKey, CreatedAt, Base):
    """The reasons, evidence and assessment prepared for one state of a notice (Phase 3). Never edited: preparing again
    adds a row, and `inputs_hash` shows whether the notice, its corrections or the policies changed since."""

    __tablename__ = "denial_evidence_packages"
    __table_args__ = (
        CheckConstraint(f"assessment_status IN ({_in(ASSESSMENT_STATUSES)})", name="assessment_status_valid"),
        Index("ix_denial_evidence_packages_denial_created", "denial_id", text("created_at DESC")),
    )

    denial_id: Mapped[UUID] = mapped_column(ForeignKey("denial_notices.id", ondelete="CASCADE"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("document_processing_jobs.id", ondelete="CASCADE"))
    assessment_status: Mapped[str] = mapped_column(Text)
    requires_human_review: Mapped[bool]
    inputs_hash: Mapped[str] = mapped_column(String(64))
    package: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))

class DenialExplanation(UUIDPrimaryKey, CreatedAt, Base):
    """What the customer was shown, in one language, for one evidence package (Phase 4). Never edited: writing it again
    adds a row. It quotes the notice, so it is deleted with it. Follow-up questions are in the conversation tables."""

    __tablename__ = "denial_explanations"
    __table_args__ = (
        CheckConstraint(f"language IN ({_in(EXPLANATION_LANGUAGES)})", name="language_valid"),
        CheckConstraint(f"generation_method IN ({_in(GENERATION_METHODS)})", name="generation_method_valid"),
        CheckConstraint(f"status IN ({_in(EXPLANATION_STATUSES)})", name="status_valid"),
        CheckConstraint(f"validation_status IN ({_in(VALIDATION_STATUSES)})", name="validation_status_valid"),
        CheckConstraint(f"human_review_status IN ({_in(HUMAN_REVIEW_STATUSES)})", name="human_review_status_valid"),
        Index("ix_denial_explanations_denial_language", "denial_id", "language", text("created_at DESC")),
        Index("ix_denial_explanations_user_created", "user_id", "created_at"),
    )

    denial_id: Mapped[UUID] = mapped_column(ForeignKey("denial_notices.id", ondelete="CASCADE"))
    package_id: Mapped[UUID] = mapped_column(ForeignKey("denial_evidence_packages.id", ondelete="CASCADE"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    language: Mapped[str] = mapped_column(String(2))
    rules_version: Mapped[str] = mapped_column(String(40))
    generation_method: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    validation_status: Mapped[str] = mapped_column(Text)
    human_review_status: Mapped[str] = mapped_column(Text)
    evidence_refs: Mapped[list[str]] = mapped_column(JSONB)  # ids of the package's items and of notice passages
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)


class DenialReviewEntry(UUIDPrimaryKey, CreatedAt, Base):
    """What a support agent found or wrote while working on the notice's case (Phase 6). Append-only: a database trigger
    refuses updates, and a second look at the same field adds a row. The notice, the extracted values and the
    automatic explanation stay as they are. The rows are deleted with the notice, because they quote it."""

    __tablename__ = "denial_review_entries"
    __table_args__ = (
        CheckConstraint(f"kind IN ({_in(REVIEW_KINDS)})", name="kind_valid"),
        CheckConstraint(f"(kind IN ({_in(REVIEW_KINDS[:3])})) = (field_name IS NOT NULL)", name="field_iff_finding"),
        CheckConstraint("kind <> 'FIELD_CORRECTED' OR (reviewed_value IS NOT NULL AND reason IS NOT NULL AND "
                        "source_page >= 1 AND source_quote IS NOT NULL AND evidence_check IS NOT NULL)",
                        name="correction_complete"),
        CheckConstraint("evidence_check IS NULL OR evidence_check IN ('FOUND_ON_PAGE', 'NOT_MACHINE_READABLE', "
                        "'VALUES_IN_SOURCES', 'VALUES_CONFIRMED_BY_REVIEWER')",
                        name="evidence_check_valid"),
        CheckConstraint("(kind = 'EXPLANATION') = (explanation_text IS NOT NULL AND language IS NOT NULL)",
                        name="explanation_complete"),
        CheckConstraint(f"language IS NULL OR language IN ({_in(EXPLANATION_LANGUAGES)})", name="language_valid"),
        Index("ix_denial_review_entries_denial_created", "denial_id", "created_at"),
    )

    denial_id: Mapped[UUID] = mapped_column(ForeignKey("denial_notices.id", ondelete="CASCADE"))
    case_id: Mapped[UUID] = mapped_column(ForeignKey("support_cases.id", ondelete="CASCADE"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("document_processing_jobs.id", ondelete="CASCADE"))
    reviewer_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(Text)
    field_name: Mapped[str | None] = mapped_column(String(60))
    original_value: Mapped[str | None] = mapped_column(Text)  # what was extracted, copied at that moment
    reviewed_value: Mapped[str | None] = mapped_column(String(1000))
    reason: Mapped[str | None] = mapped_column(String(1000))
    source_page: Mapped[int | None]
    source_quote: Mapped[str | None] = mapped_column(String(1000))
    evidence_check: Mapped[str | None] = mapped_column(Text)
    requested_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    language: Mapped[str | None] = mapped_column(String(2))
    explanation_text: Mapped[str | None] = mapped_column(Text)
    # The automatic explanation the reviewer had in front of them, if there was one.
    explanation_id: Mapped[UUID | None] = mapped_column(ForeignKey("denial_explanations.id", ondelete="CASCADE"))

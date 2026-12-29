"""Runs one document-processing job (doc 02 Workflow C, doc 07 §5.2), at most MAX_CONCURRENT_DOCUMENT_JOBS
at a time per process. IHSA 2.0 Phase 6: called by the background-job worker (`app.jobs`), either in the
API process or in a separate worker process (JOB_RUNNER).

Status transitions are enforced here: QUEUED → RUNNING → {COMPLETED | COMPLETED_WITH_WARNINGS | FAILED}
and QUEUED → FAILED. RUNNING → QUEUED happens only when the queue will retry a transient failure.
Terminal jobs are never modified; re-analysis creates a new job. Extracted text
exists only in memory during the run; only fields, page metadata and warning codes are stored."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_session_factory
from app.documents import classifier, denial, quality
from app.documents import fields as field_rules
from app.documents.extraction import JobTimeoutError, PdfParseError, extract_pages
from app.documents.llm_extraction import AnthropicFieldExtractor, LlmUnavailableError
from app.documents.ocr import OcrEngine, OcrResult, get_ocr_engine
from app.documents.storage import FileStorage, StorageError, get_storage
from app.jobs.errors import RetryableJobError
from app.models import (
    DenialAnalysis,
    DenialNotice,
    DenialStatement,
    DocumentProcessingJob,
    DocumentReviewItem,
    ExtractedField,
    PaRequirementSet,
    UploadedDocument,
    User,
)
from app.models.document import TERMINAL_JOB_STATUSES
from app.models.enums import AuditOutcome
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)

_ALLOWED = {"QUEUED": {"RUNNING", "FAILED"},
            "RUNNING": {"COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED", "QUEUED"}}
_SAFE_DETAIL = {
    "PDF_PARSE_ERROR": "The PDF could not be read.",
    "TIMEOUT": "Processing took longer than the time limit.",
    "INTERNAL_ERROR": "Processing failed unexpectedly. Please try again.",
}
_slots: threading.BoundedSemaphore | None = None
_slots_lock = threading.Lock()


class InvalidTransitionError(Exception):
    pass


def transition(job: DocumentProcessingJob, new_status: str) -> None:
    if job.status in TERMINAL_JOB_STATUSES or new_status not in _ALLOWED.get(job.status, set()):
        raise InvalidTransitionError(f"{job.status} -> {new_status}")
    job.status = new_status
    if new_status == "QUEUED":  # put back for a retry: nothing has run yet
        job.stage = None


def _stage(db: Session, job: DocumentProcessingJob, stage: str) -> None:
    """Records where the run is, so the uploader sees real progress. Commits the stage only."""
    if job.stage != stage:
        job.stage = stage
        db.commit()


class _StagedOcr:
    """The configured OCR engine, noting the OCR stage the first time a page needs it."""

    def __init__(self, engine: OcrEngine, started) -> None:
        self._engine, self._started = engine, started
        self.name = getattr(engine, "name", "ocr")

    def available(self) -> bool:
        return self._engine.available()

    def recognize(self, image: bytes, timeout: float) -> OcrResult:
        if self._started is not None:
            self._started, started = None, self._started
            started()
        return self._engine.recognize(image, timeout)


def _semaphore(settings: Settings) -> threading.BoundedSemaphore:
    global _slots
    with _slots_lock:
        if _slots is None:
            _slots = threading.BoundedSemaphore(settings.max_concurrent_document_jobs)
        return _slots


@dataclass
class _Actor:
    user_id: UUID
    role: str


def run_job(job_id: UUID, *, storage: FileStorage | None = None, ocr: OcrEngine | None = None,
            settings: Settings | None = None, llm_client=None, final_attempt: bool = True) -> None:
    """Every outcome is recorded on the job. On a transient failure that is not the final attempt it raises
    RetryableJobError after putting the job back to QUEUED, so the queue can retry it; otherwise it never raises."""
    settings = settings or get_settings()
    slots = _semaphore(settings)
    if not slots.acquire(timeout=settings.job_timeout_seconds):
        if not final_attempt:
            raise RetryableJobError("WORKER_BUSY", "All processing slots were busy.")
        _fail(job_id, "TIMEOUT", "Processing could not start in time; please try again.")
        return
    try:
        _run(job_id, storage or get_storage(), ocr or get_ocr_engine(), settings, llm_client, final_attempt)
    except RetryableJobError:
        raise
    except Exception as exc:  # noqa: BLE001 - last-resort guard; details stay in the log
        logger.error("document_job_crashed", extra={"error_type": type(exc).__name__})
        if not final_attempt and requeue(job_id):
            raise RetryableJobError("INTERNAL_ERROR") from None
        _fail(job_id, "INTERNAL_ERROR", _SAFE_DETAIL["INTERNAL_ERROR"])
    finally:
        slots.release()


def requeue(job_id: UUID) -> bool:
    """Puts a RUNNING job back to QUEUED for a retry (its partial results were never committed)."""
    with get_session_factory()() as db:
        job = db.get(DocumentProcessingJob, job_id)
        if job is None or job.status != "RUNNING":
            return job is not None and job.status == "QUEUED"
        transition(job, "QUEUED")
        job.started_at = None
        db.commit()
        return True


def fail_job(job_id: UUID, code: str, detail: str) -> None:
    """Public: used by the queue when the background job is dead-lettered."""
    _fail(job_id, code, detail)


def _fail(job_id: UUID, code: str, detail: str) -> None:
    with get_session_factory()() as db:
        job = db.get(DocumentProcessingJob, job_id)
        if job is None or job.status in TERMINAL_JOB_STATUSES:
            return
        transition(job, "FAILED")
        job.error_code, job.error_detail, job.completed_at = code, detail, datetime.now(UTC)
        _audit(db, job, "DOCUMENT_ANALYSIS_FAILED", AuditOutcome.FAILURE, error_code=code)
        db.commit()


def _audit(db: Session, job: DocumentProcessingJob, action: str, outcome: AuditOutcome, **meta) -> None:
    owner = db.get(User, job.requested_by_user_id)
    AuditService().add_to_transaction(
        db,
        action,
        outcome,
        actor=_Actor(owner.id, owner.role) if owner else None,
        resource_type="uploaded_document",
        resource_ref=str(job.uploaded_document_id),
        reason_code=meta.pop("error_code", None),
        metadata=meta,
    )


def _run(job_id: UUID, storage: FileStorage, ocr: OcrEngine, settings: Settings, llm_client,
         final_attempt: bool = True) -> None:
    deadline = time.monotonic() + settings.job_timeout_seconds
    with get_session_factory()() as db:
        job = db.get(DocumentProcessingJob, job_id)
        if job is None or job.status != "QUEUED":
            return  # already handled (e.g. duplicate scheduling): never re-run a job
        doc = db.get(UploadedDocument, job.uploaded_document_id)
        transition(job, "RUNNING")
        job.started_at = datetime.now(UTC)
        job.stage = "EXTRACTING_TEXT"
        db.commit()

        storage_key = doc.storage_key
        mime_type = doc.mime_type
        notice = db.scalars(select(DenialNotice).where(DenialNotice.uploaded_document_id == doc.id)).first()
        denial_flow = notice is not None or doc.declared_purpose == "DENIAL_NOTICE"
        owner_says_denial = notice is not None and notice.owner_says_denial
        try:
            data = storage.read(storage_key)
            staged = cast(OcrEngine, _StagedOcr(ocr, lambda: _stage(db, job, "OCR")))
            pages = extract_pages(data, mime_type, settings, staged, deadline)
        except StorageError:
            db.rollback()
            job = db.get(DocumentProcessingJob, job_id)
            if job is None:
                return
            if not final_attempt:  # e.g. the storage volume is briefly unavailable: let the queue retry
                transition(job, "QUEUED")
                job.started_at = None
                db.commit()
                raise RetryableJobError("STORAGE_UNAVAILABLE", "The stored file could not be read.") from None
            return _finish_failed(db, job, "INTERNAL_ERROR", _SAFE_DETAIL["INTERNAL_ERROR"])
        except PdfParseError:
            return _finish_failed(db, job, "PDF_PARSE_ERROR", _SAFE_DETAIL["PDF_PARSE_ERROR"])
        except JobTimeoutError:
            return _finish_failed(db, job, "TIMEOUT", _SAFE_DETAIL["TIMEOUT"])

        ocr_warnings = {p.warning for p in pages if p.warning and p.warning.startswith("OCR_")}
        if not any(p.text for p in pages) and ocr_warnings & {"OCR_UNAVAILABLE", "OCR_FAILED", "OCR_TIMEOUT"}:
            detail = (
                "No text could be read: this file needs OCR, and the OCR engine is not available."
                if "OCR_UNAVAILABLE" in ocr_warnings
                else "No text could be read: OCR did not succeed for this file."
            )
            job.page_details = [p.detail() for p in pages]
            return _finish_failed(db, job, "OCR_FAILED", detail)

        _stage(db, job, "CLASSIFYING")
        classification = classifier.classify(pages)
        doc_type = classification.document_type
        match = classifier.denial_match(pages)
        if owner_says_denial and match.status == denial.NOT_DENIAL:
            match.status = denial.NEEDS_CONFIRMATION
        # A notice that only partly looks like one is read as a notice only when it was uploaded as one, so its
        # owner can check it. The document type itself is not changed by that.
        as_denial = doc_type == "DENIAL_NOTICE" or (denial_flow and match.status == denial.NEEDS_CONFIRMATION)
        schema = "DENIAL_NOTICE" if as_denial else doc_type
        _stage(db, job, "EXTRACTING_FIELDS")
        active = set(db.scalars(select(PaRequirementSet.procedure_code).where(PaRequirementSet.is_active)))
        warnings: list[str] = []
        llm_spans: dict[str, tuple[str, int]] | None = None
        if settings.llm_provider == "anthropic" and schema not in field_rules.NO_GUESSING:
            specs = field_rules.missing_specs(schema, pages)
            if specs:
                try:
                    found = AnthropicFieldExtractor(settings, llm_client).extract(specs, pages)
                    llm_spans = found.spans
                    if found.discarded:
                        warnings.append(f"UNGROUNDED_EXTRACTION_DISCARDED:{found.discarded}")
                except LlmUnavailableError:
                    warnings.append("LLM_EXTRACTION_UNAVAILABLE")
        if time.monotonic() > deadline:
            return _finish_failed(db, job, "TIMEOUT", _SAFE_DETAIL["TIMEOUT"])

        results = field_rules.extract_fields(schema, pages, active, settings.extraction_low_confidence, llm_spans)
        statements = denial_statements(pages, results, settings.extraction_low_confidence) if as_denial else []
        _stage(db, job, "VALIDATING_FIELDS")
        if doc_type == "UNRECOGNIZED":
            warnings.append("DOCUMENT_TYPE_UNRECOGNIZED")
        if not any(p.text for p in pages):
            warnings.append("DOCUMENT_EMPTY")
        warnings += [f"PAGE_{p.page_number}_{p.warning}" for p in pages if p.warning]
        warnings += [f"FIELD_{r.field_name}_{r.validation_status}" for r in results
                     if r.validation_status != "VALID" and not (as_denial and r.validation_status == "ABSENT")]
        if as_denial and not any(s.kind == denial.REASON for s in statements):
            warnings.append("DENIAL_REASON_NOT_FOUND")

        fingerprint = quality.text_fingerprint(pages)
        duplicate = _duplicate_of(db, job.uploaded_document_id, fingerprint)
        quality_status, checks = quality.run(pages, data, mime_type, duplicate)
        warnings += [f"QUALITY_{c.code}" for c in checks if c.status != quality.PASS]

        ocr_confs = [p.ocr_confidence for p in pages if p.method == "OCR" and p.ocr_confidence is not None]
        job.detected_document_type = doc_type
        job.classification_confidence = classification.confidence
        job.classification_signals = classification.signals[:12]
        job.quality_status = quality_status
        job.quality_checks = [c.as_dict() for c in checks]
        job.text_sha256 = fingerprint
        job.pages_text_layer = sum(p.method == "TEXT_LAYER" for p in pages)
        job.pages_ocr = sum(p.method == "OCR" for p in pages)
        job.ocr_mean_confidence = round(sum(ocr_confs) / len(ocr_confs), 2) if ocr_confs else None
        job.extraction_schema_version = field_rules.SCHEMA_VERSION
        job.pipeline_version = field_rules.PIPELINE_VERSION
        job.page_details = [p.detail() for p in pages]
        job.warnings = warnings
        job.warning_count = len(warnings)
        job.fields = [
            ExtractedField(
                field_name=r.field_name,
                raw_value=r.raw_value,
                normalized_value=r.normalized_value,
                validation_status=r.validation_status,
                validation_message=r.validation_message,
                source_page=r.source_page,
                extraction_method=r.extraction_method,
                confidence=r.confidence,
                engine=r.engine,
                span_start=r.span_start,
                span_end=r.span_end,
                field_confidence=r.field_confidence,
            )
            for r in results
        ]
        if as_denial or denial_flow:
            db.add(DenialAnalysis(job_id=job.id, status=match.status, notice_type=match.notice_type,
                                  confidence=match.confidence, signals=match.signals))
            db.add_all(statements)
            for s in statements:
                s.job_id = job.id
        db.flush()
        reviews = review_items(job, classification, quality_status, settings.document_review_below)
        db.add_all(reviews)
        transition(job, "COMPLETED_WITH_WARNINGS" if warnings else "COMPLETED")
        job.stage = "COMPLETED"
        job.completed_at = datetime.now(UTC)
        _audit(db, job, "DOCUMENT_ANALYSIS_COMPLETED", AuditOutcome.SUCCESS, job_status=job.status,
               document_type=doc_type, result_count=len(results), review_count=len(reviews),
               quality_status=quality_status)
        db.commit()


def denial_statements(pages: list, results: list[field_rules.FieldResult],
                      low_confidence: float) -> list[DenialStatement]:
    """The notice's reasons, instructions and conflicting values as rows, each with its page and position."""
    found = denial.find_statements(pages)
    clashing = denial.code_conflicts(found)
    rows: list[DenialStatement] = []
    for s in found:
        confidence, illegible = field_rules.ocr_signal(s.quote, s.page)
        status = ("INCONSISTENT" if s.kind == denial.REASON and s.code in clashing else "ILLEGIBLE" if illegible
                  else "LOW_CONFIDENCE" if confidence is not None and confidence < low_confidence else "VALID")
        rows.append(DenialStatement(kind=s.kind, quote=s.quote, code=s.code, source_page=s.page.page_number,
                                    span_start=s.start, span_end=s.end, validation_status=status,
                                    extraction_method=s.page.method or "TEXT_LAYER", confidence=confidence))
    by_page = {p.page_number: p for p in pages}
    for r in results:
        if r.validation_status != "INCONSISTENT":
            continue
        seen: set[str] = set()
        for value, page_number, start, end in field_rules.all_values("DENIAL_NOTICE", r.field_name, pages):
            if value.lower() in seen:
                continue
            seen.add(value.lower())
            rows.append(DenialStatement(
                kind=denial.CONFLICTING_VALUE, field_name=r.field_name, quote=value, source_page=page_number,
                span_start=start, span_end=end, validation_status="INCONSISTENT",
                extraction_method=by_page[page_number].method or "TEXT_LAYER",
                confidence=field_rules.ocr_signal(value, by_page[page_number])[0]))
    for i, row in enumerate(rows):
        row.display_order = i
    return rows


_REVIEW_STATUSES = {"LOW_CONFIDENCE", "INCONSISTENT", "ILLEGIBLE", "INVALID_FORMAT"}


def review_items(job: DocumentProcessingJob, classification: classifier.Classification, quality_status: str,
                 review_below: float) -> list[DocumentReviewItem]:
    """Values a person should check. ABSENT fields aren't here: a missing value is for the uploader to add."""
    items = []
    for f in job.fields:
        conf = float(f.field_confidence) if f.field_confidence is not None else None
        if f.raw_value is None and f.validation_status != "INCONSISTENT":
            continue
        if f.validation_status in _REVIEW_STATUSES or (conf is not None and conf < review_below):
            items.append(DocumentReviewItem(
                job_id=job.id, uploaded_document_id=job.uploaded_document_id, item_type="FIELD",
                field_name=f.field_name, reason=f.validation_status if f.validation_status in _REVIEW_STATUSES
                else "LOW_FIELD_CONFIDENCE", ai_value=f.raw_value, ai_confidence=conf, source_page=f.source_page))
    if classification.document_type == "UNRECOGNIZED" and classification.runner_up:
        items.append(DocumentReviewItem(
            job_id=job.id, uploaded_document_id=job.uploaded_document_id, item_type="DOCUMENT_TYPE",
            field_name="document_type", reason="LOW_TYPE_CONFIDENCE", ai_value=classification.runner_up,
            ai_confidence=classification.confidence))
    if quality_status == "POOR":
        items.append(DocumentReviewItem(
            job_id=job.id, uploaded_document_id=job.uploaded_document_id, item_type="QUALITY",
            field_name="quality", reason="QUALITY_POOR", ai_value=quality_status))
    return items


def _duplicate_of(db: Session, document_id: UUID, fingerprint: str | None) -> str | None:
    """File name of another current upload of the same owner with the same text, if any."""
    owner = db.scalar(select(UploadedDocument.owner_user_id).where(UploadedDocument.id == document_id))
    if fingerprint is None or owner is None:
        return None
    other = db.execute(
        select(UploadedDocument.original_filename)
        .join(DocumentProcessingJob, DocumentProcessingJob.uploaded_document_id == UploadedDocument.id)
        .where(DocumentProcessingJob.text_sha256 == fingerprint, UploadedDocument.owner_user_id == owner,
               UploadedDocument.id != document_id, UploadedDocument.deleted_at.is_(None),
               UploadedDocument.expires_at > datetime.now(UTC))
        .limit(1)
    ).scalar()
    return other


def _finish_failed(db: Session, job: DocumentProcessingJob, code: str, detail: str) -> None:
    transition(job, "FAILED")
    job.error_code, job.error_detail, job.completed_at = code, detail, datetime.now(UTC)
    _audit(db, job, "DOCUMENT_ANALYSIS_FAILED", AuditOutcome.FAILURE, error_code=code)
    db.commit()

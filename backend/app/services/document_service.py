"""Document intake, retrieval and analysis requests (doc 02 Workflow C, doc 06 §3.6).

Ownership is always the authenticated principal. Other users' documents (and expired or deleted
ones) are reported as not found, with an ACCESS_DENIED audit event, so IDs can't be probed."""

from __future__ import annotations

import hashlib
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Literal, cast
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, load_principal
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, NotFoundError, RateLimitedError
from app.core.metrics import UPLOAD_SCANS
from app.documents import links, pipeline
from app.documents.extraction import JobTimeoutError, PdfParseError, extract_pages
from app.documents.ocr import OcrEngine, get_ocr_engine
from app.documents.scanning import build_scanner
from app.documents.storage import FileStorage, StorageError, get_storage
from app.documents.validation import ACCEPTED_TYPES, validate_upload
from app.jobs import queue as job_queue
from app.models import (
    ChecklistDocument,
    DocumentProcessingJob,
    DocumentReviewItem,
    ExtractedField,
    UploadedDocument,
)
from app.models.document import TERMINAL_JOB_STATUSES
from app.models.enums import AuditOutcome
from app.repositories import user_repository
from app.schemas.document import (
    AcceptedType,
    AnalyzeResponse,
    DeclaredPurpose,
    DocumentDetail,
    DocumentField,
    DocumentPage,
    DocumentSummary,
    DocumentText,
    DocumentTextPage,
    DownloadLink,
    FieldStatus,
    JobDetail,
    JobStage,
    JobStatus,
    JobSummary,
    PageDetail,
    QualityCheck,
    ReviewDecision,
    ReviewItem,
    UploadOptions,
)
from app.services import rate_limits
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)


class JobAlreadyRunningError(AppError):
    status_code = 409
    code = "JOB_ALREADY_RUNNING"
    message = "This document is already being analyzed."


class UploadFailedError(AppError):
    status_code = 500
    code = "UPLOAD_FAILED"
    message = "The document couldn't be stored. Nothing was saved; please try again."


# IHSA 2.0 Phase 6: upload malware scan.
class FileQuarantinedError(AppError):
    status_code = 422
    code = "FILE_QUARANTINED"
    message = "The security scan flagged this file. It was set aside and will not be processed."


class DocumentQuarantinedError(AppError):
    status_code = 409
    code = "DOCUMENT_QUARANTINED"
    message = "This file was blocked by the security scan, so it can't be analyzed or read."


class ScanUnavailableError(AppError):
    status_code = 503
    code = "SCAN_UNAVAILABLE"
    message = "Uploads are paused because the security scan isn't available. Nothing was saved; please try later."


# --- mapping --------------------------------------------------------------------------------------


def _num(value: float | None) -> float | None:
    return float(value) if value is not None else None  # Numeric columns load as Decimal


def _open_reviews(db: Session, job_ids: list[UUID]) -> dict[UUID, int]:
    if not job_ids:
        return {}
    rows = db.execute(
        select(DocumentReviewItem.job_id, func.count())
        .where(DocumentReviewItem.job_id.in_(job_ids), DocumentReviewItem.status == "OPEN")
        .group_by(DocumentReviewItem.job_id)
    ).all()
    return {job_id: count for job_id, count in rows}


def review_item(item: DocumentReviewItem) -> ReviewItem:
    return ReviewItem(
        item_id=item.id, document_id=item.uploaded_document_id,
        item_type=cast(Literal["FIELD", "DOCUMENT_TYPE", "QUALITY"], item.item_type), field_name=item.field_name,
        reason=item.reason, ai_value=item.ai_value, ai_confidence=_num(item.ai_confidence),
        source_page=item.source_page, status=cast(Literal["OPEN", "RESOLVED"], item.status),
        decision=cast(ReviewDecision | None, item.decision), reviewer_value=item.reviewer_value,
        reviewer_note=item.reviewer_note, reviewed_at=item.reviewed_at, created_at=item.created_at,
    )


def _job_summary(job: DocumentProcessingJob, open_reviews: int = 0) -> JobSummary:
    return JobSummary(
        job_id=job.id,
        status=cast(JobStatus, job.status),
        stage=cast(JobStage | None, job.stage),
        detected_document_type=job.detected_document_type,
        classification_confidence=_num(job.classification_confidence),
        quality_status=cast(Literal["GOOD", "NEEDS_ATTENTION", "POOR"] | None, job.quality_status),
        open_review_items=open_reviews,
        pages_text_layer=job.pages_text_layer,
        pages_ocr=job.pages_ocr,
        ocr_mean_confidence=float(job.ocr_mean_confidence) if job.ocr_mean_confidence is not None else None,
        warning_count=job.warning_count,
        error_code=job.error_code,
        error_detail=job.error_detail,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


def _job_detail(db: Session, job: DocumentProcessingJob) -> JobDetail:
    items = db.scalars(select(DocumentReviewItem).where(DocumentReviewItem.job_id == job.id)
                       .order_by(DocumentReviewItem.created_at, DocumentReviewItem.field_name)).all()
    return JobDetail(
        **_job_summary(job, sum(i.status == "OPEN" for i in items)).model_dump(),
        classification_signals=list(job.classification_signals or []),
        quality_checks=[QualityCheck(**c) for c in job.quality_checks or []],
        review_items=[review_item(i) for i in items],
        extraction_schema_version=job.extraction_schema_version,
        pipeline_version=job.pipeline_version,
        warnings=list(job.warnings or []),
        pages=[PageDetail(**p) for p in job.page_details or []],
        fields=[
            DocumentField(
                field_id=f.id,
                field_name=f.field_name,
                raw_value=f.raw_value,
                normalized_value=f.normalized_value,
                validation_status=cast(FieldStatus, f.validation_status),
                validation_message=f.validation_message,
                source_page=f.source_page,
                extraction_method=cast(Literal["TEXT_LAYER", "OCR"] | None, f.extraction_method),
                confidence=float(f.confidence) if f.confidence is not None else None,
                engine=cast(Literal["LABEL_RULE", "PATTERN_RULE", "LLM_GROUNDED"] | None, f.engine),
                span_start=f.span_start,
                span_end=f.span_end,
                field_confidence=_num(f.field_confidence),
            )
            for f in job.fields
        ],
    )


def latest_job(db: Session, document_id: UUID) -> DocumentProcessingJob | None:
    return db.scalars(
        select(DocumentProcessingJob)
        .where(DocumentProcessingJob.uploaded_document_id == document_id)
        .order_by(DocumentProcessingJob.created_at.desc(), DocumentProcessingJob.id.desc())
        .limit(1)
    ).first()


def latest_jobs_for(db: Session, document_ids: list[UUID]) -> dict[UUID, DocumentProcessingJob]:
    if not document_ids:
        return {}
    rows = db.scalars(
        select(DocumentProcessingJob)
        .ext(distinct_on(DocumentProcessingJob.uploaded_document_id))
        .where(DocumentProcessingJob.uploaded_document_id.in_(document_ids))
        .order_by(
            DocumentProcessingJob.uploaded_document_id,
            DocumentProcessingJob.created_at.desc(),
            DocumentProcessingJob.id.desc(),
        )
    ).all()
    return {j.uploaded_document_id: j for j in rows}


def _summary(db: Session, doc: UploadedDocument, *, job: DocumentProcessingJob | None = None,
             job_loaded: bool = False, open_reviews: int | None = None) -> DocumentSummary:
    if not job_loaded:
        job = latest_job(db, doc.id)
    if job is not None and open_reviews is None:
        open_reviews = _open_reviews(db, [job.id]).get(job.id, 0)
    return DocumentSummary(
        document_id=doc.id,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        size_bytes=doc.size_bytes,
        scan_status=cast(Literal["CLEAN", "NOT_SCANNED", "QUARANTINED"], doc.scan_status),
        scan_engine=doc.scan_engine,
        page_count=doc.page_count,
        declared_purpose=cast(DeclaredPurpose | None, doc.declared_purpose),
        created_at=doc.created_at,
        expires_at=doc.expires_at,
        latest_job=_job_summary(job, open_reviews or 0) if job else None,
    )


def detail(db: Session, doc: UploadedDocument) -> DocumentDetail:
    job = latest_job(db, doc.id)
    summary = _summary(db, doc).model_dump(exclude={"latest_job"})
    return DocumentDetail(**summary, latest_job=_job_detail(db, job) if job else None)


# --- operations -----------------------------------------------------------------------------------


def _usable(doc: UploadedDocument | None, now: datetime) -> bool:
    return doc is not None and doc.deleted_at is None and doc.expires_at > now


def owned_document(db: Session, audit: AuditService, principal: Principal, document_id: UUID,
                   *, for_update: bool = False) -> UploadedDocument:
    query = select(UploadedDocument).where(UploadedDocument.id == document_id)
    if for_update:
        query = query.with_for_update()
    doc = db.scalars(query).first()
    if doc is None or not _usable(doc, datetime.now(UTC)) or doc.owner_user_id != principal.user_id:
        reason = "NOT_EXISTS" if doc is None else ("NOT_OWNER" if doc.owner_user_id != principal.user_id
                                                   else "NOT_EXISTS")
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="uploaded_document",
                     resource_ref=str(document_id), reason_code=reason)
        raise NotFoundError()
    return doc


def has_usable_documents(db: Session, principal: Principal) -> bool:
    return bool(
        db.scalar(
            select(UploadedDocument.id)
            .where(
                UploadedDocument.owner_user_id == principal.user_id,
                UploadedDocument.deleted_at.is_(None),
                UploadedDocument.expires_at > datetime.now(UTC),
            )
            .limit(1)
        )
    )


def read_own_documents(db: Session, principal: Principal, filename_contains: str | None = None,
                       *, document_ids: list[UUID] | None = None, storage: FileStorage | None = None,
                       ocr: OcrEngine | None = None) -> list[dict]:
    """Page text of the caller's usable uploads, newest first, for one chat answer. The text is read
    from the private file each time and held in memory only (no extracted text is ever persisted)."""
    settings = get_settings()
    query = (select(UploadedDocument)
             .where(UploadedDocument.owner_user_id == principal.user_id, UploadedDocument.deleted_at.is_(None),
                    UploadedDocument.expires_at > datetime.now(UTC))
             .order_by(UploadedDocument.created_at.desc())
             .limit(settings.chat_max_documents_read))
    wanted = (filename_contains or "").lower()
    files = storage or get_storage()
    engine = ocr or get_ocr_engine()
    deadline = time.monotonic() + settings.job_timeout_seconds
    documents = []
    candidates = [doc for doc in db.scalars(query)
                  if not (wanted and wanted not in doc.original_filename.lower())
                  and not (document_ids and doc.id not in document_ids)]
    jobs = latest_jobs_for(db, [doc.id for doc in candidates])
    for doc in candidates:
        job = jobs.get(doc.id)
        doc_type = job.detected_document_type if job is not None and job.status in TERMINAL_JOB_STATUSES else None
        try:
            pages = extract_pages(files.read(doc.storage_key), doc.mime_type, settings, engine, deadline)
        except (StorageError, PdfParseError, JobTimeoutError):
            pages = []
        documents.append({
            "document_id": doc.id,
            "filename": doc.original_filename,
            "document_type": None if doc_type == "UNRECOGNIZED" else doc_type,
            "pages": [{"page_number": p.page_number, "readable": p.readable, "text": p.text,
                       "handwritten": p.handwritten, "unclear_words": p.unclear_words} for p in pages],
        })
    return documents


def upload_options(settings: Settings, ocr: OcrEngine) -> UploadOptions:
    return UploadOptions(
        accepted_types=[AcceptedType(mime_type=m, extensions=e) for m, e in ACCEPTED_TYPES.items()],
        max_bytes=settings.max_upload_bytes, max_pdf_pages=settings.max_pdf_pages,
        max_image_megapixels=settings.max_image_megapixels, retention_days=settings.document_retention_days,
        scans_readable=ocr.available())


def upload(
    db: Session,
    audit: AuditService,
    settings: Settings,
    storage: FileStorage,
    principal: Principal,
    *,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    declared_purpose: str | None,
) -> tuple[DocumentSummary, bool]:
    """Returns (document, created). created=False: the caller already uploaded this exact file."""
    since = datetime.now(UTC) - timedelta(hours=1)
    recent = (
        db.scalar(
            select(func.count()).select_from(UploadedDocument)
            .where(UploadedDocument.owner_user_id == principal.user_id, UploadedDocument.created_at >= since)
        )
        or 0
    )
    if recent >= settings.document_uploads_per_hour:
        raise RateLimitedError("Too many uploads. Please try again later.", headers={"Retry-After": "600"})

    rate_limits.enforce_hourly(db, principal.user_id, "DOCUMENT_UPLOAD_REJECTED", settings.rejected_uploads_per_hour,
                               "Too many files were refused. Please try again later.")

    try:
        checked = validate_upload(filename, content_type, data, settings)
    except AppError as exc:
        issue = exc.details[0]["issue"] if exc.details else exc.code
        audit.record("DOCUMENT_UPLOAD_REJECTED", AuditOutcome.FAILURE, actor=principal,
                     resource_type="uploaded_document", reason_code=str(issue)[:50],
                     metadata={"mime_type": (content_type or "")[:60], "size_bytes": len(data)})
        raise

    digest = hashlib.sha256(data).hexdigest()
    now = datetime.now(UTC)
    existing = db.scalars(
        select(UploadedDocument).where(
            UploadedDocument.owner_user_id == principal.user_id,
            UploadedDocument.content_sha256 == digest,
            UploadedDocument.deleted_at.is_(None),
            UploadedDocument.expires_at > now,
        )
    ).first()
    if existing is not None:
        if existing.scan_status == "QUARANTINED":
            raise FileQuarantinedError(details=[{"field": "document_id", "issue": str(existing.id)}])
        return _summary(db, existing), False

    scan = build_scanner(settings).scan(data)
    UPLOAD_SCANS.inc(result=scan.verdict)
    scan_status, scan_engine = "NOT_SCANNED", None
    if scan.verdict == "ERROR":
        logger.warning("upload_scan_failed", extra={"error_type": scan.error})
        if settings.malware_scan_required:
            audit.record("DOCUMENT_UPLOAD_REJECTED", AuditOutcome.FAILURE, actor=principal,
                         resource_type="uploaded_document", reason_code="SCAN_UNAVAILABLE",
                         metadata={"mime_type": checked.mime_type, "size_bytes": len(data)})
            raise ScanUnavailableError()
        scan_engine = scan.engine  # configured but unreachable, and not required: stored as NOT_SCANNED
    elif scan.verdict in ("CLEAN", "INFECTED"):
        scan_status, scan_engine = ("QUARANTINED" if scan.verdict == "INFECTED" else "CLEAN"), scan.engine
    quarantined = scan_status == "QUARANTINED"

    key = storage.new_key(quarantine=quarantined)
    try:
        storage.save(key, data)
    except StorageError as exc:
        logger.error("document_store_failed", extra={"error_type": str(exc)})
        raise UploadFailedError() from None
    doc = UploadedDocument(
        owner_user_id=principal.user_id,
        original_filename=checked.display_name,
        storage_key=key,
        mime_type=checked.mime_type,
        size_bytes=len(data),
        page_count=checked.page_count,
        content_sha256=digest,
        declared_purpose=declared_purpose,
        expires_at=now + timedelta(days=settings.document_retention_days),
        scan_status=scan_status,
        scan_engine=scan_engine,
        scan_signature=scan.signature if quarantined else None,
        scanned_at=now if scan_status != "NOT_SCANNED" else None,
    )
    try:
        db.add(doc)
        db.flush()
        meta = {"mime_type": checked.mime_type, "size_bytes": len(data), "scan_result": scan_status}
        if quarantined:
            audit.add_to_transaction(db, "DOCUMENT_QUARANTINED", AuditOutcome.DENIED, actor=principal,
                                     resource_type="uploaded_document", resource_ref=str(doc.id),
                                     reason_code="MALWARE_DETECTED", metadata=meta)
        else:
            audit.add_to_transaction(db, "DOCUMENT_UPLOADED", AuditOutcome.SUCCESS, actor=principal,
                                     resource_type="uploaded_document", resource_ref=str(doc.id), metadata=meta)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        storage.delete(key)
        concurrent = db.scalars(
            select(UploadedDocument).where(
                UploadedDocument.owner_user_id == principal.user_id,
                UploadedDocument.content_sha256 == digest,
                UploadedDocument.deleted_at.is_(None),
                UploadedDocument.expires_at > now,
            )
        ).first()
        if concurrent is not None:
            return _summary(db, concurrent), False
        logger.error("document_row_failed", extra={"error_type": type(exc).__name__})
        raise UploadFailedError() from None
    except SQLAlchemyError as exc:
        db.rollback()
        storage.delete(key)  # no orphan file without its row
        logger.error("document_row_failed", extra={"error_type": type(exc).__name__})
        raise UploadFailedError() from None
    db.refresh(doc)
    if quarantined:
        logger.warning("upload_quarantined", extra={"document_id": str(doc.id), "scan_engine": scan.engine})
        raise FileQuarantinedError(details=[{"field": "document_id", "issue": str(doc.id)}])
    return _summary(db, doc), True


class DocumentInUseError(AppError):
    status_code = 409
    code = "DOCUMENT_IN_USE"
    message = ("This document is linked to a support case, a checklist, a claim, an appeal or an authorization "
               "request, so it can't be removed now.")


def delete_document(db: Session, audit: AuditService, storage: FileStorage, principal: Principal,
                    document_id: UUID) -> None:
    """Removes the owner's document now, the same way retention does later: values and quotes are deleted, the
    row is marked deleted, then the file goes. Refused while a support case or a checklist relies on it."""
    from app.services import retention_service  # local import: avoids a service import cycle

    doc = owned_document(db, audit, principal, document_id, for_update=True)
    job = latest_job(db, doc.id)
    if job is not None and job.status not in TERMINAL_JOB_STATUSES:
        db.rollback()
        raise JobAlreadyRunningError()
    now = datetime.now(UTC)
    linked = db.scalar(select(UploadedDocument.id).where(UploadedDocument.id == doc.id,
                                                         retention_service.protected(now)))
    if linked or db.scalar(select(ChecklistDocument.checklist_id)
                           .where(ChecklistDocument.uploaded_document_id == doc.id).limit(1)):
        db.rollback()
        raise DocumentInUseError()
    job_ids = select(DocumentProcessingJob.id).where(DocumentProcessingJob.uploaded_document_id == doc.id)
    db.execute(delete(ExtractedField).where(ExtractedField.job_id.in_(job_ids)))
    db.execute(delete(DocumentReviewItem).where(DocumentReviewItem.uploaded_document_id == doc.id))
    retention_service.purge_denials(db, [doc.id])
    doc.deleted_at = now
    key = doc.storage_key
    audit.add_to_transaction(db, "DOCUMENT_DELETED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="uploaded_document", resource_ref=str(document_id))
    db.commit()
    try:
        storage.delete(key)
    except StorageError:  # the row is already gone for everyone; the leftover file is reported, not hidden
        logger.error("document_file_delete_failed", extra={"document_id": str(document_id)})


def list_documents(db: Session, principal: Principal, limit: int = 50) -> DocumentPage:
    now = datetime.now(UTC)
    docs = db.scalars(
        select(UploadedDocument)
        .where(UploadedDocument.owner_user_id == principal.user_id, UploadedDocument.deleted_at.is_(None),
               UploadedDocument.expires_at > now)
        .order_by(UploadedDocument.created_at.desc())
        .limit(limit)
    ).all()
    jobs = latest_jobs_for(db, [d.id for d in docs])
    reviews = _open_reviews(db, [j.id for j in jobs.values()])
    return DocumentPage(items=[
        _summary(db, d, job=jobs.get(d.id), job_loaded=True,
                 open_reviews=reviews.get(jobs[d.id].id, 0) if d.id in jobs else 0)
        for d in docs
    ])


def authorize_read(db: Session, audit: AuditService, principal: Principal,
                    document_id: UUID) -> tuple[UploadedDocument, bool]:
    """Returns (document, read by staff who don't own it)."""
    from app.services import support_case_service  # local import: avoids a service import cycle

    doc = db.get(UploadedDocument, document_id)
    if (doc is not None and doc.owner_user_id != principal.user_id and _usable(doc, datetime.now(UTC))
            and support_case_service.case_linked(db, principal, document_id=document_id)):
        return doc, True
    return owned_document(db, audit, principal, document_id), False


def _authorize_download(db: Session, audit: AuditService, principal: Principal,
                        document_id: UUID) -> UploadedDocument:
    """The read rule, plus files attached to a claim, appeal or authorization request this person works on. Those
    stay available until retention removes them, even if the owner's own period has ended."""
    from app.services import attachments  # local import: avoids a service import cycle

    if attachments.downloadable(db, principal, document_id):
        return db.get_one(UploadedDocument, document_id)
    return authorize_read(db, audit, principal, document_id)[0]


def get_document(db: Session, audit: AuditService, principal: Principal, document_id: UUID) -> DocumentDetail:
    doc, is_case_linked = authorize_read(db, audit, principal, document_id)
    if is_case_linked:
        # The assigned agent of a case linking this document (documents:read:case_linked, doc 06 §3.6).
        audit.record("DOCUMENT_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="uploaded_document",
                     resource_ref=str(document_id))
    return detail(db, doc)


def read_text(db: Session, audit: AuditService, settings: Settings, storage: FileStorage, ocr: OcrEngine,
              principal: Principal, document_id: UUID) -> DocumentText:
    """Same access rule as get_document. The text is held in memory for this response only."""
    doc, _ = authorize_read(db, audit, principal, document_id)
    if doc.scan_status == "QUARANTINED":
        raise DocumentQuarantinedError()
    rate_limits.enforce_hourly(db, principal.user_id, "DOCUMENT_TEXT_VIEWED", settings.document_reads_per_hour,
                               "Too many pages were opened. Please try again later.")
    deadline = time.monotonic() + settings.job_timeout_seconds
    try:
        pages = extract_pages(storage.read(doc.storage_key), doc.mime_type, settings, ocr, deadline)
    except (StorageError, PdfParseError, JobTimeoutError):
        pages = []
    audit.record("DOCUMENT_TEXT_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="uploaded_document",
                 resource_ref=str(document_id))
    return DocumentText(document_id=document_id, pages=[
        DocumentTextPage(page_number=p.page_number, text=p.text, readable=p.readable, handwritten=p.handwritten,
                         unclear_words=p.unclear_words)
        for p in pages
    ])


def request_analysis(db: Session, audit: AuditService, settings: Settings, principal: Principal,
                     document_id: UUID) -> tuple[AnalyzeResponse, UUID]:
    """Creates a QUEUED processing job and, in the same transaction, a background job for it (IHSA 2.0
    Phase 6). Returns (response, background job id). The document row is locked so concurrent requests
    can't both create a job."""
    doc = owned_document(db, audit, principal, document_id, for_update=True)
    if doc.scan_status == "QUARANTINED":
        db.rollback()
        raise DocumentQuarantinedError()
    job = latest_job(db, doc.id)
    now = datetime.now(UTC)
    if job is not None and job.status not in TERMINAL_JOB_STATUSES:
        stale_after = timedelta(seconds=2 * settings.job_timeout_seconds)
        if now - job.created_at < stale_after:
            db.rollback()
            raise JobAlreadyRunningError(details=[{"field": "job_id", "issue": str(job.id)}])
        # The process that owned this job stopped (e.g. a restart): close it honestly, then re-run.
        pipeline.transition(job, "FAILED")
        job.error_code, job.error_detail, job.completed_at = "TIMEOUT", "Processing was interrupted.", now

    since = now - timedelta(hours=1)
    recent = (
        db.scalar(
            select(func.count()).select_from(DocumentProcessingJob)
            .where(DocumentProcessingJob.requested_by_user_id == principal.user_id,
                   DocumentProcessingJob.created_at >= since)
        )
        or 0
    )
    if recent >= settings.document_analyses_per_hour:
        db.rollback()
        raise RateLimitedError("Too many analysis requests. Please try again later.", headers={"Retry-After": "600"})

    new = DocumentProcessingJob(uploaded_document_id=doc.id, requested_by_user_id=principal.user_id, status="QUEUED")
    db.add(new)
    db.flush()
    background_id = job_queue.enqueue(db, "document_analysis", {"processing_job_id": str(new.id)},
                                      f"document_analysis:{new.id}", settings.job_max_attempts)
    audit.add_to_transaction(db, "DOCUMENT_ANALYSIS_REQUESTED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="uploaded_document", resource_ref=str(doc.id))
    db.commit()
    db.refresh(new)
    return (AnalyzeResponse(job_id=new.id, status=cast(JobStatus, new.status), created_at=new.created_at),
            background_id)


# --- IHSA 2.0 Phase 10: short-lived signed download links ------------------------------------------


class LinkNotValidError(AppError):
    status_code = 410
    code = "DOWNLOAD_LINK_INVALID"
    message = "This download link has expired or isn't valid. Open the document again to get a new link."


def create_download_link(db: Session, audit: AuditService, settings: Settings, principal: Principal,
                         document_id: UUID) -> DownloadLink:
    """The link is to the API, never to the storage bucket."""
    doc = _authorize_download(db, audit, principal, document_id)
    if doc.scan_status == "QUARANTINED":
        raise DocumentQuarantinedError()
    token, expires = links.sign(settings.jwt_secret.get_secret_value(), doc.id, principal.user_id,
                                principal.token_jti, settings.document_link_ttl_seconds)
    audit.record("DOCUMENT_LINK_CREATED", AuditOutcome.SUCCESS, actor=principal, resource_type="uploaded_document",
                 resource_ref=str(document_id), metadata={"expires_in_seconds": settings.document_link_ttl_seconds})
    return DownloadLink(document_id=doc.id, url=f"/api/v1/documents/download/{token}",
                        expires_at=datetime.fromtimestamp(expires, UTC),
                        expires_in_seconds=settings.document_link_ttl_seconds)


def download_by_link(db: Session, audit: AuditService, settings: Settings, storage: FileStorage,
                     token: str) -> tuple[UploadedDocument, bytes]:
    """Checks the link, then the reader's access as it is now, then audits the download."""
    try:
        claims = links.verify(settings.jwt_secret.get_secret_value(), token)
    except links.LinkError as exc:
        audit.record("DOCUMENT_DOWNLOAD_DENIED", AuditOutcome.DENIED, resource_type="uploaded_document",
                     reason_code=f"LINK_{exc.reason}")
        raise LinkNotValidError() from None
    principal = None
    if not user_repository.is_token_revoked(db, claims.token_jti):
        principal = load_principal(db, claims.user_id, claims.token_jti, datetime.fromtimestamp(claims.expires_at, UTC))
    if principal is None:
        audit.record("DOCUMENT_DOWNLOAD_DENIED", AuditOutcome.DENIED, resource_type="uploaded_document",
                     resource_ref=str(claims.document_id), reason_code="LINK_SIGNED_OUT")
        raise LinkNotValidError()
    try:
        doc = _authorize_download(db, audit, principal, claims.document_id)
    except NotFoundError:
        raise LinkNotValidError() from None  # access ended since the link was made (ACCESS_DENIED audited)
    if doc.scan_status == "QUARANTINED":
        raise DocumentQuarantinedError()
    try:
        data = storage.read(doc.storage_key)
    except StorageError:
        logger.error("document_download_read_failed", extra={"document_id": str(doc.id)})
        raise
    audit.record("DOCUMENT_DOWNLOADED", AuditOutcome.SUCCESS, actor=principal, resource_type="uploaded_document",
                 resource_ref=str(doc.id), metadata={"size_bytes": len(data), "mime_type": doc.mime_type})
    return doc, data

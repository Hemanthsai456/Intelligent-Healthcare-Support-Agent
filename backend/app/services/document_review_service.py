"""Document review queue (IHSA 2.0 Phase 3).

Values the pipeline isn't sure about (low field confidence, a conflict, an illegible value, an unclear
document type or a poor-quality file) wait here for a person. Only the support agent assigned to a
non-cancelled case that links the document can see or decide an item, the same rule as reading the
document itself; anyone else gets 404, so IDs can't be probed. A decision is stored next to the AI
value and never overwrites it or the extracted field. It records what a person checked; it is not an
approval or denial of anything."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core.exceptions import AppError, NotFoundError
from app.models import (
    DocumentProcessingJob,
    DocumentReviewItem,
    SupportCase,
    SupportCaseDocument,
    UploadedDocument,
)
from app.models.enums import AuditOutcome
from app.schemas.document import ReviewDecisionRequest, ReviewQueue, ReviewQueueItem
from app.services import document_service
from app.services.audit_service import AuditService
from app.services.document_service import review_item


class ReviewSupersededError(AppError):
    status_code = 409
    code = "REVIEW_SUPERSEDED"
    message = "The document was analyzed again; review the newer result instead."


class ReviewAlreadyResolvedError(AppError):
    status_code = 409
    code = "REVIEW_ALREADY_RESOLVED"
    message = "This item has already been reviewed."


def _linked_documents(db: Session, principal: Principal) -> dict[UUID, list[str]]:
    """Document id → case numbers, for the caller's assigned cases that aren't finished."""
    if principal.role != "SUPPORT_AGENT":
        return {}
    rows = db.execute(
        select(SupportCaseDocument.uploaded_document_id, SupportCase.case_number)
        .join(SupportCase, SupportCase.id == SupportCaseDocument.case_id)
        .where(SupportCase.assigned_to_user_id == principal.user_id, SupportCase.status.not_in(("CLOSED", "CANCELLED")))
    ).all()
    linked: dict[UUID, list[str]] = {}
    for document_id, case_number in rows:
        linked.setdefault(document_id, []).append(case_number)
    return linked


def queue(db: Session, principal: Principal, status: str = "OPEN", limit: int = 100) -> ReviewQueue:
    linked = _linked_documents(db, principal)
    if not linked:
        return ReviewQueue(items=[], open_count=0)
    now = datetime.now(UTC)
    latest = [j.id for j in document_service.latest_jobs_for(db, list(linked)).values()]
    rows = db.execute(
        select(DocumentReviewItem, UploadedDocument.original_filename, DocumentProcessingJob.detected_document_type)
        .join(UploadedDocument, UploadedDocument.id == DocumentReviewItem.uploaded_document_id)
        .join(DocumentProcessingJob, DocumentProcessingJob.id == DocumentReviewItem.job_id)
        .where(DocumentReviewItem.job_id.in_(latest), DocumentReviewItem.status == status,
               UploadedDocument.deleted_at.is_(None), UploadedDocument.expires_at > now)
        .order_by(DocumentReviewItem.created_at, DocumentReviewItem.field_name)
        .limit(limit)
    ).all()
    items = [
        ReviewQueueItem(**review_item(item).model_dump(), filename=filename, detected_document_type=doc_type,
                        case_numbers=sorted(linked[item.uploaded_document_id]))
        for item, filename, doc_type in rows
    ]
    open_count = len(items) if status == "OPEN" else sum(
        1 for _ in db.scalars(select(DocumentReviewItem.id).where(
            DocumentReviewItem.job_id.in_(latest), DocumentReviewItem.status == "OPEN")))
    return ReviewQueue(items=items, open_count=open_count)


def decide(db: Session, audit: AuditService, principal: Principal, item_id: UUID,
           body: ReviewDecisionRequest) -> ReviewQueueItem:
    item = db.scalars(select(DocumentReviewItem).where(DocumentReviewItem.id == item_id).with_for_update()).first()
    linked = _linked_documents(db, principal)
    doc = db.get(UploadedDocument, item.uploaded_document_id) if item is not None else None
    usable = doc is not None and doc.deleted_at is None and doc.expires_at > datetime.now(UTC)
    if item is None or doc is None or item.uploaded_document_id not in linked or not usable:
        db.rollback()
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="document_review_item",
                     resource_ref=str(item_id), reason_code="NOT_CASE_LINKED")
        raise NotFoundError()
    current = document_service.latest_job(db, item.uploaded_document_id)
    if current is None or current.id != item.job_id:
        db.rollback()
        raise ReviewSupersededError()
    if item.status == "RESOLVED":
        db.rollback()
        raise ReviewAlreadyResolvedError()
    item.status = "RESOLVED"
    item.decision = body.decision
    item.reviewer_value = (body.reviewer_value or "").strip() or None if body.decision == "CORRECTED" else None
    item.reviewer_note = (body.note or "").strip() or None
    item.reviewed_by_user_id = principal.user_id
    item.reviewed_at = datetime.now(UTC)
    audit.add_to_transaction(db, "DOCUMENT_REVIEW_DECIDED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="document_review_item", resource_ref=str(item.id),
                             metadata={"decision": body.decision, "item_type": item.item_type,
                                       "field_name": item.field_name,
                                       "document_ids": [str(item.uploaded_document_id)]})
    db.commit()
    db.refresh(item)
    job = db.get(DocumentProcessingJob, item.job_id)
    return ReviewQueueItem(**review_item(item).model_dump(), filename=doc.original_filename,
                           detected_document_type=job.detected_document_type if job else None,
                           case_numbers=sorted(linked[item.uploaded_document_id]))

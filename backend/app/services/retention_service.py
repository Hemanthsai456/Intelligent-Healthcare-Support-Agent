"""Retention cleanup (NFR-021, SEC-13). Run as a scheduled maintenance job:
`python -m scripts.cleanup_expired [--dry-run]`.

- Conversation sessions (messages, citations, feedback by cascade): deleted once `expires_at` passes.
- Uploaded documents past `expires_at`: file deleted from private storage, extracted field values
  deleted, row soft-deleted (`deleted_at`). Kept while linked to a non-terminal support case, claim, appeal
  or authorization request, or to one closed less than 30 days ago (SEC-13).
- Notifications older than 90 days, read or not: the records they point to stay.
- Revoked tokens past `expires_at` (the token can't be used any more anyway).
- Audit events are NOT purged here: audit_logs is append-only for the application role (DB trigger);
  the 365-day purge needs a separate maintenance role (SEC-17), not provisioned in this prototype.
Job metadata (status, page counts, warning codes) and checklists stay: they contain no document text."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.documents.storage import FileStorage, StorageError
from app.models import (
    ChecklistEvidenceLink,
    Claim,
    ClaimAppeal,
    ClaimAppealDocument,
    ClaimDocument,
    ConversationSession,
    DenialNotice,
    DenialRelatedDocument,
    DenialStatement,
    DocumentProcessingJob,
    DocumentReviewItem,
    ExtractedField,
    Notification,
    PriorAuthorization,
    PriorAuthorizationDocument,
    RevokedToken,
    SupportCase,
    SupportCaseDocument,
    UploadedDocument,
)

logger = logging.getLogger(__name__)
CASE_GRACE = timedelta(days=30)
NOTIFICATION_PERIOD = timedelta(days=90)


@dataclass
class CleanupReport:
    sessions_deleted: int = 0
    documents_expired: int = 0
    documents_kept_for_open_cases: int = 0
    fields_deleted: int = 0
    files_deleted: int = 0
    file_errors: int = 0
    revoked_tokens_deleted: int = 0
    notifications_deleted: int = 0
    dry_run: bool = False


def _protected(now: datetime):
    """Documents linked to a case, claim, appeal or authorization request that is still open, or was closed less than 30
    days ago."""
    case = exists().where(
        SupportCaseDocument.uploaded_document_id == UploadedDocument.id,
        SupportCaseDocument.case_id == SupportCase.id,
        or_(SupportCase.status.not_in(("CLOSED", "CANCELLED")),
            SupportCase.updated_at > now - CASE_GRACE),
    )
    claim = exists().where(
        ClaimDocument.uploaded_document_id == UploadedDocument.id, ClaimDocument.claim_id == Claim.id,
        or_(Claim.status.not_in(("PROCESSED_PAID", "PROCESSED_DENIED", "CANCELLED")),
            Claim.last_status_change_at > now - CASE_GRACE),
    )
    request = exists().where(
        PriorAuthorizationDocument.uploaded_document_id == UploadedDocument.id,
        PriorAuthorizationDocument.authorization_id == PriorAuthorization.id,
        or_(PriorAuthorization.status.not_in(("APPROVED", "DENIED", "CANCELLED")),
            PriorAuthorization.last_status_change_at > now - CASE_GRACE),
    )
    appeal = exists().where(
        ClaimAppealDocument.uploaded_document_id == UploadedDocument.id,
        ClaimAppealDocument.appeal_id == ClaimAppeal.id,
        or_(ClaimAppeal.status.not_in(("OVERTURNED", "UPHELD", "WITHDRAWN")),
            ClaimAppeal.last_status_change_at > now - CASE_GRACE),
    )
    return or_(case, claim, appeal, request)


_DELETE_BATCH = 500


def _chunks(items: list, size: int = _DELETE_BATCH):
    for idx in range(0, len(items), size):
        yield items[idx : idx + size]


def purge_denials(db: Session, document_ids: list) -> None:
    """Everything quoted from or typed about a denial notice goes with its document, including the values another
    notice was compared with. Corrections and compared documents go by cascade; support cases keep their row."""
    job_ids = select(DocumentProcessingJob.id).where(DocumentProcessingJob.uploaded_document_id.in_(document_ids))
    db.execute(delete(DenialStatement).where(DenialStatement.job_id.in_(job_ids)))
    db.execute(delete(DenialRelatedDocument).where(DenialRelatedDocument.uploaded_document_id.in_(document_ids)))
    db.execute(delete(DenialNotice).where(DenialNotice.uploaded_document_id.in_(document_ids)))


def protected(now: datetime):
    return _protected(now)


def run(db: Session, storage: FileStorage, *, now: datetime | None = None, dry_run: bool = False) -> CleanupReport:
    now = now or datetime.now(UTC)
    report = CleanupReport(dry_run=dry_run)
    expired_doc = and_(UploadedDocument.deleted_at.is_(None), UploadedDocument.expires_at <= now)

    session_ids = list(db.scalars(select(ConversationSession.id).where(ConversationSession.expires_at <= now)))
    report.sessions_deleted = len(session_ids)
    report.documents_kept_for_open_cases = db.scalar(
        select(func.count()).select_from(UploadedDocument).where(expired_doc, _protected(now))
    )
    docs = list(db.scalars(select(UploadedDocument).where(expired_doc, ~_protected(now))))
    report.documents_expired = len(docs)
    token_ids = list(db.scalars(select(RevokedToken.jti).where(RevokedToken.expires_at <= now)))
    report.revoked_tokens_deleted = len(token_ids)
    old_notifications = Notification.created_at <= now - NOTIFICATION_PERIOD
    report.notifications_deleted = db.scalar(
        select(func.count()).select_from(Notification).where(old_notifications))
    if dry_run:
        return report

    for batch in _chunks(session_ids):
        db.execute(delete(ConversationSession).where(ConversationSession.id.in_(batch)))
    doc_ids = [doc.id for doc in docs]
    for batch in _chunks(doc_ids):
        job_ids = select(DocumentProcessingJob.id).where(DocumentProcessingJob.uploaded_document_id.in_(batch))
        report.fields_deleted += db.execute(delete(ExtractedField).where(ExtractedField.job_id.in_(job_ids))).rowcount
        # Review items copy field values (IHSA 2.0 Phase 3), so they go with the fields.
        db.execute(delete(DocumentReviewItem).where(DocumentReviewItem.uploaded_document_id.in_(batch)))
        purge_denials(db, batch)
        # Checklist evidence links quote values from the document (IHSA 2.0 Phase 4).
        db.execute(delete(ChecklistEvidenceLink).where(ChecklistEvidenceLink.uploaded_document_id.in_(batch)))
    for doc in docs:
        doc.deleted_at = now
    db.execute(delete(Notification).where(old_notifications))
    for batch in _chunks(token_ids):
        db.execute(delete(RevokedToken).where(RevokedToken.jti.in_(batch)))
    db.commit()
    # Files go after the commit: a crash here leaves an orphan file (logged), never a row without its file.
    for doc in docs:
        try:
            storage.delete(doc.storage_key)
            report.files_deleted += 1
        except StorageError:
            report.file_errors += 1
            logger.error("retention_file_delete_failed", extra={"document_id": str(doc.id)})
    return report

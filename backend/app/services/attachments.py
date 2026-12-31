"""Documents attached to a claim, an appeal or a prior authorization request.

Only the person who uploaded a document can attach it. Attaching lets the insurer's staff download that one file, and
colleagues at the same clinic too when the clinic attached it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core.exceptions import AppError
from app.models import (
    Claim,
    ClaimAppeal,
    ClaimAppealDocument,
    ClaimDocument,
    PriorAuthorization,
    PriorAuthorizationDocument,
    UploadedDocument,
)
from app.models.enums import Role
from app.schemas.claim_operations import AttachedDocument

Link = type[ClaimDocument] | type[PriorAuthorizationDocument] | type[ClaimAppealDocument]
_PARENT = {ClaimDocument: ClaimDocument.claim_id, ClaimAppealDocument: ClaimAppealDocument.appeal_id,
           PriorAuthorizationDocument: PriorAuthorizationDocument.authorization_id}


class AttachmentError(AppError):
    status_code = 422
    code = "ATTACHMENT_NOT_USABLE"
    message = "One of the documents can't be attached. Upload it again and retry."


def attach(db: Session, principal: Principal, link: Link, parent_id: UUID, document_ids: list[UUID]) -> None:
    """Adds the documents inside the caller's transaction. Someone else's document looks the same as a missing one."""
    if not document_ids:
        return
    usable = set(db.scalars(
        select(UploadedDocument.id).where(
            UploadedDocument.id.in_(document_ids), UploadedDocument.owner_user_id == principal.user_id,
            UploadedDocument.deleted_at.is_(None), UploadedDocument.expires_at > datetime.now(UTC),
            UploadedDocument.scan_status != "QUARANTINED")
        .with_for_update()))  # so a document can't be deleted while it is being attached
    if usable != set(document_ids):
        db.rollback()
        raise AttachmentError()
    rows = [{_PARENT[link].key: parent_id, "uploaded_document_id": d} for d in document_ids]
    db.execute(insert(link).values(rows).on_conflict_do_nothing())


def listed(db: Session, link: Link, parent_id: UUID) -> list[AttachedDocument]:
    rows = db.execute(select(UploadedDocument, link.linked_at)
                      .join(link, link.uploaded_document_id == UploadedDocument.id)
                      .where(_PARENT[link] == parent_id).order_by(link.linked_at, UploadedDocument.original_filename))
    return [AttachedDocument(document_id=d.id, original_filename=d.original_filename, mime_type=d.mime_type,
                             size_bytes=d.size_bytes, attached_at=at, available=d.deleted_at is None)
            for d, at in rows]


def downloadable(db: Session, principal: Principal, document_id: UUID) -> bool:
    """Whether this person may download a file they don't own because it is attached to something they work on."""
    claim = (select(ClaimDocument.claim_id).join(Claim, Claim.id == ClaimDocument.claim_id)
             .where(ClaimDocument.uploaded_document_id == document_id))
    request = (select(PriorAuthorizationDocument.authorization_id)
               .join(PriorAuthorization, PriorAuthorization.id == PriorAuthorizationDocument.authorization_id)
               .where(PriorAuthorizationDocument.uploaded_document_id == document_id))
    appeal = (select(ClaimAppealDocument.appeal_id)
              .join(ClaimAppeal, ClaimAppeal.id == ClaimAppealDocument.appeal_id)
              .join(Claim, Claim.id == ClaimAppeal.claim_id)
              .where(ClaimAppealDocument.uploaded_document_id == document_id))
    if principal.role == Role.PROVIDER and principal.organization_id is not None:
        claim = claim.where(Claim.provider_organization_id == principal.organization_id)
        request = request.where(PriorAuthorization.provider_organization_id == principal.organization_id)
        # The member's own appeal files stay between the member and the insurer.
        appeal = appeal.where(Claim.provider_organization_id == principal.organization_id,
                              ClaimAppeal.filed_by == Role.PROVIDER.value)
    elif principal.role != Role.CLAIMS_PROCESSOR:
        return False
    return bool(db.scalar(select(UploadedDocument.id).where(
        UploadedDocument.id == document_id, UploadedDocument.deleted_at.is_(None),
        or_(claim.exists(), request.exists(), appeal.exists()))))

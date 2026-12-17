from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.rag.embeddings import get_embedder
from app.schemas.common import ErrorResponse
from app.schemas.knowledge import (
    KnowledgeSearchResponse,
    PlanDocumentDetail,
    PlanDocumentSummary,
    VersionComparison,
    VersionedDocument,
)
from app.services import knowledge_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

Reader = Annotated[Principal, Depends(require_any_permission(Permission.KNOWLEDGE_READ))]
Db = Annotated[Session, Depends(get_db)]
_ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}}


@router.get("/documents", response_model=list[PlanDocumentSummary], responses=_ERRORS,
            summary="Plan documents I may read (members: general documents and my own plan)")
def list_documents(db: Db, principal: Reader) -> list[PlanDocumentSummary]:
    return knowledge_service.list_documents(db, principal)


@router.get("/documents/{document_id}", response_model=PlanDocumentDetail, responses=_ERRORS,
            summary="Read one plan document, by section")
def get_document(document_id: UUID, db: Db, principal: Reader,
                 audit: Annotated[AuditService, Depends(get_audit_service)]) -> PlanDocumentDetail:
    return knowledge_service.get_document(db, audit, principal, document_id)


# --- IHSA 2.0 Phase 5 ----------------------------------------------------------------------------------

Comparer = Annotated[Principal, Depends(require_any_permission(Permission.POLICY_CHANGES_READ))]
DocumentType = Literal["BENEFIT_GUIDE", "FAQ", "PROCESS_MANUAL", "PA_REQUIREMENTS", "CLAIMS_GUIDE",
                       "SUPPORT_PROCEDURE"]  # = app.models.knowledge.DOCUMENT_TYPES


@router.get("/search", response_model=KnowledgeSearchResponse, responses=_ERRORS,
            summary="Search plan documents, with document-type and effective-date filters")
def search_documents(
    db: Db, principal: Reader, audit: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_settings)],
    q: Annotated[str, Query(min_length=2, max_length=300)],
    document_type: DocumentType | None = None,
    as_of: Annotated[date | None, Query(description="Show the versions in effect on this date (default today)")] = None,
    include_superseded: Annotated[bool, Query(description="Staff and providers: also list older versions")] = False,
) -> KnowledgeSearchResponse:
    return knowledge_service.search_documents(db, settings, get_embedder(), audit, principal, q=q,
                                              document_type=document_type, as_of=as_of,
                                              include_superseded=include_superseded)


@router.get("/versions", response_model=list[VersionedDocument], responses=_ERRORS,
            summary="Documents that have more than one version")
def versioned_documents(db: Db, principal: Comparer) -> list[VersionedDocument]:
    return knowledge_service.versioned_documents(db, principal)


@router.get("/versions/{document_key}/compare", response_model=VersionComparison, responses=_ERRORS,
            summary="What changed between two versions, and which documentation requirements are affected")
def compare_versions(
    document_key: Annotated[str, Path(max_length=80, pattern=r"^[a-z0-9-]+$")],
    db: Db, principal: Comparer, audit: Annotated[AuditService, Depends(get_audit_service)],
    from_version: Annotated[str | None, Query(max_length=30)] = None,
    to_version: Annotated[str | None, Query(max_length=30)] = None,
) -> VersionComparison:
    return knowledge_service.compare_versions(db, audit, principal, document_key, from_version, to_version)

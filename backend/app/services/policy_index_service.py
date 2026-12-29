"""Indexing of the policies used as evidence for denial notices (Phase 3). The files come only from the server's own
policy folder and its manifest: nothing can be uploaded or named by path through the API."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.models import KnowledgeDocument, Plan
from app.models.enums import AuditOutcome
from app.models.knowledge import DENIAL_POLICY
from app.rag.embeddings import Embedder
from app.rag.errors import IngestionError
from app.rag.ingest import IngestReport, ingest_corpus, load_manifest
from app.schemas.denial_evidence import PolicyDocument, ReindexResult
from app.services.audit_service import AuditService


class PolicyIndexError(AppError):
    status_code = 500
    code = "POLICY_INDEX_UNAVAILABLE"
    message = "The policy folder couldn't be read. Nothing was changed."


def ingest(db: Session, settings: Settings, embedder: Embedder, *, force: frozenset[str] = frozenset()) -> IngestReport:
    return ingest_corpus(db, embedder, Path(settings.policy_knowledge_dir), chunk_words=settings.policy_chunk_words,
                         overlap_words=settings.policy_chunk_overlap_words, collection=DENIAL_POLICY, force=force)


def list_policies(db: Session) -> list[PolicyDocument]:
    rows = db.execute(select(KnowledgeDocument, Plan.plan_code).outerjoin(Plan, Plan.id == KnowledgeDocument.plan_id)
                      .where(KnowledgeDocument.collection == DENIAL_POLICY)
                      .order_by(KnowledgeDocument.title, KnowledgeDocument.version)).all()
    names = set(PolicyDocument.model_fields) - {"document_id", "plan_code"}
    return [PolicyDocument(document_id=d.id, plan_code=code, **{n: getattr(d, n) for n in names}) for d, code in rows]


def reindex(db: Session, audit: AuditService, settings: Settings, embedder: Embedder, principal: Principal,
            document_key: str | None) -> ReindexResult:
    try:
        if document_key and document_key not in {e.document_key
                                                 for e in load_manifest(Path(settings.policy_knowledge_dir))}:
            raise NotFoundError()
        report = ingest(db, settings, embedder, force=frozenset({document_key} if document_key else ()))
    except IngestionError:
        db.rollback()
        raise PolicyIndexError() from None
    audit.add_to_transaction(
        db, "POLICY_REINDEXED", AuditOutcome.FAILURE if report.failed else AuditOutcome.SUCCESS, actor=principal,
        resource_type="knowledge_corpus", resource_ref=document_key,
        metadata={"result_count": len(report.inserted) + len(report.updated), "chunk_count": report.chunks_written,
                  "failed_count": len(report.failed)})
    db.commit()
    return ReindexResult(**asdict(report))

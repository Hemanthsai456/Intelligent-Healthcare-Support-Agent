"""The plan documents a customer may read, so they can check the assistant's answers themselves.

Uses the same access rule as retrieval (audience, plus own plan for members), and only current versions.
The text comes from the indexed passages, so it's exactly what the assistant answers from."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.authz.dependencies import Principal
from app.authz.permissions import Permission
from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.models import AuthorizationChecklist, KnowledgeDocument, PaRequirementSet, Plan
from app.models.enums import AuditOutcome
from app.models.knowledge import GENERAL
from app.rag import policy_diff
from app.rag import query as query_rewrite
from app.rag.retrieval import RetrievalScope, SearchFilters, search
from app.schemas.knowledge import (
    DocumentVersionInfo,
    KnowledgeSearchHit,
    KnowledgeSearchResponse,
    PlanDocumentDetail,
    PlanDocumentSection,
    PlanDocumentSummary,
    RequirementImpactOut,
    SectionChangeOut,
    StatementChangeOut,
    VersionComparison,
    VersionedDocument,
)
from app.services.audit_service import AuditService

_MIN_OVERLAP = 20  # shortest repeated text treated as chunk overlap


def _permitted(principal: Principal):
    scope = RetrievalScope.for_user(principal.role, principal.plan_id)
    query = select(KnowledgeDocument).where(
        KnowledgeDocument.collection == GENERAL,
        KnowledgeDocument.lifecycle_status == "ACTIVE",
        KnowledgeDocument.ingestion_status == "INGESTED",
        KnowledgeDocument.audience.overlap(scope.audiences),
    )
    if scope.restrict_plan:
        query = query.where(or_(KnowledgeDocument.plan_id.is_(None), KnowledgeDocument.plan_id == scope.plan_id))
    return query


def _summary(doc: KnowledgeDocument, plans: dict[UUID, str], principal: Principal) -> PlanDocumentSummary:
    return PlanDocumentSummary(
        document_id=doc.id, title=doc.title, version=doc.version, document_type=doc.document_type,
        effective_date=doc.effective_date, plan_name=plans.get(doc.plan_id) if doc.plan_id else None,
        is_my_plan=doc.plan_id is not None and doc.plan_id == principal.plan_id,
    )


def _plan_names(db: Session) -> dict[UUID, str]:
    return {plan.id: plan.plan_name for plan in db.scalars(select(Plan))}


def list_documents(db: Session, principal: Principal) -> list[PlanDocumentSummary]:
    plans = _plan_names(db)
    items = [_summary(d, plans, principal) for d in db.scalars(_permitted(principal))]
    return sorted(items, key=lambda d: (not d.is_my_plan, d.title))  # the customer's own plan first


def _append(text: str, chunk: str) -> str:
    """Joins neighbouring passages, dropping the words they share (chunks overlap)."""
    for size in range(min(len(text), len(chunk)), _MIN_OVERLAP - 1, -1):
        if text.endswith(chunk[:size]):
            return text + chunk[size:]
    return f"{text}\n\n{chunk}"


def _sections(doc: KnowledgeDocument) -> list[PlanDocumentSection]:
    sections: list[PlanDocumentSection] = []
    for chunk in sorted(doc.chunks, key=lambda c: c.chunk_index):
        last = sections[-1] if sections else None
        if last and last.heading == chunk.section_heading and last.page == chunk.page_start:
            last.text = _append(last.text, chunk.content)
            last.chunk_ids.append(chunk.id)
        else:
            sections.append(PlanDocumentSection(heading=chunk.section_heading, page=chunk.page_start,
                                                text=chunk.content, chunk_ids=[chunk.id]))
    return sections


def get_document(db: Session, audit: AuditService, principal: Principal, document_id: UUID) -> PlanDocumentDetail:
    doc = db.scalars(_permitted(principal).where(KnowledgeDocument.id == document_id)
                     .options(selectinload(KnowledgeDocument.chunks))).first()
    if doc is None:  # same answer for "doesn't exist" and "not yours"
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="knowledge_document",
                     resource_ref=str(document_id), reason_code="NOT_PERMITTED")
        raise NotFoundError()
    sections = _sections(doc)
    audit.record("PLAN_DOCUMENT_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="knowledge_document",
                 resource_ref=str(doc.id))
    summary = _summary(doc, _plan_names(db), principal)
    return PlanDocumentDetail(**summary.model_dump(), sections=sections, retrieved_at=datetime.now(UTC))


# --- IHSA 2.0 Phase 5: filtered search and policy version comparison -----------------------------------

SEARCH_LIMIT = 10
_EXCERPT = 300


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _EXCERPT else text[: _EXCERPT - 1].rsplit(" ", 1)[0] + "…"


def search_documents(db: Session, settings: Settings, embedder, audit: AuditService, principal: Principal, *,
                     q: str, document_type: str | None, as_of: date | None,
                     include_superseded: bool) -> KnowledgeSearchResponse:
    """Passage search with metadata filters, under the same access rule as the assistant. Superseded
    versions are only shown to roles that may compare versions, and are always labelled."""
    scope = RetrievalScope.for_user(principal.role, principal.plan_id)
    day = as_of or date.today()
    rewritten = query_rewrite.rewrite(q, [], query_rewrite.vocabulary(db, scope), query_rewrite.known_words())
    candidates = search(db, query_text=rewritten.search_text, query_vector=embedder.embed_query(rewritten.search_text),
                        model_id=embedder.model_id, scope=scope,
                        filters=SearchFilters(document_types=(document_type,) if document_type else None, as_of=day))
    docs = {d.id: d for d in db.scalars(select(KnowledgeDocument).where(
        KnowledgeDocument.id.in_({c.document_id for c in candidates})))} if candidates else {}
    # The version in effect on the date: per document key, the latest effective date not after it.
    in_effect: dict[str, UUID] = {}
    for d in sorted(docs.values(), key=lambda d: d.effective_date or date.min):
        in_effect[d.document_key] = d.id
    plans = _plan_names(db)
    show_old = include_superseded and Permission.POLICY_CHANGES_READ in principal.permissions
    hits: list[KnowledgeSearchHit] = []
    for c in candidates:
        d = docs[c.document_id]
        current = in_effect.get(d.document_key) == d.id
        if not current and not show_old:
            continue
        hits.append(KnowledgeSearchHit(
            document_id=d.id, title=d.title, version=d.version, document_type=d.document_type,
            effective_date=d.effective_date, in_effect=current, superseded=d.lifecycle_status == "SUPERSEDED",
            plan_name=plans.get(d.plan_id) if d.plan_id else None, section_heading=c.section_heading,
            page=c.page_start, excerpt=_excerpt(c.content), relevance=round(c.similarity, 3),
            weak_match=c.similarity < settings.rag_min_relevance))
        if len(hits) >= SEARCH_LIMIT:
            break
    audit.record("KNOWLEDGE_SEARCHED", AuditOutcome.SUCCESS, actor=principal, resource_type="knowledge_document",
                 metadata={"result_count": len(hits), "document_type": document_type,
                           "rewritten": bool(rewritten.changes)})
    return KnowledgeSearchResponse(query=q, search_wording_changes=rewritten.changes, as_of=day,
                                   document_type=document_type, hits=hits)


def _version_info(d: KnowledgeDocument) -> DocumentVersionInfo:
    return DocumentVersionInfo(document_id=d.id, version=d.version, effective_date=d.effective_date,
                               lifecycle_status=d.lifecycle_status)


def _visible_versions(db: Session, principal: Principal):
    """All versions (any lifecycle) of documents whose audience the caller is in; plan-scoped for members."""
    scope = RetrievalScope.for_user(principal.role, principal.plan_id)
    query = select(KnowledgeDocument).where(KnowledgeDocument.collection == GENERAL,
                                            KnowledgeDocument.ingestion_status == "INGESTED",
                                            KnowledgeDocument.audience.overlap(scope.audiences))
    if scope.restrict_plan:
        query = query.where(or_(KnowledgeDocument.plan_id.is_(None), KnowledgeDocument.plan_id == scope.plan_id))
    return query


def versioned_documents(db: Session, principal: Principal) -> list[VersionedDocument]:
    groups: dict[str, list[KnowledgeDocument]] = {}
    for d in db.scalars(_visible_versions(db, principal)):
        groups.setdefault(d.document_key, []).append(d)
    out = []
    for key, docs in groups.items():
        if len(docs) < 2:
            continue
        docs.sort(key=lambda d: (d.effective_date or date.min, d.version))
        title = next((d.title for d in docs if d.lifecycle_status == "ACTIVE"), docs[-1].title)
        out.append(VersionedDocument(document_key=key, title=title, versions=[_version_info(d) for d in docs]))
    return sorted(out, key=lambda v: v.title)


def compare_versions(db: Session, audit: AuditService, principal: Principal, document_key: str,
                     from_version: str | None, to_version: str | None) -> VersionComparison:
    docs = list(db.scalars(_visible_versions(db, principal).where(KnowledgeDocument.document_key == document_key)
                           .options(selectinload(KnowledgeDocument.chunks))))
    docs.sort(key=lambda d: (d.effective_date or date.min, d.version))
    by_version = {d.version: d for d in docs}
    new = by_version.get(to_version) if to_version else next((d for d in reversed(docs)
                                                                if d.lifecycle_status == "ACTIVE"), None)
    if new is None or len(docs) < 2:
        raise NotFoundError()
    if from_version:
        old = by_version.get(from_version)
    else:
        cutoff = new.effective_date or date.min
        earlier = [d for d in docs if d is not new and (d.effective_date or date.min) <= cutoff]
        old = earlier[-1] if earlier else None
    if old is None or old is new:
        raise NotFoundError()

    def as_sections(d: KnowledgeDocument) -> list[policy_diff.Section]:
        return [policy_diff.Section(s.heading, s.text) for s in _sections(d)]

    before, after = as_sections(old), as_sections(new)
    changes = policy_diff.compare(before, after)
    requirement_rows = [
        (r.requirement_code, rs.procedure_code, r.description, r.source_phrase)
        for rs in db.scalars(select(PaRequirementSet).where(PaRequirementSet.source_document_key == document_key,
                                                            PaRequirementSet.is_active.is_(True))
                             .options(selectinload(PaRequirementSet.requirements)))
        for r in sorted(rs.requirements, key=lambda r: r.display_order)
    ]
    impact = policy_diff.requirement_impact(requirement_rows, before, after, changes)
    affected = [i for i in impact if i.status != "UNCHANGED"]
    checklists = select(func.count()).select_from(AuthorizationChecklist).where(
        AuthorizationChecklist.requirement_source_document_id == old.id)
    if principal.role == "PROVIDER":  # a provider sees counts for their own organization only
        checklists = checklists.where(AuthorizationChecklist.organization_id == principal.organization_id)
    on_old = db.scalar(checklists) or 0
    changed_sections = [c for c in changes if c.status != "UNCHANGED"]
    audit.record("POLICY_VERSIONS_COMPARED", AuditOutcome.SUCCESS, actor=principal,
                 resource_type="knowledge_document", resource_ref=str(new.id),
                 metadata={"from_version": old.version, "to_version": new.version,
                           "changed_section_count": len(changed_sections),
                           "affected_requirement_count": len(affected)})
    return VersionComparison(
        document_key=document_key, title=new.title, from_version=_version_info(old), to_version=_version_info(new),
        sections=[SectionChangeOut(heading=c.heading, status=c.status,  # type: ignore[arg-type]
                                   changes=[StatementChangeOut(op=x.op, before=x.before, after=x.after)  # type: ignore[arg-type]
                                            for x in c.changes]) for c in changes],
        requirements=[RequirementImpactOut(requirement_code=i.requirement_code, procedure_code=i.procedure_code,
                                           description=i.description, status=i.status,  # type: ignore[arg-type]
                                           section=i.section) for i in impact],
        checklists_on_from_version=on_old,
        checklist_items_to_review=on_old * len(affected),
    )

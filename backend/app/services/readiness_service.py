"""Documentation-readiness checklists (doc 02 Workflow D, doc 06 §3.7, doc 07 §6).

Requirements come from requirements_service.load_verified_set (the same source as the Phase 5 tool),
fields from the exact analysis job of each submitted document, and statuses from the deterministic
rules in readiness_rules. The reviewer summary is the doc 07 §6.5 template filled from the persisted
items; no model is involved, so its counts can't drift from the checklist."""

from __future__ import annotations

import re
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.cases import escalation
from app.core.config import get_settings
from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.documents import fields as field_rules
from app.documents import packet
from app.documents import readiness_rules as rules
from app.documents.extraction import OK as PAGE_OK
from app.documents.extraction import UNREADABLE as PAGE_UNREADABLE
from app.documents.extraction import PageText
from app.models import (
    AuthorizationChecklist,
    AuthorizationChecklistItem,
    ChecklistDocument,
    ChecklistEvidenceLink,
    ChecklistItemReview,
    DocumentProcessingJob,
    DocumentReviewItem,
    ExtractedField,
    KnowledgeDocument,
    PaRequirement,
    PaRequirementSet,
    SupportCase,
    UploadedDocument,
)
from app.models.enums import AuditOutcome
from app.rag import uploaded
from app.schemas.readiness import (
    DISCLAIMER,
    DISCLAIMER_VERSION,
    ChecklistDetail,
    ChecklistDocumentRef,
    ChecklistItem,
    ChecklistPage,
    ChecklistSummary,
    ConsistencyFinding,
    Counts,
    EscalationOffer,
    EvidenceLink,
    FieldReviewNote,
    ItemEvidence,
    ItemReview,
    ItemReviewRequest,
    ReadinessRequest,
    ReadinessReviewQueue,
    RequirementSetSummary,
    ReviewQueueItem,
)
from app.services import document_service, requirements_service
from app.services.audit_service import AuditService

_USABLE_JOBS = ("COMPLETED", "COMPLETED_WITH_WARNINGS")
# A combined packet has no single title; its section headings say which documents it contains.
_PACKET_SECTIONS = ((re.compile(r"REFERRAL"), "REFERRAL_LETTER"),
                    (re.compile(r"CLINICAL NOTE"), "CLINICAL_NOTE_SUMMARY"),
                    (re.compile(r"REQUEST FORM|PRIOR AUTHORI"), "PA_REQUEST_FORM"))


class DocumentNotAnalyzedError(AppError):
    status_code = 409
    code = "DOCUMENT_NOT_ANALYZED"
    message = "Every document must have a finished analysis before a checklist can be created."


class NoApplicableRequirementsError(AppError):
    status_code = 422
    code = "NO_APPLICABLE_REQUIREMENTS"
    message = "The requirement set has no requirements to evaluate."


def list_requirement_sets(db: Session) -> list[RequirementSetSummary]:
    return [RequirementSetSummary(procedure_code=s.procedure_code, display_name=s.display_name, version=s.version)
            for s in requirements_service.active_sets(db)]


def create_checklist(db: Session, audit: AuditService, principal: Principal, body: ReadinessRequest) -> ChecklistDetail:
    if principal.organization_id is None:
        raise ForbiddenError()
    docs = [document_service.owned_document(db, audit, principal, doc_id) for doc_id in body.document_ids]
    jobs: dict[UUID, DocumentProcessingJob] = {}
    not_ready = []
    for doc in docs:
        job = document_service.latest_job(db, doc.id)
        if job is None or job.status not in _USABLE_JOBS:
            not_ready.append({"field": "document_ids", "issue": f"{doc.id}: {job.status if job else 'NOT_ANALYZED'}"})
        else:
            jobs[doc.id] = job
    if not_ready:
        raise DocumentNotAnalyzedError(details=not_ready)

    verified = requirements_service.load_verified_set(db, audit, principal, body.procedure_code)
    if not verified.items:
        raise NoApplicableRequirementsError()

    evidence_docs = [_evidence(doc, jobs[doc.id]) for doc in docs]
    results = []
    for req, source in verified.items:
        rule = rules.Requirement(req.requirement_code, req.rule_type, req.rule_params,
                                 source_verified=source is not None)
        result = rules.evaluate(rule, evidence_docs)
        item_links = packet.links(rule, result, evidence_docs)
        results.append((req, result, item_links, packet.next_step(rule, req.source_phrase, result, item_links)))
    contradictions = packet.consistency(evidence_docs, verified.req_set.procedure_code)
    statuses = [r.item_status for _, r, _, _ in results]
    counts = {s: statuses.count(s) for s in (rules.SATISFIED, rules.MISSING, rules.UNREADABLE, rules.MANUAL)}
    warnings = _warnings(body.procedure_code, evidence_docs, jobs, verified)

    checklist = AuthorizationChecklist(
        created_by_user_id=principal.user_id,
        organization_id=principal.organization_id,
        requirement_set_id=verified.req_set.id,
        requirement_source_document_id=verified.source_doc.id,
        readiness_status=rules.overall(statuses, len(contradictions)),
        review_state="NOT_SUBMITTED",
        satisfied_count=counts[rules.SATISFIED],
        missing_count=counts[rules.MISSING],
        unreadable_count=counts[rules.UNREADABLE],
        manual_review_count=counts[rules.MANUAL],
        provider_note=body.provider_note,
        disclaimer_version=DISCLAIMER_VERSION,
        warnings=warnings,
        rules_version=rules.RULES_VERSION,
        consistency_findings=[c.as_dict() for c in contradictions],
    )
    checklist.items = [
        AuthorizationChecklistItem(
            requirement_id=req.id, item_status=r.item_status, evidence_field_ids=r.evidence_field_ids,
            explanation=r.explanation[:500], next_step=(step or None) and step[:500],
            links=[ChecklistEvidenceLink(
                uploaded_document_id=lk.document_id, field_id=lk.field_id, role=lk.role, field_name=lk.field_name,
                page=lk.page, quote=(lk.quote or None) and lk.quote[:300], span_start=lk.span_start,
                span_end=lk.span_end, basis=lk.basis, display_order=n) for n, lk in enumerate(item_links)])
        for req, r, item_links, step in results
    ]
    checklist.documents = [
        ChecklistDocument(uploaded_document_id=doc.id, job_id=jobs[doc.id].id) for doc in docs
    ]
    db.add(checklist)
    db.flush()
    detail = _detail(db, checklist)  # built from the rows just written, so summary == persisted items
    checklist.reviewer_summary = detail.reviewer_summary
    audit.add_to_transaction(
        db, "READINESS_CHECKLIST_CREATED", AuditOutcome.SUCCESS, actor=principal,
        resource_type="authorization_checklist", resource_ref=str(checklist.id),
        metadata={"procedure_code": verified.req_set.procedure_code, "readiness_status": checklist.readiness_status,
                  "satisfied_count": checklist.satisfied_count, "missing_count": checklist.missing_count,
                  "unreadable_count": checklist.unreadable_count,
                  "manual_review_count": checklist.manual_review_count, "document_count": len(docs),
                  "contradiction_count": len(contradictions)},
    )
    db.commit()
    return detail


def _read_evidence(document: dict, active_codes: set[str]) -> list[rules.DocumentEvidence]:
    """Evidence from a document's text, read now and kept in memory, using the same field rules as analysis."""
    pages = [PageText(p["page_number"], p["text"], "TEXT_LAYER", PAGE_OK if p["readable"] else PAGE_UNREADABLE)
             for p in document["pages"]]
    document_id, filename = document["document_id"], document["filename"]
    doc_type = field_rules.classify(pages)
    types, source = [doc_type], pages
    if doc_type == "UNRECOGNIZED":
        parsed = {p.page_number: uploaded.statements(str(document_id), filename, p.page_number, p.text) for p in pages}
        every = [s for group in parsed.values() for s in group]
        sections = {s.section or "" for s in every}
        types = [t for rx, t in _PACKET_SECTIONS if any(rx.search(section) for section in sections)]
        if any((s.label or "").lower() == "procedure code" for s in every) and "PA_REQUEST_FORM" not in types:
            types.append("PA_REQUEST_FORM")
        source = [PageText(p.page_number, "\n".join(s.text.removeprefix("Synthetic ") for s in parsed[p.page_number]),
                           "TEXT_LAYER", p.status) for p in pages]
    low = get_settings().extraction_low_confidence
    return [
        rules.DocumentEvidence(document_id, filename, kind, {
            r.field_name: rules.FieldEvidence(uuid4(), document_id, filename, r.field_name, r.validation_status,
                                              r.normalized_value, r.raw_value, r.source_page, r.span_start,
                                              r.span_end, r.field_confidence)
            for r in field_rules.extract_fields(kind, source, active_codes, low)
        })
        for kind in types or ["UNRECOGNIZED"]
    ]


def preview(db: Session, audit: AuditService, principal: Principal, procedure_code: str,
            document_ids: list[UUID]) -> dict:
    """Read-only readiness check for chat: the same requirements and rules as a checklist, on the caller's
    own documents. Nothing is written. Creating a reviewable checklist stays on the PA readiness screen."""
    documents = document_service.read_own_documents(db, principal, document_ids=document_ids)
    if not documents:
        raise NotFoundError()
    verified = requirements_service.load_verified_set(db, audit, principal, procedure_code)
    active = {s.procedure_code for s in requirements_service.active_sets(db)}
    evidence = [e for d in documents for e in _read_evidence(d, active)]
    items = []
    statuses = []
    for req, source in verified.items:
        rule = rules.Requirement(req.requirement_code, req.rule_type, req.rule_params,
                                 source_verified=source is not None)
        result = rules.evaluate(rule, evidence)
        statuses.append(result.item_status)
        first = result.evidence[0] if result.evidence else None
        item_links = packet.links(rule, result, evidence)
        items.append({
            "requirement_code": req.requirement_code, "description": req.description, "status": result.item_status,
            "found": first.raw_value if first else None, "document_id": first.document_id if first else None,
            "filename": first.filename if first else None, "page": first.source_page if first else None,
            "next_step": packet.next_step(rule, req.source_phrase, result, item_links),
        })
    contradictions = packet.consistency(evidence, verified.req_set.procedure_code)
    stated = {e.fields["procedure_code"].normalized_value for e in evidence
              if "procedure_code" in e.fields and e.fields["procedure_code"].validation_status == "VALID"}
    warnings = [f"The document states {code}, not {verified.req_set.procedure_code}."
                for code in sorted(c for c in stated if c and c != verified.req_set.procedure_code)]
    return {"procedure_code": verified.req_set.procedure_code, "display_name": verified.req_set.display_name,
            "readiness_status": rules.overall(statuses, len(contradictions)), "items": items,
            "document_names": [d["filename"] for d in documents], "warnings": warnings, "disclaimer": DISCLAIMER,
            "contradictions": [c.detail for c in contradictions if c.kind != "PROCEDURE_MISMATCH"]}


def _evidence(doc: UploadedDocument, job: DocumentProcessingJob) -> rules.DocumentEvidence:
    return rules.DocumentEvidence(
        document_id=doc.id,
        filename=doc.original_filename,
        detected_type=job.detected_document_type or "UNRECOGNIZED",
        fields={
            f.field_name: rules.FieldEvidence(f.id, doc.id, doc.original_filename, f.field_name, f.validation_status,
                                              f.normalized_value, f.raw_value, f.source_page, f.span_start,
                                              f.span_end, float(f.field_confidence)
                                              if f.field_confidence is not None else None)
            for f in job.fields
        },
    )


def _warnings(code: str, docs: list[rules.DocumentEvidence], jobs: dict[UUID, DocumentProcessingJob],
              verified: requirements_service.VerifiedSet) -> list[str]:
    out = []
    for d in docs:
        stated = d.fields.get("procedure_code")
        if stated and stated.validation_status == "VALID" and stated.normalized_value != code:
            out.append(f"PROCEDURE_CODE_MISMATCH: {d.filename} states {stated.normalized_value}")
        job = jobs[d.document_id]
        if job.status == "COMPLETED_WITH_WARNINGS":
            out.append(f"DOCUMENT_HAS_WARNINGS: {d.filename} ({job.warning_count})")
    if any(source is None for _, source in verified.items):
        out.append("REQUIREMENT_SOURCE_PARTIALLY_VERIFIED")
    return out


def _counts(c: AuthorizationChecklist) -> Counts:
    return Counts(SATISFIED=c.satisfied_count, MISSING=c.missing_count, UNREADABLE=c.unreadable_count,
                  NEEDS_MANUAL_REVIEW=c.manual_review_count)


def _detail(db: Session, c: AuthorizationChecklist) -> ChecklistDetail:
    req_set = db.get(PaRequirementSet, c.requirement_set_id)
    source_doc = db.get(KnowledgeDocument, c.requirement_source_document_id) if c.requirement_source_document_id \
        else None
    reqs = {r.id: r for r in db.scalars(select(PaRequirement).where(
        PaRequirement.requirement_set_id == c.requirement_set_id))}
    field_ids = [fid for item in c.items for fid in item.evidence_field_ids]
    fields = {f.id: f for f in db.scalars(select(ExtractedField).where(ExtractedField.id.in_(field_ids)))} \
        if field_ids else {}
    job_doc = {cd.job_id: cd.uploaded_document_id for cd in c.documents}
    jobs = {j.id: j for j in db.scalars(select(DocumentProcessingJob).where(
        DocumentProcessingJob.id.in_(list(job_doc))))}
    docs = {d.id: d for d in db.scalars(select(UploadedDocument).where(
        UploadedDocument.id.in_(list(job_doc.values()))))}

    ordered_items = sorted(c.items, key=lambda i: reqs[i.requirement_id].display_order)
    reviews = {r.checklist_item_id: r for r in db.scalars(select(ChecklistItemReview).where(
        ChecklistItemReview.checklist_id == c.id))}
    field_reviews = _field_reviews(db, [lk.field_id for i in ordered_items for lk in i.links if lk.field_id])
    sources = (
        requirements_service.locate_many(db, source_doc, [reqs[i.requirement_id].source_phrase for i in ordered_items])
        if source_doc
        else {}
    )
    items = []
    for item in ordered_items:
        req = reqs[item.requirement_id]
        items.append(ChecklistItem(
            requirement_code=req.requirement_code,
            description=req.description,
            rule_type=req.rule_type,
            is_mandatory=req.is_mandatory,
            item_status=item.item_status,
            explanation=item.explanation,
            evidence=[
                ItemEvidence(field_id=f.id, document_id=job_doc[f.job_id], field_name=f.field_name,
                             validation_status=f.validation_status, normalized_value=f.normalized_value,
                             source_page=f.source_page)
                for fid in item.evidence_field_ids if (f := fields.get(fid)) is not None and f.job_id in job_doc
            ],
            # Located in the exact source-document version recorded when the checklist was created.
            requirement_source=sources.get(req.source_phrase) if source_doc else None,
            next_step=item.next_step,
            links=[
                EvidenceLink(document_id=lk.uploaded_document_id,
                             original_filename=docs[lk.uploaded_document_id].original_filename
                             if lk.uploaded_document_id in docs else "document",
                             role=lk.role, page=lk.page,  # type: ignore[arg-type]
                             field_name=lk.field_name, quote=lk.quote,
                             span_start=lk.span_start, span_end=lk.span_end, basis=lk.basis,
                             field_review=field_reviews.get(lk.field_id) if lk.field_id else None)
                for lk in sorted(item.links, key=lambda x: x.display_order)
            ],
            review=_item_review(reviews.get(item.id)),
        ))
    documents = [
        ChecklistDocumentRef(document_id=cd.uploaded_document_id, original_filename=docs[cd.uploaded_document_id]
                             .original_filename, job_id=cd.job_id,
                             detected_document_type=jobs[cd.job_id].detected_document_type)
        for cd in c.documents
    ]
    detail = ChecklistDetail(
        checklist_id=c.id,
        procedure_code=req_set.procedure_code,
        display_name=req_set.display_name,
        requirement_set_version=req_set.version,
        requirement_source_document=f"{source_doc.title} v{source_doc.version}" if source_doc else None,
        rules_version=c.rules_version,
        readiness_status=c.readiness_status,
        review_state=c.review_state,
        counts=_counts(c),
        documents=documents,
        items=items,
        warnings=list(c.warnings or []),
        provider_note=c.provider_note,
        reviewer_summary=c.reviewer_summary or "",
        created_at=c.created_at,
        consistency_findings=[ConsistencyFinding(**f) for f in c.consistency_findings or []],
    )
    if not c.reviewer_summary:
        detail.reviewer_summary = reviewer_summary(detail, source_doc.effective_date if source_doc else None)
    decision = escalation.readiness_decision(c.readiness_status)
    if decision is not None and c.review_state == "NOT_SUBMITTED":
        attention = [f"{i.requirement_code} {i.item_status}" for i in items if i.item_status != "SATISFIED"]
        detail.escalation_offer = EscalationOffer(
            category=decision.category, escalation_reason=decision.escalation_reason,
            summary=escalation.readiness_summary(req_set.procedure_code, c.readiness_status,
                                                 detail.counts.model_dump(), attention),
            related_checklist_id=c.id, document_ids=[d.document_id for d in documents],
        )
    return detail


def _item_review(r: ChecklistItemReview | None) -> ItemReview | None:
    if r is None:
        return None
    return ItemReview(decision=r.decision, note=r.note, reviewed_at=r.created_at)  # type: ignore[arg-type]


def _field_reviews(db: Session, field_ids: list[UUID]) -> dict[UUID, FieldReviewNote]:
    """Resolved document-review decisions (Phase 3) for the linked values, keyed by extracted field id."""
    if not field_ids:
        return {}
    pairs = {(f.job_id, f.field_name): f.id for f in db.scalars(select(ExtractedField).where(
        ExtractedField.id.in_(field_ids)))}
    if not pairs:
        return {}
    rows = db.scalars(select(DocumentReviewItem).where(
        DocumentReviewItem.job_id.in_({job for job, _ in pairs}), DocumentReviewItem.item_type == "FIELD",
        DocumentReviewItem.status == "RESOLVED"))
    return {pairs[(r.job_id, r.field_name)]: FieldReviewNote(decision=r.decision,  # type: ignore[arg-type]
                                                             reviewer_value=r.reviewer_value)
            for r in rows if (r.job_id, r.field_name) in pairs}


def reviewer_summary(d: ChecklistDetail, effective: date | None) -> str:
    """doc 07 §6.5 template. Counts are recomputed from the items (they must match the stored counts)."""
    tally = {s: sum(i.item_status == s for i in d.items) for s in ("SATISFIED", "MISSING", "UNREADABLE",
                                                                   "NEEDS_MANUAL_REVIEW")}
    attention = [i for i in d.items if i.item_status != "SATISFIED"]
    lines = [
        "DRAFT — Documentation readiness summary (prepared by IHSA prototype; synthetic data)",
        f"Procedure: {d.display_name} ({d.procedure_code}), requirement set v{d.requirement_set_version}",
        "Documents reviewed: " + ", ".join(
            f"{doc.original_filename} ({doc.detected_document_type or 'UNRECOGNIZED'})" for doc in d.documents),
        f"Result: {d.readiness_status} — {tally['SATISFIED']} satisfied, {tally['MISSING']} missing, "
        f"{tally['UNREADABLE']} unreadable, {tally['NEEDS_MANUAL_REVIEW']} need manual review",
    ]
    if attention:
        lines.append("Items needing attention:")
        lines += [f" - {i.requirement_code} {i.description}: {i.item_status} — {i.explanation}" for i in attention]
    if d.consistency_findings:
        lines.append("Contradictions across the documents (not resolved automatically):")
        lines += [f" - {f.detail}" for f in d.consistency_findings]
    steps = [f" - {i.requirement_code}: {i.next_step}" for i in attention if i.next_step]
    if steps:
        lines.append("Next steps:")
        lines += steps
    if d.warnings:
        lines.append("Warnings: " + "; ".join(d.warnings))
    lines.append(f"Requirement source: {d.requirement_source_document or 'not available'}, effective "
                 f"{effective.isoformat() if effective else 'not stated'}")
    lines.append(DISCLAIMER)
    return "\n".join(lines)


def list_checklists(db: Session, principal: Principal, limit: int = 50) -> ChecklistPage:
    rows = db.scalars(
        select(AuthorizationChecklist)
        .where(AuthorizationChecklist.created_by_user_id == principal.user_id)
        .order_by(AuthorizationChecklist.created_at.desc())
        .limit(limit)
    ).all()
    codes = {s.id: s.procedure_code for s in db.scalars(select(PaRequirementSet).where(
        PaRequirementSet.id.in_({r.requirement_set_id for r in rows})))} if rows else {}
    return ChecklistPage(items=[
        ChecklistSummary(checklist_id=r.id, procedure_code=codes[r.requirement_set_id],
                         readiness_status=r.readiness_status, review_state=r.review_state, counts=_counts(r),
                         created_at=r.created_at)
        for r in rows
    ])


def get_checklist(db: Session, audit: AuditService, principal: Principal, checklist_id: UUID) -> ChecklistDetail:
    c = db.get(AuthorizationChecklist, checklist_id)
    from app.services import support_case_service  # local import: avoids a service import cycle

    if c is not None and c.created_by_user_id != principal.user_id and support_case_service.case_linked(
            db, principal, checklist_id=checklist_id):
        audit.record("READINESS_CHECKLIST_VIEWED", AuditOutcome.SUCCESS, actor=principal,
                     resource_type="authorization_checklist", resource_ref=str(checklist_id))
        return _detail(db, c)
    if c is None or c.created_by_user_id != principal.user_id:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="authorization_checklist",
                     resource_ref=str(checklist_id), reason_code="NOT_EXISTS" if c is None else "NOT_OWNER")
        raise NotFoundError()
    return _detail(db, c)


# --- staff review of checklist items (IHSA 2.0 Phase 4) ----------------------------------------------


class ItemAlreadyReviewedError(AppError):
    status_code = 409
    code = "ITEM_ALREADY_REVIEWED"
    message = "This checklist item has already been reviewed."


def _assigned_checklists(db: Session, principal: Principal) -> dict[UUID, list[str]]:
    """Checklist id → case numbers, for the caller's assigned cases that aren't finished."""
    if principal.role != "SUPPORT_AGENT":
        return {}
    rows = db.execute(select(SupportCase.related_checklist_id, SupportCase.case_number).where(
        SupportCase.assigned_to_user_id == principal.user_id, SupportCase.status.not_in(("CLOSED", "CANCELLED")),
        SupportCase.related_checklist_id.is_not(None))).all()
    out: dict[UUID, list[str]] = {}
    for checklist_id, number in rows:
        if checklist_id is not None:
            out.setdefault(checklist_id, []).append(number)
    return out


def review_queue(db: Session, principal: Principal) -> ReadinessReviewQueue:
    """Items that aren't satisfied and that no person has checked yet, on checklists linked to the
    caller's assigned cases."""
    linked = _assigned_checklists(db, principal)
    if not linked:
        return ReadinessReviewQueue(items=[])
    checklists = db.scalars(select(AuthorizationChecklist).where(AuthorizationChecklist.id.in_(list(linked)))
                            .order_by(AuthorizationChecklist.created_at)).all()
    reviewed = set(db.scalars(select(ChecklistItemReview.checklist_item_id).where(
        ChecklistItemReview.checklist_id.in_(list(linked)))))
    reqs = {r.id: r for r in db.scalars(select(PaRequirement).where(
        PaRequirement.requirement_set_id.in_({c.requirement_set_id for c in checklists})))}
    sets = {r.id: r.procedure_code for r in db.scalars(select(PaRequirementSet).where(
        PaRequirementSet.id.in_({c.requirement_set_id for c in checklists})))}
    items = []
    for c in checklists:
        for item in sorted(c.items, key=lambda i: reqs[i.requirement_id].display_order):
            if item.item_status == rules.SATISFIED or item.id in reviewed:
                continue
            req = reqs[item.requirement_id]
            items.append(ReviewQueueItem(
                checklist_id=c.id, procedure_code=sets[c.requirement_set_id], case_numbers=sorted(linked[c.id]),
                requirement_code=req.requirement_code, description=req.description,
                item_status=item.item_status,  # type: ignore[arg-type]
                next_step=item.next_step, contradiction_count=len(c.consistency_findings or []),
                created_at=c.created_at))
    return ReadinessReviewQueue(items=items)


def review_item(db: Session, audit: AuditService, principal: Principal, checklist_id: UUID, requirement_code: str,
                body: ItemReviewRequest) -> ChecklistDetail:
    """Records a support reviewer's check of one item. The engine's status stays as computed; the
    decision is shown next to it. It is not an approval or a denial."""
    c = db.get(AuthorizationChecklist, checklist_id)
    if c is None or checklist_id not in _assigned_checklists(db, principal):
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="authorization_checklist",
                     resource_ref=str(checklist_id), reason_code="NOT_CASE_LINKED")
        raise NotFoundError()
    reqs = {r.id: r.requirement_code for r in db.scalars(select(PaRequirement).where(
        PaRequirement.requirement_set_id == c.requirement_set_id))}
    item = next((i for i in c.items if reqs.get(i.requirement_id) == requirement_code), None)
    if item is None:
        raise NotFoundError()
    if db.scalar(select(ChecklistItemReview.id).where(ChecklistItemReview.checklist_item_id == item.id)):
        raise ItemAlreadyReviewedError()
    db.add(ChecklistItemReview(checklist_item_id=item.id, checklist_id=c.id, reviewer_user_id=principal.user_id,
                               decision=body.decision, note=(body.note or "").strip() or None))
    audit.add_to_transaction(db, "READINESS_ITEM_REVIEWED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="authorization_checklist", resource_ref=str(c.id),
                             metadata={"requirement_code": requirement_code, "decision": body.decision})
    try:
        db.commit()
    except IntegrityError:  # a concurrent review of the same item won
        db.rollback()
        raise ItemAlreadyReviewedError() from None
    return _detail(db, c)

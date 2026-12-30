"""Human review of denial notices (Denial Explanation Assistant, Phase 6).

The support case is the review: its status, its assigned agent and its history are the existing ones. This module adds
what a reviewer records about the notice, which cases need one and why, and what has to be done before "resolved".

Only the agent the case is assigned to can write, only while it is in progress, and every write is audited in the same
transaction. A finding is a new row beside the extracted and the owner's value. Nothing here can change the document,
the extraction, the automatic explanation or the insurer's decision."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, NoReturn, cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.cases import workflow
from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.denials import explanation_checks as checks
from app.documents import fields as field_rules
from app.documents.storage import FileStorage
from app.models import (
    DenialEvidencePackage,
    DenialExplanation,
    DenialNotice,
    DenialReviewEntry,
    Member,
    SupportCase,
    UploadedDocument,
    User,
)
from app.models.document import TERMINAL_JOB_STATUSES
from app.models.enums import AuditOutcome
from app.schemas import denial_review as out
from app.schemas.denial import DenialDetail
from app.schemas.denial_evidence import EvidencePackage
from app.schemas.support_case import UpdateCaseRequest
from app.services import denial_service, support_case_service
from app.services.audit_service import AuditService

# The insurer's own words: a reviewer can only point at words printed in the notice, never enter others.
INSURER_WORDS = {denial_service.REASON_FIELD, "denial_status"}
FINDINGS = ("FIELD_CONFIRMED", "FIELD_CORRECTED", "FIELD_NOT_IN_NOTICE")


class ReviewNotOpenError(AppError):
    status_code = 409
    code = "REVIEW_NOT_OPEN"
    message = "The review can only be changed while the case is in progress."


class ReviewInvalidError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"
    message = "The review entry isn't complete or doesn't match the notice."


class ExplanationRefusedError(AppError):
    status_code = 422
    code = "EXPLANATION_NOT_ALLOWED"
    message = ("The explanation promises a result, decides whether the denial is right, or gives medical, legal or "
               "payment advice. Say what the documents state instead.")


class ValuesNotInSourcesError(AppError):
    status_code = 422
    code = "VALUES_NOT_IN_SOURCES"
    message = "Some values aren't in the notice or its evidence. Check them, or confirm that they are right."


# --- why a person is needed -----------------------------------------------------------------------------

_FROM_REASON = {
    "REASON_MISSING": "REASON_UNCLEAR", "REASON_UNCLEAR": "REASON_UNCLEAR", "DOCUMENT_UNREADABLE":
    "EXTRACTION_UNRELIABLE", "EVIDENCE_CONFLICTS": "FIELDS_CONFLICT", "POLICY_NOT_IDENTIFIED": "POLICY_NOT_FOUND",
    "POLICY_VERSION_UNCERTAIN": "POLICY_CONFLICT", "POLICY_OUT_OF_DATE": "EVIDENCE_OUTDATED",
    "VALIDATION_FAILED": "VALIDATION_FAILED", "CUSTOMER_DISPUTES_REASON": "CUSTOMER_DISPUTES",
    "PERSON_REQUESTED": "PERSON_REQUESTED", "DECISION_REQUESTED": "DECISION_REQUESTED",
    "PROFESSIONAL_ADVICE": "DECISION_REQUESTED"}
_POLICY_CONFLICTS = {"POLICY_VERSIONS_OVERLAP", "NAMED_POLICY_VERSION_DIFFERS", "DOCUMENT_STATES_THE_OPPOSITE"}
_ORDER = out.Trigger.__args__  # type: ignore[attr-defined]


def _package(db: Session, denial_id: UUID) -> EvidencePackage | None:
    row = db.scalars(select(DenialEvidencePackage).where(DenialEvidencePackage.denial_id == denial_id)
                     .order_by(DenialEvidencePackage.created_at.desc()).limit(1)).first()
    return EvidencePackage.model_validate(row.package) if row else None


def _explanations(db: Session, denial_id: UUID) -> list[DenialExplanation]:
    """The newest one in each language."""
    rows = db.scalars(select(DenialExplanation).where(DenialExplanation.denial_id == denial_id)
                      .order_by(DenialExplanation.created_at.desc())).all()
    return list({r.language: r for r in reversed(rows)}.values())


def _extraction_status(detail: DenialDetail) -> str:
    """How the reading went. The notice's own status only says "support requested" once there is a case."""
    job = detail.processing_history[0] if detail.processing_history else None
    if job is None:
        return "NOT_READ"
    if job.status == "FAILED":
        return "FAILED"
    if job.status not in TERMINAL_JOB_STATUSES:
        return "IN_PROGRESS"
    issues = {f.issue for f in detail.fields if f.required or f.issue == "CONFLICTING_VALUES"}
    if "CONFLICTING_VALUES" in issues:
        return "CONFLICTING_VALUES"
    if detail.unreadable_pages or issues & {"UNREADABLE", "LOW_CONFIDENCE", "INVALID_FORMAT"}:
        return "PARTLY_READ"
    return "DETAILS_MISSING" if "ABSENT" in issues or not detail.fields else "COMPLETE"


def triggers(detail: DenialDetail, package: EvidencePackage | None, explanations: list[DenialExplanation],
             requested: str | None) -> list[str]:
    found = {_FROM_REASON[requested]} if requested in _FROM_REASON else set()
    for f in detail.fields:
        if f.issue == "CONFLICTING_VALUES":
            found.add("FIELDS_CONFLICT")
        elif f.field_name == denial_service.REASON_FIELD and f.issue:
            found.add("REASON_UNCLEAR")
        elif f.required and f.issue in ("UNREADABLE", "INVALID_FORMAT", "LOW_CONFIDENCE"):
            found.add("EXTRACTION_UNRELIABLE")
    if detail.unreadable_pages or detail.status in ("FAILED", "UNREADABLE"):
        found.add("EXTRACTION_UNRELIABLE")
    if package is not None:
        kinds = {c.type for c in package.evidence_assessment.conflicts}
        statuses = {package.evidence_assessment.status, *(r.status for r in package.evidence_assessment.reasons)}
        found |= {"POLICY_CONFLICT"} if kinds & _POLICY_CONFLICTS else set()
        found |= {"FIELDS_CONFLICT"} if kinds - _POLICY_CONFLICTS else set()
        found |= {"POLICY_NOT_FOUND"} if "POLICY_NOT_FOUND" in statuses else set()
        found |= {"EVIDENCE_OUTDATED"} if "OUTDATED_EVIDENCE" in statuses else set()
    for row in explanations:
        # An "evidence conflict" is named more exactly above, from the evidence itself.
        reasons = set(row.content["escalation"]["reasons"]) - {"EVIDENCE_CONFLICTS"}
        found |= {_FROM_REASON[r] for r in reasons if r in _FROM_REASON}
        if row.validation_status != checks.PASSED:
            found.add("VALIDATION_FAILED")
        if row.language != "en" and row.generation_method == "LANGUAGE_MODEL_REWORDED":
            found.add("TRANSLATION_UNCERTAIN")
    return [t for t in _ORDER if t in found]


# --- what is recorded -----------------------------------------------------------------------------------


def _entries(db: Session, denial_id: UUID) -> list[tuple[DenialReviewEntry, str]]:
    return [(e, name) for e, name in db.execute(
        select(DenialReviewEntry, User.display_name).join(User, User.id == DenialReviewEntry.reviewer_user_id)
        .where(DenialReviewEntry.denial_id == denial_id)
        .order_by(DenialReviewEntry.created_at.desc(), DenialReviewEntry.id))]


def _job_id(detail: DenialDetail) -> UUID | None:
    return detail.processing_history[0].job_id if detail.processing_history else None


def _open_points(detail: DenialDetail, entries: list[DenialReviewEntry]) -> list[out.OpenPoint]:
    """Every required or conflicting value with a problem needs a finding, and the customer needs a human answer.
    Both have to be about the latest reading of the document."""
    current = [e for e in entries if e.job_id == _job_id(detail)]
    done = {e.field_name for e in current if e.kind in FINDINGS}
    points = [out.OpenPoint(field=f.field_name, issue="NEEDS_REVIEW") for f in detail.fields
              if (f.required and f.issue or f.issue == "CONFLICTING_VALUES") and f.field_name not in done]
    if not any(e.kind == "EXPLANATION" for e in current):
        points.append(out.OpenPoint(field="explanation", issue="MISSING"))
    return points


def open_points(db: Session, principal: Principal, case: SupportCase) -> list[dict[str, Any]]:
    """For the case service, before "resolved". A notice the customer has deleted leaves nothing to review."""
    notice = db.get(DenialNotice, case.related_denial_id)
    doc = db.get(UploadedDocument, notice.uploaded_document_id) if notice else None
    if notice is None or doc is None or doc.deleted_at is not None:
        return []
    detail = denial_service.detail_of(db, notice, doc, principal)
    return [p.model_dump() for p in _open_points(detail, [e for e, _ in _entries(db, notice.id)])]


def _case_of(db: Session, denial_id: UUID, *, lock: bool = False) -> SupportCase | None:
    query = select(SupportCase).where(SupportCase.related_denial_id == denial_id,
                                      SupportCase.status.not_in(workflow.TERMINAL))
    return db.scalars(query.with_for_update().execution_options(populate_existing=True) if lock else query).first()


def _review(db: Session, principal: Principal, detail: DenialDetail) -> out.DenialReview:
    case = _case_of(db, detail.denial_id)
    reviewer = case is not None and case.assigned_to_user_id == principal.user_id
    entries = _entries(db, detail.denial_id)
    job_id = _job_id(detail)
    result = out.DenialReview(denial_id=detail.denial_id, case=detail.support_case)
    for e, name in entries:
        current = e.job_id == job_id
        if e.kind == "EXPLANATION":
            result.explanations.append(out.HumanExplanation(
                entry_id=e.id, language=cast(Any, e.language), text=e.explanation_text or "",
                value_check=cast(Any, e.evidence_check), written_by=name, written_at=e.created_at, is_current=current))
        elif e.kind == "INFORMATION_REQUESTED":
            result.information_requests.append(out.InformationRequest(
                entry_id=e.id, items=[out.RequestedItem.model_validate(i) for i in e.requested_items], note=e.reason,
                requested_by=name, requested_at=e.created_at))
        else:
            result.findings.append(out.Finding(
                entry_id=e.id, field_name=e.field_name or "", kind=cast(Any, e.kind), original_value=e.original_value,
                reviewed_value=e.reviewed_value, reason=e.reason, source_page=e.source_page,
                source_quote=e.source_quote, evidence_check=cast(Any, e.evidence_check), reviewed_by=name,
                reviewed_at=e.created_at, is_current=current))
    if case is not None and reviewer:
        result.case_version = case.version
        result.can_review = case.status == "IN_PROGRESS"
        result.triggers = cast(Any, triggers(detail, _package(db, detail.denial_id),
                                             _explanations(db, detail.denial_id), case.requested_reason))
        result.open_points = _open_points(detail, [e for e, _ in entries])
    return result


def get(db: Session, audit: AuditService, principal: Principal, denial_id: UUID) -> out.DenialReview:
    _, detail = denial_service.load_detail(db, audit, principal, denial_id)
    return _review(db, principal, detail)


# --- the queue -------------------------------------------------------------------------------------------


def _masked(number: str) -> str:
    return "•" * max(len(number) - 3, 0) + number[-3:]


def queue(db: Session, principal: Principal, scope: str, limit: int, offset: int) -> out.ReviewQueue:
    """Oldest first. No priority is shown, because no business rule defines one. Until a case is assigned to the reader
    it shows what is needed to pick it up: states and categories, not what the notice says."""
    query = support_case_service.scoped(principal, scope).where(SupportCase.related_denial_id.is_not(None),
                                                               SupportCase.status.not_in(workflow.TERMINAL))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    cases = db.scalars(query.order_by(SupportCase.created_at, SupportCase.id).limit(limit).offset(offset)).all()
    rows = []
    for case in cases:
        notice = db.get(DenialNotice, case.related_denial_id)
        doc = db.get(UploadedDocument, notice.uploaded_document_id) if notice else None
        if notice is None or doc is None:
            continue
        mine = case.assigned_to_user_id == principal.user_id and principal.role == "SUPPORT_AGENT"
        detail = denial_service.detail_of(db, notice, doc, principal)
        package, explanations = _package(db, notice.id), _explanations(db, notice.id)
        by_name = {f.field_name: f for f in detail.fields}
        reason, deadline = by_name.get(denial_service.REASON_FIELD), by_name.get("appeal_deadline")
        number = db.scalar(select(Member.member_number).where(Member.user_id == notice.owner_user_id))
        reviewer = db.get(User, case.assigned_to_user_id) if case.assigned_to_user_id else None
        rows.append(out.ReviewQueueRow(
            case_id=case.id, case_number=case.case_number, case_status=cast(Any, case.status), denial_id=notice.id,
            member_reference=number if mine or number is None else _masked(number), notice_type=detail.notice_type,
            reason_category=package.classification.primary_category if package else None,
            original_reason=reason.extracted_value if mine and reason else None,
            appeal_deadline=deadline.extracted_value if mine and deadline and deadline.status == "SATISFIED" else None,
            content_withheld=not mine, extraction_status=cast(Any, _extraction_status(detail)),
            evidence_status=package.evidence_assessment.status if package else None,
            explanation_status=detail.explanation_state.status if detail.explanation_state else None,
            triggers=cast(Any, triggers(detail, package, explanations, case.requested_reason)),
            assigned_to=reviewer.display_name if reviewer else None, created_at=case.created_at,
            updated_at=case.updated_at))
    return out.ReviewQueue(items=rows, total=total)


# --- recording -------------------------------------------------------------------------------------------


def _open(db: Session, audit: AuditService, principal: Principal, denial_id: UUID, version: int,
          job_id: UUID | None) -> tuple[SupportCase, DenialDetail]:
    """The caller's own case about this notice, locked, in progress and unchanged since they looked at it."""
    _, detail = denial_service.load_detail(db, audit, principal, denial_id)  # 404 and audited without access
    case = _case_of(db, denial_id, lock=True)
    if case is None or case.assigned_to_user_id != principal.user_id:
        db.rollback()  # they may read the document through another case, but this review isn't theirs
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="denial_notice",
                     resource_ref=str(denial_id), reason_code="NOT_ASSIGNED")
        raise NotFoundError()
    problem: AppError | None = None
    if case.status != "IN_PROGRESS":
        problem = ReviewNotOpenError()
    elif case.version != version:
        problem = support_case_service.VersionConflictError()
    elif job_id is not None and job_id != _job_id(detail):
        problem = denial_service.DenialNotReadyError()
    if problem is not None:
        db.rollback()
        raise problem
    return case, detail


def _refuse(db: Session, field: str, issue: str) -> NoReturn:
    db.rollback()
    raise ReviewInvalidError(details=[{"field": field, "issue": issue}])


def _printed(name: str, value: str, quote: str) -> bool:
    """Does the quote contain the value? A date may be written another way there."""
    quote = checks.squash(quote)
    if checks.squash(value).casefold() in quote.casefold():
        return True
    spec = denial_service.SCHEMA.get(name)
    if spec is None or spec.kind != field_rules.DATE:
        return False
    return value in {field_rules.format_check(spec, d, set())[0] for d in field_rules.dates_in(quote)}


def record_finding(db: Session, audit: AuditService, settings: Settings, storage: FileStorage, principal: Principal,
                   denial_id: UUID, body: out.FieldReviewRequest) -> out.DenialReview:
    from app.services.denial_explanation_service import file_pages  # reads the file only when it is needed

    case, detail = _open(db, audit, principal, denial_id, body.case_version, body.job_id)
    field = next((f for f in detail.fields if f.field_name == body.field_name), None)
    if field is None:
        _refuse(db, "field_name", "This field isn't one of the notice's details")
    value, check = None, None
    if body.kind == "FIELD_CONFIRMED":
        if field.extracted_value is None and not field.conflicting_values:
            _refuse(db, "kind", "Nothing was read for this field, so there is nothing to confirm")
        if field.conflicting_values and body.reason is None:
            _refuse(db, "reason", "Say what you found about the different values")
    elif body.kind == "FIELD_CORRECTED":
        typed, quote, page_number = body.value or "", body.source_quote or "", body.source_page or 0  # all required
        if body.field_name in INSURER_WORDS:
            value = checks.squash(typed)
        else:
            try:
                value = denial_service.checked_correction(body.field_name, typed)
            except AppError:
                db.rollback()
                raise
        if not _printed(body.field_name, value, quote):
            _refuse(db, "value", "The value has to appear in the words you quote from the notice")
        pages = file_pages(db, settings, storage, detail.document_id)
        if (page := pages.get(page_number)) is not None:
            if checks.squash(quote).casefold() not in page.casefold():
                _refuse(db, "source_quote", "These words aren't on that page of the notice")
            check = "FOUND_ON_PAGE"
        elif page_number > denial_service.page_count(db, detail):
            _refuse(db, "source_page", "The notice doesn't have that page")
        else:
            check = "NOT_MACHINE_READABLE"  # a scan: the reviewer read it, and the record says so
    db.add(DenialReviewEntry(
        denial_id=denial_id, case_id=case.id, job_id=body.job_id, reviewer_user_id=principal.user_id, kind=body.kind,
        field_name=body.field_name, original_value=" | ".join(
            v.value for v in field.conflicting_values) or field.extracted_value,
        reviewed_value=value, reason=body.reason, source_page=body.source_page, source_quote=body.source_quote,
        evidence_check=check, created_at=datetime.now(UTC)))
    label = body.field_name.replace("_", " ")
    verb = {"FIELD_CONFIRMED": "Checked", "FIELD_CORRECTED": "Corrected",
            "FIELD_NOT_IN_NOTICE": "Not found in the notice"}[body.kind]
    support_case_service.add_review_event(db, case, principal, f"{verb}: {label}.")
    audit.add_to_transaction(db, "DENIAL_FIELD_REVIEWED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="denial_notice", resource_ref=str(denial_id),
                             metadata={"decision": body.kind, "field_name": body.field_name,
                                       **({"evidence_check": check} if check else {})})
    db.commit()
    return _review(db, principal, detail)


def request_information(db: Session, audit: AuditService, principal: Principal, denial_id: UUID,
                        body: out.InformationRequestBody) -> out.DenialReview:
    """Lists what is missing and hands the case to the customer; both happen, or neither does."""
    case, detail = _open(db, audit, principal, denial_id, body.case_version, None)
    job_id = _job_id(detail)
    if job_id is None:
        db.rollback()
        raise denial_service.DenialNotReadyError()
    items = [i.model_dump() for i in body.items]
    db.add(DenialReviewEntry(
        denial_id=denial_id, case_id=case.id, job_id=job_id, reviewer_user_id=principal.user_id,
        kind="INFORMATION_REQUESTED", requested_items=items, reason=body.note, created_at=datetime.now(UTC)))
    audit.add_to_transaction(db, "DENIAL_INFORMATION_REQUESTED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="denial_notice", resource_ref=str(denial_id),
                             metadata={"requested_count": len(items)})
    note = "We need: " + "; ".join(i.description for i in body.items) + "." + (f" {body.note}" if body.note else "")
    support_case_service.update_case(db, audit, principal, case.id, UpdateCaseRequest(
        version=body.case_version, status="AWAITING_USER", note=note[:2000]))  # commits both, or rolls both back
    return get(db, audit, principal, denial_id)


def _known_values(detail: DenialDetail, package: EvidencePackage | None, entries: list[DenialReviewEntry]) -> set[str]:
    s = detail.statements
    texts = [q.quote for group in (s.reasons, s.unmatched_reason_codes, s.missing_documents, s.information_requests,
                                   s.appeal_instructions, s.contact) for q in group]
    texts += [q.code for q in (*s.reasons, *s.unmatched_reason_codes) if q.code]
    for f in detail.fields:
        texts += [f.extracted_value or "", f.normalized_value or "", *(v.value for v in f.conflicting_values)]
    texts += [t for e in entries for t in (e.reviewed_value or "", e.source_quote or "")]
    texts += [e.text for e in package.evidence] if package else []
    return checks.tokens(" \n ".join(texts))


def write_explanation(db: Session, audit: AuditService, principal: Principal, denial_id: UUID,
                      body: out.HumanExplanationRequest) -> out.DenialReview:
    """A person's own explanation. It gets the same limits as the automatic one: no promise, no decision about the
    denial, no advice. A value that no source contains has to be confirmed by the person who writes it."""
    case, detail = _open(db, audit, principal, denial_id, body.case_version, body.job_id)
    if checks.unsafe(body.text, written_by_person=True):
        db.rollback()
        audit.record("DENIAL_EXPLANATION_REFUSED", AuditOutcome.FAILURE, actor=principal,
                     resource_type="denial_notice", resource_ref=str(denial_id), reason_code="UNSAFE_WORDING")
        raise ExplanationRefusedError()
    entries = [e for e, _ in _entries(db, denial_id)]
    unknown = sorted(checks.tokens(body.text) - _known_values(detail, _package(db, denial_id), entries)
                     - {case.case_number})
    if unknown and not body.values_confirmed:
        db.rollback()
        raise ValuesNotInSourcesError(details=[{"field": "text", "issue": v[:60]} for v in unknown[:10]])
    shown = db.scalars(select(DenialExplanation.id).where(DenialExplanation.denial_id == denial_id)
                       .order_by(DenialExplanation.created_at.desc()).limit(1)).first()
    db.add(DenialReviewEntry(
        denial_id=denial_id, case_id=case.id, job_id=body.job_id, reviewer_user_id=principal.user_id,
        kind="EXPLANATION", language=body.language, explanation_text=body.text, explanation_id=shown,
        evidence_check="VALUES_CONFIRMED_BY_REVIEWER" if unknown else "VALUES_IN_SOURCES",
        created_at=datetime.now(UTC)))
    support_case_service.add_review_event(db, case, principal, "Added an explanation written by a person.")
    audit.add_to_transaction(db, "DENIAL_EXPLANATION_REVIEWED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="denial_notice", resource_ref=str(denial_id),
                             metadata={"language": body.language, "problem_count": len(unknown),
                                       "evidence_check": "VALUES_CONFIRMED_BY_REVIEWER" if unknown
                                       else "VALUES_IN_SOURCES"})
    db.commit()
    return _review(db, principal, detail)

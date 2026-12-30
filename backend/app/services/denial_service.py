"""Denial notice intake: the owner's record of a notice, what was extracted, their corrections and confirmation
(Denial Explanation Assistant, Phase 2).

Files, analysis jobs and access rules are the document service's. A notice belongs to the person who uploaded it; the
support agent assigned to a case linking its document may read it; everyone else gets "not found" and an audit event.
Nothing here explains a denial or decides whether it is right, and a correction by the owner is stored beside the
extracted value, never over it."""

from __future__ import annotations

import base64
import time
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.authz.dependencies import Principal
from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.documents import denial as rules
from app.documents import fields as field_rules
from app.documents.classifier import classify, denial_match
from app.documents.extraction import JobTimeoutError, PdfParseError, extract_pages
from app.documents.ocr import OcrEngine
from app.documents.storage import FileStorage, StorageError
from app.models import (
    DenialAnalysis,
    DenialCorrection,
    DenialExplanation,
    DenialNotice,
    DenialRelatedDocument,
    DenialStatement,
    DocumentProcessingJob,
    ExtractedField,
    Member,
    SupportCase,
    SupportCaseDocument,
    UploadedDocument,
    User,
)
from app.models.document import TERMINAL_JOB_STATUSES
from app.models.enums import AuditOutcome
from app.schemas.denial import (
    CaseLink,
    Correction,
    CreateDenialRequest,
    DenialCase,
    DenialClassification,
    DenialDetail,
    DenialField,
    DenialPage,
    DenialQuote,
    DenialStatus,
    DenialSummary,
    DetailsRequest,
    ExplanationState,
    ProcessingRun,
    RelatedDocument,
    Source,
    SourcedValue,
    Statements,
    SupportRequest,
)
from app.schemas.support_case import CreateCaseRequest
from app.services import document_service, rate_limits, support_case_service
from app.services.audit_service import AuditService

REASON_FIELD = "denial_reason"
MAX_RELATED = 5
SCHEMA = {s.name: s for s in field_rules.SCHEMAS["DENIAL_NOTICE"]}
FIELD_GROUPS = {
    **dict.fromkeys(("member_name", "patient_name", "member_number", "claim_number", "authorization_number",
                     "plan_name", "plan_identifier", "insurer_name", "provider_name"), "MEMBER_AND_CLAIM"),
    **dict.fromkeys(("notice_date", "date_of_service", "requested_service", "medication", "procedure_code",
                     "denial_status", REASON_FIELD), "DENIAL"),
    **dict.fromkeys(("policy_reference", "policy_section", "benefit_reference", "authorization_requirement"),
                    "POLICY"),
    **dict.fromkeys(("appeal_deadline", "appeal_window"), "REVIEW"),
}
# The same fact under its name in the other document types. A referral date or a letter date is a different event,
# so it is never compared with a notice date or a date of service.
_EQUIVALENT = {"referred_service": "requested_service", "procedure_description": "requested_service",
               "requested_service_date": "date_of_service", "service_date": "date_of_service"}
_COMPARED = ("member_name", "patient_name", "member_number", "claim_number", "authorization_number",
             "date_of_service", "requested_service", "medication", "procedure_code")
_REFERENCES = ("claim_number", "authorization_number")
_WORDED = {"member_name", "patient_name", "requested_service", "medication", REASON_FIELD}
_ISSUES = {"ABSENT": ("MISSING", "ABSENT"), "ILLEGIBLE": ("UNREADABLE", "UNREADABLE"),
           "INCONSISTENT": ("NEEDS_MANUAL_REVIEW", "CONFLICTING_VALUES"),
           "INVALID_FORMAT": ("NEEDS_MANUAL_REVIEW", "INVALID_FORMAT"),
           "LOW_CONFIDENCE": ("NEEDS_MANUAL_REVIEW", "LOW_CONFIDENCE"), "VALID": ("SATISFIED", None)}


class DenialNotReadyError(AppError):
    status_code = 409
    code = "DENIAL_NOT_READY"
    message = "The document hasn't been read yet, or it was read again. Check the latest details and try again."


class DenialTypeRequiredError(AppError):
    status_code = 422
    code = "DENIAL_TYPE_REQUIRED"
    message = "Choose what kind of denial notice this is before confirming."


class CorrectionInvalidError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"
    message = "A corrected value isn't valid."


class RelatedDocumentError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"
    message = "That document can't be compared with this notice."


class PageCursorInvalidError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"
    message = "The page cursor isn't valid."


# --- access -------------------------------------------------------------------------------------------


def _load(db: Session, audit: AuditService, principal: Principal, denial_id: UUID,
          *, edit: bool = False) -> tuple[DenialNotice, UploadedDocument]:
    """The document service decides who may read or change the notice's document, and audits a refusal."""
    notice = db.get(DenialNotice, denial_id)
    if notice is None:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="denial_notice",
                     resource_ref=str(denial_id), reason_code="NOT_EXISTS")
        raise NotFoundError()
    if edit:
        doc = document_service.owned_document(db, audit, principal, notice.uploaded_document_id, for_update=True)
        db.refresh(notice)
    else:
        doc, as_agent = document_service.authorize_read(db, audit, principal, notice.uploaded_document_id)
        if as_agent:
            audit.record("DENIAL_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="denial_notice",
                         resource_ref=str(denial_id))
    return notice, doc


# --- reading ------------------------------------------------------------------------------------------


def _source(doc: UploadedDocument, row: ExtractedField | DenialStatement) -> Source:
    return Source(document_id=doc.id, filename=doc.original_filename, page=row.source_page,
                  span_start=row.span_start, span_end=row.span_end, method=cast(Any, row.extraction_method))


def _quote(doc: UploadedDocument, s: DenialStatement) -> DenialQuote:
    status, issue = _ISSUES[s.validation_status]
    return DenialQuote(quote=" ".join(s.quote.split()), code=s.code, status=cast(Any, status),
                       issue=cast(Any, issue), source=_source(doc, s),
                       confidence=float(s.confidence) if s.confidence is not None else None)


def _required(notice_type: str, present: set[str]) -> set[str]:
    """What a person needs to act on a notice: one name or member number, one reference, the service or medication,
    the notice date and the reason. Any of the alternatives that the notice gives is enough."""
    default_reference = "authorization_number" if notice_type == "PRIOR_AUTHORIZATION_DENIAL" else "claim_number"
    reference = default_reference if default_reference in present else next(
        (n for n in _REFERENCES if n in present), default_reference)
    who = next((n for n in ("member_name", "patient_name", "member_number") if n in present), "member_name")
    medication = notice_type == "MEDICATION_DENIAL" or ("medication" in present
                                                        and "requested_service" not in present)
    return {"notice_date", REASON_FIELD, who, reference, "medication" if medication else "requested_service"}


def _same(field_name: str, a: str, b: str) -> bool:
    return rules.same_text(a, b) if field_name in _WORDED else a.strip() == b.strip()


def _cross_conflicts(fields: dict[str, DenialField], reasons: list[DenialQuote],
                     related: list[tuple[DenialRelatedDocument, UploadedDocument]]) -> None:
    """Adds the values of compared documents that differ from the notice. Both sides are kept. A document about
    another claim or authorization describes another event, so only that reference is reported as different."""
    for link, doc in related:
        values = {v["field_name"]: v for v in link.values}

        def differs(name: str, values: dict = values) -> bool:
            f = fields.get(name)
            stated = (f.normalized_value or f.extracted_value) if f else None
            return bool(name in values and stated and not _same(name, stated, values[name]["value"]))

        other_event = [n for n in _REFERENCES if differs(n)]
        names = other_event or [n for n in _COMPARED if differs(n)]
        if not other_event and REASON_FIELD in values and reasons and not any(
                _same(REASON_FIELD, r.quote, values[REASON_FIELD]["value"]) for r in reasons):
            names.append(REASON_FIELD)
        for name in names:
            f = fields[name]
            if not f.conflicting_values and f.extracted_value and f.source:
                f.conflicting_values = [SourcedValue(value=f.extracted_value, source=f.source)]
            v = values[name]
            f.conflicting_values = [*f.conflicting_values, SourcedValue(value=v["printed"], source=Source(
                document_id=doc.id, filename=doc.original_filename, page=v["page"], span_start=v.get("start"),
                span_end=v.get("end"), method=v.get("method")))]
            f.status, f.issue = "NEEDS_MANUAL_REVIEW", "CONFLICTING_VALUES"
            f.message = "Your documents give different values. Check which one is right."


def _related(db: Session, denial_id: UUID) -> list[tuple[DenialRelatedDocument, UploadedDocument]]:
    rows = db.execute(select(DenialRelatedDocument, UploadedDocument)
                      .join(UploadedDocument, UploadedDocument.id == DenialRelatedDocument.uploaded_document_id)
                      .where(DenialRelatedDocument.denial_id == denial_id, UploadedDocument.deleted_at.is_(None))
                      .order_by(DenialRelatedDocument.added_at)).all()
    return [(r[0], r[1]) for r in rows]


def _open_cases(db: Session, denial_ids: list[UUID]) -> dict[UUID, DenialCase]:
    rows = db.scalars(select(SupportCase).where(SupportCase.related_denial_id.in_(denial_ids),
                                                SupportCase.status.not_in(("CLOSED", "CANCELLED")))).all()
    return {c.related_denial_id: DenialCase(case_id=c.id, case_number=c.case_number, status=c.status)
            for c in rows if c.related_denial_id}


def _fields(db: Session, doc: UploadedDocument, notice: DenialNotice, job: DocumentProcessingJob, notice_type: str,
            statements: list[DenialStatement], unreadable: list[int]) -> list[DenialField]:
    corrections: dict[str, Correction] = {}
    for c, name in db.execute(select(DenialCorrection, User.display_name)
                                .join(User, User.id == DenialCorrection.corrected_by_user_id)
                                .where(DenialCorrection.denial_id == notice.id, DenialCorrection.job_id == job.id)
                                .order_by(DenialCorrection.created_at, DenialCorrection.id)).all():
        corrections[c.field_name] = Correction(value=c.corrected_value, corrected_at=c.created_at,
                                                 corrected_by=name)
    out: dict[str, DenialField] = {}
    stored = {f.field_name: f for f in job.fields}
    for name, group in FIELD_GROUPS.items():
        if name == REASON_FIELD:
            continue
        row = stored.get(name)
        status, issue = _ISSUES[row.validation_status if row else "ABSENT"]
        out[name] = DenialField(
            field_name=name, group=cast(Any, group), required=False, status=cast(Any, status),
            issue=cast(Any, issue), message=row.validation_message if row else None,
            extracted_value=" ".join(row.raw_value.split()) if row and row.raw_value else None,
            normalized_value=" ".join(row.normalized_value.split()) if row and row.normalized_value else None,
            confidence=float(row.field_confidence) if row and row.field_confidence is not None else None,
            source=_source(doc, row) if row and row.source_page else None,
            conflicting_values=[SourcedValue(value=s.quote, source=_source(doc, s)) for s in statements
                                if s.kind == rules.CONFLICTING_VALUE and s.field_name == name],
            correction=corrections.get(name))
    reasons = [_quote(doc, s) for s in statements if s.kind == rules.REASON]
    worst = next((r for r in reasons if r.issue), None)
    if reasons:
        reason = DenialField(field_name=REASON_FIELD, group="DENIAL", required=True, source=reasons[0].source,
                             status=worst.status if worst else "SATISFIED", issue=worst.issue if worst else None,
                             extracted_value=reasons[0].quote,
                             message=f"{len(reasons)} reasons are stated in the notice." if len(reasons) > 1 else None)
    elif unreadable:
        reason = DenialField(field_name=REASON_FIELD, group="DENIAL", required=True, status="UNREADABLE",
                             issue="UNREADABLE", message="No reason was found on the pages that could be read.")
    else:
        reason = DenialField(field_name=REASON_FIELD, group="DENIAL", required=True, status="MISSING",
                             issue="ABSENT", message="The notice doesn't state a reason that could be found.")
    reason.correction = corrections.get(REASON_FIELD)
    out[REASON_FIELD] = reason
    _cross_conflicts(out, reasons, _related(db, notice.id))
    present = {n for n, f in out.items() if f.extracted_value or f.conflicting_values or f.correction}
    for name in _required(notice_type, present):
        out[name].required = True
    return [out[name] for name in FIELD_GROUPS]


def _status(notice: DenialNotice, job: DocumentProcessingJob | None, analysis: DenialAnalysis | None,
            fields: list[DenialField], case: DenialCase | None, warnings: list[str]) -> DenialStatus:
    if case is not None:
        return "SUPPORT_REQUESTED"
    if job is None:
        return "UPLOADED"
    if job.status not in TERMINAL_JOB_STATUSES:
        return "PROCESSING"
    if job.status == "FAILED":
        return "UNREADABLE" if job.error_code == "OCR_FAILED" else "FAILED"
    if analysis is None:
        return "UPLOADED"  # read before it was added here; it is read again as a notice
    if not any(p.get("char_count") for p in job.page_details or []):
        return "UNREADABLE"
    if analysis.status == rules.NOT_DENIAL:
        return "NOT_A_DENIAL_NOTICE"
    if notice.confirmed_job_id != job.id:
        return "AWAITING_CONFIRMATION"
    if "MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT" in warnings or any(f.issue == "CONFLICTING_VALUES" for f in fields):
        return "NEEDS_MANUAL_REVIEW"  # the owner's word can't settle what the insurer recorded
    if any(f.required and f.issue in ("ABSENT", "UNREADABLE") and not f.correction for f in fields):
        return "MORE_INFORMATION_REQUIRED"
    if any(f.required and f.issue and not f.correction for f in fields):
        return "NEEDS_MANUAL_REVIEW"
    return "DETAILS_CONFIRMED"


_CHOSEN_MATCH = {"MEDICAL_CLAIM": {"CLAIM_DENIAL_NOTICE"}, "PRIOR_AUTHORIZATION": {"PRIOR_AUTHORIZATION_DENIAL"},
                 "MEDICATION": {"MEDICATION_DENIAL"}}


def _warnings(db: Session, notice: DenialNotice, analysis: DenialAnalysis, fields: list[DenialField],
              unreadable: list[int]) -> list[str]:
    out = []
    number = next((f.normalized_value for f in fields if f.field_name == "member_number"), None)
    own = db.scalar(select(Member.member_number).where(Member.user_id == notice.owner_user_id))
    if number and own and number != own:
        out.append("MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT")
    if unreadable:
        out.append("PAGES_NOT_FULLY_READ")
    expected = _CHOSEN_MATCH.get(notice.chosen_type)
    if (expected and analysis.status == rules.DETECTED and not notice.confirmed_notice_type
            and analysis.notice_type not in expected):
        out.append("TYPE_DIFFERS_FROM_SELECTION")
    return out


def _detail(db: Session, notice: DenialNotice, doc: UploadedDocument, principal: Principal) -> DenialDetail:
    runs = db.scalars(select(DocumentProcessingJob).options(selectinload(DocumentProcessingJob.fields))
                      .where(DocumentProcessingJob.uploaded_document_id == doc.id)
                      .order_by(DocumentProcessingJob.created_at.desc(), DocumentProcessingJob.id.desc())
                      .limit(20)).all()
    job = runs[0] if runs else None
    analysis = db.get(DenialAnalysis, job.id) if job is not None else None
    case = _open_cases(db, [notice.id]).get(notice.id)
    fields: list[DenialField] = []
    statements: list[DenialStatement] = []
    unreadable: list[int] = []
    warnings: list[str] = []
    notice_type = None
    if job is not None and analysis is not None:
        notice_type = notice.confirmed_notice_type or analysis.notice_type
        unreadable = [p["page_number"] for p in job.page_details or [] if p["status"] not in ("OK", "EMPTY")]
        if analysis.status != rules.NOT_DENIAL:
            statements = list(db.scalars(select(DenialStatement).where(DenialStatement.job_id == job.id)
                                         .order_by(DenialStatement.display_order)))
            fields = _fields(db, doc, notice, job, notice_type, statements, unreadable)
            warnings = _warnings(db, notice, analysis, fields, unreadable)
    by_name = {f.field_name: f for f in fields}

    def quotes(kind: str) -> list[DenialQuote]:
        return [_quote(doc, s) for s in statements if s.kind == kind]

    def value(name: str) -> str | None:
        f = by_name.get(name)
        return f.normalized_value if f else None

    owner = notice.owner_user_id == principal.user_id
    explained = db.scalars(select(DenialExplanation).where(DenialExplanation.denial_id == notice.id)
                           .order_by(DenialExplanation.created_at.desc()).limit(1)).first()
    languages = db.scalars(select(DenialExplanation.language).where(
        DenialExplanation.denial_id == notice.id).distinct()).all() if explained else []
    moments = [notice.updated_at, *([job.completed_at or job.created_at] if job else []),
               *([explained.created_at] if explained else [])]
    return DenialDetail(
        denial_id=notice.id, document_id=doc.id, original_filename=doc.original_filename,
        chosen_type=cast(Any, notice.chosen_type), notice_type=cast(Any, notice_type),
        status=_status(notice, job, analysis, fields, case, warnings), stage=cast(Any, job.stage) if job else None,
        reference_number=value("claim_number") or value("authorization_number"), notice_date=value("notice_date"),
        support_case=case, created_at=notice.created_at, updated_at=notice.updated_at,
        last_activity_at=max(moments),
        explanation_state=ExplanationState(
            status=cast(Any, explained.status), language=cast(Any, explained.language),
            languages=[cast(Any, x) for x in ("en", "te", "hi") if x in languages],
            human_review=cast(Any, explained.human_review_status), created_at=explained.created_at)
        if explained else None,
        error_detail=job.error_detail if job else None,
        classification=DenialClassification(
            status=cast(Any, analysis.status), notice_type=cast(Any, analysis.notice_type),
            confidence=float(analysis.confidence), evidence=list(analysis.signals),
            confirmed_notice_type=cast(Any, notice.confirmed_notice_type)) if analysis else None,
        confirmed_at=notice.confirmed_at if job and notice.confirmed_job_id == job.id else None,
        fields=fields,
        statements=Statements(
            reasons=quotes(rules.REASON), unmatched_reason_codes=quotes(rules.REASON_CODE),
            missing_documents=quotes(rules.MISSING_DOCUMENT), information_requests=quotes(rules.INFORMATION_REQUEST),
            appeal_instructions=quotes(rules.APPEAL_INSTRUCTION), contact=quotes(rules.CONTACT)),
        warnings=cast(Any, warnings), unreadable_pages=unreadable,
        related_documents=[RelatedDocument(document_id=d.id, filename=d.original_filename,
                                           fully_readable=r.fully_readable, compared_field_count=len(r.values),
                                           added_at=r.added_at) for r, d in _related(db, notice.id)],
        processing_history=[ProcessingRun(
            job_id=j.id, status=cast(Any, j.status), stage=cast(Any, j.stage), error_code=j.error_code,
            error_detail=j.error_detail, pages_text_layer=j.pages_text_layer, pages_ocr=j.pages_ocr,
            created_at=j.created_at, completed_at=j.completed_at) for j in runs],
        can_edit=owner)


def get(db: Session, audit: AuditService, principal: Principal, denial_id: UUID) -> DenialDetail:
    notice, doc = _load(db, audit, principal, denial_id)
    return _detail(db, notice, doc, principal)


def load_detail(db: Session, audit: AuditService, principal: Principal, denial_id: UUID, *,
                edit: bool = False) -> tuple[DenialNotice, DenialDetail]:
    """For the evidence service: the notice after the same access check, with everything known about it."""
    notice, doc = _load(db, audit, principal, denial_id, edit=edit)
    return notice, _detail(db, notice, doc, principal)


def _decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        added, denial_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(added), UUID(denial_id)
    except ValueError:
        raise PageCursorInvalidError(details=[{"field": "cursor", "issue": "invalid"}]) from None


def history(db: Session, principal: Principal, limit: int = 20, cursor: str | None = None) -> DenialPage:
    """The caller's own notices, last added first. That order doesn't change while someone pages through it."""
    query = (select(DenialNotice, UploadedDocument)
             .join(UploadedDocument, UploadedDocument.id == DenialNotice.uploaded_document_id)
             .where(DenialNotice.owner_user_id == principal.user_id, UploadedDocument.deleted_at.is_(None),
                    UploadedDocument.expires_at > datetime.now(UTC)))
    if cursor:
        query = query.where(tuple_(DenialNotice.created_at, DenialNotice.id) < _decode_cursor(cursor))
    found = db.execute(query.order_by(DenialNotice.created_at.desc(), DenialNotice.id.desc()).limit(limit + 1)).all()
    rows, more = found[:limit], len(found) > limit
    last = rows[-1][0] if rows else None
    following = (base64.urlsafe_b64encode(f"{last.created_at.isoformat()}|{last.id}".encode()).decode()
                 if more and last else None)
    # The status depends on the same facts as the detail, so it is worked out by the same code.
    return DenialPage(items=[DenialSummary(**_detail(db, n, d, principal).model_dump(
        include=set(DenialSummary.model_fields))) for n, d in rows], next_cursor=following)


# --- changes ------------------------------------------------------------------------------------------


def create(db: Session, audit: AuditService, settings: Settings, principal: Principal,
           body: CreateDenialRequest) -> tuple[DenialDetail, bool, UUID | None]:
    """Returns (notice, created, background job to run). The document must be the caller's own upload; it is read
    again only when it has never been read as a notice."""
    doc = document_service.owned_document(db, audit, principal, body.document_id, for_update=True)
    if doc.scan_status == "QUARANTINED":
        db.rollback()
        raise document_service.DocumentQuarantinedError()
    notice = db.scalars(select(DenialNotice).where(DenialNotice.uploaded_document_id == doc.id)).first()
    created = notice is None
    if notice is None:
        notice = DenialNotice(owner_user_id=principal.user_id, uploaded_document_id=doc.id,
                              chosen_type=body.denial_type)
        db.add(notice)
        db.flush()
        audit.add_to_transaction(db, "DENIAL_CREATED", AuditOutcome.SUCCESS, actor=principal,
                                 resource_type="denial_notice", resource_ref=str(notice.id))
    elif body.denial_type != "NOT_SURE":
        notice.chosen_type = body.denial_type
    db.commit()  # the document row stays the lock for the job below
    background = None
    job = document_service.latest_job(db, doc.id)
    if job is None or (job.status in TERMINAL_JOB_STATUSES and job.status != "FAILED"
                       and db.get(DenialAnalysis, job.id) is None):
        background = _analyze(db, audit, settings, principal, doc.id)
    return _detail(db, notice, doc, principal), created, background


def _analyze(db: Session, audit: AuditService, settings: Settings, principal: Principal,
             document_id: UUID) -> UUID | None:
    try:
        return document_service.request_analysis(db, audit, settings, principal, document_id)[1]
    except document_service.JobAlreadyRunningError:
        return None  # a double click: the run that is already going is the one to wait for


def reprocess(db: Session, audit: AuditService, settings: Settings, principal: Principal, denial_id: UUID,
              treat_as_denial: bool) -> tuple[DenialDetail, UUID]:
    notice, doc = _load(db, audit, principal, denial_id, edit=True)
    if treat_as_denial:
        notice.owner_says_denial = True
    db.flush()
    _, background = document_service.request_analysis(db, audit, settings, principal, doc.id)
    return _detail(db, notice, doc, principal), background


def detail_of(db: Session, notice: DenialNotice, doc: UploadedDocument, principal: Principal) -> DenialDetail:
    """For the review service, which decides itself what of it the caller may see. No access check here."""
    return _detail(db, notice, doc, principal)


def page_count(db: Session, detail: DenialDetail) -> int:
    job = document_service.latest_job(db, detail.document_id)
    return max((p["page_number"] for p in (job.page_details if job else None) or []), default=0)


def checked_correction(name: str, value: str) -> str:
    """The value as typed (trimmed). Dates and identifiers must have the field's format."""
    value = " ".join(value.split())
    spec = SCHEMA.get(name)
    if name != REASON_FIELD and spec is None:
        raise CorrectionInvalidError(details=[{"field": name[:60], "issue": "This field can't be corrected"}])
    if not value:
        raise CorrectionInvalidError(details=[{"field": name, "issue": "Enter a value"}])
    if spec is not None and spec.kind in (field_rules.PATTERN, field_rules.DATE, field_rules.TEXT):
        normalized, problem = field_rules.format_check(spec, value, set())
        if problem:
            raise CorrectionInvalidError(details=[{"field": name, "issue": problem}])
        return normalized or value
    return value


def save_details(db: Session, audit: AuditService, principal: Principal, denial_id: UUID,
                 body: DetailsRequest) -> DenialDetail:
    notice, doc = _load(db, audit, principal, denial_id, edit=True)
    job = document_service.latest_job(db, doc.id)
    analysis = db.get(DenialAnalysis, job.id) if job is not None else None
    if (job is None or job.id != body.job_id or analysis is None or job.status not in TERMINAL_JOB_STATUSES
            or analysis.status == rules.NOT_DENIAL):
        db.rollback()
        raise DenialNotReadyError()
    try:
        checked = {c.field_name: checked_correction(c.field_name, c.value) for c in body.corrections}
    except CorrectionInvalidError:
        db.rollback()
        raise
    before = {f.field_name: f for f in _detail(db, notice, doc, principal).fields}
    for name, value in checked.items():
        db.add(DenialCorrection(denial_id=notice.id, job_id=job.id, field_name=name,
                                extracted_value=before[name].extracted_value, corrected_value=value,
                                corrected_by_user_id=principal.user_id))
    if checked:
        audit.add_to_transaction(db, "DENIAL_DETAILS_CORRECTED", AuditOutcome.SUCCESS, actor=principal,
                                 resource_type="denial_notice", resource_ref=str(notice.id),
                                 metadata={"correction_count": len(checked)})
        notice.confirmed_at = notice.confirmed_job_id = None  # changed details are confirmed again
    if body.notice_type is not None:
        notice.confirmed_notice_type = body.notice_type
    if body.confirm:
        if notice.confirmed_notice_type is None and (analysis.status != rules.DETECTED
                                                     or analysis.notice_type == "UNKNOWN_DOCUMENT_TYPE"):
            db.rollback()
            raise DenialTypeRequiredError()
        notice.confirmed_at, notice.confirmed_job_id = datetime.now(UTC), job.id
        audit.add_to_transaction(
            db, "DENIAL_DETAILS_CONFIRMED", AuditOutcome.SUCCESS, actor=principal, resource_type="denial_notice",
            resource_ref=str(notice.id),
            metadata={"notice_type": notice.confirmed_notice_type or analysis.notice_type,
                      "classification_status": analysis.status,
                      "conflict_count": sum(f.issue == "CONFLICTING_VALUES" for f in before.values())})
    notice.updated_at = datetime.now(UTC)
    db.commit()
    return _detail(db, notice, doc, principal)


def _comparable_values(pages: list, settings: Settings) -> list[dict[str, Any]]:
    """The values of another document that can be compared with a notice, by label or explicit wording only."""
    out: dict[str, dict[str, Any]] = {}
    kind = classify(pages, similarity=None).document_type
    for schema in dict.fromkeys(("DENIAL_NOTICE", kind)):
        for r in field_rules.extract_fields(schema, pages, set(), settings.extraction_low_confidence,
                                            label_matcher=None):
            name = _EQUIVALENT.get(r.field_name, r.field_name)
            if name in _COMPARED and name not in out and r.validation_status == "VALID" and r.raw_value \
                    and r.engine != field_rules.VALUE_SHAPE:
                out[name] = {"field_name": name, "value": r.normalized_value, "printed": " ".join(r.raw_value.split()),
                             "page": r.source_page, "start": r.span_start, "end": r.span_end,
                             "method": r.extraction_method}
    if denial_match(pages).status == rules.DETECTED:
        reason = next((s for s in rules.find_statements(pages) if s.kind == rules.REASON), None)
        if reason:
            out[REASON_FIELD] = {"field_name": REASON_FIELD, "value": reason.text, "printed": reason.text,
                                 "page": reason.page.page_number, "start": reason.start, "end": reason.end,
                                 "method": reason.page.method}
    return list(out.values())


def add_related(db: Session, audit: AuditService, settings: Settings, storage: FileStorage, ocr: OcrEngine,
                principal: Principal, denial_id: UUID, document_id: UUID) -> DenialDetail:
    notice, doc = _load(db, audit, principal, denial_id, edit=True)
    other = document_service.owned_document(db, audit, principal, document_id)
    if other.id == doc.id or other.scan_status == "QUARANTINED":
        db.rollback()
        raise RelatedDocumentError()
    existing = db.get(DenialRelatedDocument, (notice.id, other.id))
    if existing is None and len(_related(db, notice.id)) >= MAX_RELATED:
        db.rollback()
        raise RelatedDocumentError(f"At most {MAX_RELATED} documents can be compared with a notice.")
    rate_limits.enforce_hourly(db, principal.user_id, "DENIAL_DOCUMENT_COMPARED",
                               settings.document_comparisons_per_hour,
                               "Too many documents were compared. Please try again later.")
    try:
        pages = extract_pages(storage.read(other.storage_key), other.mime_type, settings, ocr,
                              time.monotonic() + settings.job_timeout_seconds)
    except (StorageError, PdfParseError, JobTimeoutError):
        db.rollback()
        raise RelatedDocumentError("That document couldn't be read, so it wasn't compared.") from None
    link = existing or DenialRelatedDocument(denial_id=notice.id, uploaded_document_id=other.id)
    link.values = _comparable_values(pages, settings)
    link.fully_readable = all(p.readable for p in pages)
    db.add(link)
    case = _open_cases(db, [notice.id]).get(notice.id)
    if case and db.get(SupportCaseDocument, (case.case_id, other.id)) is None:
        db.add(SupportCaseDocument(case_id=case.case_id, uploaded_document_id=other.id))  # the agent needs it too
    notice.confirmed_at = notice.confirmed_job_id = None  # a new comparison can show a conflict
    notice.updated_at = datetime.now(UTC)
    audit.add_to_transaction(db, "DENIAL_DOCUMENT_COMPARED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="denial_notice", resource_ref=str(notice.id),
                             metadata={"result_count": len(link.values)})
    db.commit()
    return _detail(db, notice, doc, principal)


def remove_related(db: Session, audit: AuditService, principal: Principal, denial_id: UUID,
                   document_id: UUID) -> DenialDetail:
    notice, doc = _load(db, audit, principal, denial_id, edit=True)
    link = db.get(DenialRelatedDocument, (notice.id, document_id))
    if link is not None:
        db.delete(link)
        notice.confirmed_at = notice.confirmed_job_id = None
    db.commit()
    return _detail(db, notice, doc, principal)


_CASE_REASON = {
    "PERSON_REQUESTED": "USER_REQUESTED_HUMAN", "CUSTOMER_DISPUTES_REASON": "CONFLICTING_INFORMATION",
    "EVIDENCE_CONFLICTS": "CONFLICTING_INFORMATION", "DOCUMENT_UNREADABLE": "DOCUMENT_REQUIRES_REVIEW",
    "REASON_UNCLEAR": "NO_ADEQUATE_ANSWER", "POLICY_NOT_IDENTIFIED": "NO_ADEQUATE_ANSWER",
    "DECISION_REQUESTED": "OUT_OF_SCOPE", "PROFESSIONAL_ADVICE": "OUT_OF_SCOPE"}


def case_reason(requested: str, found: list[str]) -> str:
    """The support case's reason. A plain "I want a person" takes the more useful reason when one was found."""
    if requested == "PERSON_REQUESTED":
        requested = next((r for r in ("EVIDENCE_CONFLICTS", "DOCUMENT_UNREADABLE") if r in found), requested)
    return _CASE_REASON[requested]


def words(names: list[str]) -> str:
    return ", ".join(n.replace("_", " ").lower() for n in names)


def support_category(reasons: list[str]) -> str:
    return "DOCUMENT_ISSUE" if "DOCUMENT_UNREADABLE" in reasons else "CLAIM_INQUIRY"


def request_support(db: Session, audit: AuditService, principal: Principal, denial_id: UUID,
                    body: SupportRequest, *, summary: str | None = None, category: str | None = None,
                    escalation_reason: str | None = None, session_id: UUID | None = None) -> CaseLink:
    """Opens a support case for the notice, or returns the one that is already open. The explanation service passes its
    own summary, category and reason, and the questions about the notice when the customer shares them."""
    notice, doc = _load(db, audit, principal, denial_id, edit=True)
    detail = _detail(db, notice, doc, principal)
    if detail.support_case is not None:
        db.rollback()
        return CaseLink(case=detail.support_case, already_open=True)
    conflicts = [f for f in detail.fields if f.issue == "CONFLICTING_VALUES"]
    needs = [f.field_name.replace("_", " ") for f in detail.fields
             if f.issue and (f.required or f.issue == "CONFLICTING_VALUES")]
    given = summary is not None
    why = "" if body.reason == "PERSON_REQUESTED" else f" ({words([body.reason])})"
    summary = summary or f"Help requested with a denial notice{why}."
    if needs and not given:
        summary += f" Needs attention: {', '.join(needs)}."
    if body.note:
        summary += f" Note from the requester: {body.note}"
    request = CreateCaseRequest(
        category=cast(Any, category or support_category([body.reason])), summary=summary[:2000],
        escalation_reason=cast(Any, escalation_reason or case_reason(
            body.reason, ["EVIDENCE_CONFLICTS"] if conflicts else [])),
        related_session_id=session_id,
        document_ids=[doc.id, *(r.document_id for r in detail.related_documents)])
    try:
        case, _ = support_case_service.create_case(db, audit, principal, request, uuid4(), denial_id=notice.id,
                                                      requested_reason=body.reason)
    except (support_case_service.CaseCreationFailedError, IntegrityError):
        existing = _open_cases(db, [denial_id]).get(denial_id)  # another request opened it first
        if existing is None:
            raise
        return CaseLink(case=existing, already_open=True)
    return CaseLink(case=DenialCase(case_id=case.case_id, case_number=case.case_number, status=case.status),
                    already_open=False, created_at=case.created_at)


def remove(db: Session, audit: AuditService, storage: FileStorage, principal: Principal, denial_id: UUID) -> None:
    """Removes the notice with its document (to replace it, or because it was the wrong file)."""
    _, doc = _load(db, audit, principal, denial_id, edit=True)
    document_service.delete_document(db, audit, storage, principal, doc.id)

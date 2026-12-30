"""IHSA 2.0 Phase 9: support and document operations analytics (roadmap 3.8).

Adds to the Phase 7 admin metrics what the roadmap lists for human-support operations:

- backlog ageing and idle cases (current snapshot);
- workload per support agent (current snapshot; staff display names only, never members);
- time to first assignment and to resolution, with sample sizes; reopened cases;
- document processing: failure, unreadable, poor-quality and duplicate-text rates, processing time for text-layer
  and OCR documents, and manual-review volume;
- avoidable rework: the same file uploaded again, repeated questions, several cases from one requester or about
  one claim.

Every number is a database aggregate over persisted records. Periods are whole UTC days, as in
admin_service.period. Medians over fewer than SMALL_SAMPLE records are withheld (shown as null with the sample
size), because one case would move them a lot. Nothing here is a forecast.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Float, and_, cast, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, aliased

from app.documents.denial import DETECTED, NEEDS_CONFIRMATION, NOT_DENIAL
from app.models import (
    AuthorizationChecklist,
    AuthorizationChecklistItem,
    ConversationMessage,
    ConversationSession,
    DenialAnalysis,
    DenialExplanation,
    DenialNotice,
    DocumentProcessingJob,
    DocumentReviewItem,
    SupportCase,
    SupportCaseEvent,
    UploadedDocument,
    User,
)
from app.services.admin_service import OPEN_WORK, period

SMALL_SAMPLE = 3
AGE_BUCKETS = (("under_1_day", 0, 1), ("1_to_3_days", 1, 3), ("3_to_7_days", 3, 7), ("7_to_14_days", 7, 14),
               ("over_14_days", 14, None))
IDLE_DAYS = 3
LIMITATIONS = [
    "Synthetic prototype data: the volumes are small and were created by tests and demos, not real members.",
    "Snapshots (backlog, workload) describe the moment the page was loaded; period figures cover the chosen dates.",
    f"Medians and percentiles are withheld when fewer than {SMALL_SAMPLE} records are available.",
    "Rework indicators count patterns that may be legitimate (for example, a corrected file uploaded again); "
    "they point at where to look, not at mistakes.",
    "No forecasting: nothing here predicts future workload.",
]


def _hours(expr):
    return cast(func.extract("epoch", expr), Float) / 3600.0


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _percentiles(db: Session, value, *where) -> dict[str, Any]:
    n, p50, p90 = db.execute(select(
        func.count(value),
        func.percentile_cont(0.5).within_group(value),
        func.percentile_cont(0.9).within_group(value),
    ).where(*where)).one()
    enough = n >= SMALL_SAMPLE
    return {"sample_size": n, "p50": round(p50, 2) if enough and p50 is not None else None,
            "p90": round(p90, 2) if enough and p90 is not None else None}


def _check(code: str, *statuses: str):
    return or_(*(DocumentProcessingJob.quality_checks.contains([{"code": code, "status": s}]) for s in statuses))


def _denials(db: Session, start: datetime, end: datetime) -> dict[str, Any]:
    """Counts about the denial notices added in the period. No notice, person or reason is named."""
    added = and_(DenialNotice.created_at >= start, DenialNotice.created_at < end)
    latest = (select(DocumentProcessingJob.id, DocumentProcessingJob.status, DocumentProcessingJob.uploaded_document_id)
              .ext(distinct_on(DocumentProcessingJob.uploaded_document_id))
              .order_by(DocumentProcessingJob.uploaded_document_id, DocumentProcessingJob.created_at.desc())
              .subquery())
    reading: dict[str, int] = {}
    confirmed = 0
    for status, outcome, n, n_confirmed in db.execute(
        select(latest.c.status, DenialAnalysis.status, func.count(),
               func.count().filter(DenialNotice.confirmed_job_id == latest.c.id))
        .select_from(DenialNotice).outerjoin(latest, latest.c.uploaded_document_id == DenialNotice.uploaded_document_id)
        .outerjoin(DenialAnalysis, DenialAnalysis.job_id == latest.c.id).where(added)
        .group_by(latest.c.status, DenialAnalysis.status)
    ):
        key = ("failed" if status == "FAILED" else "read_as_denial" if outcome == DETECTED
               else "type_uncertain" if outcome == NEEDS_CONFIRMATION else "not_a_denial" if outcome == NOT_DENIAL
               else "not_finished")
        reading[key] = reading.get(key, 0) + n
        confirmed += n_confirmed

    def explained(column) -> dict[str, int]:
        return {k: n for k, n in db.execute(
            select(column, func.count(func.distinct(DenialExplanation.denial_id)))
            .join(DenialNotice, DenialNotice.id == DenialExplanation.denial_id).where(added).group_by(column)).all()}

    return {
        "notices": sum(reading.values()),
        "reading": {k: reading.get(k, 0) for k in ("read_as_denial", "type_uncertain", "not_a_denial", "failed",
                                                   "not_finished")},
        "confirmed_by_requester": confirmed,
        "explained": db.scalar(select(func.count(func.distinct(DenialExplanation.denial_id)))
                               .join(DenialNotice, DenialNotice.id == DenialExplanation.denial_id).where(added)),
        "explained_by_language": explained(DenialExplanation.language),
        "sent_to_a_person": db.scalar(select(func.count(func.distinct(SupportCase.related_denial_id)))
                                      .join(DenialNotice, DenialNotice.id == SupportCase.related_denial_id)
                                      .where(added)),
    }


def support_operations(db: Session, date_from: date | None, date_to: date | None,
                       now: datetime | None = None) -> dict[str, Any]:
    d_from, d_to, start, end = period(date_from, date_to)
    now = now or datetime.now(UTC)
    in_period = lambda col: and_(col >= start, col < end)  # noqa: E731
    open_work = SupportCase.status.in_(OPEN_WORK)

    # --- backlog ageing (snapshot) ------------------------------------------------------------------------
    age_days = _hours(literal_column("now()") - SupportCase.created_at) / 24.0
    buckets = {}
    for key, lo, hi in AGE_BUCKETS:
        cond = [open_work, age_days >= lo] + ([age_days < hi] if hi is not None else [])
        buckets[key] = db.scalar(select(func.count()).select_from(SupportCase).where(*cond))
    by_status_age = {
        s: _percentiles(db, _hours(literal_column("now()") - SupportCase.created_at), SupportCase.status == s)
        for s in OPEN_WORK
    }
    oldest = db.scalar(select(func.max(_hours(literal_column("now()") - SupportCase.created_at))).where(open_work))
    idle = db.scalar(select(func.count()).select_from(SupportCase).where(
        open_work, SupportCase.updated_at < literal_column("now()") - timedelta(days=IDLE_DAYS)))

    # --- workload per agent (snapshot) ------------------------------------------------------------------
    agents = db.execute(select(User.id, User.display_name)
                        .where(User.role == "SUPPORT_AGENT", User.account_status == "ACTIVE")
                        .order_by(User.display_name)).all()
    load = {}
    for agent_id, status, n, oldest_h in db.execute(
        select(SupportCase.assigned_to_user_id, SupportCase.status, func.count(),
               func.max(_hours(literal_column("now()") - SupportCase.created_at)))
        .where(open_work, SupportCase.assigned_to_user_id.is_not(None))
        .group_by(SupportCase.assigned_to_user_id, SupportCase.status)
    ):
        row = load.setdefault(agent_id, {"total": 0, "by_status": {}, "oldest_hours": 0.0})
        row["total"] += n
        row["by_status"][status] = n
        row["oldest_hours"] = max(row["oldest_hours"], round(oldest_h or 0.0, 1))
    workload = [{"agent": name, **load.get(aid, {"total": 0, "by_status": {}, "oldest_hours": None})}
                for aid, name in agents]
    unassigned = db.scalar(select(func.count()).select_from(SupportCase).where(
        SupportCase.status == "OPEN", SupportCase.assigned_to_user_id.is_(None)))

    # --- timing (period) --------------------------------------------------------------------------------
    first_assign = (select(SupportCaseEvent.case_id, func.min(SupportCaseEvent.created_at).label("at"))
                    .where(SupportCaseEvent.event_type == "ASSIGNED").group_by(SupportCaseEvent.case_id).subquery())
    to_assign = _percentiles(
        db, _hours(first_assign.c.at - SupportCase.created_at),
        SupportCase.id == first_assign.c.case_id, in_period(SupportCase.created_at))
    to_resolve = _percentiles(db, _hours(SupportCase.resolved_at - SupportCase.created_at),
                              SupportCase.resolved_at.is_not(None), in_period(SupportCase.resolved_at))
    by_category = {}
    for (cat,) in db.execute(select(SupportCase.category).where(
            SupportCase.resolved_at.is_not(None), in_period(SupportCase.resolved_at)).distinct()):
        by_category[cat] = _percentiles(db, _hours(SupportCase.resolved_at - SupportCase.created_at),
                                        SupportCase.resolved_at.is_not(None), in_period(SupportCase.resolved_at),
                                        SupportCase.category == cat)
    reopened = db.scalar(select(func.count()).select_from(SupportCaseEvent).where(
        SupportCaseEvent.event_type == "STATUS_CHANGED", SupportCaseEvent.from_status == "RESOLVED",
        SupportCaseEvent.to_status.in_(OPEN_WORK), in_period(SupportCaseEvent.created_at)))

    # --- documents (period) -----------------------------------------------------------------------------
    job_period = in_period(DocumentProcessingJob.created_at)
    done = ("COMPLETED", "COMPLETED_WITH_WARNINGS")
    finished = DocumentProcessingJob.status.in_((*done, "FAILED"))
    n_finished = db.scalar(select(func.count()).select_from(DocumentProcessingJob).where(job_period, finished))
    n_failed = db.scalar(select(func.count()).select_from(DocumentProcessingJob).where(
        job_period, DocumentProcessingJob.status == "FAILED"))
    analysed = and_(job_period, DocumentProcessingJob.status.in_(done))
    n_analysed = db.scalar(select(func.count()).select_from(DocumentProcessingJob).where(analysed))

    def count(*where) -> int:
        return db.scalar(select(func.count()).select_from(DocumentProcessingJob).where(analysed, *where))

    run_ms = cast(func.extract("epoch", DocumentProcessingJob.completed_at - DocumentProcessingJob.started_at),
                  Float) * 1000.0
    timed = and_(DocumentProcessingJob.started_at.is_not(None), DocumentProcessingJob.completed_at.is_not(None))
    review_items = dict(db.execute(select(DocumentReviewItem.status, func.count())
                                   .where(in_period(DocumentReviewItem.created_at))
                                   .group_by(DocumentReviewItem.status)).all())
    manual_items = db.scalar(
        select(func.count()).select_from(AuthorizationChecklistItem)
        .join(AuthorizationChecklist, AuthorizationChecklist.id == AuthorizationChecklistItem.checklist_id)
        .where(AuthorizationChecklistItem.item_status == "NEEDS_MANUAL_REVIEW",
               in_period(AuthorizationChecklist.created_at)))

    # --- avoidable rework (period) ----------------------------------------------------------------------
    earlier = aliased(UploadedDocument)
    same_file = (select(func.count(UploadedDocument.id), func.count(func.distinct(UploadedDocument.owner_user_id)))
                 .where(in_period(UploadedDocument.created_at),
                        select(earlier.id).where(earlier.owner_user_id == UploadedDocument.owner_user_id,
                                                 earlier.content_sha256 == UploadedDocument.content_sha256,
                                                 earlier.created_at < UploadedDocument.created_at).exists()))
    reuploads, reupload_owners = db.execute(same_file).one()
    uploads = db.scalar(select(func.count()).select_from(UploadedDocument)
                        .where(in_period(UploadedDocument.created_at)))

    norm = func.regexp_replace(func.lower(func.btrim(ConversationMessage.content)), r"[^a-z0-9 ]+", "", "g")
    repeated_q = select(ConversationSession.user_id, norm.label("q"), func.count().label("n")) \
        .join(ConversationSession, ConversationSession.id == ConversationMessage.session_id) \
        .where(ConversationMessage.sender == "USER", in_period(ConversationMessage.created_at),
               ConversationSession.denial_id.is_(None)) \
        .group_by(ConversationSession.user_id, "q").having(func.count() >= 2).subquery()
    rq_groups, rq_users = db.execute(select(func.count(), func.count(func.distinct(repeated_q.c.user_id)))
                                     .select_from(repeated_q)).one()
    per_requester = select(SupportCase.created_by_user_id, SupportCase.category, func.count().label("n")) \
        .where(in_period(SupportCase.created_at)) \
        .group_by(SupportCase.created_by_user_id, SupportCase.category).having(func.count() >= 2).subquery()
    rc_groups, rc_cases = db.execute(select(func.count(), func.coalesce(func.sum(per_requester.c.n), 0))
                                     .select_from(per_requester)).one()
    per_claim = select(SupportCase.related_claim_id, func.count().label("n")) \
        .where(in_period(SupportCase.created_at), SupportCase.related_claim_id.is_not(None)) \
        .group_by(SupportCase.related_claim_id).having(func.count() >= 2).subquery()
    claims_multi = db.scalar(select(func.count()).select_from(per_claim))

    return {
        "data_environment": "SYNTHETIC_PROTOTYPE",
        "period": {"from": d_from.isoformat(), "to": d_to.isoformat(), "timezone": "UTC"},
        "generated_at": now.isoformat(timespec="seconds"),
        "backlog": {
            "open_work": sum(buckets.values()),
            "unassigned": unassigned,
            "by_age": buckets,
            "age_hours_by_status": by_status_age,
            "oldest_open_hours": round(oldest, 1) if oldest is not None else None,
            "idle_over_days": IDLE_DAYS,
            "idle": idle,
        },
        "workload": workload,
        "timing": {
            "hours_to_first_assignment": to_assign,
            "hours_to_resolution": to_resolve,
            "hours_to_resolution_by_category": by_category,
            "reopened": reopened,
        },
        "documents": {
            "finished_jobs": n_finished,
            "failed": n_failed,
            "failure_rate_pct": _pct(n_failed, n_finished),
            "analysed": n_analysed,
            "unreadable": (u := count(_check("UNREADABLE_PAGES", "WARN", "FAIL"))),
            "unreadable_rate_pct": _pct(u, n_analysed),
            "poor_quality": (pq := count(DocumentProcessingJob.quality_status == "POOR")),
            "poor_quality_rate_pct": _pct(pq, n_analysed),
            "duplicate_text": (dup := count(_check("DUPLICATE_CONTENT", "WARN", "FAIL"))),
            "duplicate_text_rate_pct": _pct(dup, n_analysed),
            "used_ocr": count(DocumentProcessingJob.pages_ocr > 0),
            "processing_ms_text_layer": _percentiles(db, run_ms, analysed, timed, DocumentProcessingJob.pages_ocr == 0),
            "processing_ms_ocr": _percentiles(db, run_ms, analysed, timed, DocumentProcessingJob.pages_ocr > 0),
            "review_items": {"open": review_items.get("OPEN", 0), "resolved": review_items.get("RESOLVED", 0)},
            "checklist_items_for_manual_review": manual_items,
        },
        "denial_notices": _denials(db, start, end),
        "rework": {
            "uploads": uploads,
            "same_file_uploaded_again": reuploads,
            "same_file_uploaders": reupload_owners,
            "same_file_rate_pct": _pct(reuploads, uploads),
            "repeated_questions": rq_groups,
            "repeated_question_users": rq_users,
            "requesters_with_several_cases_same_category": rc_groups,
            "cases_from_those_requesters": int(rc_cases),
            "claims_with_several_cases": claims_multi,
        },
        "limitations": LIMITATIONS,
    }

"""Appeals against a denied claim.

The member or the clinic files one; a claims processor who did not deny the claim decides it. Overturning pays the
claim in the same transaction. No deadline is shown or enforced: the claim record doesn't hold one, and guessing it
from a general rule could mislead a member. No language model takes part.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.authz.dependencies import Principal
from app.core.exceptions import AppError, NotFoundError
from app.models import Claim, ClaimAppeal, ClaimAppealDocument, ClaimAppealEvent, ClaimEvent, Member
from app.models.enums import AppealEventType, AppealStatus, AuditOutcome, ClaimEventType, ClaimStatus, Role
from app.schemas.appeal import (
    AppealDecisionRequest,
    AppealDetail,
    AppealEventOut,
    AppealPage,
    AppealReplyRequest,
    AppealSummary,
    FileAppealRequest,
    MyAppeals,
    WithdrawAppealRequest,
)
from app.services import attachments, claim_operations_service, notification_service
from app.services.audit_service import AuditService

S, E = AppealStatus, AppealEventType
OPEN = (S.SUBMITTED, S.IN_REVIEW, S.PENDING_INFORMATION)
PAGE_SIZE = claim_operations_service.PAGE_SIZE

# action -> (statuses it is allowed from, new status, event, what the status line says)
_TRANSITIONS = {
    "START": ({S.SUBMITTED}, S.IN_REVIEW, E.STARTED, "The appeal is being reviewed."),
    "REQUEST_INFORMATION": ({S.IN_REVIEW}, S.PENDING_INFORMATION, E.INFORMATION_REQUESTED,
                            "The insurer asked for more information."),
    "OVERTURN": ({S.IN_REVIEW}, S.OVERTURNED, E.OVERTURNED, "The denial was overturned and the claim was paid."),
    "UPHOLD": ({S.IN_REVIEW, S.PENDING_INFORMATION}, S.UPHELD, E.UPHELD, "The denial stays in place."),
}
_FILER_EVENTS = {E.SUBMITTED, E.INFORMATION_PROVIDED, E.WITHDRAWN}
SAME_PERSON = "You denied this claim, so another claims processor must decide the appeal."


class AppealConflictError(AppError):
    status_code = 409
    code = "APPEAL_CONFLICT"
    message = "This appeal was changed by someone else. Reload it and try again."


class AlreadyAppealedError(AppError):
    status_code = 409
    code = "ALREADY_APPEALED"
    message = "This claim was already appealed."


class SameReviewerError(AppError):
    status_code = 403
    code = "SAME_REVIEWER"
    message = SAME_PERSON


# --- reading ---

def _query():
    return select(ClaimAppeal).join(ClaimAppeal.claim).options(
        joinedload(ClaimAppeal.claim).joinedload(Claim.member), joinedload(ClaimAppeal.claim).joinedload(Claim.plan),
        joinedload(ClaimAppeal.claim).joinedload(Claim.provider_organization))


def _own_claims(query, principal: Principal):
    """Limits a query on claims to the ones this person may see appeals for."""
    if principal.role == Role.CLAIMS_PROCESSOR:
        return query
    if principal.role == Role.MEMBER and principal.member_id is not None:
        return query.where(Claim.member_id == principal.member_id)
    if principal.role == Role.PROVIDER and principal.organization_id is not None:
        return query.where(Claim.provider_organization_id == principal.organization_id)
    return query.where(text("false"))


def _refuse(audit: AuditService, principal: Principal, kind: str, number: str) -> NotFoundError:
    audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type=kind, resource_ref=number,
                 reason_code="NOT_FOUND_OR_NOT_PERMITTED")
    return NotFoundError()


def _require(db: Session, audit: AuditService, principal: Principal, number: str) -> ClaimAppeal:
    appeal = db.scalars(_own_claims(_query(), principal).where(ClaimAppeal.appeal_number == number)).first()
    if appeal is None:
        raise _refuse(audit, principal, "claim_appeal", number)
    return appeal


def _viewed(audit: AuditService, principal: Principal, *, ref: str | None = None, count: int | None = None) -> None:
    audit.record("APPEAL_LOOKUP", AuditOutcome.SUCCESS, actor=principal, resource_type="claim_appeal",
                 resource_ref=ref, metadata=None if count is None else {"result_count": count})


def list_mine(db: Session, audit: AuditService, principal: Principal, claim_number: str | None) -> MyAppeals:
    query = _own_claims(_query(), principal)
    if claim_number:
        query = query.where(Claim.claim_number == claim_number)
    rows = list(db.scalars(query.order_by(ClaimAppeal.created_at.desc()).limit(PAGE_SIZE)))
    _viewed(audit, principal, count=len(rows))
    return MyAppeals(items=[_detail(db, principal, r) for r in rows])


def list_reviews(db: Session, audit: AuditService, principal: Principal, statuses: list[str] | None) -> AppealPage:
    query = _own_claims(_query(), principal)
    if statuses:
        query = query.where(ClaimAppeal.status.in_(statuses))
    rows = list(db.scalars(query.order_by(ClaimAppeal.created_at).limit(PAGE_SIZE + 1)))
    _viewed(audit, principal, count=min(len(rows), PAGE_SIZE))
    return AppealPage(items=[AppealSummary(**_summary(r)) for r in rows[:PAGE_SIZE]], has_more=len(rows) > PAGE_SIZE)


def get_review(db: Session, audit: AuditService, principal: Principal, number: str) -> AppealDetail:
    appeal = _require(db, audit, principal, number)
    _viewed(audit, principal, ref=number)
    return _detail(db, principal, appeal)


# --- filing and answering ---

def _lock_claim(db: Session, claim_id: UUID, member_id: UUID) -> Claim:
    """The member row first, like a claim submission: the two can't pay for the same visit at the same time."""
    db.scalars(select(Member.id).where(Member.id == member_id).with_for_update()).one()
    return db.scalars(select(Claim).where(Claim.id == claim_id).with_for_update()
                      .execution_options(populate_existing=True)).one()


def file(db: Session, audit: AuditService, principal: Principal, body: FileAppealRequest) -> AppealDetail:
    found = db.execute(_own_claims(select(Claim.id, Claim.member_id), principal)
                       .where(Claim.claim_number == body.claim_number)).first()
    if found is None:
        raise _refuse(audit, principal, "claim", body.claim_number)
    claim = _lock_claim(db, found.id, found.member_id)
    if db.scalar(select(ClaimAppeal.id).where(ClaimAppeal.claim_id == claim.id, ClaimAppeal.status != S.WITHDRAWN)):
        raise AlreadyAppealedError()
    if claim.status != ClaimStatus.PROCESSED_DENIED:
        raise AppealConflictError("Only a denied claim can be appealed.")
    if claim_operations_service.replacement_exists(db, claim):
        raise AppealConflictError("The clinic already sent a new claim for this visit, so this one can't be appealed.")
    now = datetime.now(UTC)
    sequence = int(db.scalar(text("SELECT nextval('appeal_number_seq')")))
    appeal = ClaimAppeal(
        appeal_number=f"SYN-APL-{now.year}-{sequence:06d}", claim_id=claim.id, filed_by=principal.role,
        filed_by_user_id=principal.user_id, reason=body.reason, denial_description=claim.status_description,
        status=S.SUBMITTED, status_description="Appeal received and awaiting review.", last_status_change_at=now)
    db.add(appeal)
    db.flush()
    db.add(ClaimAppealEvent(appeal_id=appeal.id, event_type=E.SUBMITTED, to_status=S.SUBMITTED,
                            actor_user_id=principal.user_id))
    attachments.attach(db, principal, ClaimAppealDocument, appeal.id, body.document_ids)
    number = appeal.appeal_number
    audit.add_to_transaction(db, "APPEAL_FILED", AuditOutcome.SUCCESS, actor=principal, resource_type="claim_appeal",
                             resource_ref=number, metadata={"to_status": S.SUBMITTED.value,
                                                            "document_count": len(body.document_ids)})
    _announce(db, principal, appeal, claim, E.SUBMITTED)
    db.commit()
    return _detail(db, principal, _require(db, audit, principal, number))


def _lock(db: Session, audit: AuditService, principal: Principal, number: str, version: int) -> ClaimAppeal:
    appeal = _require(db, audit, principal, number)
    if principal.role != Role.CLAIMS_PROCESSOR and appeal.filed_by != principal.role:
        raise _refuse(audit, principal, "claim_appeal", number)  # the other party can read it, not change it
    appeal = db.scalars(select(ClaimAppeal).where(ClaimAppeal.appeal_number == number).with_for_update()
                        .execution_options(populate_existing=True)).one()
    if appeal.version != version:
        raise AppealConflictError()
    return appeal


def _announce(db: Session, principal: Principal, appeal: ClaimAppeal, claim: Claim, event: AppealEventType) -> None:
    """The party that filed hears everything, the other party when it starts and how it ends. The processor who denied
    the claim can't act on the appeal, so only the others are told about it."""
    number, tell = claim.claim_number, notification_service
    who = "member" if appeal.filed_by == Role.MEMBER else "clinic"
    insurer = {E.SUBMITTED: f"New appeal against the denial of claim {number}",
               E.INFORMATION_PROVIDED: f"The {who} answered about the appeal on claim {number}",
               E.WITHDRAWN: f"The {who} withdrew the appeal on claim {number}"}.get(event)
    both = {E.OVERTURNED: f"Appeal decided: claim {number} is now paid",
            E.UPHELD: f"Appeal decided: claim {number} stays denied",
            E.WITHDRAWN: f"The {who} withdrew the appeal on claim {number}",
            E.SUBMITTED: f"The {who} appealed the denial of claim {number}"}.get(event)
    filer = {E.STARTED: f"The insurer started reviewing your appeal on claim {number}",
             E.INFORMATION_REQUESTED: f"The insurer needs information from you about the appeal on claim {number}"
             }.get(event)
    if insurer:
        tell.notify(db, principal, tell.staff(Role.CLAIMS_PROCESSOR), "APPEAL", insurer,
                    f"/appeal-reviews?open={appeal.appeal_number}", but_not=_denied_by(db, claim.id))
    parties = {"MEMBER": (tell.member(claim.member_id), "/claims"),
               "PROVIDER": (tell.clinic(claim.provider_organization_id), "/provider-claims")}
    for party, (audience, page) in parties.items():
        if title := both or (filer if party == appeal.filed_by else None):
            tell.notify(db, principal, audience, "APPEAL", title, f"{page}?open={number}")


def _move(db: Session, audit: AuditService, principal: Principal, appeal: ClaimAppeal, to: AppealStatus,
          event: AppealEventType, *, description: str, note: str | None = None) -> AppealDetail:
    before, number = appeal.status, appeal.appeal_number
    appeal.status, appeal.status_description = to, description
    appeal.last_status_change_at = datetime.now(UTC)
    appeal.version += 1
    db.add(ClaimAppealEvent(appeal_id=appeal.id, event_type=event, from_status=before, to_status=to,
                            actor_user_id=principal.user_id, note=note))
    audit.add_to_transaction(db, "APPEAL_STATUS_CHANGED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="claim_appeal", resource_ref=number,
                             metadata={"from_status": str(before), "to_status": to.value})
    _announce(db, principal, appeal, appeal.claim, event)
    db.commit()
    return _detail(db, principal, _require(db, audit, principal, number))


def provide_information(db: Session, audit: AuditService, principal: Principal, number: str,
                        body: AppealReplyRequest) -> AppealDetail:
    appeal = _lock(db, audit, principal, number, body.version)
    if appeal.status != S.PENDING_INFORMATION:
        raise AppealConflictError("The insurer isn't waiting for information on this appeal.")
    attachments.attach(db, principal, ClaimAppealDocument, appeal.id, body.document_ids)
    return _move(db, audit, principal, appeal, S.IN_REVIEW, E.INFORMATION_PROVIDED, note=body.message,
                 description="The requested information was sent; the appeal is being reviewed.")


def withdraw(db: Session, audit: AuditService, principal: Principal, number: str,
             body: WithdrawAppealRequest) -> AppealDetail:
    appeal = _lock(db, audit, principal, number, body.version)
    if appeal.status not in OPEN:
        raise AppealConflictError("Only an appeal without a decision can be withdrawn.")
    return _move(db, audit, principal, appeal, S.WITHDRAWN, E.WITHDRAWN,
                 description="Withdrawn. The claim stays denied.")


# --- deciding ---

def _denied_by(db: Session, claim_id: UUID) -> UUID | None:
    return db.scalar(select(ClaimEvent.actor_user_id).where(
        ClaimEvent.claim_id == claim_id, ClaimEvent.event_type == ClaimEventType.DENIED)
        .order_by(ClaimEvent.created_at.desc()).limit(1))


def decide(db: Session, audit: AuditService, principal: Principal, number: str,
           body: AppealDecisionRequest) -> AppealDetail:
    appeal = _lock(db, audit, principal, number, body.version)
    if _denied_by(db, appeal.claim_id) == principal.user_id:
        audit.record("APPEAL_DECISION_REFUSED", AuditOutcome.DENIED, actor=principal, resource_type="claim_appeal",
                     resource_ref=number, reason_code="SAME_REVIEWER")
        raise SameReviewerError()
    allowed_from, to, event, description = _TRANSITIONS[body.action]
    if appeal.status not in allowed_from:
        raise AppealConflictError("This action isn't possible in the appeal's current status.")
    if body.action == "OVERTURN":
        assert body.allowed_amount is not None and body.member_responsibility is not None  # noqa: S101  # schema
        claim = _lock_claim(db, appeal.claim_id, appeal.claim.member_id)
        claim_operations_service.pay_after_appeal(db, audit, principal, claim, body.allowed_amount,
                                                  body.member_responsibility)
    return _move(db, audit, principal, appeal, to, event, description=description, note=body.message)


# --- building responses ---

def _summary(a: ClaimAppeal) -> dict:
    c = a.claim
    return {
        "appeal_number": a.appeal_number, "claim_number": c.claim_number, "filed_by": a.filed_by,
        "member_number": c.member.member_number,
        "provider_name": c.provider_organization.name if c.provider_organization else None,
        "service_name": c.service_name, "service_date": c.service_date, "denial_description": a.denial_description,
        "status": a.status, "status_description": a.status_description, "created_at": a.created_at,
        "last_status_change_at": a.last_status_change_at, "version": a.version,
    }


def _detail(db: Session, principal: Principal, a: ClaimAppeal) -> AppealDetail:
    processor = principal.role == Role.CLAIMS_PROCESSOR
    filer = a.filed_by == principal.role
    notice, actions = None, []
    if processor:
        if a.status in OPEN and _denied_by(db, a.claim_id) == principal.user_id:
            notice = SAME_PERSON
        else:
            actions = [name for name, (sources, *_) in _TRANSITIONS.items() if a.status in sources]
    elif filer:
        actions = (["PROVIDE_INFORMATION"] if a.status == S.PENDING_INFORMATION else []) + (
            ["WITHDRAW"] if a.status in OPEN else [])
    rows = db.scalars(select(ClaimAppealEvent).where(ClaimAppealEvent.appeal_id == a.id)
                      .order_by(ClaimAppealEvent.created_at))
    # What the member and the clinic write to the insurer isn't shown to each other.
    events = [AppealEventOut(
        event_type=e.event_type, to_status=e.to_status, created_at=e.created_at,
        actor=a.filed_by if e.event_type in _FILER_EVENTS else "INSURER",
        note=e.note if processor or filer or e.event_type not in _FILER_EVENTS else None) for e in rows]
    return AppealDetail(
        **_summary(a), reason=a.reason if processor or filer else None, events=events, notice=notice,
        documents=attachments.listed(db, ClaimAppealDocument, a.id) if processor or filer else [],
        claim=claim_operations_service.claim_detail(db, principal, a.claim) if processor else None,
        allowed_actions=actions)

"""Submitting and processing claims.

A provider submits claims for its own organization, and a member for a bill they paid. Whoever submitted a claim can
correct or cancel it until it is decided. A claims processor (the simulated insurer) decides it. Every
decision is made by a signed-in person. No language model is involved, and the checks shown to the processor are
facts read from the records, not a recommendation.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, joinedload

from app.authz.dependencies import Principal
from app.core.exceptions import AppError, NotFoundError
from app.models import Claim, ClaimAppeal, ClaimDocument, ClaimEvent, Member, PlanBenefit, PriorAuthorization
from app.models.enums import AppealStatus, AuditOutcome, AuthorizationStatus, ClaimEventType, ClaimStatus, Role
from app.schemas.claim_operations import (
    CancelClaimRequest,
    ClaimAmounts,
    ClaimChange,
    ClaimCheck,
    ClaimDecisionRequest,
    ClaimEventOut,
    ClaimHistory,
    CorrectClaimRequest,
    EligibilityRequest,
    EligibilityResult,
    EligibleService,
    MemberClaimRequest,
    ProvideInformationRequest,
    StaffClaim,
    StaffClaimDetail,
    StaffClaimPage,
    SubmitClaimRequest,
    ValidAuthorization,
)
from app.services import attachments, notification_service
from app.services.audit_service import AuditService
from app.services.claim_service import _summary_fields

S, E = ClaimStatus, ClaimEventType
PAGE_SIZE = 100

REASONS = {
    "PI-01": "Itemized bill requested",
    "PI-02": "Referral documentation requested",
    "PI-03": "More information requested",
    "DN-01": "Coverage was not active on the service date",
    "DN-02": "Prior authorization was not on file",
    "DN-03": "Requested information was not received",
    "DN-04": "Service not listed in the plan benefits",
    "DN-05": "Duplicate of another claim",
}

# action -> (statuses it is allowed from, new status, event)
_TRANSITIONS = {
    "START": ({S.RECEIVED}, S.UNDER_PROCESSING, E.STARTED),
    "REQUEST_INFORMATION": ({S.UNDER_PROCESSING}, S.PENDING_INFORMATION, E.INFORMATION_REQUESTED),
    "PAY": ({S.UNDER_PROCESSING}, S.PROCESSED_PAID, E.PAID),
    "DENY": ({S.UNDER_PROCESSING, S.PENDING_INFORMATION}, S.PROCESSED_DENIED, E.DENIED),
}
_SUBMITTER_EVENTS = {E.SUBMITTED, E.INFORMATION_PROVIDED, E.CORRECTED, E.CANCELLED}
_UNDECIDED = {S.RECEIVED, S.UNDER_PROCESSING, S.PENDING_INFORMATION}
_NOT_COUNTED = (S.PROCESSED_DENIED, S.CANCELLED)  # these don't stand in the way of a new claim for the visit
_CORRECTABLE = ("service_date", "service_name", "care_provider_name", "billed_amount", "prior_auth_number")


class ClaimConflictError(AppError):
    status_code = 409
    code = "CLAIM_CONFLICT"
    message = "This claim was changed by someone else. Reload it and try again."


class DuplicateClaimError(AppError):
    status_code = 409
    code = "DUPLICATE_CLAIM"
    message = "A claim for this member, service and date was already submitted."


class ClaimNotAcceptedError(AppError):
    status_code = 422
    code = "CLAIM_NOT_ACCEPTED"
    message = "The claim can't be accepted."


def _today() -> date:
    return datetime.now(UTC).date()


# --- eligibility and submission ---

def find_member(db: Session, audit: AuditService, principal: Principal, number: str, *, lock: bool = False) -> Member:
    query = select(Member).options(joinedload(Member.plan)).where(Member.member_number == number)
    member = db.scalars(query.with_for_update(of=Member) if lock else query).first()
    if member is None:
        audit.record("ELIGIBILITY_CHECKED", AuditOutcome.FAILURE, actor=principal, resource_type="member",
                     resource_ref=number, reason_code="NOT_EXISTS")
        raise NotFoundError()
    return member


def coverage_problem(member: Member, day: date) -> str | None:
    """Why the member is not covered on this day, or None when they are."""
    plan = member.plan
    if day < member.coverage_start or (member.coverage_end and day > member.coverage_end):
        return "The member's coverage was not active on this date."
    if day < plan.effective_start or (plan.effective_end and day > plan.effective_end):
        return "The member's plan was not in effect on this date."
    return None


def plan_benefits(db: Session, plan_id: UUID) -> list[PlanBenefit]:
    return list(db.scalars(select(PlanBenefit).where(PlanBenefit.plan_id == plan_id)
                           .order_by(PlanBenefit.benefit_category, PlanBenefit.service_name)))


def check_eligibility(db: Session, audit: AuditService, principal: Principal,
                      request: EligibilityRequest) -> EligibilityResult:
    member = find_member(db, audit, principal, request.member_number)
    return _eligibility(db, audit, principal, member, request.service_date)


def member_eligibility(db: Session, audit: AuditService, principal: Principal, day: date) -> EligibilityResult:
    """The same facts for the signed-in member, with their approvals from every clinic."""
    return _eligibility(db, audit, principal, _own_member(db, principal), day)


def _own_member(db: Session, principal: Principal, *, lock: bool = False) -> Member:
    query = select(Member).options(joinedload(Member.plan)).where(Member.id == principal.member_id)
    member = db.scalars(query.with_for_update(of=Member) if lock else query).first()
    if member is None:
        raise NotFoundError()
    return member


def _eligibility(db: Session, audit: AuditService, principal: Principal, member: Member, day: date
                 ) -> EligibilityResult:
    problem = coverage_problem(member, day)
    approvals = select(PriorAuthorization).where(
        PriorAuthorization.member_id == member.id, PriorAuthorization.status == AuthorizationStatus.APPROVED,
        PriorAuthorization.valid_from <= day, PriorAuthorization.valid_to >= day)
    if principal.role != Role.MEMBER:
        approvals = approvals.where(PriorAuthorization.provider_organization_id == principal.organization_id)
    audit.record("ELIGIBILITY_CHECKED", AuditOutcome.SUCCESS, actor=principal, resource_type="member",
                 resource_ref=member.member_number)
    return EligibilityResult(
        member_number=member.member_number, service_date=day, covered=problem is None, reason=problem,
        plan_code=member.plan.plan_code, plan_name=member.plan.plan_name,
        services=[EligibleService(service_name=b.service_name, benefit_category=b.benefit_category,
                                  prior_auth_required=b.prior_auth_required,
                                  in_network_cost_share=b.in_network_cost_share)
                  for b in plan_benefits(db, member.plan_id)],
        authorizations=[ValidAuthorization(auth_number=a.auth_number, service_name=a.service_name)
                        for a in db.scalars(approvals.order_by(PriorAuthorization.auth_number))],
    )


def _same_visit(claim: Claim):
    return (Claim.member_id == claim.member_id, Claim.service_date == claim.service_date,
            func.lower(Claim.service_name) == claim.service_name.lower())


def _same_service(claim: Claim):
    """The same visit at the same provider: a clinic by its record, a member's claim by the name they typed."""
    name, column = claim.care_provider_name, Claim.care_provider_name
    return (*_same_visit(claim), Claim.provider_organization_id == claim.provider_organization_id,
            column.is_(None) if name is None else func.lower(column) == name.lower())


def replacement_exists(db: Session, claim: Claim) -> bool:
    """Whether another claim for the same visit is open or paid, so paying this one too would be a double payment."""
    if claim.service_name is None:
        return False
    return bool(db.scalar(select(Claim.id).where(*_same_service(claim), Claim.id != claim.id,
                                                 Claim.status.not_in(_NOT_COUNTED)).limit(1)))


def _refuse_duplicate(db: Session, claim: Claim) -> None:
    """The caller holds the member's row, so two quick requests for one visit can't both get through."""
    if replacement_exists(db, claim):
        raise DuplicateClaimError()
    if db.scalar(select(ClaimAppeal.id).join(Claim, Claim.id == ClaimAppeal.claim_id).where(
            *_same_service(claim), ClaimAppeal.status.not_in((AppealStatus.UPHELD, AppealStatus.WITHDRAWN))).limit(1)):
        raise DuplicateClaimError("The denied claim for this visit is being appealed, so a new one can't be sent now.")


def _next_claim_number(db: Session, year: int) -> str:
    return f"SYN-CLM-{year}-{int(db.scalar(text("SELECT nextval('claim_number_seq')"))):06d}"


def submit_claim(db: Session, audit: AuditService, principal: Principal,
                 request: SubmitClaimRequest) -> StaffClaimDetail:
    member = find_member(db, audit, principal, request.member_number, lock=True)
    number = _submit(db, audit, principal, member, request, organization_id=principal.organization_id)
    return claim_detail(db, principal, _load(db, principal, number))


def preview_claim(db: Session, audit: AuditService, principal: Principal, request: SubmitClaimRequest) -> str | None:
    """What submitting would do, without doing it: raises what it would raise, and returns a coverage problem."""
    member = find_member(db, audit, principal, request.member_number)
    _checked_claim(db, principal, member, request, organization_id=principal.organization_id)
    return coverage_problem(member, request.service_date)


def submit_member_claim(db: Session, audit: AuditService, principal: Principal,
                        request: MemberClaimRequest) -> ClaimHistory:
    member = _own_member(db, principal, lock=True)
    number = _submit(db, audit, principal, member, request, care_provider_name=request.care_provider_name)
    return _history(db, _load(db, principal, number))


def _checked_claim(db: Session, principal: Principal, member: Member, request: SubmitClaimRequest | MemberClaimRequest,
                   *, organization_id: UUID | None = None, care_provider_name: str | None = None) -> Claim:
    today = _today()
    if request.service_date > today:
        raise ClaimNotAcceptedError("The service date can't be in the future.")
    claim = Claim(
        member_id=member.id, plan_id=member.plan_id, provider_organization_id=organization_id,
        care_provider_name=care_provider_name, filed_by=Role(principal.role).value,
        submitted_by_user_id=principal.user_id,
        service_date=request.service_date, submission_date=today, service_name=request.service_name,
        prior_auth_number=request.prior_auth_number, billed_amount=request.billed_amount, status=S.RECEIVED,
        status_description="Claim received and awaiting processing.", last_status_change_at=datetime.now(UTC),
    )
    _refuse_duplicate(db, claim)
    return claim


def _submit(db: Session, audit: AuditService, principal: Principal, member: Member,
            request: SubmitClaimRequest | MemberClaimRequest, *, organization_id: UUID | None = None,
            care_provider_name: str | None = None) -> str:
    claim = _checked_claim(db, principal, member, request, organization_id=organization_id,
                           care_provider_name=care_provider_name)
    claim.claim_number = _next_claim_number(db, claim.submission_date.year)
    db.add(claim)
    db.flush()
    db.add(ClaimEvent(claim_id=claim.id, event_type=E.SUBMITTED, to_status=S.RECEIVED,
                      actor_user_id=principal.user_id))
    attachments.attach(db, principal, ClaimDocument, claim.id, request.document_ids)
    audit.add_to_transaction(db, "CLAIM_SUBMITTED", AuditOutcome.SUCCESS, actor=principal, resource_type="claim",
                             resource_ref=claim.claim_number,
                             metadata={"to_status": S.RECEIVED.value, "document_count": len(request.document_ids)})
    _announce(db, principal, claim, E.SUBMITTED)
    number = claim.claim_number
    db.commit()
    return number


# --- reading ---

def _scope(query, principal: Principal):
    """Providers see their own organization's claims; a claims processor sees every claim sent to the insurer. A member
    works only on the claims they sent; what they may read is wider (member_history)."""
    if principal.role == Role.CLAIMS_PROCESSOR:
        return query
    if principal.role == Role.PROVIDER and principal.organization_id is not None:
        return query.where(Claim.provider_organization_id == principal.organization_id)
    if principal.role == Role.MEMBER and principal.member_id is not None:
        return query.where(Claim.member_id == principal.member_id, Claim.filed_by == Role.MEMBER.value)
    return query.where(text("false"))


def _load(db: Session, principal: Principal, number: str) -> Claim | None:
    query = select(Claim).options(joinedload(Claim.member), joinedload(Claim.plan),
                                  joinedload(Claim.provider_organization)).where(Claim.claim_number == number)
    return db.scalars(_scope(query, principal)).first()


def _require(db: Session, audit: AuditService, principal: Principal, number: str) -> Claim:
    claim = _load(db, principal, number)
    if claim is None:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="claim",
                     resource_ref=number, reason_code="NOT_FOUND_OR_NOT_PERMITTED")
        raise NotFoundError()
    return claim


def list_claims(db: Session, audit: AuditService, principal: Principal,
                statuses: list[str] | None) -> StaffClaimPage:
    query = _scope(select(Claim).options(joinedload(Claim.member), joinedload(Claim.plan),
                                         joinedload(Claim.provider_organization)), principal)
    if statuses:
        query = query.where(Claim.status.in_(statuses))
    # The insurer works oldest first; a provider looks for what it sent last.
    order = ((Claim.submission_date, Claim.claim_number) if principal.role == Role.CLAIMS_PROCESSOR
             else (Claim.submission_date.desc(), Claim.claim_number.desc()))
    claims = list(db.scalars(query.order_by(*order).limit(PAGE_SIZE + 1)))
    items = [StaffClaim(**_staff_fields(c)) for c in claims[:PAGE_SIZE]]
    audit.record("CLAIM_LOOKUP", AuditOutcome.SUCCESS, actor=principal, resource_type="claim",
                 metadata={"result_count": len(items), "status_filter": statuses or []})
    return StaffClaimPage(items=items, has_more=len(claims) > PAGE_SIZE)


def get_claim(db: Session, audit: AuditService, principal: Principal, number: str) -> StaffClaimDetail:
    claim = _require(db, audit, principal, number)
    audit.record("CLAIM_LOOKUP", AuditOutcome.SUCCESS, actor=principal, resource_type="claim", resource_ref=number)
    return claim_detail(db, principal, claim)


def member_history(db: Session, audit: AuditService, principal: Principal, number: str) -> ClaimHistory:
    claim = db.scalars(select(Claim).where(Claim.claim_number == number,
                                           Claim.member_id == principal.member_id)).first()
    if claim is None:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="claim",
                     resource_ref=number, reason_code="NOT_FOUND_OR_NOT_PERMITTED")
        raise NotFoundError()
    audit.record("CLAIM_HISTORY_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="claim",
                 resource_ref=number)
    return _history(db, claim)


def _history(db: Session, claim: Claim) -> ClaimHistory:
    mine = claim.filed_by == Role.MEMBER
    return ClaimHistory(claim_number=claim.claim_number, status=claim.status, filed_by=claim.filed_by,
                        version=claim.version, service_name=claim.service_name,
                        prior_auth_number=claim.prior_auth_number, amounts=_amounts(claim),
                        documents=attachments.listed(db, ClaimDocument, claim.id) if mine else [],
                        allowed_actions=_submitter_actions(claim) if mine else [],
                        events=_events(db, claim, for_member=True))


def _submitter_actions(claim: Claim) -> list[str]:
    return ((["PROVIDE_INFORMATION"] if claim.status == S.PENDING_INFORMATION else [])
            + (["CORRECT", "CANCEL"] if claim.status in _UNDECIDED else []))


def _answer(db: Session, principal: Principal, claim: Claim) -> StaffClaimDetail | ClaimHistory:
    return _history(db, claim) if principal.role == Role.MEMBER else claim_detail(db, principal, claim)


# --- changing a claim ---

def _lock(db: Session, audit: AuditService, principal: Principal, number: str, version: int) -> Claim:
    _require(db, audit, principal, number)
    claim = db.scalars(select(Claim).where(Claim.claim_number == number).with_for_update()
                       .execution_options(populate_existing=True)).one()
    if claim.version != version:
        raise ClaimConflictError()
    return claim


def _move(db: Session, audit: AuditService, principal: Principal, claim: Claim, to: ClaimStatus, event: ClaimEventType,
          *, description: str, reason_code: str | None = None, note: str | None = None,
          changes: list[dict] | None = None) -> StaffClaimDetail | ClaimHistory:
    _change(db, audit, principal, claim, to, event, description=description, reason_code=reason_code, note=note,
            changes=changes)
    number = claim.claim_number
    db.commit()
    return _answer(db, principal, _load(db, principal, number))


def _change(db: Session, audit: AuditService, principal: Principal, claim: Claim, to: ClaimStatus,
            event: ClaimEventType, *, description: str | None, reason_code: str | None, note: str | None = None,
            changes: list[dict] | None = None) -> None:
    """The new status, its history step and its audit entry, inside the caller's transaction."""
    before = claim.status
    claim.status, claim.status_reason_code, claim.status_description = to, reason_code, description
    claim.last_status_change_at = datetime.now(UTC)
    claim.version += 1
    db.add(ClaimEvent(claim_id=claim.id, event_type=event, from_status=before, to_status=to,
                      actor_user_id=principal.user_id, reason_code=reason_code, note=note, changes=changes))
    action = "CLAIM_CORRECTED" if event == E.CORRECTED else "CLAIM_STATUS_CHANGED"
    audit.add_to_transaction(db, action, AuditOutcome.SUCCESS, actor=principal,
                             resource_type="claim", resource_ref=claim.claim_number, reason_code=reason_code,
                             metadata={"from_status": str(before), "to_status": to.value})
    _announce(db, principal, claim, event)


def _announce(db: Session, principal: Principal, claim: Claim, event: ClaimEventType) -> None:
    """Tells the insurer, the clinic and the member. An overturned appeal is announced as an appeal instead."""
    number, tell = claim.claim_number, notification_service
    mine = claim.filed_by == Role.MEMBER
    who = "member" if mine else "clinic"
    insurer = {E.SUBMITTED: f"New claim to process: {number}",
               E.INFORMATION_PROVIDED: f"The {who} answered about claim {number}",
               E.CORRECTED: f"The {who} corrected claim {number}",
               E.CANCELLED: f"The {who} cancelled claim {number}"}.get(event)
    clinic = {E.STARTED: f"The insurer started processing claim {number}",
              E.INFORMATION_REQUESTED: f"The insurer needs information from you about claim {number}",
              E.PAID: f"Claim {number} was paid", E.DENIED: f"Claim {number} was denied"}.get(event)
    member = clinic if mine else {
              E.SUBMITTED: f"Your clinic sent claim {number} to the insurer",
              E.CORRECTED: f"Your clinic corrected claim {number}",
              E.CANCELLED: f"Your clinic cancelled claim {number}",
              E.STARTED: f"The insurer started processing claim {number}",
              E.INFORMATION_REQUESTED: f"The insurer asked your clinic for information about claim {number}",
              E.PAID: f"Claim {number} was paid", E.DENIED: f"Claim {number} was denied"}.get(event)
    if insurer:
        tell.notify(db, principal, tell.staff(Role.CLAIMS_PROCESSOR), "CLAIM", insurer,
                    f"/claim-processing?open={number}")
    if clinic and not mine:
        tell.notify(db, principal, tell.clinic(claim.provider_organization_id), "CLAIM", clinic,
                    f"/provider-claims?open={number}")
    if member:
        tell.notify(db, principal, tell.member(claim.member_id), "CLAIM", member, f"/claims?open={number}")


def _set_payment(claim: Claim, allowed: Decimal, share: Decimal) -> None:
    if claim.billed_amount is None or allowed > claim.billed_amount:
        raise ClaimNotAcceptedError("The allowed amount can't be more than the billed amount.")
    claim.allowed_amount, claim.member_responsibility, claim.plan_paid_amount = allowed, share, allowed - share


def pay_after_appeal(db: Session, audit: AuditService, principal: Principal, claim: Claim, allowed: Decimal,
                     share: Decimal) -> None:
    """Pays a denied claim whose appeal is being overturned. The caller holds the lock and commits."""
    if claim.status != S.PROCESSED_DENIED or replacement_exists(db, claim):
        raise ClaimConflictError("This claim can't be paid now: it isn't denied, or another claim replaced it.")
    _set_payment(claim, allowed, share)
    _change(db, audit, principal, claim, S.PROCESSED_PAID, E.APPEAL_OVERTURNED, reason_code="PD-00",
            description="Paid after an appeal (simulated).")


def provide_information(db: Session, audit: AuditService, principal: Principal, number: str,
                        request: ProvideInformationRequest) -> StaffClaimDetail | ClaimHistory:
    claim = _lock(db, audit, principal, number, request.version)
    if claim.status != S.PENDING_INFORMATION:
        raise ClaimConflictError("The insurer isn't waiting for information on this claim.")
    attachments.attach(db, principal, ClaimDocument, claim.id, request.document_ids)
    return _move(db, audit, principal, claim, S.UNDER_PROCESSING, E.INFORMATION_PROVIDED, note=request.message,
                 description=f"The {'member' if claim.filed_by == Role.MEMBER else 'provider'} sent the requested "
                             "information; the claim is being processed.")


def correct(db: Session, audit: AuditService, principal: Principal, number: str,
            request: CorrectClaimRequest) -> StaffClaimDetail | ClaimHistory:
    """Changes an undecided claim in place. The history keeps every old value, and the new version stops a processor
    from deciding on the old one."""
    found = _require(db, audit, principal, number)
    # The member's row first, like a submission.
    db.scalars(select(Member.id).where(Member.id == found.member_id).with_for_update()).one()
    claim = _lock(db, audit, principal, number, request.version)
    if claim.status not in _UNDECIDED:
        raise ClaimConflictError("This claim can't be corrected any more: it was decided or cancelled.")
    if (request.care_provider_name is None) == (claim.filed_by == Role.MEMBER):
        raise ClaimNotAcceptedError("Only a member's claim names the provider, and it has to.")
    if request.service_date > claim.submission_date:
        raise ClaimNotAcceptedError("The service date can't be after the day the claim was submitted.")
    changes = []
    for field in _CORRECTABLE:
        before, after = getattr(claim, field), getattr(request, field)
        if before != after:
            changes.append({"field": field, "before": None if before is None else str(before),
                            "after": None if after is None else str(after)})
            setattr(claim, field, after)
    if not changes and not request.document_ids:
        raise ClaimNotAcceptedError("Nothing was changed.")
    if any(c["field"] in ("service_date", "service_name", "care_provider_name") for c in changes):
        with db.no_autoflush:
            _refuse_duplicate(db, claim)
    attachments.attach(db, principal, ClaimDocument, claim.id, request.document_ids)
    return _move(db, audit, principal, claim, S(claim.status), E.CORRECTED, note=request.reason, changes=changes,
                 description=claim.status_description, reason_code=claim.status_reason_code)


def cancel(db: Session, audit: AuditService, principal: Principal, number: str,
           request: CancelClaimRequest) -> StaffClaimDetail | ClaimHistory:
    claim = _lock(db, audit, principal, number, request.version)
    if claim.status not in _UNDECIDED:
        raise ClaimConflictError("This claim can't be cancelled any more: it was decided or cancelled.")
    who = "member" if claim.filed_by == Role.MEMBER else "provider"
    return _move(db, audit, principal, claim, S.CANCELLED, E.CANCELLED,
                 description=f"Cancelled by the {who} before a decision.")


def decide(db: Session, audit: AuditService, principal: Principal, number: str,
           request: ClaimDecisionRequest) -> StaffClaimDetail:
    claim = _lock(db, audit, principal, number, request.version)
    allowed_from, to, event = _TRANSITIONS[request.action]
    if claim.status not in allowed_from:
        raise ClaimConflictError("This action isn't possible in the claim's current status.")
    reason = request.reason_code
    if request.action == "PAY":
        _set_payment(claim, request.allowed_amount, request.member_responsibility)
        reason = "PD-00"
    payee = "member" if claim.filed_by == Role.MEMBER else "provider"
    description = {"START": "Claim is being processed.", "PAY": f"Processed; payment issued to {payee} (simulated)."
                   }.get(request.action) or f"{REASONS[reason]}."
    return _move(db, audit, principal, claim, to, event, description=description, reason_code=reason,
                 note=request.message)


# --- building responses ---

def _staff_fields(claim: Claim) -> dict:
    return {**_summary_fields(claim), "member_number": claim.member.member_number, "service_name": claim.service_name,
            "billed_amount": claim.billed_amount, "version": claim.version}


def _amounts(claim: Claim) -> ClaimAmounts:
    return ClaimAmounts(billed=claim.billed_amount, allowed=claim.allowed_amount, plan_paid=claim.plan_paid_amount,
                        member_responsibility=claim.member_responsibility)


def _events(db: Session, claim: Claim, *, for_member: bool = False) -> list[ClaimEventOut]:
    rows = db.scalars(select(ClaimEvent).where(ClaimEvent.claim_id == claim.id).order_by(ClaimEvent.created_at))
    out = []
    for row in rows:
        by_submitter = row.event_type in _SUBMITTER_EVENTS
        # What the provider writes to the insurer stays between them; the member sees that they replied.
        note = None if for_member and by_submitter and claim.filed_by != Role.MEMBER else row.note
        out.append(ClaimEventOut(event_type=row.event_type, to_status=row.to_status, note=note,
                                 changes=[ClaimChange(**c) for c in row.changes or []],
                                 actor=claim.filed_by if by_submitter else "INSURER", created_at=row.created_at))
    return out


def _authorization_problem(db: Session, claim: Claim) -> str | None:
    """Why the number on the claim isn't a valid approval for this visit, or None when it is."""
    number = claim.prior_auth_number
    if number is None:
        return "Required for this service, but no number was given."
    found = db.scalars(select(PriorAuthorization).where(PriorAuthorization.auth_number == number)).first()
    if found is None or found.member_id != claim.member_id:
        return f"{number} is not on file for this member."
    if claim.filed_by != Role.MEMBER and found.provider_organization_id != claim.provider_organization_id:
        return f"{number} is not on file for this member and provider."
    if found.status != AuthorizationStatus.APPROVED:
        return f"{number} is on file, but it is not approved."
    if found.service_name.lower() != (claim.service_name or "").lower():
        return f"{number} is for another service: {found.service_name}."
    if not found.valid_from <= claim.service_date <= found.valid_to:
        return f"{number} was valid from {found.valid_from} to {found.valid_to}, not on the service date."
    return None


def _checks(db: Session, claim: Claim) -> list[ClaimCheck]:
    problem = coverage_problem(claim.member, claim.service_date)
    checks = [ClaimCheck(label="Coverage on the service date", passed=problem is None, detail=problem or "Active.")]
    if claim.service_name is None:
        return checks  # older demo claims don't say which service it was
    benefit = next((b for b in plan_benefits(db, claim.plan_id)
                    if b.service_name.lower() == claim.service_name.lower()), None)
    checks.append(ClaimCheck(
        label="Service in the plan benefits", passed=benefit is not None,
        detail=f"Listed; member's share in network: {benefit.in_network_cost_share or 'not stated'}." if benefit
        else "Not listed for this plan."))
    if claim.prior_auth_number or (benefit and benefit.prior_auth_required):
        auth_problem = _authorization_problem(db, claim)
        checks.append(ClaimCheck(label="Prior authorization", passed=auth_problem is None,
                                 detail=auth_problem or f"{claim.prior_auth_number} is approved for this visit."))
    others = list(db.scalars(select(Claim.claim_number).where(
        *_same_visit(claim), Claim.id != claim.id, Claim.status != S.CANCELLED).order_by(Claim.claim_number)))
    checks.append(ClaimCheck(label="No other claim for the same service and date", passed=not others,
                             detail=f"Also submitted as {', '.join(others)}." if others else "None found."))
    return checks


def claim_detail(db: Session, principal: Principal, claim: Claim) -> StaffClaimDetail:
    processor = principal.role == Role.CLAIMS_PROCESSOR
    if processor:
        actions = [name for name, (sources, _, _) in _TRANSITIONS.items() if claim.status in sources]
    else:
        actions = _submitter_actions(claim)
    return StaffClaimDetail(**_staff_fields(claim), status_description=claim.status_description,
                            prior_auth_number=claim.prior_auth_number, amounts=_amounts(claim),
                            events=_events(db, claim), checks=_checks(db, claim) if processor else [],
                            documents=attachments.listed(db, ClaimDocument, claim.id),
                            allowed_actions=actions)


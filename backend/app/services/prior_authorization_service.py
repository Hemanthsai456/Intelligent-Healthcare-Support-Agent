"""Prior authorization: a provider asks before the service, and the simulated insurer's staff decide.

Every decision is made by a signed-in person. The readiness check and the record checks only state facts, and no
language model takes part.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, joinedload

from app.authz.dependencies import Principal
from app.core.exceptions import AppError, NotFoundError
from app.models import PriorAuthorization, PriorAuthorizationDocument, PriorAuthorizationEvent
from app.models.enums import AuditOutcome, AuthorizationEventType, AuthorizationStatus, Role
from app.schemas.claim_operations import ClaimCheck
from app.schemas.prior_authorization import (
    AuthorizationDecisionRequest,
    AuthorizationDetail,
    AuthorizationEventOut,
    AuthorizationPage,
    AuthorizationReplyRequest,
    AuthorizationSummary,
    CancelAuthorizationRequest,
    MemberAuthorization,
    MemberAuthorizations,
    SubmitAuthorizationRequest,
)
from app.services import attachments, notification_service
from app.services.audit_service import AuditService
from app.services.claim_operations_service import PAGE_SIZE, coverage_problem, find_member, plan_benefits

S, E = AuthorizationStatus, AuthorizationEventType
OPEN = (S.SUBMITTED, S.IN_REVIEW, S.PENDING_INFORMATION)

DENIAL_REASONS = {
    "AD-01": "Service not covered by the plan",
    "AD-02": "Required documentation was not received",
    "AD-03": "The request does not meet the plan's requirements",
    "AD-04": "Duplicate of another request",
}

# action -> (statuses it is allowed from, new status, event)
_TRANSITIONS = {
    "START": ({S.SUBMITTED}, S.IN_REVIEW, E.STARTED),
    "REQUEST_INFORMATION": ({S.IN_REVIEW}, S.PENDING_INFORMATION, E.INFORMATION_REQUESTED),
    "APPROVE": ({S.IN_REVIEW}, S.APPROVED, E.APPROVED),
    "DENY": ({S.IN_REVIEW, S.PENDING_INFORMATION}, S.DENIED, E.DENIED),
}
_PROVIDER_EVENTS = {E.SUBMITTED, E.INFORMATION_PROVIDED, E.CANCELLED}


class AuthorizationConflictError(AppError):
    status_code = 409
    code = "AUTHORIZATION_CONFLICT"
    message = "This request was changed by someone else. Reload it and try again."


class DuplicateAuthorizationError(AppError):
    status_code = 409
    code = "DUPLICATE_AUTHORIZATION"
    message = "An open or approved request for this member, service and date already exists."


class AuthorizationNotAcceptedError(AppError):
    status_code = 422
    code = "AUTHORIZATION_NOT_ACCEPTED"
    message = "The request can't be accepted."


# --- reading ---

def _query():
    return select(PriorAuthorization).options(
        joinedload(PriorAuthorization.member), joinedload(PriorAuthorization.plan),
        joinedload(PriorAuthorization.provider_organization))


def _scope(query, principal: Principal):
    """Providers see their own organization's requests; a claims processor sees every request."""
    if principal.role == Role.CLAIMS_PROCESSOR:
        return query
    if principal.role == Role.PROVIDER and principal.organization_id is not None:
        return query.where(PriorAuthorization.provider_organization_id == principal.organization_id)
    return query.where(text("false"))


def _require(db: Session, audit: AuditService, principal: Principal, number: str) -> PriorAuthorization:
    row = db.scalars(_scope(_query(), principal).where(PriorAuthorization.auth_number == number)).first()
    if row is None:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="prior_authorization",
                     resource_ref=number, reason_code="NOT_FOUND_OR_NOT_PERMITTED")
        raise NotFoundError()
    return row


def list_requests(db: Session, audit: AuditService, principal: Principal,
                  statuses: list[str] | None) -> AuthorizationPage:
    query = _scope(_query(), principal)
    if statuses:
        query = query.where(PriorAuthorization.status.in_(statuses))
    if principal.role == Role.CLAIMS_PROCESSOR:  # urgent first, then oldest first
        order = ((PriorAuthorization.urgency == "URGENT").desc(), PriorAuthorization.created_at)
    else:
        order = (PriorAuthorization.created_at.desc(),)
    rows = list(db.scalars(query.order_by(*order, PriorAuthorization.auth_number).limit(PAGE_SIZE + 1)))
    items = [AuthorizationSummary(**_summary(r)) for r in rows[:PAGE_SIZE]]
    audit.record("AUTHORIZATION_LOOKUP", AuditOutcome.SUCCESS, actor=principal, resource_type="prior_authorization",
                 metadata={"result_count": len(items), "status_filter": statuses or []})
    return AuthorizationPage(items=items, has_more=len(rows) > PAGE_SIZE)


def get_request(db: Session, audit: AuditService, principal: Principal, number: str) -> AuthorizationDetail:
    row = _require(db, audit, principal, number)
    audit.record("AUTHORIZATION_LOOKUP", AuditOutcome.SUCCESS, actor=principal, resource_type="prior_authorization",
                 resource_ref=number)
    return _detail(db, principal, row)


def list_for_member(db: Session, audit: AuditService, principal: Principal) -> MemberAuthorizations:
    rows = [] if principal.member_id is None else list(db.scalars(
        _query().where(PriorAuthorization.member_id == principal.member_id)
        .order_by(PriorAuthorization.created_at.desc()).limit(PAGE_SIZE)))
    audit.record("AUTHORIZATION_LOOKUP", AuditOutcome.SUCCESS, actor=principal, resource_type="prior_authorization",
                 metadata={"result_count": len(rows)})
    shown = ("auth_number", "provider_name", "service_name", "service_date", "status", "status_description",
             "valid_from", "valid_to", "last_status_change_at")
    return MemberAuthorizations(items=[
        MemberAuthorization(**{k: v for k, v in _summary(r).items() if k in shown},
                            events=_events(db, r, for_member=True)) for r in rows])


# --- changing a request ---

def submit(db: Session, audit: AuditService, principal: Principal,
           body: SubmitAuthorizationRequest) -> AuthorizationDetail:
    today = datetime.now(UTC).date()
    if body.service_date < today:
        raise AuthorizationNotAcceptedError(
            "Prior authorization is requested before the service, so the date can't be in the past.")
    member = find_member(db, audit, principal, body.member_number, lock=True)
    if db.scalar(select(PriorAuthorization.id).where(
            PriorAuthorization.member_id == member.id,
            PriorAuthorization.provider_organization_id == principal.organization_id,
            PriorAuthorization.service_date == body.service_date,
            func.lower(PriorAuthorization.service_name) == body.service_name.lower(),
            PriorAuthorization.status.in_((*OPEN, S.APPROVED))).limit(1)):
        raise DuplicateAuthorizationError()
    sequence = int(db.scalar(text("SELECT nextval('auth_number_seq')")))
    row = PriorAuthorization(
        auth_number=f"SYN-AUTH-{today.year}-{sequence:06d}", member_id=member.id, plan_id=member.plan_id,
        provider_organization_id=principal.organization_id, requested_by_user_id=principal.user_id,
        service_name=body.service_name, service_date=body.service_date, urgency=body.urgency,
        justification=body.justification, status=S.SUBMITTED,
        status_description="Request received and awaiting review.", last_status_change_at=datetime.now(UTC))
    db.add(row)
    db.flush()
    db.add(PriorAuthorizationEvent(authorization_id=row.id, event_type=E.SUBMITTED, to_status=S.SUBMITTED,
                                   actor_user_id=principal.user_id))
    attachments.attach(db, principal, PriorAuthorizationDocument, row.id, body.document_ids)
    audit.add_to_transaction(db, "AUTHORIZATION_REQUESTED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="prior_authorization", resource_ref=row.auth_number,
                             metadata={"to_status": S.SUBMITTED.value, "document_count": len(body.document_ids)})
    _announce(db, principal, row, E.SUBMITTED)
    number = row.auth_number
    db.commit()
    return _detail(db, principal, _require(db, audit, principal, number))


def _lock(db: Session, audit: AuditService, principal: Principal, number: str, version: int) -> PriorAuthorization:
    _require(db, audit, principal, number)
    row = db.scalars(select(PriorAuthorization).where(PriorAuthorization.auth_number == number).with_for_update()
                     .execution_options(populate_existing=True)).one()
    if row.version != version:
        raise AuthorizationConflictError()
    return row


def _move(db: Session, audit: AuditService, principal: Principal, row: PriorAuthorization, to: AuthorizationStatus,
          event: AuthorizationEventType, *, description: str, reason_code: str | None = None,
          note: str | None = None) -> AuthorizationDetail:
    before, number = row.status, row.auth_number
    row.status, row.status_reason_code, row.status_description = to, reason_code, description
    row.last_status_change_at = datetime.now(UTC)
    row.version += 1
    db.add(PriorAuthorizationEvent(authorization_id=row.id, event_type=event, from_status=before, to_status=to,
                                   actor_user_id=principal.user_id, reason_code=reason_code, note=note))
    audit.add_to_transaction(db, "AUTHORIZATION_STATUS_CHANGED", AuditOutcome.SUCCESS, actor=principal,
                             resource_type="prior_authorization", resource_ref=number, reason_code=reason_code,
                             metadata={"from_status": str(before), "to_status": to.value})
    _announce(db, principal, row, event)
    db.commit()
    return _detail(db, principal, _require(db, audit, principal, number))


def _announce(db: Session, principal: Principal, row: PriorAuthorization, event: AuthorizationEventType) -> None:
    number, tell = row.auth_number, notification_service
    urgent = "Urgent: new" if row.urgency == "URGENT" else "New"
    insurer = {E.SUBMITTED: f"{urgent} prior authorization request {number}",
               E.INFORMATION_PROVIDED: f"The clinic answered about request {number}",
               E.CANCELLED: f"The clinic cancelled request {number}"}.get(event)
    clinic = {E.STARTED: f"The insurer started reviewing request {number}",
              E.INFORMATION_REQUESTED: f"The insurer needs information from you about request {number}",
              E.APPROVED: f"Request {number} was approved", E.DENIED: f"Request {number} was denied"}.get(event)
    member = {E.SUBMITTED: f"Your clinic sent prior authorization request {number}",
              E.INFORMATION_REQUESTED: f"The insurer asked your clinic for information about request {number}",
              E.APPROVED: f"Prior authorization {number} was approved",
              E.DENIED: f"Prior authorization {number} was denied",
              E.CANCELLED: f"Your clinic cancelled request {number}"}.get(event)
    if insurer:
        tell.notify(db, principal, tell.staff(Role.CLAIMS_PROCESSOR), "AUTHORIZATION", insurer,
                    f"/authorization-reviews?open={number}")
    if clinic:
        tell.notify(db, principal, tell.clinic(row.provider_organization_id), "AUTHORIZATION", clinic,
                    f"/provider-authorizations?open={number}")
    if member:
        tell.notify(db, principal, tell.member(row.member_id), "AUTHORIZATION", member,
                    f"/my-authorizations?open={number}")


def provide_information(db: Session, audit: AuditService, principal: Principal, number: str,
                        body: AuthorizationReplyRequest) -> AuthorizationDetail:
    row = _lock(db, audit, principal, number, body.version)
    if row.status != S.PENDING_INFORMATION:
        raise AuthorizationConflictError("The insurer isn't waiting for information on this request.")
    attachments.attach(db, principal, PriorAuthorizationDocument, row.id, body.document_ids)
    return _move(db, audit, principal, row, S.IN_REVIEW, E.INFORMATION_PROVIDED, note=body.message,
                 description="The provider sent the requested information; the request is being reviewed.")


def cancel(db: Session, audit: AuditService, principal: Principal, number: str,
           body: CancelAuthorizationRequest) -> AuthorizationDetail:
    row = _lock(db, audit, principal, number, body.version)
    if row.status not in OPEN:
        raise AuthorizationConflictError("Only a request without a decision can be cancelled.")
    return _move(db, audit, principal, row, S.CANCELLED, E.CANCELLED, description="Cancelled by the provider.")


def decide(db: Session, audit: AuditService, principal: Principal, number: str,
           body: AuthorizationDecisionRequest) -> AuthorizationDetail:
    row = _lock(db, audit, principal, number, body.version)
    allowed_from, to, event = _TRANSITIONS[body.action]
    if row.status not in allowed_from:
        raise AuthorizationConflictError("This action isn't possible in the request's current status.")
    if body.action == "APPROVE":
        assert body.valid_from is not None and body.valid_to is not None  # noqa: S101  # checked by the schema
        if not body.valid_from <= row.service_date <= body.valid_to:
            raise AuthorizationNotAcceptedError("The approved period must include the requested service date.")
        row.valid_from, row.valid_to = body.valid_from, body.valid_to
    description = {
        "START": "The request is being reviewed.",
        "REQUEST_INFORMATION": "More information was requested from the provider.",
        "APPROVE": "Approved. An approval is not a promise of payment; the claim is still checked.",
    }.get(body.action) or f"{DENIAL_REASONS[body.reason_code or '']}."
    return _move(db, audit, principal, row, to, event, description=description, reason_code=body.reason_code,
                 note=body.message)


# --- building responses ---

def _summary(r: PriorAuthorization) -> dict:
    return {
        "auth_number": r.auth_number, "member_number": r.member.member_number, "plan_code": r.plan.plan_code,
        "provider_name": r.provider_organization.name, "service_name": r.service_name,
        "service_date": r.service_date, "urgency": r.urgency, "status": r.status,
        "status_description": r.status_description, "valid_from": r.valid_from, "valid_to": r.valid_to,
        "created_at": r.created_at, "last_status_change_at": r.last_status_change_at, "version": r.version,
    }


def _events(db: Session, r: PriorAuthorization, *, for_member: bool = False) -> list[AuthorizationEventOut]:
    rows = db.scalars(select(PriorAuthorizationEvent).where(PriorAuthorizationEvent.authorization_id == r.id)
                      .order_by(PriorAuthorizationEvent.created_at))
    return [AuthorizationEventOut(
        event_type=e.event_type, to_status=e.to_status, created_at=e.created_at,
        actor="PROVIDER" if e.event_type in _PROVIDER_EVENTS else "INSURER",
        note=None if for_member and e.event_type in _PROVIDER_EVENTS else e.note) for e in rows]


def _checks(db: Session, r: PriorAuthorization, document_count: int) -> list[ClaimCheck]:
    problem = coverage_problem(r.member, r.service_date)
    benefit = next((b for b in plan_benefits(db, r.plan_id) if b.service_name.lower() == r.service_name.lower()), None)
    needed = "Prior authorization is required." if benefit and benefit.prior_auth_required \
        else "The plan doesn't require prior authorization for it."
    others = list(db.scalars(select(PriorAuthorization.auth_number).where(
        PriorAuthorization.member_id == r.member_id, PriorAuthorization.id != r.id,
        func.lower(PriorAuthorization.service_name) == r.service_name.lower(),
        PriorAuthorization.status.in_((*OPEN, S.APPROVED))).order_by(PriorAuthorization.auth_number)))
    return [
        ClaimCheck(label="Coverage on the service date", passed=problem is None, detail=problem or "Active."),
        ClaimCheck(label="Service in the plan benefits", passed=benefit is not None,
                   detail=f"Listed. {needed}" if benefit else "Not listed for this plan."),
        ClaimCheck(label="Documents attached", passed=document_count > 0,
                   detail=f"{document_count} attached. Open them to check what they say."),
        ClaimCheck(label="No other request for the same service", passed=not others,
                   detail=f"Also {', '.join(others)}." if others else "None open or approved."),
    ]


def _detail(db: Session, principal: Principal, r: PriorAuthorization) -> AuthorizationDetail:
    processor = principal.role == Role.CLAIMS_PROCESSOR
    documents = attachments.listed(db, PriorAuthorizationDocument, r.id)
    if processor:
        actions = [name for name, (sources, _, _) in _TRANSITIONS.items() if r.status in sources]
    else:
        actions = (["PROVIDE_INFORMATION"] if r.status == S.PENDING_INFORMATION else []) + (
            ["CANCEL"] if r.status in OPEN else [])
    return AuthorizationDetail(**_summary(r), justification=r.justification, documents=documents,
                               events=_events(db, r),
                               checks=_checks(db, r, len(documents)) if processor else [], allowed_actions=actions)

"""Accounts an administrator can create: members, providers, support agents and claims processors.

Administrator accounts stay with the seed script: a stolen admin session can't make more of them, block them or take
them over."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.authz.dependencies import Principal
from app.core import totp
from app.core.exceptions import AppError, NotFoundError
from app.core.security import hash_password
from app.models import Member, Organization, Plan, SupportCase, User
from app.models.enums import AccountStatus, AuditOutcome, OrgType, Role
from app.schemas.user_admin import (
    CreateUserRequest,
    ManagedUser,
    OrganizationOption,
    PlanOption,
    TemporaryPassword,
    UserFormOptions,
)
from app.services import account_service
from app.services.audit_service import AuditService

_ROLE_FOR_ORG = {OrgType.PROVIDER_PRACTICE: Role.PROVIDER, OrgType.SUPPORT_CENTER: Role.SUPPORT_AGENT,
                 OrgType.INSURER: Role.CLAIMS_PROCESSOR}
_LIST_LIMIT = 500
TEMPORARY_PASSWORD_HOURS = 24


class EmailInUseError(AppError):
    status_code = 409
    code = "EMAIL_IN_USE"
    message = "An account with this email already exists."


class AdministratorAccountError(AppError):
    status_code = 409
    code = "ADMINISTRATOR_ACCOUNT"
    message = "Administrator accounts can't be changed here."


class NoAccessChangeError(AppError):
    status_code = 409
    code = "NO_CHANGE"
    message = "This account was already changed. Reload the list."


class InvalidLinkError(AppError):
    status_code = 422
    code = "INVALID_ACCOUNT_LINK"
    message = "The selected plan or organization can't be used for this role."


def _managed(user: User, member: Member | None, open_cases: int = 0) -> ManagedUser:
    return ManagedUser(
        id=user.id, email=user.email, display_name=user.display_name, role=user.role,
        account_status=user.account_status, organization_name=user.organization.name if user.organization else None,
        member_number=member.member_number if member else None, plan_name=member.plan.plan_name if member else None,
        created_at=user.created_at, last_login_at=user.last_login_at,
        setup_pending=user.must_change_password, two_step_enabled=user.two_step_enabled_at is not None,
        open_case_count=open_cases,
    )


def list_users(db: Session, role: str | None) -> list[ManagedUser]:
    query = (
        select(User, Member)
        .options(joinedload(User.organization))
        .outerjoin(Member, Member.user_id == User.id)
        .options(joinedload(Member.plan))
        .order_by(User.role, User.display_name)
    )
    if role:
        query = query.where(User.role == role)
    held = _open_cases(db)
    return [_managed(user, member, held.get(user.id, 0)) for user, member in db.execute(query.limit(_LIST_LIMIT))]


def _open_cases(db: Session) -> dict[UUID, int]:
    """Cases that wait for an agent who may not be there any more: an administrator has to give them to another one."""
    rows = db.execute(select(SupportCase.assigned_to_user_id, func.count()).where(
        SupportCase.assigned_to_user_id.is_not(None),
        SupportCase.status.in_(("ASSIGNED", "IN_PROGRESS", "AWAITING_USER"))).group_by(SupportCase.assigned_to_user_id))
    return {user_id: count for user_id, count in rows}


def _changeable(db: Session, audit: AuditService, principal: Principal, user_id: UUID) -> User:
    user = db.scalars(select(User).where(User.id == user_id).with_for_update(of=User)).first()
    if user is None:
        raise NotFoundError()
    if user.role == Role.ADMIN:
        db.rollback()
        audit.record("USER_CHANGE_REFUSED", AuditOutcome.DENIED, actor=principal, resource_type="user",
                     resource_ref=str(user_id), reason_code="ADMINISTRATOR_ACCOUNT")
        raise AdministratorAccountError()
    return user


def change_access(db: Session, audit: AuditService, principal: Principal, user_id: UUID, action: str) -> ManagedUser:
    """Blocks, unblocks, or turns two-step sign-in off for someone who lost their phone. Each ends every session."""
    user = _changeable(db, audit, principal, user_id)
    before = user.account_status
    if action == "TURN_OFF_TWO_STEP":
        if not user.two_step_enabled_at:
            db.rollback()
            raise NoAccessChangeError()
        account_service.clear_two_step(user)
        account_service.tell_owner(db, principal, user.id, "An administrator turned off your two-step sign-in")
    else:
        target = AccountStatus.DISABLED if action == "BLOCK" else AccountStatus.ACTIVE
        if before == target:
            db.rollback()
            raise NoAccessChangeError()
        user.account_status = target.value
    user.token_version += 1
    name = {"BLOCK": "USER_BLOCKED", "UNBLOCK": "USER_UNBLOCKED", "TURN_OFF_TWO_STEP": "USER_TWO_STEP_TURNED_OFF"}
    audit.add_to_transaction(db, name[action], AuditOutcome.SUCCESS, actor=principal, resource_type="user",
                             resource_ref=str(user.id),
                             metadata={"from_status": before, "to_status": user.account_status})
    db.commit()
    member = db.scalars(select(Member).options(joinedload(Member.plan)).where(Member.user_id == user.id)).first()
    return _managed(user, member, _open_cases(db).get(user.id, 0))


def reset_password(db: Session, audit: AuditService, principal: Principal, user_id: UUID) -> TemporaryPassword:
    user = _changeable(db, audit, principal, user_id)
    password, now = totp.temporary_password(), datetime.now(UTC)
    expires = now + timedelta(hours=TEMPORARY_PASSWORD_HOURS)
    user.password_hash = hash_password(password)
    user.password_changed_at = now
    user.must_change_password = True
    user.temporary_password_expires_at = expires
    user.token_version += 1
    account_service.tell_owner(db, principal, user.id, "An administrator reset your password")
    audit.add_to_transaction(db, "USER_PASSWORD_RESET", AuditOutcome.SUCCESS, actor=principal, resource_type="user",
                             resource_ref=str(user.id))
    db.commit()
    return TemporaryPassword(temporary_password=password, expires_at=expires)


def _open_plans():
    """Plans a new member can join: retired ones keep their history but take nobody new."""
    today = datetime.now(UTC).date()
    return select(Plan).where(or_(Plan.effective_end.is_(None), Plan.effective_end >= today))


def form_options(db: Session) -> UserFormOptions:
    orgs: list[OrganizationOption] = []
    for o in db.scalars(select(Organization).order_by(Organization.name)):
        mapped = _ROLE_FOR_ORG.get(OrgType(o.org_type))
        if mapped is not None:
            orgs.append(OrganizationOption(id=o.id, name=o.name, role=mapped.value))
    return UserFormOptions(
        plans=[PlanOption(plan_code=p.plan_code, plan_name=p.plan_name)
               for p in db.scalars(_open_plans().order_by(Plan.plan_name))],
        organizations=orgs,
    )


def _next_member_number(db: Session) -> str:
    while True:
        number = int(db.scalar(text("SELECT nextval('member_number_seq')")))
        candidate = f"SYN-M-{number:06d}"
        if db.scalar(select(Member.id).where(Member.member_number == candidate)) is None:
            return candidate


def create_user(db: Session, audit: AuditService, principal: Principal, request: CreateUserRequest) -> ManagedUser:
    if db.scalar(select(User.id).where(User.email == request.email)):
        raise EmailInUseError()
    plan = None
    if request.role == Role.MEMBER:
        plan = db.scalars(_open_plans().where(Plan.plan_code == request.plan_code)).first()
        if plan is None:
            raise InvalidLinkError()
    else:
        organization = db.get(Organization, request.organization_id)
        if organization is None or _ROLE_FOR_ORG.get(OrgType(organization.org_type)) != request.role:
            raise InvalidLinkError()

    user = User(email=request.email, display_name=request.display_name, role=request.role,
                password_hash=hash_password(request.password), must_change_password=True,
                organization_id=None if plan else request.organization_id)
    db.add(user)
    member = None
    try:
        db.flush()
        if plan:
            member = Member(member_number=_next_member_number(db), user_id=user.id, plan_id=plan.id,
                            coverage_start=datetime.now(UTC).date(), plan=plan)
            db.add(member)
            db.flush()
        audit.add_to_transaction(db, "USER_CREATED", AuditOutcome.SUCCESS, actor=principal, resource_type="user",
                                 resource_ref=str(user.id))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", "") or ""
        if "email" in constraint or "users_email" in str(exc.orig).lower():
            raise EmailInUseError("That account couldn't be created. Please try again.") from None
        raise AppError("That account couldn't be created. Please try again.") from None
    db.refresh(user)
    return _managed(user, member)

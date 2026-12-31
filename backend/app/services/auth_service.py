"""Login, logout and profile (FR-001)."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core.config import Settings
from app.core.exceptions import AppError, InvalidCredentialsError, RateLimitedError
from app.core.security import create_access_token, email_fingerprint, verify_password
from app.models import User
from app.models.enums import AccountStatus, AuditOutcome
from app.repositories import user_repository
from app.schemas.auth import LoginResponse, MemberRef, MeResponse, OrganizationRef, UserSummary
from app.services.audit_service import AuditService


class SecondStepRequiredError(AppError):
    status_code = 403
    code = "SECOND_STEP_REQUIRED"
    message = "Enter the code from your authenticator app."


class InvalidSignInCodeError(AppError):
    status_code = 401
    code = "INVALID_SIGN_IN_CODE"
    message = "That code isn't right, or it was already used."


class TemporaryPasswordExpiredError(AppError):
    status_code = 403
    code = "TEMPORARY_PASSWORD_EXPIRED"
    message = "This temporary password has expired. Ask an administrator for a new one."


def session_for(settings: Settings, user: User) -> LoginResponse:
    token = create_access_token(settings, user.id, user.role, user.token_version)
    return LoginResponse(
        access_token=token.token,
        expires_in=settings.jwt_access_token_minutes * 60,
        user=UserSummary(id=user.id, display_name=user.display_name, role=user.role),
    )


def login(
    db: Session,
    settings: Settings,
    audit: AuditService,
    email: str,
    password: str,
    client_ip: str | None = None,
    code: str | None = None,
) -> LoginResponse:
    email_hash = email_fingerprint(settings, email)
    ip_hash = email_fingerprint(settings, client_ip) if client_ip else None
    now = datetime.now(UTC)
    window = timedelta(minutes=settings.login_failure_window_minutes)

    user = user_repository.get_by_email(db, email)
    # A new password starts a new count: whoever forgot the old one can use it at once.
    since = max(now - window, user.password_changed_at) if user and user.password_changed_at else now - window

    def check_limit() -> None:
        failures, oldest = user_repository.recent_login_failures(db, email_hash, since)
        blocked = failures >= settings.login_max_failures
        if not blocked and ip_hash is not None:
            failures, oldest = user_repository.recent_login_failures_for_ip(db, ip_hash, now - window)
            blocked = failures >= settings.login_max_failures * 4
        if not blocked:
            return
        if not user_repository.login_block_recorded(db, email_hash, now - window):  # once, however often it is tried
            audit.record("AUTH_LOGIN_BLOCKED", AuditOutcome.DENIED, resource_type="user", reason_code="RATE_LIMITED",
                         metadata={"email_hash": email_hash, **({"ip_hash": ip_hash} if ip_hash else {})})
        raise RateLimitedError(max(math.ceil(((oldest or now) + window - now).total_seconds()), 1))

    check_limit()

    password_ok = verify_password(password, user.password_hash if user else None)
    meta = {"email_hash": email_hash, **({"ip_hash": ip_hash} if ip_hash else {})}
    if user is None or not password_ok or user.account_status != AccountStatus.ACTIVE:
        if user is not None:
            user_repository.increment_failed_login(db, user.id)
            db.commit()
        # Same response for unknown email, wrong password and disabled account.
        reason = "UNKNOWN_EMAIL" if user is None else ("DISABLED" if password_ok else "BAD_PASSWORD")
        audit.record("AUTH_LOGIN_FAILED", AuditOutcome.FAILURE, actor=None if user is None else actor_for(user),
                     resource_type="user", reason_code=reason, metadata=meta)
        raise InvalidCredentialsError()

    check_limit()  # again: guesses sent at the same moment all passed the first check
    if user.temporary_password_expires_at and user.temporary_password_expires_at <= now:
        raise TemporaryPasswordExpiredError()
    if user.two_step_enabled_at:
        _second_step(db, settings, audit, user, code, meta, check_limit)
    user.failed_login_count = 0
    user.last_login_at = now
    db.commit()
    session = session_for(settings, user)
    audit.record("AUTH_LOGIN_SUCCEEDED", AuditOutcome.SUCCESS, actor=actor_for(user), resource_type="user",
                 resource_ref=str(user.id), metadata={"email_hash": email_hash})
    return session


def _second_step(db: Session, settings: Settings, audit: AuditService, user: User, code: str | None,
                 meta: dict[str, str], check_limit: Callable[[], None]) -> None:
    from app.services import account_service  # local import: it uses this module

    if not code:
        audit.record("AUTH_SECOND_STEP_ASKED", AuditOutcome.SUCCESS, actor=actor_for(user), resource_type="user",
                     resource_ref=str(user.id))
        raise SecondStepRequiredError()
    # Locked, so that the same code sent twice at once works once.
    locked = db.scalars(select(User).where(User.id == user.id).with_for_update(of=User, key_share=True)
                        .execution_options(populate_existing=True)).one()
    check_limit()
    if locked.two_step_enabled_at and not account_service.use_code(settings, locked, code):
        user_repository.increment_failed_login(db, user.id)
        # Counted with the wrong passwords, so codes can't be guessed either.
        audit.record("AUTH_LOGIN_FAILED", AuditOutcome.FAILURE, actor=actor_for(user), resource_type="user",
                     reason_code="BAD_CODE", metadata=meta)
        db.commit()
        raise InvalidSignInCodeError()


def logout(db: Session, audit: AuditService, principal: Principal) -> None:
    user_repository.revoke_token(db, principal.token_jti, principal.user_id, principal.token_expires_at)
    db.commit()
    audit.record("AUTH_LOGOUT", AuditOutcome.SUCCESS, actor=principal, resource_type="user",
                 resource_ref=str(principal.user_id))


def me(principal: Principal) -> MeResponse:
    return MeResponse(
        id=principal.user_id,
        display_name=principal.display_name,
        email=principal.email,
        role=principal.role,
        organization=(OrganizationRef(id=principal.organization_id, name=principal.organization_name)
                      if principal.organization_id and principal.organization_name else None),
        member=(MemberRef(member_number=principal.member_number, plan_code=principal.plan_code)
                if principal.member_number and principal.plan_code else None),
        permissions=sorted(p.value for p in principal.permissions),
        setup_pending=principal.must_change_password,
        two_step_enabled=principal.two_step_enabled,
        recovery_codes_left=principal.recovery_codes_left,
    )


@dataclass(frozen=True)
class _UserActor:
    """Minimal audit actor for events that happen before a Principal exists."""

    user_id: UUID
    role: str


def actor_for(user: User) -> _UserActor:
    return _UserActor(user_id=user.id, role=user.role)

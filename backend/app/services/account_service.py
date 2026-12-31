"""A person's own password and two-step sign-in, and the request for help when they can't sign in.

Every change here ends the account's other sessions: a token carries the account's `token_version`, and a change raises
it. The session that made the change goes on with the new token it gets back."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core import totp
from app.core.config import Settings
from app.core.exceptions import AppError, RateLimitedError
from app.core.security import email_fingerprint, hash_password, verify_password
from app.models import AuditLog, User
from app.models.enums import AccountStatus, AuditOutcome, Role
from app.repositories import user_repository
from app.schemas.auth import LoginResponse, TwoStepEnabled, TwoStepSetup
from app.services import auth_service, notification_service
from app.services.audit_service import AuditService

HELP_REQUESTS_PER_HOUR = 10  # from one network address


class WrongPasswordError(AppError):
    status_code = 422  # not 401: the session itself is fine
    code = "WRONG_PASSWORD"
    message = "The current password isn't right."


class WeakPasswordError(AppError):
    status_code = 422
    code = "PASSWORD_NOT_ALLOWED"
    message = "Choose a password that is new and doesn't contain your name or email."


class WrongCodeError(AppError):
    status_code = 422
    code = "WRONG_CODE"
    message = "That code isn't right, or it was already used."


class TwoStepStateError(AppError):
    status_code = 409
    code = "TWO_STEP_STATE"
    message = "Two-step sign-in has already changed. Reload the page."


def _locked(db: Session, principal: Principal) -> User:
    # "No key update": the audit log can still refer to this row while it is locked.
    return db.scalars(select(User).where(User.id == principal.user_id).with_for_update(of=User, key_share=True)
                      .execution_options(populate_existing=True)).one()


def _refuse(db: Session, audit: AuditService, principal: Principal, reason: str, error: AppError) -> AppError:
    # Recorded before the lock is released, so guesses sent at once are counted one by one.
    audit.record("ACCOUNT_CHECK_FAILED", AuditOutcome.FAILURE, actor=principal, resource_type="user",
                 resource_ref=str(principal.user_id), reason_code=reason)
    db.rollback()
    return error


def _checked(db: Session, settings: Settings, audit: AuditService, principal: Principal,
             password: str | None = None) -> User:
    """The signed-in user, after too many wrong guesses were ruled out and the password, when given, was right."""
    user = _locked(db, principal)
    since = datetime.now(UTC) - timedelta(minutes=settings.login_failure_window_minutes)
    if user.password_changed_at:
        since = max(since, user.password_changed_at)
    failures = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.actor_user_id == principal.user_id, AuditLog.action == "ACCOUNT_CHECK_FAILED",
        AuditLog.occurred_at >= since)) or 0
    if failures >= settings.login_max_failures:
        db.rollback()
        raise RateLimitedError(settings.login_failure_window_minutes * 60)
    if password is not None and not verify_password(password, user.password_hash):
        raise _refuse(db, audit, principal, "BAD_PASSWORD", WrongPasswordError())
    return user


def _finish(db: Session, settings: Settings, audit: AuditService, principal: Principal, user: User,
            action: str) -> LoginResponse:
    user.token_version += 1
    audit.add_to_transaction(db, action, AuditOutcome.SUCCESS, actor=principal, resource_type="user",
                             resource_ref=str(user.id))
    db.commit()
    return auth_service.session_for(settings, user)


def _too_personal(password: str, user: User) -> bool:
    words = [*user.email.partition("@")[0].split("."), *user.display_name.split()]
    return any(len(w) >= 4 and w.lower() in password.lower() for w in words)


def change_password(db: Session, settings: Settings, audit: AuditService, principal: Principal, current: str,
                    new: str) -> LoginResponse:
    user = _checked(db, settings, audit, principal, current)
    if verify_password(new, user.password_hash) or _too_personal(new, user):
        db.rollback()
        raise WeakPasswordError()
    user.password_hash = hash_password(new)
    user.password_changed_at = datetime.now(UTC)
    user.must_change_password = False
    user.temporary_password_expires_at = None
    return _finish(db, settings, audit, principal, user, "PASSWORD_CHANGED")


# --- two-step sign-in ---

def start_two_step(db: Session, settings: Settings, audit: AuditService, principal: Principal,
                   password: str) -> TwoStepSetup:
    user = _checked(db, settings, audit, principal, password)
    if user.two_step_enabled_at:
        db.rollback()
        raise TwoStepStateError()
    user.two_step_salt = totp.new_salt()
    user.two_step_last_step = None
    secret, email = totp.secret(settings, user.id, user.two_step_salt), user.email
    db.commit()
    uri = totp.setup_uri(secret, email)
    return TwoStepSetup(secret=secret, setup_uri=uri, qr_rows=totp.qr_rows(uri))


def confirm_two_step(db: Session, settings: Settings, audit: AuditService, principal: Principal,
                     code: str) -> TwoStepEnabled:
    user = _checked(db, settings, audit, principal)
    if user.two_step_enabled_at or not user.two_step_salt:
        db.rollback()
        raise TwoStepStateError()
    step = totp.matching_step(totp.secret(settings, user.id, user.two_step_salt), code, None)
    if step is None:
        raise _refuse(db, audit, principal, "BAD_CODE", WrongCodeError())
    codes = totp.recovery_codes()
    user.two_step_enabled_at = datetime.now(UTC)
    user.two_step_last_step = step
    user.recovery_code_hashes = [totp.recovery_hash(settings, user.id, c) for c in codes]
    session = _finish(db, settings, audit, principal, user, "TWO_STEP_ENABLED")
    return TwoStepEnabled(recovery_codes=codes, session=session)


def use_code(settings: Settings, user: User, code: str) -> bool:
    """Takes a code from the app or a recovery code, once each. The caller holds the row lock and commits."""
    if code.isdigit() and user.two_step_salt:
        step = totp.matching_step(totp.secret(settings, user.id, user.two_step_salt), code, user.two_step_last_step)
        if step is None:
            return False
        user.two_step_last_step = step
        return True
    hashed = totp.recovery_hash(settings, user.id, code)
    if hashed not in user.recovery_code_hashes:
        return False
    user.recovery_code_hashes = [h for h in user.recovery_code_hashes if h != hashed]
    return True


def clear_two_step(user: User) -> None:
    user.two_step_enabled_at = user.two_step_salt = user.two_step_last_step = None
    user.recovery_code_hashes = []


def stop_two_step(db: Session, settings: Settings, audit: AuditService, principal: Principal, password: str,
                  code: str) -> LoginResponse:
    user = _checked(db, settings, audit, principal, password)
    if not user.two_step_enabled_at:
        db.rollback()
        raise TwoStepStateError()
    if not use_code(settings, user, code):
        raise _refuse(db, audit, principal, "BAD_CODE", WrongCodeError())
    clear_two_step(user)
    return _finish(db, settings, audit, principal, user, "TWO_STEP_DISABLED")


# --- "I can't sign in" ---

def ask_for_help(db: Session, settings: Settings, audit: AuditService, email: str, client_ip: str | None) -> None:
    """Tells the administrators. The caller learns nothing about whether the account exists."""
    since = datetime.now(UTC) - timedelta(hours=1)
    asked = select(func.count()).select_from(AuditLog).where(
        AuditLog.action == "PASSWORD_HELP_REQUESTED", AuditLog.occurred_at >= since)
    email_hash = email_fingerprint(settings, email)
    meta = {"email_hash": email_hash}
    if client_ip:
        meta["ip_hash"] = email_fingerprint(settings, client_ip)
        if (db.scalar(asked.where(AuditLog.event_metadata["ip_hash"].astext == meta["ip_hash"])) or 0
                ) >= HELP_REQUESTS_PER_HOUR:
            raise RateLimitedError(3600)
    repeated = bool(db.scalar(asked.where(AuditLog.event_metadata["email_hash"].astext == email_hash)))
    user = user_repository.get_by_email(db, email)
    can_be_reset = user is not None and user.account_status == AccountStatus.ACTIVE and user.role != Role.ADMIN
    audit.record("PASSWORD_HELP_REQUESTED", AuditOutcome.SUCCESS, resource_type="user",
                 reason_code=None if can_be_reset else "NO_RESET_POSSIBLE", metadata=meta)
    if user is None or not can_be_reset or repeated:
        return
    notification_service.notify(db, auth_service.actor_for(user), notification_service.staff(Role.ADMIN), "ACCOUNT",
                                f"{user.display_name} can't sign in and asks for a new password",
                                f"/users?user={user.id}")
    db.commit()


def tell_owner(db: Session, principal: Principal, user_id: UUID, title: str) -> None:
    notification_service.notify(db, principal, notification_service.person(user_id), "ACCOUNT", title, "/account")

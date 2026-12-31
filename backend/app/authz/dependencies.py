"""Authentication and authorization dependencies (doc 03 §4).

Identity always comes from a verified bearer token and a fresh database read of the user;
nothing the client sends in a path, query or body is treated as proof of identity.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.authz.permissions import Permission, permissions_for
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, ForbiddenError, UnauthenticatedError
from app.core.request_context import user_id_var
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.enums import AccountStatus, AuditOutcome
from app.repositories import user_repository
from app.services.audit_service import AuditService, get_audit_service


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    role: str
    email: str
    display_name: str
    organization_id: UUID | None
    organization_name: str | None
    member_id: UUID | None
    member_number: str | None
    plan_id: UUID | None
    plan_code: str | None
    token_jti: UUID
    token_expires_at: datetime
    token_version: int = 0
    must_change_password: bool = False
    two_step_enabled: bool = False
    recovery_codes_left: int = 0

    @property
    def permissions(self) -> frozenset[Permission]:
        return permissions_for(self.role)

    def has(self, permission: Permission) -> bool:
        return permission in self.permissions


# All that an account can do until its owner replaced the password an administrator gave them.
_WITH_TEMPORARY_PASSWORD = frozenset(f"/api/v1/auth/{name}" for name in ("me", "logout", "password"))


class PasswordChangeRequiredError(AppError):
    status_code = 403
    code = "PASSWORD_CHANGE_REQUIRED"
    message = "Choose your own password first."


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def load_principal(db: Session, user_id: UUID, token_jti: UUID, token_expires_at: datetime) -> Principal | None:
    """The principal for an active user, with the role read from the database (not from any token)."""
    loaded = user_repository.get_with_member(db, user_id)
    if loaded is None:
        return None
    user, member = loaded
    if user.account_status != AccountStatus.ACTIVE:
        return None
    return Principal(
        user_id=user.id,
        role=user.role,  # the database role wins over the token claim
        email=user.email,
        display_name=user.display_name,
        organization_id=user.organization_id,
        organization_name=user.organization.name if user.organization else None,
        member_id=member.id if member else None,
        member_number=member.member_number if member else None,
        plan_id=member.plan_id if member else None,
        plan_code=member.plan.plan_code if member else None,
        token_jti=token_jti,
        token_expires_at=token_expires_at,
        token_version=user.token_version,
        must_change_password=user.must_change_password,
        two_step_enabled=user.two_step_enabled_at is not None,
        recovery_codes_left=len(user.recovery_code_hashes),
    )


def get_current_principal(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Principal:
    token = _bearer_token(request)
    claims = decode_access_token(settings, token) if token else None
    if claims is None or user_repository.is_token_revoked(db, claims.jti):
        raise UnauthenticatedError()
    principal = load_principal(db, claims.user_id, claims.jti, claims.expires_at)
    if principal is None or principal.token_version != claims.version:
        raise UnauthenticatedError()
    if principal.must_change_password and request.url.path not in _WITH_TEMPORARY_PASSWORD:
        raise PasswordChangeRequiredError()
    user_id_var.set(principal.user_id)
    request.state.user_id = principal.user_id
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


def require_any_permission(*required: Permission) -> Callable[..., Principal]:
    """Dependency factory: the caller's role must hold at least one of `required`."""

    def dependency(
        request: Request,
        principal: CurrentPrincipal,
        audit: Annotated[AuditService, Depends(get_audit_service)],
    ) -> Principal:
        if not principal.permissions.intersection(required):
            audit.record(
                "ACCESS_DENIED",
                AuditOutcome.DENIED,
                actor=principal,
                reason_code="ROLE_NOT_PERMITTED",
                metadata={"route": request.url.path, "required_permissions": sorted(required)},
            )
            raise ForbiddenError()
        return principal

    dependency.required_permissions = frozenset(required)  # type: ignore[attr-defined]  # route inventory test
    return dependency

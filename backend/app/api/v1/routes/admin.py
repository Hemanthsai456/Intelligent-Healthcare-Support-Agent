"""Administration (doc 06 §3.9). There is no route that edits or deletes audit records."""

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.enums import AuditOutcome
from app.rag.embeddings import Embedder, get_embedder
from app.schemas.common import ErrorResponse
from app.schemas.denial_evidence import PolicyDocument, ReindexRequest, ReindexResult
from app.schemas.support_case import AgentSummary
from app.schemas.user_admin import (
    CreateUserRequest,
    ManagedUser,
    TemporaryPassword,
    UserAccessRequest,
    UserFormOptions,
)
from app.services import (
    admin_service,
    operations_analytics,
    policy_index_service,
    support_case_service,
    user_admin_service,
)
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(prefix="/admin", tags=["administration"])
Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
UserManager = Annotated[Principal, Depends(require_any_permission(Permission.USERS_MANAGE))]
_ERRORS = {s: {"model": ErrorResponse} for s in (401, 403, 422)}
From = Annotated[date | None, Query(alias="from")]
To = Annotated[date | None, Query(alias="to")]


@router.get("/metrics", responses=_ERRORS, summary="Aggregate operational counts for a UTC date range (≤366 days)")
def get_metrics(
    db: Db, audit: Audit, principal: Annotated[Principal, Depends(require_any_permission(Permission.METRICS_READ))],
    date_from: From = None, date_to: To = None,
) -> dict[str, Any]:
    result = admin_service.metrics(db, date_from, date_to)
    audit.record("ADMIN_METRICS_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="admin_metrics")
    return result


@router.get("/support-operations", responses=_ERRORS,
            summary="Backlog ageing, agent workload, timing, document processing and rework indicators")
def get_support_operations(
    db: Db, audit: Audit, principal: Annotated[Principal, Depends(require_any_permission(Permission.METRICS_READ))],
    date_from: From = None, date_to: To = None,
) -> dict[str, Any]:
    result = operations_analytics.support_operations(db, date_from, date_to)
    audit.record("ADMIN_METRICS_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="support_operations")
    return result


@router.get("/knowledge-gaps", responses=_ERRORS, summary="Unanswered/conflicting question topics (aggregated)")
def get_knowledge_gaps(
    db: Db, audit: Audit,
    principal: Annotated[Principal, Depends(require_any_permission(Permission.KNOWLEDGE_GAPS_READ))],
    date_from: From = None, date_to: To = None,
) -> dict[str, Any]:
    result = admin_service.knowledge_gaps(db, date_from, date_to)
    audit.record("KNOWLEDGE_GAPS_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="knowledge_gaps")
    return result


@router.get("/audit-events", responses=_ERRORS, summary="Audit events, newest first (read-only)")
def get_audit_events(
    db: Db, audit: Audit, principal: Annotated[Principal, Depends(require_any_permission(Permission.AUDIT_READ))],
    date_from: Annotated[datetime | None, Query(alias="from")] = None,
    date_to: Annotated[datetime | None, Query(alias="to")] = None,
    action: Annotated[str | None, Query(pattern=r"^[A-Z_]{3,60}$")] = None,
    outcome: Annotated[Literal["SUCCESS", "DENIED", "FAILURE"] | None, Query()] = None,
    actor_user_id: UUID | None = None,
    resource_type: Annotated[str | None, Query(pattern=r"^[a-z_]{2,40}$")] = None,
    resource_ref: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    if date_from and date_to and date_from > date_to:
        raise admin_service.InvalidPeriodError()
    result = admin_service.audit_events(
        db, date_from=date_from, date_to=date_to, action=action, outcome=outcome, actor_user_id=actor_user_id,
        resource_type=resource_type, resource_ref=resource_ref, limit=limit, cursor=cursor,
    )
    audit.record("AUDIT_EVENTS_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="audit_log")
    return result


@router.get("/support-agents", response_model=list[AgentSummary], responses=_ERRORS,
            summary="Active support agents (assignment targets)")
def get_support_agents(
    db: Db, principal: Annotated[Principal, Depends(require_any_permission(Permission.CASES_ASSIGN_ANY))],
) -> list[AgentSummary]:
    return support_case_service.list_agents(db)


@router.get("/users/options", response_model=UserFormOptions, responses=_ERRORS,
            summary="Plans and organizations a new user can join")
def get_user_options(db: Db, principal: UserManager) -> UserFormOptions:
    return user_admin_service.form_options(db)


@router.get("/users", response_model=list[ManagedUser], responses=_ERRORS, summary="All user accounts")
def get_users(
    db: Db, audit: Audit, principal: UserManager,
    role: Annotated[Literal["MEMBER", "PROVIDER", "SUPPORT_AGENT", "CLAIMS_PROCESSOR", "ADMIN"] | None, Query()] = None,
) -> list[ManagedUser]:
    result = user_admin_service.list_users(db, role)
    audit.record("USERS_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="user")
    return result


@router.post("/users", response_model=ManagedUser, status_code=201,
             responses={s: {"model": ErrorResponse} for s in (401, 403, 409, 422)},
             summary="Create a member, provider, support agent or claims processor")
def create_user(body: CreateUserRequest, db: Db, audit: Audit, principal: UserManager) -> ManagedUser:
    return user_admin_service.create_user(db, audit, principal, body)


_CHANGE = {s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 422)}


@router.post("/users/{user_id}/access", response_model=ManagedUser, responses=_CHANGE,
             summary="Block or unblock a user, or turn off their two-step sign-in; their sessions end at once")
def change_user_access(user_id: UUID, body: UserAccessRequest, db: Db, audit: Audit,
                       principal: UserManager) -> ManagedUser:
    return user_admin_service.change_access(db, audit, principal, user_id, body.action)


@router.post("/users/{user_id}/password-reset", response_model=TemporaryPassword, responses=_CHANGE,
             summary="Give a user a temporary password, shown once and valid for 24 hours")
def reset_user_password(user_id: UUID, db: Db, audit: Audit, principal: UserManager) -> TemporaryPassword:
    return user_admin_service.reset_password(db, audit, principal, user_id)


Configurer = Annotated[Principal, Depends(require_any_permission(Permission.CONFIG_MANAGE))]


@router.get("/policies", response_model=list[PolicyDocument], responses=_ERRORS,
            summary="Policies indexed as evidence for denial notices, with versions, dates and index state")
def list_policies(db: Db, principal: Configurer) -> list[PolicyDocument]:
    return policy_index_service.list_policies(db)


@router.post("/policies/reindex", response_model=ReindexResult, responses=_ERRORS,
             summary="Index the policy folder again: what changed, or one named document in any case")
def reindex_policies(body: ReindexRequest, db: Db, audit: Audit, principal: Configurer,
                     settings: Annotated[Settings, Depends(get_settings)],
                     embedder: Annotated[Embedder, Depends(get_embedder)]) -> ReindexResult:
    return policy_index_service.reindex(db, audit, settings, embedder, principal, body.document_key)

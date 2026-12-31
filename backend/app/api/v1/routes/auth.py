from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.authz.dependencies import CurrentPrincipal
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.auth import (
    ChangePasswordRequest,
    ConfirmTwoStepRequest,
    LoginRequest,
    LoginResponse,
    MeResponse,
    PasswordHelpRequest,
    PasswordOnly,
    StopTwoStepRequest,
    TwoStepEnabled,
    TwoStepSetup,
)
from app.schemas.common import ErrorResponse
from app.services import account_service, auth_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(prefix="/auth", tags=["auth"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Config = Annotated[Settings, Depends(get_settings)]


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Exchange email and password for an access token (public)",
    responses={s: {"model": ErrorResponse} for s in (401, 403, 422, 429)},
)
def login(body: LoginRequest, request: Request, db: Db, audit: Audit,
          settings: Config) -> LoginResponse:
    client_ip = request.client.host if request.client else None
    return auth_service.login(db, settings, audit, body.email, body.password, client_ip=client_ip, code=body.code)


@router.post("/logout", status_code=204, summary="Revoke the current access token",
             responses={401: {"model": ErrorResponse}})
def logout(principal: CurrentPrincipal, db: Db, audit: Audit) -> Response:
    auth_service.logout(db, audit, principal)
    return Response(status_code=204)


@router.get("/me", response_model=MeResponse, summary="Current user profile",
            responses={401: {"model": ErrorResponse}})
def me(principal: CurrentPrincipal) -> MeResponse:
    return auth_service.me(principal)

_ACCOUNT = {s: {"model": ErrorResponse} for s in (401, 409, 422, 429)}


@router.post("/password", response_model=LoginResponse, responses=_ACCOUNT,
             summary="Change my password; every other session of mine ends")
def change_password(body: ChangePasswordRequest, principal: CurrentPrincipal, db: Db, audit: Audit,
                    settings: Config) -> LoginResponse:
    return account_service.change_password(db, settings, audit, principal, body.current_password, body.new_password)


@router.post("/password-help", status_code=202, responses={s: {"model": ErrorResponse} for s in (422, 429)},
             summary="Ask the administrators for a new password (public; the answer never says if the account exists)")
def password_help(body: PasswordHelpRequest, request: Request, db: Db, audit: Audit, settings: Config) -> Response:
    account_service.ask_for_help(db, settings, audit, body.email, request.client.host if request.client else None)
    return Response(status_code=202)


@router.post("/two-step/setup", response_model=TwoStepSetup, responses=_ACCOUNT,
             summary="Start two-step sign-in: the key for an authenticator app")
def start_two_step(body: PasswordOnly, principal: CurrentPrincipal, db: Db, audit: Audit,
                   settings: Config) -> TwoStepSetup:
    return account_service.start_two_step(db, settings, audit, principal, body.password)


@router.post("/two-step/confirm", response_model=TwoStepEnabled, responses=_ACCOUNT,
             summary="Turn two-step sign-in on with a first code; returns the recovery codes once")
def confirm_two_step(body: ConfirmTwoStepRequest, principal: CurrentPrincipal, db: Db, audit: Audit,
                     settings: Config) -> TwoStepEnabled:
    return account_service.confirm_two_step(db, settings, audit, principal, body.code)


@router.post("/two-step/stop", response_model=LoginResponse, responses=_ACCOUNT,
             summary="Turn two-step sign-in off, with the password and a code")
def stop_two_step(body: StopTwoStepRequest, principal: CurrentPrincipal, db: Db, audit: Audit,
                  settings: Config) -> LoginResponse:
    return account_service.stop_two_step(db, settings, audit, principal, body.password, body.code)

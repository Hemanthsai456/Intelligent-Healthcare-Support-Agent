"""Notifications: every signed-in user reads and clears their own."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.authz.dependencies import CurrentPrincipal
from app.db.session import get_db
from app.schemas.common import ErrorResponse
from app.schemas.notification import MarkReadRequest, NotificationList
from app.services import notification_service as service

router = APIRouter(prefix="/notifications", tags=["notifications"])

Db = Annotated[Session, Depends(get_db)]


@router.get("", response_model=NotificationList, responses={401: {"model": ErrorResponse}},
            summary="My latest notifications and how many are unread")
def list_notifications(db: Db, principal: CurrentPrincipal) -> NotificationList:
    return service.list_mine(db, principal)


@router.post("/read", response_model=NotificationList,
             responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
             summary="Mark some or all of my notifications as read")
def mark_read(body: MarkReadRequest, db: Db, principal: CurrentPrincipal) -> NotificationList:
    return service.mark_read(db, principal, body)

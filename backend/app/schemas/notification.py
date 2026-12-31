"""Notifications of the signed-in user."""

from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import ApiModel, RequestModel, UtcDatetime


class NotificationOut(ApiModel):
    notification_id: UUID
    kind: Literal["CLAIM", "AUTHORIZATION", "APPEAL", "CASE", "ACCOUNT"]
    title: str
    link: str
    read: bool
    created_at: UtcDatetime


class NotificationList(ApiModel):
    items: list[NotificationOut]
    unread_count: int


class MarkReadRequest(RequestModel):
    """Either the listed ones, or every one the user has."""

    notification_ids: list[UUID] = Field(default=[], max_length=50)
    all: bool = False

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if self.all == bool(self.notification_ids):
            raise ValueError("give notification_ids, or all")
        return self

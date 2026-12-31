"""One line telling one user that something they work on changed."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import CreatedAt, UUIDPrimaryKey

NOTIFICATION_KINDS = ("CLAIM", "AUTHORIZATION", "APPEAL", "CASE", "ACCOUNT")


class Notification(UUIDPrimaryKey, CreatedAt, Base):
    """Holds a number and what happened, never the messages, reasons or amounts: those stay in the record itself."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("kind IN ('CLAIM', 'AUTHORIZATION', 'APPEAL', 'CASE', 'ACCOUNT')", name="kind_valid"),
        CheckConstraint("link LIKE '/%' AND link NOT LIKE '//%'", name="link_internal"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
        Index("ix_notifications_unread", "user_id", postgresql_where=text("read_at IS NULL")),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    link: Mapped[str] = mapped_column(String(200))  # a page of this app
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

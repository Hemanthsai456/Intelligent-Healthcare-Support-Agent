"""Appeals against a denied claim, their history and the documents attached to them."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.claim import Claim
from app.models.enums import AppealEventType, AppealStatus, sql_in
from app.models.mixins import CreatedAt, Synthetic, Timestamps, UUIDPrimaryKey


class ClaimAppeal(UUIDPrimaryKey, Synthetic, Timestamps, Base):
    """Filed by the member or the clinic. Decided by a claims processor who did not deny the claim."""

    __tablename__ = "claim_appeals"
    __table_args__ = (
        CheckConstraint("appeal_number ~ '^SYN-APL-[0-9]{4}-[0-9]{6}$'", name="appeal_number_format"),
        CheckConstraint(f"status IN ({sql_in(AppealStatus)})", name="status_valid"),
        CheckConstraint("filed_by IN ('MEMBER', 'PROVIDER')", name="filed_by_valid"),
        # One appeal per claim, unless the earlier one was withdrawn.
        Index("uq_claim_appeals_one_per_claim", "claim_id", unique=True,
              postgresql_where=text("status <> 'WITHDRAWN'")),
        Index(None, "status"),
    )

    appeal_number: Mapped[str] = mapped_column(String(25), unique=True)
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"))
    filed_by: Mapped[str] = mapped_column(String(10))
    filed_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason: Mapped[str] = mapped_column(String(1000))
    denial_description: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(30))
    status_description: Mapped[str] = mapped_column(String(300))
    last_status_change_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(server_default=text("1"))

    claim: Mapped[Claim] = relationship()


class ClaimAppealEvent(UUIDPrimaryKey, CreatedAt, Base):
    """One step in an appeal's history. Append-only: a trigger refuses updates."""

    __tablename__ = "claim_appeal_events"
    __table_args__ = (
        CheckConstraint(f"event_type IN ({sql_in(AppealEventType)})", name="event_type_valid"),
        Index("ix_claim_appeal_events_appeal_created", "appeal_id", "created_at"),
    )

    appeal_id: Mapped[UUID] = mapped_column(ForeignKey("claim_appeals.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    note: Mapped[str | None] = mapped_column(String(500))


class ClaimAppealDocument(Base):
    __tablename__ = "claim_appeal_documents"

    appeal_id: Mapped[UUID] = mapped_column(ForeignKey("claim_appeals.id", ondelete="CASCADE"), primary_key=True)
    uploaded_document_id: Mapped[UUID] = mapped_column(ForeignKey("uploaded_documents.id"), primary_key=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))

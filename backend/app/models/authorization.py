"""Prior authorization requests, their history, and documents attached to requests and claims."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import AuthorizationEventType, AuthorizationStatus, sql_in
from app.models.member import Member
from app.models.mixins import CreatedAt, Synthetic, Timestamps, UUIDPrimaryKey
from app.models.organization import Organization
from app.models.plan import Plan


class PriorAuthorization(UUIDPrimaryKey, Synthetic, Timestamps, Base):
    """A provider's request, decided by a signed-in claims processor. An approval always has a validity period."""

    __tablename__ = "prior_authorizations"
    __table_args__ = (
        CheckConstraint("auth_number ~ '^SYN-AUTH-[0-9]{4}-[0-9]{6}$'", name="auth_number_format"),
        CheckConstraint(f"status IN ({sql_in(AuthorizationStatus)})", name="status_valid"),
        CheckConstraint("urgency IN ('STANDARD', 'URGENT')", name="urgency_valid"),
        CheckConstraint("(status = 'APPROVED') = (valid_from IS NOT NULL AND valid_to IS NOT NULL)",
                        name="approval_has_period"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="period_ordered"),
        Index(None, "member_id"),
        Index(None, "provider_organization_id"),
        Index(None, "status"),
    )

    auth_number: Mapped[str] = mapped_column(String(25), unique=True)
    member_id: Mapped[UUID] = mapped_column(ForeignKey("members.id", ondelete="RESTRICT"))
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("plans.id", ondelete="RESTRICT"))
    provider_organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    requested_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    service_name: Mapped[str] = mapped_column(String(150))
    service_date: Mapped[date]
    urgency: Mapped[str] = mapped_column(String(10))
    justification: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(30))
    status_reason_code: Mapped[str | None] = mapped_column(String(20))
    status_description: Mapped[str] = mapped_column(String(300))
    valid_from: Mapped[date | None]
    valid_to: Mapped[date | None]
    last_status_change_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(server_default=text("1"))

    member: Mapped[Member] = relationship()
    plan: Mapped[Plan] = relationship()
    provider_organization: Mapped[Organization] = relationship()


class PriorAuthorizationEvent(UUIDPrimaryKey, CreatedAt, Base):
    """One step in a request's history. Append-only: a trigger refuses updates."""

    __tablename__ = "prior_authorization_events"
    __table_args__ = (
        CheckConstraint(f"event_type IN ({sql_in(AuthorizationEventType)})", name="event_type_valid"),
        Index("ix_prior_authorization_events_auth_created", "authorization_id", "created_at"),
    )

    authorization_id: Mapped[UUID] = mapped_column(ForeignKey("prior_authorizations.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason_code: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(500))


class PriorAuthorizationDocument(Base):
    """Attaching a document lets the insurer open it; nothing else the provider uploaded is visible to them."""

    __tablename__ = "prior_authorization_documents"

    authorization_id: Mapped[UUID] = mapped_column(
        ForeignKey("prior_authorizations.id", ondelete="CASCADE"), primary_key=True)
    uploaded_document_id: Mapped[UUID] = mapped_column(ForeignKey("uploaded_documents.id"), primary_key=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ClaimDocument(Base):
    __tablename__ = "claim_documents"

    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True)
    uploaded_document_id: Mapped[UUID] = mapped_column(ForeignKey("uploaded_documents.id"), primary_key=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))

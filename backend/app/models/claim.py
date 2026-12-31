from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ClaimEventType, ClaimStatus, sql_in
from app.models.member import Member
from app.models.mixins import CreatedAt, Synthetic, Timestamps, UUIDPrimaryKey
from app.models.organization import Organization
from app.models.plan import Plan


class Claim(UUIDPrimaryKey, Synthetic, Timestamps, Base):
    """Synthetic claim. Only a signed-in claims processor or whoever submitted it changes it, through
    claim_operations_service; the assistant only reads it (doc 02 §3.9)."""

    __tablename__ = "claims"
    __table_args__ = (
        CheckConstraint("claim_number ~ '^SYN-CLM-[0-9]{4}-[0-9]{6}$'", name="claim_number_format"),
        CheckConstraint(f"status IN ({sql_in(ClaimStatus)})", name="status_valid"),
        CheckConstraint("submission_date >= service_date", name="submission_after_service"),
        CheckConstraint("billed_amount IS NULL OR billed_amount >= 0", name="billed_amount_non_negative"),
        CheckConstraint(
            "allowed_amount IS NULL OR (allowed_amount >= 0 AND plan_paid_amount >= 0 AND member_responsibility >= 0 "
            "AND allowed_amount = plan_paid_amount + member_responsibility AND allowed_amount <= billed_amount)",
            name="amounts_consistent",
        ),
        CheckConstraint("filed_by = 'PROVIDER' OR (filed_by = 'MEMBER' AND provider_organization_id IS NULL "
                        "AND care_provider_name IS NOT NULL)", name="filed_by_valid"),
        Index(None, "member_id", "submission_date"),
        Index(None, "status"),
        Index(None, "plan_id"),
        Index(None, "provider_organization_id"),
    )

    claim_number: Mapped[str] = mapped_column(String(25), unique=True)
    member_id: Mapped[UUID] = mapped_column(ForeignKey("members.id", ondelete="RESTRICT"))
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("plans.id", ondelete="RESTRICT"))
    provider_organization_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    service_date: Mapped[date]
    submission_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(30))
    status_reason_code: Mapped[str | None] = mapped_column(String(20))
    status_description: Mapped[str | None] = mapped_column(String(300))
    billed_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    last_status_change_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    filed_by: Mapped[str] = mapped_column(String(20), server_default=text("'PROVIDER'"))
    care_provider_name: Mapped[str | None] = mapped_column(String(150))  # typed by a member for a bill they paid
    service_name: Mapped[str | None] = mapped_column(String(150))
    prior_auth_number: Mapped[str | None] = mapped_column(String(30))
    allowed_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    plan_paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    member_responsibility: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    version: Mapped[int] = mapped_column(server_default=text("1"))

    member: Mapped[Member] = relationship()
    plan: Mapped[Plan] = relationship()
    provider_organization: Mapped[Organization | None] = relationship()

    @property
    def provider_name(self) -> str | None:
        return self.provider_organization.name if self.provider_organization else self.care_provider_name


class ClaimEvent(UUIDPrimaryKey, CreatedAt, Base):
    """One step in a claim's history. Append-only: a trigger refuses updates."""

    __tablename__ = "claim_events"
    __table_args__ = (
        CheckConstraint(f"event_type IN ({sql_in(ClaimEventType)})", name="event_type_valid"),
        Index("ix_claim_events_claim_created", "claim_id", "created_at"),
    )

    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason_code: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(500))
    changes: Mapped[list[dict] | None] = mapped_column(JSONB)  # what a correction changed: field, before, after

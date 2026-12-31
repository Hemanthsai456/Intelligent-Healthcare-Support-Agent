from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import AccountStatus, Role, sql_in
from app.models.mixins import Synthetic, Timestamps, UUIDPrimaryKey
from app.models.organization import Organization


class User(UUIDPrimaryKey, Synthetic, Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN ({sql_in(Role)})", name="role_valid"),
        CheckConstraint(f"account_status IN ({sql_in(AccountStatus)})", name="account_status_valid"),
        # Emails are stored lower-cased so the plain unique index is case-insensitive.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint(
            "(role IN ('PROVIDER', 'SUPPORT_AGENT', 'CLAIMS_PROCESSOR') AND organization_id IS NOT NULL) "
            "OR role IN ('MEMBER', 'ADMIN')",
            name="org_required_for_staff",
        ),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_non_negative"),
        CheckConstraint("two_step_enabled_at IS NULL OR two_step_salt IS NOT NULL", name="two_step_has_salt"),
        Index(None, "role"),
        Index(None, "organization_id"),
    )

    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    organization_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    account_status: Mapped[str] = mapped_column(String(20), server_default=text("'ACTIVE'"))
    failed_login_count: Mapped[int] = mapped_column(server_default=text("0"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Tokens carry this number; raising it ends every session of the account.
    token_version: Mapped[int] = mapped_column(server_default=text("0"))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when an administrator chose the password: nothing else works until the user picks their own.
    must_change_password: Mapped[bool] = mapped_column(server_default=text("false"))
    temporary_password_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Two-step sign-in. The salt is only half of the secret, see app/core/totp.py.
    two_step_salt: Mapped[str | None] = mapped_column(String(40))
    two_step_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    two_step_last_step: Mapped[int | None] = mapped_column(BigInteger)
    recovery_code_hashes: Mapped[list[str]] = mapped_column(ARRAY(String(64)), server_default=text("'{}'"))

    organization: Mapped[Organization | None] = relationship(lazy="joined")

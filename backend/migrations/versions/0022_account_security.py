"""account security: ended sessions, temporary passwords, two-step sign-in

Revision ID: 0022
Revises: 0021
Create Date: 2027-01-01 06:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0022'
down_revision: str | None = '0021'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = "ck_notifications_kind_valid"


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False))
    op.add_column("users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), server_default=sa.text("false"),
                                     nullable=False))
    op.add_column("users", sa.Column("temporary_password_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("two_step_salt", sa.String(length=40), nullable=True))
    op.add_column("users", sa.Column("two_step_enabled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("two_step_last_step", sa.BigInteger(), nullable=True))
    op.add_column("users", sa.Column("recovery_code_hashes", postgresql.ARRAY(sa.String(length=64)),
                                     server_default=sa.text("'{}'"), nullable=False))
    op.create_check_constraint(op.f("ck_users_two_step_has_salt"), "users",
                               "two_step_enabled_at IS NULL OR two_step_salt IS NOT NULL")
    op.drop_constraint(op.f(_KIND), "notifications", type_="check")
    op.create_check_constraint(op.f(_KIND), "notifications",
                               "kind IN ('CLAIM', 'AUTHORIZATION', 'APPEAL', 'CASE', 'ACCOUNT')")


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE kind = 'ACCOUNT'")
    op.drop_constraint(op.f(_KIND), "notifications", type_="check")
    op.create_check_constraint(op.f(_KIND), "notifications", "kind IN ('CLAIM', 'AUTHORIZATION', 'APPEAL', 'CASE')")
    op.drop_constraint(op.f("ck_users_two_step_has_salt"), "users", type_="check")
    for column in ("recovery_code_hashes", "two_step_last_step", "two_step_enabled_at", "two_step_salt",
                   "temporary_password_expires_at", "must_change_password", "password_changed_at", "token_version"):
        op.drop_column("users", column)

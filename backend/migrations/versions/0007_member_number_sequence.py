"""member_number_sequence

Creates a PostgreSQL sequence for synthetic member numbers (SYN-M-NNNNNN) so concurrent
user creation cannot race on MAX(member_number).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12 13:10:00.000000
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS member_number_seq START 1")
    op.execute(
        "SELECT setval('member_number_seq', "
        "COALESCE((SELECT MAX(CAST(split_part(member_number, '-', 3) AS BIGINT)) "
        "FROM members WHERE member_number ~ '^SYN-M-[0-9]+$'), 0) + 1, false)"
    )


def downgrade() -> None:
    op.execute("DROP SEQUENCE IF EXISTS member_number_seq")

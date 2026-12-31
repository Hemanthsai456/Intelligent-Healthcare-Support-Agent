"""renew_demo_plans

The two active demo plans ended on 2026-12-31, so from 2027 nobody could join them and no new visit was covered.
Only those two synthetic plans change, and only while they still have the original end date.

Revision ID: 0018
Revises: 0017
Create Date: 2027-01-01 00:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0018'
down_revision: str | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _move_end(old: str, new: str) -> None:
    op.get_bind().execute(
        sa.text("UPDATE plans SET effective_end = CAST(:new AS date) WHERE effective_end = CAST(:old AS date) "
                "AND plan_code IN ('SYN-PLAN-GOLD-01', 'SYN-PLAN-BRONZE-01') AND is_synthetic"),
        {"new": new, "old": old})


def upgrade() -> None:
    _move_end("2026-12-31", "2027-12-31")


def downgrade() -> None:
    _move_end("2027-12-31", "2026-12-31")

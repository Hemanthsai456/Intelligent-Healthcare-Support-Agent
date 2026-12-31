"""claims: cancel, correct, and claims sent by a member

Revision ID: 0023
Revises: 0022
Create Date: 2027-01-01 08:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0023'
down_revision: str | None = '0022'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUSES = "'RECEIVED', 'UNDER_PROCESSING', 'PENDING_INFORMATION', 'PROCESSED_PAID', 'PROCESSED_DENIED'"
_EVENTS = ("'SUBMITTED', 'STARTED', 'INFORMATION_REQUESTED', 'INFORMATION_PROVIDED', 'PAID', 'DENIED', "
           "'APPEAL_OVERTURNED'")


def _checks(statuses: str, events: str) -> None:
    op.drop_constraint(op.f("ck_claims_status_valid"), "claims", type_="check")
    op.create_check_constraint(op.f("ck_claims_status_valid"), "claims", f"status IN ({statuses})")
    op.drop_constraint(op.f("ck_claim_events_event_type_valid"), "claim_events", type_="check")
    op.create_check_constraint(op.f("ck_claim_events_event_type_valid"), "claim_events", f"event_type IN ({events})")


def upgrade() -> None:
    _checks(f"{_STATUSES}, 'CANCELLED'", f"{_EVENTS}, 'CORRECTED', 'CANCELLED'")
    op.add_column("claims", sa.Column("filed_by", sa.String(length=20), server_default=sa.text("'PROVIDER'"),
                                      nullable=False))
    op.add_column("claims", sa.Column("care_provider_name", sa.String(length=150), nullable=True))
    op.create_check_constraint(op.f("ck_claims_filed_by_valid"), "claims",
                               "filed_by = 'PROVIDER' OR (filed_by = 'MEMBER' AND provider_organization_id IS NULL "
                               "AND care_provider_name IS NOT NULL)")
    op.add_column("claim_events", sa.Column("changes", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    # Stops with a constraint error while cancelled or corrected claims exist: deleting them is a person's decision.
    _checks(_STATUSES, _EVENTS)
    op.drop_column("claim_events", "changes")
    op.drop_constraint(op.f("ck_claims_filed_by_valid"), "claims", type_="check")
    op.drop_column("claims", "care_provider_name")
    op.drop_column("claims", "filed_by")

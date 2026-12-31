"""claim_operations

Claim submission and processing: a CLAIMS_PROCESSOR role in an INSURER organization, the service, amounts and
version on a claim, and an append-only history of everything that happened to it.

Revision ID: 0017
Revises: 0016
Create Date: 2027-01-01 00:10:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_AMOUNTS = ("allowed_amount", "plan_paid_amount", "member_responsibility")


def _user_checks(roles: str, org_roles: str, free_roles: str, org_types: str) -> None:
    op.drop_constraint(op.f("ck_users_role_valid"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_role_valid"), "users", f"role IN ({roles})")
    op.drop_constraint(op.f("ck_users_org_required_for_staff"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_org_required_for_staff"), "users",
                               f"(role IN ({org_roles}) AND organization_id IS NOT NULL) OR role IN ({free_roles})")
    op.drop_constraint(op.f("ck_organizations_org_type_valid"), "organizations", type_="check")
    op.create_check_constraint(op.f("ck_organizations_org_type_valid"), "organizations", f"org_type IN ({org_types})")


def upgrade() -> None:
    _user_checks("'MEMBER', 'PROVIDER', 'SUPPORT_AGENT', 'CLAIMS_PROCESSOR', 'ADMIN'",
                 "'PROVIDER', 'SUPPORT_AGENT', 'CLAIMS_PROCESSOR'", "'MEMBER', 'ADMIN'",
                 "'PROVIDER_PRACTICE', 'SUPPORT_CENTER', 'INSURER'")

    op.add_column("claims", sa.Column("submitted_by_user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_claims_submitted_by_user_id_users"), "claims", "users",
                          ["submitted_by_user_id"], ["id"], ondelete="RESTRICT")
    op.add_column("claims", sa.Column("service_name", sa.String(length=150), nullable=True))
    op.add_column("claims", sa.Column("prior_auth_number", sa.String(length=30), nullable=True))
    for name in _AMOUNTS:
        op.add_column("claims", sa.Column(name, sa.Numeric(precision=10, scale=2), nullable=True))
    op.add_column("claims", sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False))
    op.create_check_constraint(
        op.f("ck_claims_amounts_consistent"), "claims",
        "allowed_amount IS NULL OR (allowed_amount >= 0 AND plan_paid_amount >= 0 AND member_responsibility >= 0 "
        "AND allowed_amount = plan_paid_amount + member_responsibility AND allowed_amount <= billed_amount)")

    op.create_table(
        "claim_events",
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=30), nullable=False),
        sa.Column("from_status", sa.String(length=30), nullable=True),
        sa.Column("to_status", sa.String(length=30), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("reason_code", sa.String(length=20), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("event_type IN ('SUBMITTED', 'STARTED', 'INFORMATION_REQUESTED', 'INFORMATION_PROVIDED', "
                           "'PAID', 'DENIED')", name=op.f("ck_claim_events_event_type_valid")),
        sa.ForeignKeyConstraint(["claim_id"], ["claims.id"], name=op.f("fk_claim_events_claim_id_claims"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name=op.f("fk_claim_events_actor_user_id_users"),
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claim_events")),
    )
    op.create_index("ix_claim_events_claim_created", "claim_events", ["claim_id", "created_at"], unique=False)
    op.execute("CREATE SEQUENCE claim_number_seq START 100001 MAXVALUE 999999")
    op.execute("""
        CREATE FUNCTION claim_events_no_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'claim_events is append-only';
        END;
        $$;
    """)
    op.execute("CREATE TRIGGER trg_claim_events_no_update BEFORE UPDATE ON claim_events "
               "FOR EACH ROW EXECUTE FUNCTION claim_events_no_update();")


def downgrade() -> None:
    # Stops with a constraint error while claims processor accounts exist: deleting accounts is a person's decision.
    op.drop_index("ix_claim_events_claim_created", table_name="claim_events")
    op.drop_table("claim_events")
    op.execute("DROP FUNCTION IF EXISTS claim_events_no_update();")
    op.execute("DROP SEQUENCE IF EXISTS claim_number_seq")
    op.drop_constraint(op.f("ck_claims_amounts_consistent"), "claims", type_="check")
    op.drop_constraint(op.f("fk_claims_submitted_by_user_id_users"), "claims", type_="foreignkey")
    for name in ("version", *_AMOUNTS, "prior_auth_number", "service_name", "submitted_by_user_id"):
        op.drop_column("claims", name)
    _user_checks("'MEMBER', 'PROVIDER', 'SUPPORT_AGENT', 'ADMIN'", "'PROVIDER', 'SUPPORT_AGENT'",
                 "'MEMBER', 'ADMIN'", "'PROVIDER_PRACTICE', 'SUPPORT_CENTER'")

"""prior_authorizations

Prior authorization requests with their append-only history, and documents attached to requests and claims.

Revision ID: 0019
Revises: 0018
Create Date: 2027-01-01 01:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0019'
down_revision: str | None = '0018'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ref(table: str, column: str, target: str, ondelete: str | None) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"),
                                   ondelete=ondelete)


def _base_columns() -> list[sa.Column]:
    return [sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)]


def _link_table(name: str, column: str, target: str) -> None:
    op.create_table(
        name,
        sa.Column(column, sa.Uuid(), nullable=False),
        sa.Column("uploaded_document_id", sa.Uuid(), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        _ref(name, column, target, "CASCADE"),
        _ref(name, "uploaded_document_id", "uploaded_documents", None),
        sa.PrimaryKeyConstraint(column, "uploaded_document_id", name=op.f(f"pk_{name}")),
    )


def upgrade() -> None:
    table = "prior_authorizations"
    op.create_table(
        table,
        sa.Column("auth_number", sa.String(length=25), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("provider_organization_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("service_name", sa.String(length=150), nullable=False),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("urgency", sa.String(length=10), nullable=False),
        sa.Column("justification", sa.String(length=1000), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("status_reason_code", sa.String(length=20), nullable=True),
        sa.Column("status_description", sa.String(length=300), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("last_status_change_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        *_base_columns(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("auth_number ~ '^SYN-AUTH-[0-9]{4}-[0-9]{6}$'", name=op.f(f"ck_{table}_auth_number_format")),
        sa.CheckConstraint("status IN ('SUBMITTED', 'IN_REVIEW', 'PENDING_INFORMATION', 'APPROVED', 'DENIED', "
                           "'CANCELLED')", name=op.f(f"ck_{table}_status_valid")),
        sa.CheckConstraint("urgency IN ('STANDARD', 'URGENT')", name=op.f(f"ck_{table}_urgency_valid")),
        sa.CheckConstraint("(status = 'APPROVED') = (valid_from IS NOT NULL AND valid_to IS NOT NULL)",
                           name=op.f(f"ck_{table}_approval_has_period")),
        sa.CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name=op.f(f"ck_{table}_period_ordered")),
        _ref(table, "member_id", "members", "RESTRICT"),
        _ref(table, "plan_id", "plans", "RESTRICT"),
        _ref(table, "provider_organization_id", "organizations", "RESTRICT"),
        _ref(table, "requested_by_user_id", "users", "RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("auth_number", name=op.f(f"uq_{table}_auth_number")),
    )
    for column in ("member_id", "provider_organization_id", "status"):
        op.create_index(op.f(f"ix_{table}_{column}"), table, [column], unique=False)

    events = "prior_authorization_events"
    op.create_table(
        events,
        sa.Column("authorization_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=30), nullable=False),
        sa.Column("from_status", sa.String(length=30), nullable=True),
        sa.Column("to_status", sa.String(length=30), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("reason_code", sa.String(length=20), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        *_base_columns(),
        sa.CheckConstraint("event_type IN ('SUBMITTED', 'STARTED', 'INFORMATION_REQUESTED', 'INFORMATION_PROVIDED', "
                           "'APPROVED', 'DENIED', 'CANCELLED')", name=op.f(f"ck_{events}_event_type_valid")),
        _ref(events, "authorization_id", table, "CASCADE"),
        _ref(events, "actor_user_id", "users", "RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{events}")),
    )
    op.create_index("ix_prior_authorization_events_auth_created", events, ["authorization_id", "created_at"],
                    unique=False)
    _link_table("prior_authorization_documents", "authorization_id", table)
    _link_table("claim_documents", "claim_id", "claims")
    op.execute("CREATE SEQUENCE auth_number_seq START 100001 MAXVALUE 999999")
    op.execute("""
        CREATE FUNCTION prior_authorization_events_no_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'prior_authorization_events is append-only';
        END;
        $$;
    """)
    op.execute("CREATE TRIGGER trg_prior_authorization_events_no_update BEFORE UPDATE ON prior_authorization_events "
               "FOR EACH ROW EXECUTE FUNCTION prior_authorization_events_no_update();")


def downgrade() -> None:
    for name in ("claim_documents", "prior_authorization_documents", "prior_authorization_events",
                 "prior_authorizations"):
        op.drop_table(name)
    op.execute("DROP FUNCTION IF EXISTS prior_authorization_events_no_update();")
    op.execute("DROP SEQUENCE IF EXISTS auth_number_seq")

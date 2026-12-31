"""claim_appeals

Appeals against denied claims, with their append-only history and attached documents.

Revision ID: 0020
Revises: 0019
Create Date: 2027-01-01 03:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0020'
down_revision: str | None = '0019'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CLAIM_EVENTS = "'SUBMITTED', 'STARTED', 'INFORMATION_REQUESTED', 'INFORMATION_PROVIDED', 'PAID', 'DENIED'"


def _ref(table: str, column: str, target: str, ondelete: str | None) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"),
                                   ondelete=ondelete)


def _base_columns() -> list[sa.Column]:
    return [sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)]


def _claim_event_types(values: str) -> None:
    name = op.f("ck_claim_events_event_type_valid")
    op.drop_constraint(name, "claim_events", type_="check")
    op.create_check_constraint(name, "claim_events", f"event_type IN ({values})")


def upgrade() -> None:
    _claim_event_types(f"{_CLAIM_EVENTS}, 'APPEAL_OVERTURNED'")
    table, events, documents = "claim_appeals", "claim_appeal_events", "claim_appeal_documents"
    op.create_table(
        table,
        sa.Column("appeal_number", sa.String(length=25), nullable=False),
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("filed_by", sa.String(length=10), nullable=False),
        sa.Column("filed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("denial_description", sa.String(length=300), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("status_description", sa.String(length=300), nullable=False),
        sa.Column("last_status_change_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        *_base_columns(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("appeal_number ~ '^SYN-APL-[0-9]{4}-[0-9]{6}$'",
                           name=op.f(f"ck_{table}_appeal_number_format")),
        sa.CheckConstraint("status IN ('SUBMITTED', 'IN_REVIEW', 'PENDING_INFORMATION', 'OVERTURNED', 'UPHELD', "
                           "'WITHDRAWN')", name=op.f(f"ck_{table}_status_valid")),
        sa.CheckConstraint("filed_by IN ('MEMBER', 'PROVIDER')", name=op.f(f"ck_{table}_filed_by_valid")),
        _ref(table, "claim_id", "claims", "CASCADE"),
        _ref(table, "filed_by_user_id", "users", "RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("appeal_number", name=op.f(f"uq_{table}_appeal_number")),
    )
    op.create_index("uq_claim_appeals_one_per_claim", table, ["claim_id"], unique=True,
                    postgresql_where=sa.text("status <> 'WITHDRAWN'"))
    op.create_index(op.f(f"ix_{table}_status"), table, ["status"], unique=False)
    op.create_table(
        events,
        sa.Column("appeal_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=30), nullable=False),
        sa.Column("from_status", sa.String(length=30), nullable=True),
        sa.Column("to_status", sa.String(length=30), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        *_base_columns(),
        sa.CheckConstraint("event_type IN ('SUBMITTED', 'STARTED', 'INFORMATION_REQUESTED', 'INFORMATION_PROVIDED', "
                           "'OVERTURNED', 'UPHELD', 'WITHDRAWN')", name=op.f(f"ck_{events}_event_type_valid")),
        _ref(events, "appeal_id", table, "CASCADE"),
        _ref(events, "actor_user_id", "users", "RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{events}")),
    )
    op.create_index("ix_claim_appeal_events_appeal_created", events, ["appeal_id", "created_at"], unique=False)
    op.create_table(
        documents,
        sa.Column("appeal_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_document_id", sa.Uuid(), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        _ref(documents, "appeal_id", table, "CASCADE"),
        _ref(documents, "uploaded_document_id", "uploaded_documents", None),
        sa.PrimaryKeyConstraint("appeal_id", "uploaded_document_id", name=op.f(f"pk_{documents}")),
    )
    op.execute("CREATE SEQUENCE appeal_number_seq START 100001 MAXVALUE 999999")
    op.execute("""
        CREATE FUNCTION claim_appeal_events_no_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'claim_appeal_events is append-only';
        END;
        $$;
    """)
    op.execute("CREATE TRIGGER trg_claim_appeal_events_no_update BEFORE UPDATE ON claim_appeal_events "
               "FOR EACH ROW EXECUTE FUNCTION claim_appeal_events_no_update();")


def downgrade() -> None:
    for name in ("claim_appeal_documents", "claim_appeal_events", "claim_appeals"):
        op.drop_table(name)
    op.execute("DROP FUNCTION IF EXISTS claim_appeal_events_no_update();")
    op.execute("DROP SEQUENCE IF EXISTS appeal_number_seq")
    # Fails if an appeal was already overturned: that history must not be lost silently.
    _claim_event_types(_CLAIM_EVENTS)

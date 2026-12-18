"""label_meaning_engine

IHSA 2.0 Phase 13: a field value can now be found by what its label means (app.documents.similarity), so the
extraction engine LABEL_MEANING is allowed. Written by hand.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-18 12:00:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = 'ck_extracted_fields_engine_valid'  # passed through op.f(): already the full name, no prefix added again


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), 'extracted_fields', type_='check')
    op.create_check_constraint(op.f(NAME), 'extracted_fields',
                               "engine IS NULL OR engine IN ('LABEL_RULE', 'PATTERN_RULE', 'LLM_GROUNDED', "
                               "'LABEL_MEANING')")


def downgrade() -> None:
    # Values found by label meaning become plain label matches, the closest older engine.
    op.execute("UPDATE extracted_fields SET engine = 'LABEL_RULE' WHERE engine = 'LABEL_MEANING'")
    op.drop_constraint(op.f(NAME), 'extracted_fields', type_='check')
    op.create_check_constraint(op.f(NAME), 'extracted_fields',
                               "engine IS NULL OR engine IN ('LABEL_RULE', 'PATTERN_RULE', 'LLM_GROUNDED')")

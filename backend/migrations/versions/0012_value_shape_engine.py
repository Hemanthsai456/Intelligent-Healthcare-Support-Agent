"""value_shape_engine

IHSA 2.0 Phase 14: a field value can now be found by elimination, as the only labelled line left with the shape
of the only field of that shape still missing (app.documents.fields._shape_hits), so the extraction engine
VALUE_SHAPE is allowed. Written by hand.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-19 12:00:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = 'ck_extracted_fields_engine_valid'  # passed through op.f(): already the full name, no prefix added again


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), 'extracted_fields', type_='check')
    op.create_check_constraint(op.f(NAME), 'extracted_fields',
                               "engine IS NULL OR engine IN ('LABEL_RULE', 'PATTERN_RULE', 'LLM_GROUNDED', "
                               "'LABEL_MEANING', 'VALUE_SHAPE')")


def downgrade() -> None:
    # Values found by their shape become format matches, the closest older engine.
    op.execute("UPDATE extracted_fields SET engine = 'PATTERN_RULE' WHERE engine = 'VALUE_SHAPE'")
    op.drop_constraint(op.f(NAME), 'extracted_fields', type_='check')
    op.create_check_constraint(op.f(NAME), 'extracted_fields',
                               "engine IS NULL OR engine IN ('LABEL_RULE', 'PATTERN_RULE', 'LLM_GROUNDED', "
                               "'LABEL_MEANING')")

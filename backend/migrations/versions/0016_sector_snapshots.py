"""sector_snapshots table and sector_states.archive_id (contract 0235).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0016"
down_revision: Union[str, Sequence[str], None] = "0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sector_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("built_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("inputs_key", sa.String(), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=False),
    )
    op.add_column("sector_states", sa.Column("archive_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("sector_states", "archive_id")
    op.drop_table("sector_snapshots")

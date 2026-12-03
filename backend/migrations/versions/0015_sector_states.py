"""sector_states table (contract 0234).

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0015"
down_revision: Union[str, Sequence[str], None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sector_states",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("blob", sa.LargeBinary(), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("pull_ids", sa.String(), nullable=False),
        sa.Column("pulled_through", sa.Date(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("built_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("sector_states")

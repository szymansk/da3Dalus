"""gh-1535 step 3: airframe masses per aeroplane (geometry format version 7)

``aeroplanes.structure_mass`` (JSON) holds the document's ``structure_mass`` list as given: the
mass and centre of gravity of each airframe assembly. NULL on every existing row: nothing is
inferred.

Revision ID: f8e72e72a0d4
Revises: 467795252b3f
Create Date: 2026-12-24 20:00:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f8e72e72a0d4"
down_revision: Union[str, None] = "467795252b3f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the nullable JSON column (no table rebuild, also on SQLite)."""
    op.add_column("aeroplanes", sa.Column("structure_mass", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Drop the column."""
    with op.batch_alter_table("aeroplanes") as batch_op:
        batch_op.drop_column("structure_mass")

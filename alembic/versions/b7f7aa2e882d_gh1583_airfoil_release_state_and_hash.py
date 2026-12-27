"""gh-1583 slice 1: airfoil content hash, release state and a case-insensitive unique name

Adds to ``airfoils``: ``content_hash`` (sha256 of the contour, NOT NULL after the backfill,
indexed), ``release_state`` (``in_work`` | ``closed``, CHECK, default ``closed``) and
``closed_at``; plus a unique index on ``lower(name)``. Every existing row is closed and gets
``closed_at = created_at``. The hash rule below is a frozen copy of
``airfoil_service.content_hash`` (a test pins that both agree); it must never import app code.

Operator: take a backup before upgrading:
``sqlite3 db/test.db ".backup db/test.db.before-gh1583.bak"``.

Revision ID: b7f7aa2e882d
Revises: f8e72e72a0d4
Create Date: 2026-12-27 12:00:00.000000
"""

from __future__ import annotations

import hashlib
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7f7aa2e882d"
down_revision: Union[str, None] = "f8e72e72a0d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _content_hash(coordinates) -> str:
    """Frozen hash rule: sha256 hex of ``";".join("x,y")`` with 6 decimals, ``-0.000000`` -> ``0.000000``."""

    def fmt(value) -> str:
        text = f"{float(value):.6f}"
        return "0.000000" if text == "-0.000000" else text

    joined = ";".join(f"{fmt(p[0])},{fmt(p[1])}" for p in coordinates)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def upgrade() -> None:
    """Add the columns, backfill the hash, then tighten and index."""
    op.add_column("airfoils", sa.Column("content_hash", sa.String(64), nullable=True))
    op.add_column(
        "airfoils",
        sa.Column("release_state", sa.String(16), nullable=False, server_default="closed"),
    )
    op.add_column("airfoils", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))

    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, coordinates FROM airfoils")).fetchall()
    for row_id, coordinates in rows:
        if isinstance(coordinates, (str, bytes)):
            coordinates = json.loads(coordinates)
        bind.execute(
            sa.text("UPDATE airfoils SET content_hash = :h WHERE id = :i"),
            {"h": _content_hash(coordinates), "i": row_id},
        )
    bind.execute(sa.text("UPDATE airfoils SET closed_at = created_at"))

    with op.batch_alter_table("airfoils") as batch_op:
        batch_op.alter_column("content_hash", existing_type=sa.String(64), nullable=False)
        batch_op.create_check_constraint(
            "ck_airfoils_release_state", "release_state IN ('in_work', 'closed')"
        )
    op.create_index("ix_airfoils_content_hash", "airfoils", ["content_hash"])
    op.create_index("ix_airfoils_name_lower", "airfoils", [sa.text("lower(name)")], unique=True)


def downgrade() -> None:
    """Drop the indexes, the constraint and the columns."""
    op.drop_index("ix_airfoils_name_lower", table_name="airfoils")
    op.drop_index("ix_airfoils_content_hash", table_name="airfoils")
    with op.batch_alter_table("airfoils") as batch_op:
        batch_op.drop_constraint("ck_airfoils_release_state", type_="check")
        batch_op.drop_column("closed_at")
        batch_op.drop_column("release_state")
        batch_op.drop_column("content_hash")

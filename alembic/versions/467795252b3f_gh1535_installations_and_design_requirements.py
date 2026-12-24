"""gh-1535 / gh-1543: installations in the component tree, design requirements per aeroplane

Geometry format version 5. An installed part is a ``cots`` node of the component tree; it gains:

- ``selection_source``: who chose or sized the part (marks the node as an installation),
- ``placement_status`` / ``placement_source``: how and by whom it was placed; the node is placed
  exactly when ``placement_status`` is set,
- ``drives_wing`` / ``drives_role``: the control surface a servo moves.

``aeroplanes.design_requirements`` (JSON) holds the designer's loads and CG target.
Every new column is NULL on every existing row: nothing is inferred.

Seeds the component types ``landing_gear`` and ``ballast`` (non-deletable, no specs). The type
definitions are duplicated here rather than imported, as in d8015f98814c.

Revision ID: 467795252b3f
Revises: 054bdccea9a7
Create Date: 2026-12-24 18:00:00.000000
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "467795252b3f"
down_revision: Union[str, None] = "054bdccea9a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NODE_COLUMNS = (
    "selection_source",
    "placement_status",
    "placement_source",
    "drives_wing",
    "drives_role",
)

_NEW_TYPES = [
    {
        "name": "landing_gear",
        "label": "Landing Gear",
        "description": "Landing gear, wheels and struts.",
        "schema": [],
    },
    {
        "name": "ballast",
        "label": "Ballast",
        "description": "Ballast mass for the centre of gravity.",
        "schema": [],
    },
]

_component_types = sa.table(
    "component_types",
    sa.column("name", sa.String),
    sa.column("label", sa.String),
    sa.column("description", sa.String),
    sa.column("schema", sa.JSON),
    sa.column("deletable", sa.Boolean),
    sa.column("created_at", sa.String),
    sa.column("updated_at", sa.String),
)


def upgrade() -> None:
    """Add the installation columns, the design requirements and the two component types."""
    # Adding a nullable column needs no table rebuild, also on SQLite (as in 054bdccea9a7).
    for name in _NODE_COLUMNS:
        op.add_column("component_tree", sa.Column(name, sa.String(), nullable=True))
    op.add_column("aeroplanes", sa.Column("design_requirements", sa.JSON(), nullable=True))

    conn = op.get_bind()
    now = datetime.now(timezone.utc).isoformat()
    for t in _NEW_TYPES:
        existing = conn.execute(
            sa.text("SELECT id FROM component_types WHERE name = :n"), {"n": t["name"]}
        ).fetchone()
        if existing is None:
            conn.execute(
                _component_types.insert().values(
                    name=t["name"],
                    label=t["label"],
                    description=t["description"],
                    schema=t["schema"],
                    deletable=False,
                    created_at=now,
                    updated_at=now,
                )
            )


def downgrade() -> None:
    """Drop the columns and the two component types (only if no component uses them)."""
    conn = op.get_bind()
    for t in _NEW_TYPES:
        used = conn.execute(
            sa.text("SELECT COUNT(*) FROM components WHERE component_type = :n"), {"n": t["name"]}
        ).scalar()
        if not used:
            conn.execute(sa.text("DELETE FROM component_types WHERE name = :n"), {"n": t["name"]})
    with op.batch_alter_table("aeroplanes") as batch_op:
        batch_op.drop_column("design_requirements")
    with op.batch_alter_table("component_tree") as batch_op:
        for name in reversed(_NODE_COLUMNS):
            batch_op.drop_column(name)

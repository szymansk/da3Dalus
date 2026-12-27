"""gh-1583 slice 3: ``wing_xsecs.airfoil`` holds the bare airfoil name

Rewrites every stored reference of a wing cross-section to the bare airfoil name: no folder, no
trailing ``.dat`` (``./components/airfoils/rg15.dat`` -> ``rg15``), in the spelling of the airfoil
row where one exists (matched case-insensitively). A name that is already bare is kept as it is,
including a dotted one such as ``naca23013.5``. A URL is kept as it is.

Before anything is written, a guard checks every path-form reference: one that has no airfoil row
and is not in ``DECIDED_MISSING`` aborts the upgrade (run ``python -m scripts.import_airfoil_seed``
first). ``DECIDED_MISSING`` are the three profiles of the OpenVSP-imported aircraft ``bugatti``
that have no source and no substitute (maintainer decision of 2026-12-27); their references stay
missing and are reported by the application. On a database without cross-sections the upgrade does
nothing.

The pre-image of every ``(id, airfoil)`` is copied to ``wing_xsecs_airfoil_gh1583`` before the
rewrite; the downgrade restores the ``airfoil`` column from it byte for byte and drops it. The
rule below is a frozen copy of ``airfoil_service.airfoil_reference_name``; it must never import
application code.

Operator: take a backup before upgrading:
``sqlite3 db/test.db ".backup db/test.db.before-gh1583-s3.bak"``.

Revision ID: a279b7290bc0
Revises: b7f7aa2e882d
Create Date: 2026-12-27 18:00:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a279b7290bc0"
down_revision: Union[str, None] = "b7f7aa2e882d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PRE_IMAGE_TABLE = "wing_xsecs_airfoil_gh1583"

# Maintainer decision of 2026-12-27 (gh-1583): no source, no substitute; stay missing.
DECIDED_MISSING = {"naca13009", "naca13010", "naca13015"}


def _name_of(reference: str) -> str:
    """Frozen rule: basename minus a trailing ``.dat`` (case-insensitive); never ``Path.stem``."""
    base = reference.replace("\\", "/").rsplit("/", 1)[-1]
    return base[:-4] if base.lower().endswith(".dat") else base


def _is_path_form(reference: str) -> bool:
    return "/" in reference or "\\" in reference or reference.lower().endswith(".dat")


def _new_value(reference: str, row_names: dict[str, str]) -> str:
    """The reference to store: the row's spelling of the name, else the name as written."""
    if "://" in reference:
        return reference
    name = _name_of(reference)
    return row_names.get(name.lower(), name)


def upgrade() -> None:
    """Guard, copy the pre-image, then rewrite the references."""
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, airfoil FROM wing_xsecs")).fetchall()
    if not rows:
        return
    row_names = {
        name.lower(): name for (name,) in bind.execute(sa.text("SELECT name FROM airfoils"))
    }

    unresolved = sorted(
        {
            _name_of(airfoil)
            for _id, airfoil in rows
            if "://" not in airfoil
            and _is_path_form(airfoil)
            and _name_of(airfoil).lower() not in row_names
            and _name_of(airfoil).lower() not in DECIDED_MISSING
        }
    )
    if unresolved:
        raise RuntimeError(
            "gh-1583: wing cross-sections reference airfoils that have no row in the airfoil "
            f"table: {', '.join(unresolved)}. Run `python -m scripts.import_airfoil_seed` first."
        )

    op.create_table(
        PRE_IMAGE_TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("airfoil", sa.String(), nullable=False),
    )
    bind.execute(
        sa.text(f"INSERT INTO {PRE_IMAGE_TABLE} (id, airfoil) VALUES (:id, :airfoil)"),
        [{"id": row_id, "airfoil": airfoil} for row_id, airfoil in rows],
    )
    changes = [
        {"id": row_id, "airfoil": _new_value(airfoil, row_names)}
        for row_id, airfoil in rows
        if _new_value(airfoil, row_names) != airfoil
    ]
    if changes:
        bind.execute(sa.text("UPDATE wing_xsecs SET airfoil = :airfoil WHERE id = :id"), changes)


def downgrade() -> None:
    """Restore ``airfoil`` from the pre-image and drop it."""
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(PRE_IMAGE_TABLE):
        return
    rows = bind.execute(sa.text(f"SELECT id, airfoil FROM {PRE_IMAGE_TABLE}")).fetchall()
    if rows:
        bind.execute(
            sa.text("UPDATE wing_xsecs SET airfoil = :airfoil WHERE id = :id"),
            [{"id": row_id, "airfoil": airfoil} for row_id, airfoil in rows],
        )
    op.drop_table(PRE_IMAGE_TABLE)

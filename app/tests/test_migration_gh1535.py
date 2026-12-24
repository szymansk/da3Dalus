"""gh-1535 / gh-1543: alembic upgrade / downgrade of the installation columns, the design
requirements and the two component types.

Runs against a throw-away SQLite file, never the real DB.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

WORKTREE = Path(__file__).resolve().parents[2]
ALEMBIC_CFG = WORKTREE / "alembic.ini"
PREV_REVISION = "054bdccea9a7"
THIS_REVISION = "467795252b3f"
NODE_COLUMNS = {
    "selection_source",
    "placement_status",
    "placement_source",
    "drives_wing",
    "drives_role",
}


def _run_alembic(db_url: str, command: str) -> None:
    env = os.environ.copy()
    env["SQLALCHEMY_DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(WORKTREE)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_CFG), *command.split()],
        cwd=str(WORKTREE),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"alembic {command!r} failed:\n{result.stdout}\n{result.stderr}")


def _columns(path: str, table: str) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    finally:
        conn.close()


def _query(path: str, sql: str) -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


@pytest.fixture
def tmp_db():
    fd, path = tempfile.mkstemp(suffix=".db", prefix="gh1535_test_")
    os.close(fd)
    try:
        yield path
    finally:
        os.unlink(path)


def test_upgrade_adds_the_columns_and_types_and_downgrade_removes_them(tmp_db) -> None:
    url = f"sqlite:///{tmp_db}"
    _run_alembic(url, f"upgrade {PREV_REVISION}")
    tree_before = _columns(tmp_db, "component_tree")
    planes_before = _columns(tmp_db, "aeroplanes")
    conn = sqlite3.connect(tmp_db)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            "INSERT INTO component_tree (aeroplane_id, node_type, name, pos_x) "
            "VALUES ('a', 'cots', 'battery', 12.5)"
        )
        conn.commit()
    finally:
        conn.close()

    _run_alembic(url, f"upgrade {THIS_REVISION}")
    tree_after = _columns(tmp_db, "component_tree")
    assert set(tree_after) - set(tree_before) == NODE_COLUMNS
    assert set(_columns(tmp_db, "aeroplanes")) - set(planes_before) == {"design_requirements"}
    # an existing node keeps its values and gets NULL in every new column
    row = _query(
        tmp_db,
        "SELECT name, pos_x, selection_source, placement_status, placement_source, "
        "drives_wing, drives_role FROM component_tree",
    )
    assert row == [("battery", 12.5, None, None, None, None, None)]
    types = _query(
        tmp_db,
        "SELECT name, deletable FROM component_types "
        "WHERE name IN ('landing_gear', 'ballast') ORDER BY name",
    )
    assert types == [("ballast", 0), ("landing_gear", 0)]

    _run_alembic(url, f"downgrade {PREV_REVISION}")
    assert _columns(tmp_db, "component_tree") == tree_before
    assert _columns(tmp_db, "aeroplanes") == planes_before
    assert _query(tmp_db, "SELECT name, pos_x FROM component_tree") == [("battery", 12.5)]
    assert _query(
        tmp_db,
        "SELECT COUNT(*) FROM component_types WHERE name IN ('landing_gear', 'ballast')",
    ) == [(0,)]


def test_the_migration_is_the_single_head_and_chains_on_the_previous_one() -> None:
    """Single head when it was written; later migrations (gh-1535 step 3) stack on top of it."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(Config(str(ALEMBIC_CFG)))
    heads = script.get_heads()
    assert len(heads) == 1
    assert THIS_REVISION in {r.revision for r in script.iterate_revisions(heads[0], "base")}
    assert script.get_revision(THIS_REVISION).down_revision == PREV_REVISION

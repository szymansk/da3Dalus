"""gh-1535 step 3: alembic upgrade / downgrade of ``aeroplanes.structure_mass``.

Runs against a throw-away SQLite file, never the real DB.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile

import pytest

from app.tests.test_migration_gh1535 import ALEMBIC_CFG, _columns, _query, _run_alembic

PREV_REVISION = "467795252b3f"
THIS_REVISION = "f8e72e72a0d4"


@pytest.fixture
def tmp_db():
    fd, path = tempfile.mkstemp(suffix=".db", prefix="gh1535_s3_test_")
    os.close(fd)
    try:
        yield path
    finally:
        os.unlink(path)


def test_upgrade_adds_the_column_and_downgrade_removes_it(tmp_db) -> None:
    url = f"sqlite:///{tmp_db}"
    _run_alembic(url, f"upgrade {PREV_REVISION}")
    before = _columns(tmp_db, "aeroplanes")
    conn = sqlite3.connect(tmp_db)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            "INSERT INTO aeroplanes (name, uuid, total_mass_kg, design_requirements) "
            "VALUES ('plane', 'u-1', 1.25, '{\"cg_target\": null}')"
        )
        conn.commit()
    finally:
        conn.close()

    _run_alembic(url, f"upgrade {THIS_REVISION}")
    assert set(_columns(tmp_db, "aeroplanes")) - set(before) == {"structure_mass"}
    # an existing aeroplane keeps its values and gets NULL: nothing is inferred
    assert _query(
        tmp_db, "SELECT name, total_mass_kg, design_requirements, structure_mass FROM aeroplanes"
    ) == [("plane", 1.25, '{"cg_target": null}', None)]

    _run_alembic(url, f"downgrade {PREV_REVISION}")
    assert _columns(tmp_db, "aeroplanes") == before
    assert _query(tmp_db, "SELECT name, total_mass_kg FROM aeroplanes") == [("plane", 1.25)]


def test_the_migration_is_in_the_single_head_chain_and_chains_on_the_previous_one() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(Config(str(ALEMBIC_CFG)))
    heads = script.get_heads()
    assert len(heads) == 1
    # later migrations may sit on top of this one; it must stay inside the single chain
    assert THIS_REVISION in {r.revision for r in script.iterate_revisions(heads[0], "base")}
    assert script.get_revision(THIS_REVISION).down_revision == PREV_REVISION

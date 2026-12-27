"""gh-1583 slice 1: the airfoil release-state migration, against a throw-away SQLite file."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app.services.airfoil_service import content_hash

WORKTREE = Path(__file__).resolve().parents[2]
ALEMBIC_CFG = WORKTREE / "alembic.ini"
PREV_REVISION = "f8e72e72a0d4"
THIS_REVISION = "b7f7aa2e882d"

ROWS = [
    ("Clark", [[1.0, 0.0], [0.0, -0.0], [1.0, -0.0]], "2025-01-02 03:04:05"),
    ("rg15", [[1.0, 0.0], [0.5, 0.06], [0.0, 0.0], [1.0, 0.0]], "2025-02-03 04:05:06"),
    ("naca23013.5", [[1.0, 0.001], [0.0, 0.0], [1.0, -0.001]], "2025-03-04 05:06:07"),
]


def _alembic(db_url: str, command: str) -> None:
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


@pytest.fixture
def tmp_db():
    fd, path = tempfile.mkstemp(suffix=".db", prefix="gh1583_test_")
    os.close(fd)
    try:
        yield path
    finally:
        os.unlink(path)


def _columns(path: str) -> dict[str, tuple[str, int]]:
    with sqlite3.connect(path) as conn:
        return {r[1]: (r[2], r[3]) for r in conn.execute("PRAGMA table_info(airfoils)")}


def _indexes(path: str) -> set[str]:
    with sqlite3.connect(path) as conn:
        return {r[1] for r in conn.execute("PRAGMA index_list(airfoils)")}


def _at_previous_head_with_rows(path: str) -> str:
    url = f"sqlite:///{path}"
    _alembic(url, f"upgrade {PREV_REVISION}")
    with sqlite3.connect(path) as conn:
        for name, coords, created in ROWS:
            conn.execute(
                "INSERT INTO airfoils (name, coordinates, source_file, created_at) "
                "VALUES (?, ?, ?, ?)",
                (name, json.dumps(coords), f"{name}.dat", created),
            )
    return url


def test_upgrade_backfills_hash_closes_rows_and_adds_indexes(tmp_db) -> None:
    url = _at_previous_head_with_rows(tmp_db)
    _alembic(url, f"upgrade {THIS_REVISION}")

    columns = _columns(tmp_db)
    assert columns["content_hash"] == ("VARCHAR(64)", 1)
    assert columns["release_state"][1] == 1
    assert "closed_at" in columns
    assert {"ix_airfoils_content_hash", "ix_airfoils_name_lower"} <= _indexes(tmp_db)

    with sqlite3.connect(tmp_db) as conn:
        rows = conn.execute(
            "SELECT name, content_hash, release_state, closed_at, created_at FROM airfoils "
            "ORDER BY id"
        ).fetchall()
        for (name, coords, created), (n, digest, state, closed_at, created_at) in zip(
            ROWS, rows, strict=True
        ):
            assert (n, state) == (name, "closed")
            assert digest == content_hash(coords)
            assert closed_at == created_at == created
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO airfoils (name, coordinates, content_hash, release_state) "
                "VALUES ('z', '[]', 'h', 'open')"
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO airfoils (name, coordinates, content_hash) VALUES ('CLARK', '[]', 'h')"
            )


def test_downgrade_restores_the_previous_schema(tmp_db) -> None:
    url = _at_previous_head_with_rows(tmp_db)
    before = (_columns(tmp_db), _indexes(tmp_db))
    _alembic(url, f"upgrade {THIS_REVISION}")
    _alembic(url, f"downgrade {PREV_REVISION}")
    assert (_columns(tmp_db), _indexes(tmp_db)) == before
    with sqlite3.connect(tmp_db) as conn:
        assert conn.execute("SELECT count(*) FROM airfoils").fetchone()[0] == len(ROWS)


def test_upgrade_on_an_empty_table_succeeds(tmp_db) -> None:
    url = f"sqlite:///{tmp_db}"
    _alembic(url, f"upgrade {THIS_REVISION}")
    assert "content_hash" in _columns(tmp_db)


def test_migration_chains_onto_the_previous_head() -> None:
    text = next((WORKTREE / "alembic" / "versions").glob(f"{THIS_REVISION}_*.py")).read_text()
    assert f'down_revision: Union[str, None] = "{PREV_REVISION}"' in text


def test_alembic_has_a_single_head() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    heads = ScriptDirectory.from_config(Config(str(ALEMBIC_CFG))).get_heads()
    assert len(heads) == 1

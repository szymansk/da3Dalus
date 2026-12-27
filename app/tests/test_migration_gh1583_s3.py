"""gh-1583 slice 3: ``wing_xsecs.airfoil`` becomes a bare name (second revision).

Throw-away SQLite files only. The opt-in test at the end runs on a COPY of a real database named
by ``GH1583_REAL_DB_COPY``; it never opens the main checkout's ``db/``.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from pathlib import Path

import pytest

from app.tests.test_migration_gh1583 import THIS_REVISION as PREV_REVISION
from app.tests.test_migration_gh1583 import _alembic

THIS_REVISION = "a279b7290bc0"
PRE_IMAGE = "wing_xsecs_airfoil_gh1583"

CONTOUR = [[1.0, 0.0], [0.5, 0.06], [0.0, 0.0], [1.0, 0.0]]

# (reference stored before, expected name after)
REFERENCES = [
    ("./components/airfoils/rg15.dat", "rg15"),
    ("../components/airfoils/MH32.DAT", "mh32"),  # a different case: the row's spelling
    ("naca2412", "naca2412"),  # already bare
    ("./components/airfoils/naca23013.5.dat", "naca23013.5"),  # dotted name
    ("naca23013.5", "naca23013.5"),  # dotted, bare: no Path.stem
    ("./components/airfoils/naca13009.dat", "naca13009"),  # decided missing: stays missing
    ("https://example.org/foil.dat", "https://example.org/foil.dat"),
]
ROW_NAMES = ["rg15", "mh32", "naca2412", "naca23013.5"]


@pytest.fixture
def tmp_db():
    fd, path = tempfile.mkstemp(suffix=".db", prefix="gh1583_s3_test_")
    os.close(fd)
    try:
        yield path
    finally:
        os.unlink(path)


def _seed(path: str, references: list[str]) -> str:
    url = f"sqlite:///{path}"
    _alembic(url, f"upgrade {PREV_REVISION}")
    with sqlite3.connect(path) as conn:
        for name in ROW_NAMES:
            conn.execute(
                "INSERT INTO airfoils (name, coordinates, source_file, created_at, content_hash,"
                " release_state) VALUES (?, ?, ?, '2025-01-01 00:00:00', ?, 'closed')",
                (name, json.dumps(CONTOUR), f"{name}.dat", name),
            )
        conn.execute("INSERT INTO aeroplanes (uuid, name) VALUES ('u1', 'plane')")
        conn.execute(
            "INSERT INTO wings (name, aeroplane_id, symmetric, surface_type)"
            " VALUES ('w', 1, 1, 'main_wing')"
        )
        for index, reference in enumerate(references):
            conn.execute(
                "INSERT INTO wing_xsecs (xyz_le, chord, twist, airfoil, wing_id, sort_index)"
                " VALUES ('[0,0,0]', 0.1, 0.0, ?, 1, ?)",
                (reference, index),
            )
    return url


def _airfoils(path: str) -> list[str]:
    with sqlite3.connect(path) as conn:
        return [r[0] for r in conn.execute("SELECT airfoil FROM wing_xsecs ORDER BY id")]


def _tables(path: str) -> set[str]:
    with sqlite3.connect(path) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_upgrade_rewrites_references_to_names(tmp_db) -> None:
    url = _seed(tmp_db, [ref for ref, _ in REFERENCES])
    _alembic(url, f"upgrade {THIS_REVISION}")
    assert _airfoils(tmp_db) == [expected for _, expected in REFERENCES]


def test_upgrade_keeps_the_pre_image_byte_for_byte(tmp_db) -> None:
    url = _seed(tmp_db, [ref for ref, _ in REFERENCES])
    _alembic(url, f"upgrade {THIS_REVISION}")
    with sqlite3.connect(tmp_db) as conn:
        pre = [r[0] for r in conn.execute(f"SELECT airfoil FROM {PRE_IMAGE} ORDER BY id")]
    assert pre == [ref for ref, _ in REFERENCES]


def test_downgrade_restores_every_reference_and_drops_the_pre_image(tmp_db) -> None:
    url = _seed(tmp_db, [ref for ref, _ in REFERENCES])
    _alembic(url, f"upgrade {THIS_REVISION}")
    _alembic(url, f"downgrade {PREV_REVISION}")
    assert _airfoils(tmp_db) == [ref for ref, _ in REFERENCES]
    assert PRE_IMAGE not in _tables(tmp_db)


def test_guard_aborts_before_any_write_and_names_the_airfoils(tmp_db) -> None:
    references = ["./components/airfoils/rg15.dat", "./components/airfoils/ghost.dat"]
    url = _seed(tmp_db, references)
    with pytest.raises(RuntimeError, match="ghost.*import_airfoil_seed|import_airfoil_seed"):
        _alembic(url, f"upgrade {THIS_REVISION}")
    assert _airfoils(tmp_db) == references
    assert PRE_IMAGE not in _tables(tmp_db)


def test_guard_message_lists_the_names(tmp_db) -> None:
    url = _seed(tmp_db, ["./components/airfoils/ghost.dat", "./components/airfoils/phantom.dat"])
    with pytest.raises(RuntimeError) as raised:
        _alembic(url, f"upgrade {THIS_REVISION}")
    assert "ghost, phantom" in str(raised.value)
    assert "run `python -m scripts.import_airfoil_seed` first" in str(raised.value).replace(
        "Run", "run"
    )


def test_a_bare_reference_without_a_row_is_not_a_guard_case(tmp_db) -> None:
    url = _seed(tmp_db, ["unknownbare"])
    _alembic(url, f"upgrade {THIS_REVISION}")
    assert _airfoils(tmp_db) == ["unknownbare"]


def test_on_an_empty_database_it_is_a_no_op(tmp_db) -> None:
    url = f"sqlite:///{tmp_db}"
    _alembic(url, f"upgrade {PREV_REVISION}")
    _alembic(url, f"upgrade {THIS_REVISION}")
    assert PRE_IMAGE not in _tables(tmp_db)
    _alembic(url, f"downgrade {PREV_REVISION}")


def test_the_decided_missing_constant_is_the_maintainers_three() -> None:
    import importlib.util

    path = next(
        (Path(__file__).resolve().parents[2] / "alembic" / "versions").glob(f"{THIS_REVISION}_*.py")
    )
    spec = importlib.util.spec_from_file_location("rev_s3", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.DECIDED_MISSING == {"naca13009", "naca13010", "naca13015"}
    assert module.down_revision == PREV_REVISION


def test_the_frozen_name_rule_agrees_with_the_service() -> None:
    import importlib.util

    from app.services.airfoil_service import airfoil_reference_name

    path = next(
        (Path(__file__).resolve().parents[2] / "alembic" / "versions").glob(f"{THIS_REVISION}_*.py")
    )
    spec = importlib.util.spec_from_file_location("rev_s3b", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for reference, _ in REFERENCES:
        assert module._name_of(reference) == airfoil_reference_name(reference)


# --- opt-in: a copy of a real database --------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("GH1583_REAL_DB_COPY"), reason="GH1583_REAL_DB_COPY is not set"
)
def test_every_cross_section_resolves_to_the_same_coordinates_after_the_upgrade(tmp_path) -> None:
    """Resolve every xsec through the S2 resolver, upgrade, resolve again: exactly equal."""
    import shutil

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.config import settings
    from app.db import session as session_module
    from app.services import airfoil_service
    from app.services.create_wing_configuration import _resolve_airfoil_reference

    source = Path(os.environ["GH1583_REAL_DB_COPY"]).resolve()
    main_db_dir = (Path(__file__).resolve().parents[2].parent.parent / "db").resolve()
    assert main_db_dir not in source.parents, "refusing to open the main checkout's db/"
    copy = tmp_path / "copy.db"
    shutil.copy(source, copy)
    url = f"sqlite:///{copy}"

    def snapshot() -> dict[int, object]:
        engine = create_engine(url)
        original = session_module.SessionLocal
        session_module.SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
        original_cache = settings.AIRFOIL_CACHE_DIR
        settings.AIRFOIL_CACHE_DIR = tmp_path / "cache"
        try:
            with sqlite3.connect(copy) as conn:
                rows = conn.execute("SELECT id, airfoil FROM wing_xsecs").fetchall()
            result = {}
            for row_id, reference in rows:
                path = _resolve_airfoil_reference(reference)
                if Path(path).is_file():
                    result[row_id] = Path(path).read_text(encoding="utf-8")
                else:
                    result[row_id] = None  # unresolved: must stay unresolved
            return result
        finally:
            session_module.SessionLocal = original
            settings.AIRFOIL_CACHE_DIR = original_cache
            engine.dispose()

    assert airfoil_service  # the resolver under test is the one of this tree
    before = snapshot()
    _alembic(url, f"upgrade {THIS_REVISION}")
    after = snapshot()
    assert after == before
    assert {k for k, v in before.items() if v is None} == {k for k, v in after.items() if v is None}

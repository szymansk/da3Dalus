"""gh-1583 slice 2: materialise_dat, the cache of the airfoil table."""

from __future__ import annotations

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.db.base import Base
from app.services import airfoil_service as svc

# Floats that a fixed-precision format would not read back exactly.
POINTS = [[1.0, 0.0012345678901234567], [0.5, 0.1 + 0.2], [0.0, 0.0], [0.5, -0.0987654321098765]]


@pytest.fixture
def db():
    import app.models  # noqa: F401

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    with sessionmaker(bind=engine)() as session:
        yield session


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "AIRFOIL_CACHE_DIR", tmp_path / "cache")
    return tmp_path / "cache"


def test_default_cache_dir_is_under_repo_tmp():
    from app.core.config import REPO_ROOT, Settings

    assert Settings().AIRFOIL_CACHE_DIR == REPO_ROOT / "tmp" / "airfoil_cache"


def test_path_shape_is_cache_hash16_name_dat(db, cache):
    row = svc.create_airfoil(db, "mh32", POINTS, closed=True)
    path = svc.materialise_dat(db, "mh32")
    assert path == cache / row.content_hash[:16] / "mh32.dat"
    assert path.is_file()


def test_content_is_header_then_repr_points_and_round_trips_bit_exactly(db, cache):
    svc.create_airfoil(db, "mh32", POINTS, closed=True)
    path = svc.materialise_dat(db, "mh32")
    lines = path.read_text().splitlines()
    assert lines[0] == "mh32"
    assert len(lines) == 1 + len(POINTS)
    read_back = np.loadtxt(path, skiprows=1)
    assert [list(map(float, p)) for p in read_back] == POINTS


def test_dotted_name_keeps_its_dot_and_stem_gives_the_name(db, cache):
    from pathlib import Path

    svc.create_airfoil(db, "naca23013.5", POINTS, closed=True)
    path = svc.materialise_dat(db, "naca23013.5")
    assert path.name == "naca23013.5.dat"
    assert Path(path).stem == "naca23013.5"


def test_lookup_is_case_insensitive_and_file_uses_the_stored_name(db, cache):
    svc.create_airfoil(db, "MH32", POINTS, closed=True)
    assert svc.materialise_dat(db, "mh32").name == "MH32.dat"


def test_second_call_returns_the_same_file_without_rewriting(db, cache):
    svc.create_airfoil(db, "mh32", POINTS, closed=True)
    first = svc.materialise_dat(db, "mh32")
    mtime = first.stat().st_mtime_ns
    second = svc.materialise_dat(db, "mh32")
    assert second == first
    assert second.stat().st_mtime_ns == mtime


def test_existing_target_is_returned_and_no_temp_file_is_left(db, cache):
    row = svc.create_airfoil(db, "mh32", POINTS, closed=True)
    target = cache / row.content_hash[:16] / "mh32.dat"
    target.parent.mkdir(parents=True)
    target.write_text("written by a concurrent process\n")
    assert svc.materialise_dat(db, "mh32") == target
    assert target.read_text() == "written by a concurrent process\n"
    assert [p.name for p in target.parent.iterdir()] == ["mh32.dat"]


def test_changed_airfoil_in_work_gets_a_new_path(db, cache):
    svc.create_airfoil(db, "mine", POINTS, closed=False)
    old = svc.materialise_dat(db, "mine")
    svc.create_airfoil(db, "mine", POINTS[:-1] + [[0.5, -0.05]], closed=False, overwrite=True)
    new = svc.materialise_dat(db, "mine")
    assert new != old
    assert new.is_file()
    assert old.is_file()


def test_unknown_name_raises_not_found_naming_the_airfoil(db, cache):
    with pytest.raises(NotFoundError, match="nosuchfoil"):
        svc.materialise_dat(db, "nosuchfoil")
    assert not cache.exists()


def test_failed_replace_leaves_no_temp_file_and_reraises(db, cache, monkeypatch):
    row = svc.create_airfoil(db, "mh32", POINTS, closed=True)

    def broken_replace(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(svc.os, "replace", broken_replace)
    with pytest.raises(OSError, match="disk full"):
        svc.materialise_dat(db, "mh32")
    assert list((cache / row.content_hash[:16]).iterdir()) == []


def test_legacy_dat_file_empty_reference_is_none():
    assert svc.legacy_dat_file("") is None


def test_legacy_dat_file_takes_a_file_as_given(tmp_path):
    given = tmp_path / "own.dat"
    given.write_text("own\n")
    assert svc.legacy_dat_file(str(given)) == given.resolve()


def test_stored_airfoil_name_gives_the_row_spelling(db):
    svc.create_airfoil(db, "MH32", POINTS, closed=True)
    assert svc.stored_airfoil_name(db, "./components/airfoils/mh32.dat") == "MH32"


def test_stored_airfoil_name_falls_back_to_a_legacy_file(db, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "AIRFOILS_DIR", tmp_path)
    (tmp_path / "fresh.dat").write_text("fresh\n")
    assert svc.stored_airfoil_name(db, "fresh") == "fresh"


def test_stored_airfoil_name_is_none_for_an_unknown_reference(db, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "AIRFOILS_DIR", tmp_path)
    assert svc.stored_airfoil_name(db, "nosuch") is None


def test_schema_reference_of_a_bare_name_uses_the_stored_spelling(db, monkeypatch):
    from app.converters.model_schema_converters import _normalize_airfoil_reference_for_schema
    from contextlib import contextmanager

    svc.create_airfoil(db, "MH32", POINTS, closed=True)

    @contextmanager
    def same_session():
        yield db

    monkeypatch.setattr(svc, "reader_session", same_session)
    assert _normalize_airfoil_reference_for_schema("mh32") == "./components/airfoils/MH32.dat"
    assert _normalize_airfoil_reference_for_schema("nosuch") == "nosuch"

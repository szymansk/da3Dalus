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
    assert new != old and new.is_file() and old.is_file()


def test_unknown_name_raises_not_found_naming_the_airfoil(db, cache):
    with pytest.raises(NotFoundError, match="nosuchfoil"):
        svc.materialise_dat(db, "nosuchfoil")
    assert not cache.exists()

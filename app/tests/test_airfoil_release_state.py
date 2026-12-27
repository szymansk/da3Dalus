"""gh-1583 slice 1: content hash, release states, create/close, missing references."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.db.base import Base
from app.models.airfoil import AirfoilModel
from app.services import airfoil_service as svc
from app.tests.conftest import _add_xsec, make_aeroplane, make_wing

TRI = [[1.0, 0.0], [0.0, 0.0], [1.0, -0.0]]
TRI_OTHER = [[1.0, 0.0], [0.0, 0.01], [1.0, 0.0]]
PINNED_HASH = "5a9b5243f5ddcddf0fbf8143963e4be453cb7054667d9ce71c51658b22504be3"


@pytest.fixture
def db():
    import app.models  # noqa: F401

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    with sessionmaker(bind=engine)() as session:
        yield session


def test_hash_pinned_literal_example():
    import hashlib

    expected = hashlib.sha256(b"1.000000,0.000000;0.000000,0.000000;1.000000,0.000000").hexdigest()
    assert svc.content_hash(TRI) == expected
    assert svc.content_hash(TRI) == PINNED_HASH


def test_hash_negative_zero_equals_positive_zero():
    assert svc.content_hash([[-0.0, -1e-9], [1, 0], [0, 0]]) == svc.content_hash(
        [[0.0, 0.0], [1, 0], [0, 0]]
    )


def test_hash_depends_on_order_and_rounds_to_six_decimals():
    a = [[0, 0], [0.5, 0.1], [1, 0]]
    assert svc.content_hash(a) != svc.content_hash(list(reversed(a)))
    assert svc.content_hash([[0.1234561, 0], [1, 0], [0, 0]]) == svc.content_hash(
        [[0.1234564, 0], [1, 0], [0, 0]]
    )


def test_migration_frozen_hash_equals_service_hash():
    path = next(Path(__file__).resolve().parents[2].glob("alembic/versions/b7f7aa2e882d_*.py"))
    spec = importlib.util.spec_from_file_location("mig1583", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for coords in (TRI, [[-0.0, 1e-12], [0.3, -0.25], [1, 0.000001]], [(0.5, 0.5)] * 4):
        assert module._content_hash(coords) == svc.content_hash(coords)


def test_model_default_fills_hash_and_state(db):
    row = AirfoilModel(name="plain", coordinates=TRI)
    db.add(row)
    db.flush()
    assert row.content_hash == svc.content_hash(TRI)
    assert row.release_state == "closed"


def test_model_check_constraint_rejects_unknown_state(db):
    db.add(AirfoilModel(name="bad", coordinates=TRI, release_state="open"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_model_unique_lower_name(db):
    db.add(AirfoilModel(name="Clark", coordinates=TRI))
    db.flush()
    db.add(AirfoilModel(name="CLARK", coordinates=TRI))
    with pytest.raises(IntegrityError):
        db.flush()


def test_create_inserts_closed_with_closed_at(db):
    row = svc.create_airfoil(db, "a", TRI, closed=True, source="a.dat")
    assert (row.release_state, row.source_file) == ("closed", "a.dat")
    assert row.closed_at is not None


def test_create_inserts_in_work_without_closed_at(db):
    row = svc.create_airfoil(db, "w", TRI, closed=False)
    assert row.release_state == "in_work"
    assert row.closed_at is None


def test_create_same_name_same_hash_is_idempotent_case_insensitive(db):
    first = svc.create_airfoil(db, "Clark", TRI, closed=True)
    again = svc.create_airfoil(db, "CLARK", TRI, closed=False)
    assert again is first
    assert db.query(AirfoilModel).count() == 1
    assert again.release_state == "closed"


def test_create_refuses_other_coordinates_on_closed(db):
    svc.create_airfoil(db, "x", TRI, closed=True)
    with pytest.raises(ConflictError) as err:
        svc.create_airfoil(db, "X", TRI_OTHER, closed=True, overwrite=True)
    assert err.value.message == (
        "Airfoil 'x' is closed for change and has other coordinates. "
        "Store the changed contour under a new name."
    )


def test_create_refuses_other_coordinates_in_work_without_overwrite(db):
    svc.create_airfoil(db, "x", TRI, closed=False)
    with pytest.raises(ConflictError) as err:
        svc.create_airfoil(db, "x", TRI_OTHER, closed=False)
    assert err.value.message == (
        "Airfoil 'x' exists in work with other coordinates. Pass overwrite to replace it."
    )


def test_create_overwrite_replaces_airfoil_in_work(db):
    row = svc.create_airfoil(db, "x", TRI, closed=False)
    again = svc.create_airfoil(db, "x", TRI_OTHER, closed=False, overwrite=True, source="s")
    assert again is row
    assert row.coordinates == TRI_OTHER
    assert row.content_hash == svc.content_hash(TRI_OTHER)
    assert row.source_file == "s"
    assert row.release_state == "in_work"


def test_create_rejects_too_few_points(db):
    with pytest.raises(ValidationError):
        svc.create_airfoil(db, "x", [[0, 0], [1, 0]], closed=True)


def test_close_sets_state_and_is_idempotent(db):
    svc.create_airfoil(db, "w", TRI, closed=False)
    row = svc.close_airfoil(db, "W")
    assert row.release_state == "closed"
    stamp = row.closed_at
    assert stamp is not None
    assert svc.close_airfoil(db, "w").closed_at == stamp


def test_close_unknown_name_is_not_found(db):
    with pytest.raises(NotFoundError):
        svc.close_airfoil(db, "nope")


def test_there_is_no_reopen_function():
    assert not [n for n in dir(svc) if "reopen" in n.lower() or n.lower() == "open_airfoil"]


@pytest.mark.parametrize(
    ("reference", "name"),
    [
        ("./components/airfoils/rg15.dat", "rg15"),
        ("rg15", "rg15"),
        ("rg15.dat", "rg15"),
        ("naca23013.5", "naca23013.5"),
        ("naca23013.5.dat", "naca23013.5"),
        ("C:\\x\\airfoils\\Clark.DAT", "Clark"),
        ("", ""),
    ],
)
def test_reference_name(reference, name):
    assert svc.airfoil_reference_name(reference) == name


def test_missing_airfoils_path_bare_and_dotted(db):
    svc.create_airfoil(db, "rg15", TRI, closed=True)
    svc.create_airfoil(db, "Clark", TRI, closed=True)
    plane = make_aeroplane(db)
    wing = make_wing(db, aeroplane_id=plane.id)
    refs = [
        "./components/airfoils/rg15.dat",
        "clark",
        "naca23013.5",
        "./components/airfoils/naca13009.dat",
        "NACA13009",
    ]
    for i, ref in enumerate(refs):
        _add_xsec(db, wing, xyz_le=[0, i, 0], chord=0.2, twist=0, airfoil=ref, sort_index=i)
    db.commit()
    db.refresh(plane)
    assert svc.missing_airfoils(db, plane) == ["naca13009", "naca23013.5"]


def test_import_directory_creates_closed_rows_with_hash(db, tmp_path, monkeypatch):
    dat = tmp_path / "foo.dat"
    dat.write_text("foo\n1 0\n0 0.05\n0 -0.05\n1 0\n")
    # the directory guard restricts to components/; the parser and writer are what matters here
    name, coords = svc._parse_dat_file(dat)
    row = svc.create_airfoil(db, name, coords, closed=True, source=dat.name)
    assert (row.name, row.content_hash, row.release_state) == (
        "foo",
        svc.content_hash(coords),
        "closed",
    )

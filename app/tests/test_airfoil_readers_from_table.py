"""gh-1583 slice 2: the readers resolve airfoils from the table; files are only a cache.

Every test here points the legacy ``components/airfoils`` directory at an EMPTY directory: an
aircraft must still convert and build when the table alone holds its airfoils.
"""

from __future__ import annotations

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.exceptions import NotFoundError, ValidationDomainError
from app.db import session as session_module
from app.models.airfoil import AirfoilModel
from app.services import airfoil_service as svc
from app.tests.conftest import _add_xsec, make_aeroplane, make_wing

# A cambered contour with floats that only a repr round trip keeps.
MH32 = [
    [1.0, 0.0],
    [0.75, 0.0301234567890123],
    [0.5, 0.0612345678901234],
    [0.25, 0.0723456789012345],
    [0.0, 0.0],
    [0.25, -0.0123456789012345],
    [0.5, -0.0089012345678901],
    [0.75, -0.0034567890123456],
    [1.0, 0.0],
]
DOTTED = [[x, y * 0.5] for x, y in MH32]


@pytest.fixture
def table(tmp_path, monkeypatch):
    """A table of two airfoils; empty legacy directory; cache under tmp."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    AirfoilModel.__table__.create(bind=engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as seed:
        svc.create_airfoil(seed, "mh32", MH32, closed=True)
        svc.create_airfoil(seed, "naca23013.5", DOTTED, closed=True)
        seed.commit()
    legacy = tmp_path / "legacy_airfoils"
    legacy.mkdir()
    monkeypatch.setattr(session_module, "SessionLocal", factory)
    monkeypatch.setattr(settings, "AIRFOIL_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(svc, "AIRFOILS_DIR", legacy)
    import app.converters.openvsp_airfoil as openvsp_airfoil

    monkeypatch.setattr(openvsp_airfoil, "AIRFOILS_DIR", legacy)
    return factory


def _resolve(reference):
    from app.services.create_wing_configuration import _resolve_airfoil_reference

    return _resolve_airfoil_reference(reference)


# --- the one resolver ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reference",
    ["./components/airfoils/mh32.dat", "mh32", "MH32", "mh32.dat", "components/airfoils/MH32.DAT"],
)
def test_resolver_gives_the_cache_file_for_path_form_and_bare_names(table, reference):
    path = _resolve(reference)
    assert path.endswith("mh32.dat")
    assert "cache" in path
    assert np.loadtxt(path, skiprows=1).tolist() == MH32


def test_resolver_keeps_the_dot_of_a_dotted_bare_name(table):
    path = _resolve("naca23013.5")
    assert path.endswith("naca23013.5.dat")
    assert np.loadtxt(path, skiprows=1).tolist() == DOTTED


def test_resolver_path_form_of_a_dotted_name(table):
    assert _resolve("./components/airfoils/naca23013.5.dat").endswith("naca23013.5.dat")


def test_resolver_returns_an_unknown_reference_unchanged(table):
    assert _resolve("./components/airfoils/nosuch.dat") == "./components/airfoils/nosuch.dat"


def test_resolver_passes_a_url_through(table):
    assert _resolve("https://example.org/a.dat") == "https://example.org/a.dat"


def test_resolver_empty_reference_unchanged(table):
    assert _resolve("") == ""


def test_resolver_gives_the_table_precedence_over_a_legacy_file(table, tmp_path):
    (svc.AIRFOILS_DIR / "mh32.dat").write_text("mh32\n0 0\n1 0\n2 0\n")
    assert "cache" in _resolve("mh32")


def test_resolver_falls_back_to_a_legacy_file_for_a_name_not_in_the_table(table):
    # Writers still produce files until slice 3; the file is the stop-gap, never a substitute.
    (svc.AIRFOILS_DIR / "fresh.dat").write_text("fresh\n1 0\n0.5 0.1\n0 0\n")
    assert _resolve("./components/airfoils/fresh.dat") == str(svc.AIRFOILS_DIR / "fresh.dat")


# --- consumers, each with an empty legacy directory -----------------------------------------------


def test_cad_designer_gets_a_cache_path_and_reads_the_row(table):
    from cad_designer.cq_plugins.wing.airfoil import read_airfoil_file

    from app.schemas.wing import Airfoil as AirfoilSchema
    from app.services.create_wing_configuration import create_airfoil

    airfoil = create_airfoil(AirfoilSchema(airfoil="./components/airfoils/mh32.dat", chord=100.0))
    assert airfoil.airfoil.endswith("mh32.dat")
    assert "cache" in airfoil.airfoil
    assert [list(p) for p in read_airfoil_file(airfoil.airfoil)] == MH32


def test_cad_designer_file_fallback_reads_the_same_content(table, monkeypatch):
    from cad_designer.cq_plugins.wing.airfoil import read_airfoil_file

    path = _resolve("mh32")
    from_table = [list(p) for p in read_airfoil_file(path)]

    def no_database():
        raise RuntimeError("no database")

    monkeypatch.setattr(session_module, "SessionLocal", no_database)
    from_file = [list(p) for p in read_airfoil_file(path)]
    assert from_file == from_table == MH32


def test_asb_airfoil_is_built_from_the_table(table):
    from app.converters.model_schema_converters import _build_asb_airfoil

    airfoil = _build_asb_airfoil("./components/airfoils/mh32.dat")
    assert airfoil.name == "mh32"
    assert airfoil.coordinates.tolist() == MH32


def test_asb_airfoil_has_no_fallback_to_the_aerosandbox_library(table):
    from app.converters.model_schema_converters import _build_asb_airfoil

    with pytest.raises(NotFoundError, match="naca2412"):
        _build_asb_airfoil("naca2412")


def test_avl_node_is_a_file_for_a_table_airfoil_and_a_dotted_one(table):
    from pathlib import Path

    from app.avl.geometry import AvlAfile
    from app.services.avl_geometry_service import _build_airfoil_node

    for reference in ("mh32", "naca23013.5"):
        node = _build_airfoil_node(reference)
        assert isinstance(node, AvlAfile)
        assert Path(node.filepath).is_file()


def test_avl_naca_route_is_unchanged_and_needs_no_table_row(table):
    from app.avl.geometry import AvlNaca
    from app.services.avl_geometry_service import _build_airfoil_node

    node = _build_airfoil_node("naca2412")
    assert isinstance(node, AvlNaca)
    assert node.digits == "2412"


def test_avl_node_for_an_unresolved_reference_raises_instead_of_naca_0012(table):
    from app.services.avl_geometry_service import _build_airfoil_node

    with pytest.raises(NotFoundError, match="nosuch"):
        _build_airfoil_node("nosuch")


def test_canon_inline_airfoil_reads_the_table(table):
    from app.services.canon_aeroplane_input import inline_airfoil

    assert inline_airfoil("./components/airfoils/mh32.dat") == {"coordinates": MH32}


def test_openvsp_resolve_coords_reads_the_table(table):
    from app.converters.openvsp_airfoil import _resolve_coords

    assert [list(p) for p in _resolve_coords("mh32")] == MH32


# --- the aircraft-level refusal -------------------------------------------------------------------


@pytest.fixture
def plane_session():
    from app.db.base import Base

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        yield session


def _plane_with(session, name, airfoils):
    plane = make_aeroplane(session, name=name)
    wing = make_wing(session, aeroplane_id=plane.id, name="main_wing")
    for index, airfoil in enumerate(airfoils):
        _add_xsec(
            session,
            wing,
            xyz_le=[0.0, 0.1 * index, 0.0],
            chord=0.2,
            twist=0.0,
            airfoil=f"./components/airfoils/{airfoil}.dat",
            sort_index=index,
        )
    session.commit()
    session.refresh(plane)
    return plane


def test_aircraft_with_unresolved_airfoils_refuses_naming_aircraft_and_airfoils(
    table, plane_session
):
    from app.converters.model_schema_converters import aeroplane_model_to_aeroplane_schema_async

    plane = _plane_with(plane_session, "bugatti", ["naca13010", "mh32", "naca13009"])
    with pytest.raises(ValidationDomainError) as raised:
        aeroplane_model_to_aeroplane_schema_async(plane)
    assert raised.value.message == (
        "Aircraft 'bugatti' cannot be computed: airfoil(s) naca13009, naca13010 "
        "are not in the airfoil table."
    )


def test_aircraft_whose_airfoils_are_all_in_the_table_converts_with_an_empty_directory(
    table, plane_session
):
    from app.converters.model_schema_converters import (
        aeroplane_model_to_aeroplane_schema_async,
        aeroplane_schema_to_asb_airplane_async,
    )

    plane = _plane_with(plane_session, "fine", ["mh32", "naca23013.5"])
    schema = aeroplane_model_to_aeroplane_schema_async(plane)
    airplane = aeroplane_schema_to_asb_airplane_async(schema)
    coordinates = [xsec.airfoil.coordinates.tolist() for xsec in airplane.wings[0].xsecs]
    assert coordinates == [MH32, DOTTED]


# --- the worker process has no table (gh-1583, nightly failure) ------------------------------------


@pytest.fixture
def worker_without_table(tmp_path, monkeypatch):
    """What a spawned CAD worker sees: a ``SessionLocal`` on a database with no ``airfoils`` table."""
    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    monkeypatch.setattr(session_module, "SessionLocal", sessionmaker(bind=engine))


def test_cache_path_resolves_to_itself_in_a_worker_without_a_table(table, monkeypatch):
    path = _resolve("mh32")
    engine = create_engine("sqlite://")
    monkeypatch.setattr(session_module, "SessionLocal", sessionmaker(bind=engine))
    assert _resolve(path) == path


def test_a_bare_name_still_needs_the_table(table, worker_without_table):
    from sqlalchemy.exc import OperationalError

    with pytest.raises(OperationalError):
        _resolve("mh32")


def test_wing_airfoils_are_resolved_to_cache_paths_before_a_task_leaves_the_process(table):
    from app.schemas.aeroplaneschema import AsbWingSchema
    from app.services.create_wing_configuration import resolve_wing_airfoils

    wing = AsbWingSchema.model_validate(
        {
            "name": "w",
            "symmetric": True,
            "surface_type": "main_wing",
            "x_secs": [
                {"xyz_le": [0, 0, 0], "chord": 0.2, "twist": 0, "airfoil": "mh32"},
                {
                    "xyz_le": [0, 1, 0],
                    "chord": 0.1,
                    "twist": 0,
                    "airfoil": "./components/airfoils/naca23013.5.dat",
                },
            ],
        }
    )
    resolved = resolve_wing_airfoils(wing)
    assert [x.airfoil for x in resolved.x_secs] == [_resolve("mh32"), _resolve("naca23013.5")]
    assert [x.airfoil for x in wing.x_secs] == ["mh32", "./components/airfoils/naca23013.5.dat"]


def test_unresolvable_wing_airfoil_is_refused_in_the_parent_naming_it(table):
    from app.schemas.aeroplaneschema import AsbWingSchema
    from app.services.create_wing_configuration import resolve_wing_airfoils

    wing = AsbWingSchema.model_validate(
        {
            "name": "w",
            "symmetric": True,
            "surface_type": "main_wing",
            "x_secs": [
                {"xyz_le": [0, 0, 0], "chord": 0.2, "twist": 0, "airfoil": "nosuch"},
                {"xyz_le": [0, 1, 0], "chord": 0.1, "twist": 0, "airfoil": "mh32"},
            ],
        }
    )
    with pytest.raises(NotFoundError, match="nosuch"):
        resolve_wing_airfoils(wing)


def test_cad_task_pickle_carries_cache_paths_so_the_worker_needs_no_table(
    table, plane_session, worker_without_table, monkeypatch
):
    import pickle

    from app.services import cad_service

    # The parent resolves with the table; only afterwards does the worker's view apply.
    monkeypatch.setattr(session_module, "SessionLocal", table)
    plane = _plane_with(plane_session, "p", ["mh32", "naca23013.5"])
    wing = plane.wings[0]
    payload = cad_service._convert_wing_to_pickle(wing, "main_wing", "id")
    schema = pickle.loads(payload)["main_wing"]
    assert [x.airfoil for x in schema.x_secs] == [_resolve("mh32"), _resolve("naca23013.5")]

"""gh-1583 slice 3: the writers insert airfoil rows and store bare names; no file is written.

Every test points the legacy ``components/airfoils`` directory at an EMPTY directory and asserts
it is still empty afterwards.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.converters import openvsp_airfoil
from app.core.config import settings
from app.core.exceptions import ConflictError, ValidationError
from app.db import session as session_module
from app.models.aeroplanemodel import WingXSecModel
from app.models.airfoil import AirfoilModel
from app.services import airfoil_service as svc
from app.services import geometry_import_service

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
OTHER = [[x, y * 2.0] for x, y in MH32]


def _dat(name: str, coords) -> bytes:
    return ("\n".join([name] + [f"{x!r} {y!r}" for x, y in coords]) + "\n").encode()


@pytest.fixture
def table(tmp_path, monkeypatch):
    """An empty airfoil table; an empty legacy directory that must stay empty."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    AirfoilModel.__table__.create(bind=engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    legacy = tmp_path / "legacy_airfoils"
    legacy.mkdir()
    monkeypatch.setattr(session_module, "SessionLocal", factory)
    monkeypatch.setattr(settings, "AIRFOIL_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(svc, "AIRFOILS_DIR", legacy)
    yield factory
    assert list(legacy.iterdir()) == []


def _row(factory, name):
    with factory() as db:
        return db.query(AirfoilModel).filter(AirfoilModel.name == name).one_or_none()


# --- save_airfoil_dat (REST upload and MCP upload) -----------------------------------------------


def test_upload_inserts_an_airfoil_in_work_and_reports_no_prior_row(table):
    with table() as db:
        existed = svc.save_airfoil_dat(db, "custom.dat", _dat("custom", MH32), overwrite=False)
        db.commit()
    row = _row(table, "custom")
    assert existed is False
    assert row.release_state == "in_work"
    assert row.coordinates == MH32


def test_upload_of_the_same_contour_is_idempotent(table):
    with table() as db:
        svc.save_airfoil_dat(db, "custom.dat", _dat("custom", MH32), overwrite=False)
        existed = svc.save_airfoil_dat(db, "custom.dat", _dat("custom", MH32), overwrite=False)
        db.commit()
    assert existed is True


def test_upload_of_another_contour_needs_overwrite_for_an_airfoil_in_work(table):
    with table() as db:
        svc.save_airfoil_dat(db, "custom.dat", _dat("custom", MH32), overwrite=False)
        with pytest.raises(ConflictError):
            svc.save_airfoil_dat(db, "custom.dat", _dat("custom", OTHER), overwrite=False)
        svc.save_airfoil_dat(db, "custom.dat", _dat("custom", OTHER), overwrite=True)
        db.commit()
    assert _row(table, "custom").coordinates == OTHER


def test_upload_of_another_contour_is_refused_for_a_closed_airfoil_even_with_overwrite(table):
    with table() as db:
        svc.create_airfoil(db, "std", MH32, closed=True)
        with pytest.raises(ConflictError, match="closed for change"):
            svc.save_airfoil_dat(db, "std.dat", _dat("std", OTHER), overwrite=True)


def test_upload_of_a_dotted_name_keeps_the_dot(table):
    with table() as db:
        svc.save_airfoil_dat(db, "naca23013.5.dat", _dat("x", MH32), overwrite=False)
        db.commit()
    assert _row(table, "naca23013.5") is not None


@pytest.mark.parametrize("content", [b"", b"HEADER\n0.0 0.0\n1.0 0.0\n"])
def test_upload_refuses_empty_or_too_short_content(table, content):
    with table() as db:
        with pytest.raises(ValidationError):
            svc.save_airfoil_dat(db, "bad.dat", content, overwrite=False)


def test_parse_dat_bytes_keeps_a_first_line_that_is_a_point(table):
    assert svc.parse_dat_bytes(b"0.0 0.0\n0.5 0.1\n1.0 0.0\n") == [
        [0.0, 0.0],
        [0.5, 0.1],
        [1.0, 0.0],
    ]


def test_the_rest_upload_endpoint_stores_a_row_and_keeps_the_response_shape(table):
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import create_app

    app = create_app()

    def _db():
        with table() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as client:
        created = client.post(
            "/airfoils/datfile",
            files={"file": ("custom.dat", _dat("custom", MH32), "text/plain")},
        )
        again = client.post(
            "/airfoils/datfile",
            files={"file": ("custom.dat", _dat("custom", MH32), "text/plain")},
        )
        conflict = client.post(
            "/airfoils/datfile",
            files={"file": ("custom.dat", _dat("custom", OTHER), "text/plain")},
        )
    assert created.status_code == 201
    assert set(created.json()) == {
        "airfoil_name",
        "file_name",
        "relative_path",
        "size_bytes",
        "overwritten",
    }
    assert created.json()["airfoil_name"] == "custom"
    assert created.json()["relative_path"] is None  # no file exists, no path is invented
    assert again.status_code == 200
    assert conflict.status_code == 409
    assert _row(table, "custom").release_state == "in_work"


def test_the_mcp_upload_helper_commits_its_row(table):
    from app.api.v2.endpoints import airfoils

    with table() as db:
        result = airfoils.upload_airfoil_dat_content(db, "mcpfoil.dat", _dat("m", MH32).decode())
    assert result.airfoil_name == "mcpfoil"
    assert _row(table, "mcpfoil") is not None


def test_an_uploaded_airfoil_is_known_listed_and_readable_without_a_file(
    table, tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient

    from app.api.v2.endpoints import airfoils
    from app.main import create_app

    monkeypatch.setattr(airfoils, "AIRFOILS_DIR", svc.AIRFOILS_DIR)
    with table() as db:
        svc.save_airfoil_dat(db, "custom.dat", _dat("custom", MH32), overwrite=False)
        db.commit()
    with TestClient(create_app()) as client:
        known = client.get("/airfoils/custom/known").json()
        listed = client.get("/airfoils").json()
        stats = client.get("/airfoils/custom/geometry-stats")
    assert known["known"] is True
    assert [a["airfoil_name"] for a in listed["airfoils"]] == ["custom"]
    assert stats.status_code == 200


# --- references are names --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        ("./components/airfoils/mh32.dat", "mh32"),
        ("../components/airfoils/MH32.DAT", "MH32"),
        ("/abs/path/naca23013.5.dat", "naca23013.5"),
        ("naca23013.5", "naca23013.5"),
        ("https://example.org/x/naca0015.dat", "https://example.org/x/naca0015.dat"),
    ],
)
def test_reference_for_storage_gives_the_bare_name(table, reference, expected):
    with table() as db:
        assert svc.reference_for_storage(db, reference) == expected


def test_reference_for_storage_uses_the_spelling_of_the_row(table):
    with table() as db:
        svc.create_airfoil(db, "Clark-Y", MH32, closed=True)
        assert svc.reference_for_storage(db, "./components/airfoils/clark-y.dat") == "Clark-Y"


def test_the_schema_normaliser_returns_names(table):
    from app.converters.model_schema_converters import _normalize_airfoil_reference_for_schema

    with table() as db:
        svc.create_airfoil(db, "mh32", MH32, closed=True)
        db.commit()
    assert _normalize_airfoil_reference_for_schema("./components/airfoils/MH32.dat") == "mh32"
    assert _normalize_airfoil_reference_for_schema("") == ""


def test_the_xsec_model_stores_a_path_form_as_a_name():
    xsec = WingXSecModel(
        xyz_le=[0, 0, 0], chord=0.1, twist=0, airfoil="./components/airfoils/rg15.dat", sort_index=0
    )
    assert xsec.airfoil == "rg15"
    xsec.airfoil = "https://example.org/rg15.dat"
    assert xsec.airfoil == "https://example.org/rg15.dat"


# --- geometry import --------------------------------------------------------------------------


def test_geometry_import_inserts_closed_airfoils_under_content_names(table):
    coords = [[1, 0], [0.5, 0.05], [0, 0], [0.5, -0.05], [1, 0]]
    name = geometry_import_service.inline_airfoil_name(coords)
    assert name.startswith("airfoil-")
    assert not name.endswith(".dat")
    planned = {
        ("main", 0): geometry_import_service._AirfoilFile(
            name, geometry_import_service._float_coordinates(coords)
        ),
        ("main", 1): geometry_import_service._AirfoilFile(
            name, geometry_import_service._float_coordinates(coords)
        ),
    }
    first = geometry_import_service._write_airfoils(planned)
    second = geometry_import_service._write_airfoils(planned)
    row = _row(table, name)
    assert first == [name]
    assert second == []
    assert row.release_state == "closed"
    assert row.coordinates == [[1.0, 0.0], [0.5, 0.05], [0.0, 0.0], [0.5, -0.05], [1.0, 0.0]]


def test_geometry_import_refuses_the_same_name_with_another_contour(table):
    planned = {
        ("main", 0): geometry_import_service._AirfoilFile("airfoil-x", MH32),
    }
    with table() as db:
        svc.create_airfoil(db, "airfoil-x", OTHER, closed=True)
        db.commit()
    with pytest.raises(ConflictError):
        geometry_import_service._write_airfoils(planned)


def test_a_failed_import_removes_the_airfoils_it_inserted(table):
    planned = {("main", 0): geometry_import_service._AirfoilFile("airfoil-y", MH32)}
    created = geometry_import_service._write_airfoils(planned)
    geometry_import_service._remove_airfoils(created)
    assert _row(table, "airfoil-y") is None
    geometry_import_service._remove_airfoils([])


def test_stored_form_of_a_document_uses_names(table):
    coords = [[1, 0], [0.5, 0.05], [0, 0], [0.5, -0.05], [1, 0]]
    document = {"wings": {"main": {"x_secs": [{"airfoil": {"coordinates": coords}}]}}}
    planned = geometry_import_service._planned_airfoils(document)
    stored = geometry_import_service._stored_form(document, planned)
    assert stored["wings"]["main"]["x_secs"][0]["airfoil"] == planned[("main", 0)].name


# --- the OpenVSP importer ----------------------------------------------------------------------


def test_naca4_generation_inserts_a_closed_row_and_returns_its_name(table):
    name = openvsp_airfoil.ensure_naca4_dat(
        name="naca2412", camber=0.02, camber_loc=0.4, thick_chord=0.12
    )
    row = _row(table, "naca2412")
    assert name == "naca2412"
    assert row.release_state == "closed"
    assert len(row.coordinates) == 161


def test_naca4_generation_keeps_an_existing_airfoil_of_that_name(table):
    with table() as db:
        svc.create_airfoil(db, "NACA2412", MH32, closed=True)
        db.commit()
    name = openvsp_airfoil.ensure_naca4_dat(
        name="naca2412", camber=0.02, camber_loc=0.4, thick_chord=0.12
    )
    assert name == "NACA2412"
    assert _row(table, "NACA2412").coordinates == MH32


def test_naca5_generation_inserts_a_closed_row(table):
    name = openvsp_airfoil.ensure_naca5_dat(
        name="naca23012", camber=0.3, camber_loc=0.15, reflex=0.0, thick_chord=0.12
    )
    assert name == "naca23012"
    assert _row(table, "naca23012").release_state == "closed"


def test_naca5_out_of_range_inserts_nothing_and_warns(table):
    from app.converters.openvsp_importer import ImportContext

    ctx = ImportContext()
    name = openvsp_airfoil.ensure_naca5_dat(
        name="naca99999",
        camber=0.3,
        camber_loc=0.9,
        reflex=0.0,
        thick_chord=0.12,
        ctx=ctx,
    )
    assert name == "naca99999"
    assert _row(table, "naca99999") is None
    assert ctx.warnings


def test_a_family_generation_inserts_a_closed_row(table):
    name = openvsp_airfoil.ensure_naca_a_family_dat(
        name="naca65-410", a=1.0, design_cl=0.4, thick_chord=0.10
    )
    assert name == "naca65-410"
    assert _row(table, "naca65-410").release_state == "closed"


def test_imported_contours_dedup_under_a_content_hash_name(table):
    first = openvsp_airfoil.write_imported_airfoil_dat(MH32)
    second = openvsp_airfoil.write_imported_airfoil_dat(MH32)
    assert first == second
    assert first.startswith("vsp_imported_")
    assert _row(table, first).release_state == "closed"


def test_imported_contours_can_be_written_in_the_callers_transaction(table):
    with table() as db:
        name = openvsp_airfoil.write_imported_airfoil_dat(MH32, tag="vsp_morph", db=db)
        db.rollback()
    assert _row(table, name) is None


class _FakeVsp:
    """A VSP stand-in whose ``WriteSeligAirfoil`` writes the contour to the given path."""

    XS_FILE_AIRFOIL = 7

    def __init__(self, coords):
        self._coords = coords
        self.paths = []

    def WriteSeligAirfoil(self, path, _geom, _u):  # noqa: N802
        self.paths.append(path)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("X\n" + "\n".join(f"{x} {y}" for x, y in self._coords) + "\n")


def test_selig_export_goes_through_a_temp_file_and_stores_a_row(table, monkeypatch):
    monkeypatch.setattr(openvsp_airfoil, "foilsurf_u_for_xs", lambda *_a: 0.25)
    vsp = _FakeVsp(MH32)
    name = openvsp_airfoil._export_selig(vsp, "GEOM", object(), 0)
    assert name.startswith("vsp_imported_")
    assert _row(table, name) is not None
    assert not any(p.endswith(".dat") and "components" in p for p in vsp.paths)


def test_selig_export_of_nothing_returns_a_dangling_name_without_a_row(table, monkeypatch):
    monkeypatch.setattr(openvsp_airfoil, "foilsurf_u_for_xs", lambda *_a: None)
    name = openvsp_airfoil._export_selig(_FakeVsp([]), "G-1", object(), 2, tag="vsp_imported_cst")
    assert name == "vsp_imported_cst_G_1_xsec2"
    assert _row(table, name) is None


def test_morph_stores_a_closed_morph_row_and_returns_its_name(table):
    with table() as db:
        svc.create_airfoil(db, "a", MH32, closed=True)
        svc.create_airfoil(db, "b", OTHER, closed=True)
        db.commit()
    name = openvsp_airfoil.morph_airfoils("a", "b", 0.5)
    assert name.startswith("vsp_morph_")
    assert _row(table, name).release_state == "closed"

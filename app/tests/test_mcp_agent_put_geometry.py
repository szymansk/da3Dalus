"""put_geometry and inline airfoils of the agent MCP (gh-1540, format version 4).

The oracle is the round trip: a stored aircraft read with ``get_geometry`` and written back with
``put_geometry`` must read back as the same document apart from its name. Airfoil files live in a
temporary directory; nothing is written into the repository's ``components/airfoils``.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
from pathlib import Path

import jsonschema
import numpy as np
import pytest
from aero_kernel.solvers.asb_airplane import designation_contour
from aero_kernel.validate import is_naca_designation, validate_aircraft
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy.orm import Session

from app import mcp_agent_server
from app.models.aeroplanemodel import (
    AeroplaneModel,
    WingModel,
    WingXSecSpareModel,
    WingXSecTurbulatorModel,
)
from app.models.airfoil import AirfoilModel
from app.models.component_tree import ComponentTreeNodeModel
from app.services import (
    agent_interface_service as svc,
    canon_aeroplane_input,
    airfoil_service,
    fuselage_service,
    geometry_import_service,
    wing_service,
)
from app.tests.conftest import _add_xsec, seed_integration_aeroplane
from app.tests.test_canon_aeroplane_input import add_fuselage

SCHEMA = json.loads(
    (
        Path(__file__).resolve().parents[2] / "docs/geometry-format/airplane-geometry.schema.json"
    ).read_text()
)
TESTFOIL = "./components/airfoils/testfoil.dat"


def naca00xx(thickness: float, points_per_side: int = 25) -> list[list[float]]:
    """A symmetric NACA 4-digit contour in Selig order (upper TE -> LE -> lower TE)."""
    xs = [
        0.5 * (1.0 - math.cos(math.pi * i / (points_per_side - 1))) for i in range(points_per_side)
    ]

    def half(x: float) -> float:
        return (
            5.0
            * thickness
            * (0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4)
        )

    upper = [[x, half(x)] for x in reversed(xs)]
    lower = [[x, -half(x)] for x in xs[1:]]
    return upper + lower


def write_dat(path: Path, coordinates: list[list[float]]) -> None:
    lines = ["testfoil"] + [f"{x!r} {y!r}" for x, y in coordinates]
    path.write_text("\n".join(lines) + "\n")


@pytest.fixture
def airfoils_dir(client_and_db, tmp_path, monkeypatch) -> Path:
    """An airfoil directory of its own: the writer and every reader look only here.

    The working directory moves to ``tmp_path`` because the CAD layer (spar vectors) opens a
    reference such as ``./components/airfoils/x.dat`` relative to it.
    """
    directory = tmp_path / "components" / "airfoils"
    directory.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(airfoil_service, "AIRFOILS_DIR", directory)
    write_dat(directory / "testfoil.dat", naca00xx(0.12))
    return directory


@pytest.fixture
def session(client_and_db) -> Session:
    _, factory = client_and_db
    with factory() as db:
        yield db


@pytest.fixture
def factory(client_and_db, monkeypatch):
    _, factory = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory)
    return factory


def _wing(plane: AeroplaneModel, name: str) -> WingModel:
    return next(w for w in plane.wings if w.name == name)


def rich_plane(session: Session) -> AeroplaneModel:
    """Conventional tail with devices and deflections, a spar with section and material, a
    turbulator, explicit dihedral, file airfoils, a fuselage with contours and a canopy on it."""
    plane = seed_integration_aeroplane(session)
    main = _wing(plane, "main_wing")
    for x_sec in main.x_secs:
        x_sec.airfoil = TESTFOIL
    main.x_secs[0].dihedral = 3.0
    main.x_secs[1].dihedral = 1.5
    root = main.x_secs[0]
    root.detail.trailing_edge_device.deflection_deg = 4.0
    root.detail.spares.append(
        WingXSecSpareModel(
            sort_index=0,
            # values whose mm -> m -> mm trip is not exact with "* 1000" (gh-1540)
            spare_support_dimension_width=6.2,
            spare_support_dimension_height=6.5,
            spare_position_factor=0.25,
            spare_start=1.3,
            spare_mode="standard",
            section={"shape": "tube", "outer_diameter": 6.2, "wall_thickness": 0.9},
            material="CFK tube",
        )
    )
    root.detail.turbulator = WingXSecTurbulatorModel(
        form="zigzag", height_mm=0.4, position_root=0.25, position_tip=0.3, enabled=True
    )
    _wing(plane, "horizontal_tail").x_secs[0].detail.trailing_edge_device.deflection_deg = -2.0
    session.flush()
    wing_service._recompute_spare_vectors(main)  # as every REST spar write does
    session.commit()
    add_fuselage(session, plane.id)
    session.refresh(plane)
    return plane


def v_tail_plane(session: Session) -> AeroplaneModel:
    plane = AeroplaneModel(name="v-tail-plane", total_mass_kg=0.9, xyz_ref=[0.08, 0.0, 0.01])
    session.add(plane)
    session.flush()
    main = WingModel(name="Wing", symmetric=True, aeroplane_id=plane.id, surface_type="main_wing")
    vee = WingModel(name="V", symmetric=True, aeroplane_id=plane.id, surface_type="v_tail")
    session.add_all([main, vee])
    session.flush()
    _add_xsec(session, main, xyz_le=[0, 0, 0], chord=0.18, twist=1.0, airfoil=TESTFOIL,
              sort_index=0, x_sec_type="segment")  # fmt: skip
    _add_xsec(session, main, xyz_le=[0.02, 0.6, 0.03], chord=0.12, twist=0.0, airfoil=TESTFOIL,
              sort_index=1)  # fmt: skip
    _add_xsec(
        session, vee, xyz_le=[0.55, 0.0, 0.0], chord=0.1, twist=0.0, airfoil="naca0009",
        sort_index=0, x_sec_type="segment",
        ted_kwargs={"name": "Ruddervator", "role": "ruddervator", "rel_chord_root": 0.7,
                    "rel_chord_tip": 0.7, "positive_deflection_deg": 20.0,
                    "negative_deflection_deg": 20.0, "deflection_deg": 1.0, "symmetric": True},
    )  # fmt: skip
    _add_xsec(session, vee, xyz_le=[0.6, 0.15, 0.13], chord=0.07, twist=0.0, airfoil="naca0009",
              sort_index=1)  # fmt: skip
    session.commit()
    session.refresh(plane)
    return plane


def run(coro):
    return asyncio.run(coro)


def call(name: str, args: dict | None = None):
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            result = await client.call_tool(name, args or {})
            return result.structured_content or json.loads(result.content[0].text)

    return run(go())


def without_name(document: dict) -> dict:
    return {k: v for k, v in document.items() if k != "name"}


def put(document: dict, name: str) -> dict:
    return call("put_geometry", {"document": {**copy.deepcopy(document), "name": name}})


# --- format version 4 --------------------------------------------------------------------------


def test_format_version_is_8():
    """Format version 7 (gh-1535 step 3) adds the optional structure_mass; the negative hinge
    positions of version 6 (gh-1544), the optional members of version 5 (gh-1535) and the inline
    airfoil of version 4 stay."""
    assert SCHEMA["x-format-version"] == 8
    svc.format_version.cache_clear()
    assert svc.format_version() == 8


def test_a_version_3_document_and_an_inline_airfoil_validate(airfoils_dir, factory, session):
    plane = rich_plane(session)
    reference = call("get_geometry", {"aircraft_id": str(plane.uuid), "airfoils": "reference"})
    jsonschema.validate(reference["geometry"], SCHEMA)  # string airfoils only: a v3 document
    inline = copy.deepcopy(reference["geometry"])
    inline["wings"]["main_wing"]["x_secs"][0]["airfoil"] = {"coordinates": naca00xx(0.1)}
    jsonschema.validate(inline, SCHEMA)


@pytest.mark.parametrize(
    "airfoil",
    [
        {"coordinates": [[1.0, 0.0], [0.0, 0.0]]},
        {"coordinates": [[1.0, 0.0], [0.0, 0.0], [1.0, 0.01]], "name": "x"},
        {"coordinates": [[1.0, 0.0, 0.0], [0.0, 0.0], [1.0, 0.01]]},
    ],
)
def test_the_schema_refuses_a_malformed_inline_airfoil(airfoil):
    document = {
        "name": "x",
        "wings": {
            "w": {
                "name": "w",
                "surface_type": "main_wing",
                "x_secs": [
                    {"xyz_le": [0, 0, 0], "chord": 0.2, "twist": 0, "airfoil": airfoil},
                    {"xyz_le": [0, 1, 0], "chord": 0.2, "twist": 0, "airfoil": "naca0012"},
                ],
            }
        },
    }
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(document, SCHEMA)


# --- get_geometry in both airfoil modes ----------------------------------------------------------


def test_get_geometry_inline_by_default_and_reference_on_request(airfoils_dir, factory, session):
    plane = rich_plane(session)
    args = {"aircraft_id": str(plane.uuid)}
    inline = call("get_geometry", args)
    reference = call("get_geometry", {**args, "airfoils": "reference"})
    for out in (inline, reference):
        jsonschema.validate(out["geometry"], SCHEMA)
        assert out["format_version"] == 8
        assert out["state"]["format_version"] == 8
    root_inline = inline["geometry"]["wings"]["main_wing"]["x_secs"][0]["airfoil"]
    root_reference = reference["geometry"]["wings"]["main_wing"]["x_secs"][0]["airfoil"]
    assert root_inline == {"coordinates": naca00xx(0.12)}
    assert root_reference == "testfoil"
    # the state is the hash of the inline document in both modes
    assert inline["state"]["geometry_sha256"] == reference["state"]["geometry_sha256"]


def test_get_geometry_refuses_an_unknown_airfoil_mode(airfoils_dir, session):
    plane = rich_plane(session)
    with pytest.raises(svc.AgentInterfaceError, match="inline"):
        svc.get_geometry(session, str(plane.uuid), airfoils="embedded")


def test_a_changed_contour_changes_the_state(airfoils_dir, factory, session):
    plane = rich_plane(session)
    args = {"aircraft_id": str(plane.uuid)}
    before = call("get_geometry", args)["state"]["geometry_sha256"]
    write_dat(airfoils_dir / "testfoil.dat", naca00xx(0.10))
    assert call("get_geometry", args)["state"]["geometry_sha256"] != before


# --- the round trip ------------------------------------------------------------------------------


@pytest.mark.parametrize("build", [rich_plane, v_tail_plane])
def test_round_trip_gives_the_same_document_apart_from_the_name(
    airfoils_dir, factory, session, build
):
    plane = build(session)
    original = call("get_geometry", {"aircraft_id": str(plane.uuid)})
    created = put(original["geometry"], "copy")
    assert created["name"] == "copy"
    again = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert without_name(again["geometry"]) == without_name(original["geometry"])
    assert again["state"]["geometry_sha256"] != original["state"]["geometry_sha256"]
    renamed = {**again["geometry"], "name": original["geometry"]["name"]}
    assert svc._state(renamed).geometry_sha256 == original["state"]["geometry_sha256"]
    assert created["state"] == again["state"]


def test_round_trip_covers_the_fields_it_claims(airfoils_dir, factory, session):
    """Guard against a vacuous round trip: the source document really has every feature."""
    document = call("get_geometry", {"aircraft_id": str(rich_plane(session).uuid)})["geometry"]
    root = document["wings"]["main_wing"]["x_secs"][0]
    assert root["spare_list"][0]["section"]["shape"] == "tube"
    assert root["spare_list"][0]["material"] == "CFK tube"
    assert root["trailing_edge_device"]["deflection_deg"] == 4.0
    assert root["turbulator"]["form"] == "zigzag"
    assert root["dihedral"] == 3.0
    assert document["fuselages"]["Haube"]["attached_to"] == "Rumpf"
    assert document["fuselages"]["Haube"]["role"] == "canopy"
    assert document["fuselages"]["Rumpf"]["x_secs"][0]["contour"]
    assert document["xyz_ref"] == [0.15, 0.0, 0.0]
    assert document["total_mass_kg"] == 1.5


def test_spars_arrive_in_metres_and_are_stored_in_millimetres(airfoils_dir, factory, session):
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    spar = document["wings"]["main_wing"]["x_secs"][0]["spare_list"][0]
    assert spar["spare_support_dimension_width"] == pytest.approx(0.0062)
    created = put(document, "copy")
    stored = session.query(WingXSecSpareModel).join(WingXSecSpareModel.detail).all()
    source, copied = sorted(stored, key=lambda s: s.id)
    assert copied.spare_support_dimension_width == source.spare_support_dimension_width == 6.2
    assert copied.spare_start == source.spare_start == 1.3
    assert copied.section == source.section
    assert copied.spare_origin == source.spare_origin
    assert source.spare_origin is not None and source.spare_vector is not None
    assert created["aircraft_id"] != str(plane.uuid)


# --- inline airfoils are stored as content-named files ------------------------------------------


def _main_wing_document(airfoil, name: str = "inline-plane") -> dict:
    return {
        "name": name,
        "total_mass_kg": 1.0,
        "xyz_ref": [0.05, 0.0, 0.0],
        "wings": {
            "Wing": {
                "name": "Wing",
                "surface_type": "main_wing",
                "symmetric": True,
                "x_secs": [
                    {"xyz_le": [0, 0, 0], "chord": 0.2, "twist": 0, "airfoil": airfoil},
                    {"xyz_le": [0, 0.6, 0], "chord": 0.15, "twist": 0, "airfoil": airfoil},
                ],
            }
        },
    }


def _rows(airfoil_table, prefix: str = "airfoil-") -> list[AirfoilModel]:
    with airfoil_table() as db:
        return db.query(AirfoilModel).filter(AirfoilModel.name.like(f"{prefix}%")).all()


def test_inline_airfoils_become_one_content_named_closed_row(
    airfoils_dir, factory, session, airfoil_table
):
    coordinates = naca00xx(0.11)
    created = call("put_geometry", {"document": _main_wing_document({"coordinates": coordinates})})
    expected = geometry_import_service.inline_airfoil_name(coordinates)
    rows = [r for r in _rows(airfoil_table) if r.name == expected]
    assert [p.name for p in airfoils_dir.iterdir()] == ["testfoil.dat"]  # no file is written
    assert expected.startswith("airfoil-") and len(expected) == len("airfoil-") + 12
    assert [r.release_state for r in rows] == ["closed"]
    wing = session.query(WingModel).filter(WingModel.name == "Wing").one()
    assert {x.airfoil for x in wing.x_secs} == {expected}
    reference = call(
        "get_geometry", {"aircraft_id": created["aircraft_id"], "airfoils": "reference"}
    )
    assert reference["geometry"]["wings"]["Wing"]["x_secs"][0]["airfoil"] == expected
    inline = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert inline["geometry"]["wings"]["Wing"]["x_secs"][1]["airfoil"] == {
        "coordinates": coordinates
    }


def test_an_equal_contour_reuses_the_row_and_never_overwrites(airfoils_dir, factory, airfoil_table):
    coordinates = naca00xx(0.11)
    call("put_geometry", {"document": _main_wing_document({"coordinates": coordinates}, "a")})
    expected = geometry_import_service.inline_airfoil_name(coordinates)
    first = [r for r in _rows(airfoil_table) if r.name == expected][0]
    call("put_geometry", {"document": _main_wing_document({"coordinates": coordinates}, "b")})
    second = [r for r in _rows(airfoil_table) if r.name == expected]
    assert len(second) == 1
    assert second[0].id == first.id


def test_compute_works_with_only_the_files_put_geometry_wrote(airfoils_dir, factory, session):
    """The source airfoil file is gone; the copy carries its contour in its own file."""
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    (airfoils_dir / "testfoil.dat").unlink()
    created = put(document, "copy")
    aircraft = canon_aeroplane_input.stored_aircraft_input(
        session, created["aircraft_id"], {"aircraft-mass": 1.5}
    )
    airfoils = [x.airfoil for w in aircraft.airplane.wings.values() for x in w.x_secs]
    assert not any(isinstance(a, str) and a.endswith(".dat") for a in airfoils)
    errors = validate_aircraft(aircraft).errors
    assert [e.code for e in errors] == []


# --- refusals: every violation, nothing written --------------------------------------------------


def _counts(session: Session, airfoils_dir: Path) -> tuple[int, int, int]:
    session.expire_all()
    return (
        session.query(AeroplaneModel).count(),
        session.query(ComponentTreeNodeModel).count(),
        len(list(airfoils_dir.iterdir())),
    )


def _refusal(document: dict) -> str:
    with pytest.raises(ToolError) as info:
        call("put_geometry", {"document": document})
    return str(info.value)


def test_schema_violations_are_all_listed_with_code_and_path(airfoils_dir, factory, session):
    before = _counts(session, airfoils_dir)
    document = _main_wing_document({"coordinates": naca00xx(0.11)})
    section = document["wings"]["Wing"]["x_secs"][0]
    section["chord"] = -0.2
    section["sweep"] = 3.0
    document["wings"]["Wing"]["x_secs"][1]["airfoil"] = {"coordinates": [[1, 0], [0, 0]]}
    message = _refusal(document)
    assert "nothing was written" in message
    assert 'wings["Wing"].x_secs[0].chord' in message
    assert "'sweep' was unexpected" in message
    assert 'wings["Wing"].x_secs[1].airfoil' in message
    assert message.count("\n- ") == 3
    assert _counts(session, airfoils_dir) == before


def test_application_and_kernel_violations_are_refused(airfoils_dir, factory, session):
    before = _counts(session, airfoils_dir)
    document = _main_wing_document("naca0012")
    document["wings"]["Tail"] = copy.deepcopy(document["wings"]["Wing"])
    document["wings"]["Tail"]["name"] = "Tail"  # a second main wing
    message = _refusal(document)
    assert "main_wing" in message
    terminal = _main_wing_document("naca0012", "t")
    terminal["wings"]["Wing"]["x_secs"][1]["x_sec_type"] = "tip"
    message = _refusal(terminal)
    assert "last x-section" in message and 'wings["Wing"]' in message
    assert _counts(session, airfoils_dir) == before


def test_an_unresolvable_airfoil_reference_is_refused(airfoils_dir, factory, session):
    message = _refusal(_main_wing_document("./components/airfoils/nowhere.dat"))
    assert "unresolved_airfoil" in message and "coordinates" in message


def test_a_step_path_and_a_name_mismatch_are_refused(airfoils_dir, factory, session):
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    document["name"] = "copy"
    document["fuselages"]["Rumpf"]["step_path"] = "openvsp/x.step"
    document["wings"]["main_wing"]["name"] = "other"
    message = _refusal(document)
    assert 'fuselages["Rumpf"].step_path' in message and "not_accepted" in message
    assert 'wings["main_wing"].name' in message and "name_mismatch" in message


def test_an_existing_name_is_refused_with_advice(airfoils_dir, factory, session):
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    before = _counts(session, airfoils_dir)
    message = _refusal(document)
    assert "name_taken" in message and "choose another name" in message
    assert _counts(session, airfoils_dir) == before


def test_a_failure_while_writing_leaves_nothing_behind(airfoils_dir, factory, session, monkeypatch):
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    document["wings"]["main_wing"]["x_secs"][0]["airfoil"] = {"coordinates": naca00xx(0.09)}
    before = _counts(session, airfoils_dir)

    def boom(*_a, **_k):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(fuselage_service, "create_fuselage", boom)
    with pytest.raises(ToolError, match="nothing was written"):
        put(document, "copy")
    assert _counts(session, airfoils_dir) == before


# --- the side effects of the REST writes happen here too -----------------------------------------


def test_rest_side_effects_happen(airfoils_dir, factory, session, monkeypatch):
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    calls: dict[str, list] = {"changed": [], "surface": [], "recompute": []}
    from app.services import surface_type_service, tessellation_hooks

    real_check = surface_type_service.check_surface_type_change
    real_recompute = wing_service._recompute_spare_vectors
    monkeypatch.setattr(
        tessellation_hooks, "on_wing_changed", lambda db, a, w: calls["changed"].append(w)
    )
    monkeypatch.setattr(
        surface_type_service,
        "check_surface_type_change",
        lambda plane, name, *a, **k: (
            calls["surface"].append(name) or real_check(plane, name, *a, **k)
        ),
    )
    monkeypatch.setattr(
        wing_service,
        "_recompute_spare_vectors",
        lambda wing: calls["recompute"].append(wing.name) or real_recompute(wing),
    )
    created = put(document, "copy")
    wings = set(document["wings"])
    assert set(calls["changed"]) == wings == set(calls["surface"])
    assert "main_wing" in calls["recompute"]
    new = session.query(AeroplaneModel).filter(AeroplaneModel.name == "copy").one()
    synced = {
        n.synced_from
        for n in session.query(ComponentTreeNodeModel).filter(
            ComponentTreeNodeModel.aeroplane_id == str(new.uuid)
        )
    }
    assert synced == {f"wing:{w}" for w in wings} | {"fuselage:Rumpf", "fuselage:Haube"}
    assert created["aircraft_id"] == str(new.uuid)


def test_xyz_ref_goes_to_its_column_and_mass_to_the_mass_assumption(airfoils_dir, factory, session):
    from app.models.aeroplanemodel import DesignAssumptionModel

    created = call("put_geometry", {"document": _main_wing_document("naca0012")})
    new = session.query(AeroplaneModel).filter(AeroplaneModel.name == "inline-plane").one()
    assert new.xyz_ref == [0.05, 0.0, 0.0]
    assert new.total_mass_kg == 1.0
    mass = (
        session.query(DesignAssumptionModel)
        .filter(
            DesignAssumptionModel.aeroplane_id == new.id,
            DesignAssumptionModel.parameter_name == "mass",
        )
        .one()
    )
    assert mass.estimate_value == 1.0
    assert canon_aeroplane_input.effective_mass_kg(session, new) == 1.0
    assert created["warnings"] is not None


def test_put_geometry_description_names_units_and_the_new_aircraft_rule():
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            return {t.name: t for t in await client.list_tools()}

    tool = run(go())["put_geometry"]
    assert "new aircraft" in tool.description and "metres" in tool.description


def test_a_row_of_that_name_with_another_contour_is_never_overwritten(
    airfoils_dir, factory, session, airfoil_table
):
    coordinates = naca00xx(0.1137)
    name = geometry_import_service.inline_airfoil_name(coordinates)
    with airfoil_table() as db:
        airfoil_service.create_airfoil(db, name, naca00xx(0.08), closed=True)
        db.commit()
    with pytest.raises(ToolError, match="other coordinates"):
        call("put_geometry", {"document": _main_wing_document({"coordinates": coordinates})})
    with airfoil_table() as db:
        stored = db.query(AirfoilModel).filter(AirfoilModel.name == name).one()
        assert stored.coordinates == naca00xx(0.08)
    assert session.query(AeroplaneModel).count() == 0


# --- defects found by the live round trip over the stored fleet (PR #1545) ----------------------


def test_a_device_without_deflection_round_trips_without_one(airfoils_dir, factory, session):
    """Real rows carry deflection_deg NULL; the projected control_surface (deflection 0.0) must
    not fill it on the way back in ('Schleicher ASK-21', 'eHawk')."""
    plane = rich_plane(session)
    _wing(plane, "vertical_tail").x_secs[0].detail.trailing_edge_device.deflection_deg = None
    session.commit()
    original = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    root = original["wings"]["vertical_tail"]["x_secs"][0]
    assert "deflection_deg" not in root["trailing_edge_device"]
    assert root["control_surface"]["deflection"] == 0.0
    created = put(original, "copy")
    again = call("get_geometry", {"aircraft_id": created["aircraft_id"]})["geometry"]
    assert without_name(again) == without_name(original)


def test_given_spar_vector_and_origin_are_stored_as_given(airfoils_dir, factory, session):
    """Stored vectors and origins that a recompute would change come back bit-exact
    ('BRYAN', 'RV-7', 'negatiV', 'eHawk')."""
    plane = rich_plane(session)
    spar = _wing(plane, "main_wing").x_secs[0].detail.spares[0]
    spar.spare_vector = [0.00856, 0.99854, 0.05333]
    spar.spare_origin = [237.863, 1.3, 6.2]  # mm values whose m -> mm trip needs care
    session.commit()
    original = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    created = put(original, "copy")
    again = call("get_geometry", {"aircraft_id": created["aircraft_id"]})["geometry"]
    assert without_name(again) == without_name(original)
    session.expire_all()
    source, copied = sorted(session.query(WingXSecSpareModel).all(), key=lambda s: s.id)
    assert copied.spare_vector == source.spare_vector == [0.00856, 0.99854, 0.05333]
    assert copied.spare_origin == source.spare_origin == [237.863, 1.3, 6.2]


def test_only_a_missing_spar_vector_and_origin_are_derived(airfoils_dir, factory, session):
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    spar = document["wings"]["main_wing"]["x_secs"][0]["spare_list"][0]
    given_vector = [0.0, 1.0, 0.0]
    spar["spare_vector"] = given_vector
    del spar["spare_origin"]
    put(document, "copy")
    session.expire_all()
    source, copied = sorted(session.query(WingXSecSpareModel).all(), key=lambda s: s.id)
    assert copied.spare_vector == given_vector
    assert copied.spare_origin is not None  # derived by the recompute


def test_get_geometry_hides_the_storage_paths_of_imported_bodies(airfoils_dir, factory, session):
    """VSP-imported bodies carry step paths ('bugatti', 'spitfire', ...): never in the document,
    so the document goes back in unchanged."""
    from app.models.aeroplanemodel import FuselageModel

    plane = rich_plane(session)
    body = session.query(FuselageModel).filter(FuselageModel.name == "Rumpf").one()
    body.step_path = "openvsp/abc/rumpf.step"
    body.solid_step_path = "openvsp/abc/rumpf_solid.step"
    session.commit()
    args = {"aircraft_id": str(plane.uuid)}
    for mode in ("inline", "reference"):
        out = call("get_geometry", {**args, "airfoils": mode})
        assert not {"step_path", "solid_step_path"} & set(out["geometry"]["fuselages"]["Rumpf"])
        assert "openvsp" not in json.dumps(out)
    original = call("get_geometry", args)["geometry"]
    created = put(original, "copy")
    again = call("get_geometry", {"aircraft_id": created["aircraft_id"]})["geometry"]
    assert without_name(again) == without_name(original)


def test_a_database_failure_is_answered_without_sql(airfoils_dir, factory, session, monkeypatch):
    """'MILES_MAGISTER': a locked database reached the agent as raw SQL."""
    from sqlalchemy.exc import OperationalError

    from app.core.exceptions import InternalError

    before = _counts(session, airfoils_dir)
    for error in (
        OperationalError("INSERT INTO aeroplanes (name) VALUES (?)", {}, Exception("locked")),
        InternalError(message="Database error: (sqlite3.OperationalError) database is locked "
                      "[SQL: INSERT INTO aeroplanes ...]"),
    ):  # fmt: skip

        def boom(*_a, _error=error, **_k):
            raise _error

        monkeypatch.setattr(geometry_import_service.aeroplane_service, "create_aeroplane", boom)
        message = _refusal(_main_wing_document("naca0012"))
        assert "nothing was written" in message and "again" in message
        for leak in ("INSERT", "SQL", "sqlite", "aeroplanes", "locked"):
            assert leak not in message
    assert _counts(session, airfoils_dir) == before


# --- NACA designations in inline mode (gh-1555) ----------------------------------------------------

TAIL = "V"  # v_tail_plane: the tail carries naca0009, the main wing a file


def _airfoils(document: dict, wing: str) -> list:
    return [x_sec["airfoil"] for x_sec in document["wings"][wing]["x_secs"]]


def test_the_contour_of_a_designation_is_aerosandbox_own_open_trailing_edge_399_points():
    contour = designation_contour("naca0012")
    assert contour is not None
    assert len(contour) == 399
    assert contour[0] == [1.0, pytest.approx(0.00126)]
    assert contour[-1][0] == 1.0 and contour[-1][1] == -contour[0][1]
    assert contour[0][0] >= contour[1][0]  # Selig order: trailing edge first
    assert min(x for x, _ in contour) == 0.0


@pytest.mark.parametrize("name", ["naca0000", "naca12", "naca23012", "e168", "./a.dat", ""])
def test_a_string_the_kernel_does_not_accept_has_no_contour(name):
    assert designation_contour(name) is None
    assert not is_naca_designation(name)


def test_get_geometry_inline_gives_the_kernels_coordinates_for_a_designation(
    airfoils_dir, factory, session, airfoils_not_in_table
):
    airfoils_not_in_table("naca0009")
    plane = v_tail_plane(session)
    out = call("get_geometry", {"aircraft_id": str(plane.uuid)})
    tail = _airfoils(out["geometry"], TAIL)
    expected = designation_contour("naca0009")
    assert tail == [{"coordinates": expected}, {"coordinates": expected}]
    assert len(tail[0]["coordinates"]) == 399
    wing = _airfoils(out["geometry"], "Wing")
    assert [a["coordinates"] for a in wing] == [wing[0]["coordinates"]] * 2
    assert len(wing[0]["coordinates"]) == 25 * 2 - 1  # the file's contour, unchanged


def test_reference_mode_keeps_the_designation_and_the_file_reference(
    airfoils_dir, factory, session, airfoils_not_in_table
):
    airfoils_not_in_table("naca0009")
    plane = v_tail_plane(session)
    out = call("get_geometry", {"aircraft_id": str(plane.uuid), "airfoils": "reference"})
    assert _airfoils(out["geometry"], TAIL) == ["naca0009", "naca0009"]
    assert _airfoils(out["geometry"], "Wing") == ["testfoil"] * 2


def test_the_state_is_the_hash_of_the_inline_document_in_both_modes(airfoils_dir, factory, session):
    args = {"aircraft_id": str(v_tail_plane(session).uuid)}
    inline = call("get_geometry", args)
    reference = call("get_geometry", {**args, "airfoils": "reference"})
    assert inline["state"]["geometry_sha256"] == reference["state"]["geometry_sha256"]


def test_the_inline_document_validates_against_the_published_schema(airfoils_dir, factory, session):
    out = call("get_geometry", {"aircraft_id": str(v_tail_plane(session).uuid)})
    jsonschema.validate(out["geometry"], SCHEMA)


def test_round_trip_keeps_document_and_hash_and_stores_a_named_row_not_the_designation(
    airfoils_dir, factory, session
):
    plane = v_tail_plane(session)
    original = call("get_geometry", {"aircraft_id": str(plane.uuid)})
    created = put(original["geometry"], "copy")
    again = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert without_name(again["geometry"]) == without_name(original["geometry"])
    renamed = {**again["geometry"], "name": original["geometry"]["name"]}
    assert svc._state(renamed).geometry_sha256 == original["state"]["geometry_sha256"]
    # the designation is lost in the copy: reference mode names the content-named airfoil
    reference = call(
        "get_geometry", {"aircraft_id": created["aircraft_id"], "airfoils": "reference"}
    )
    stored = _airfoils(reference["geometry"], TAIL)
    assert all(a.startswith("airfoil-") for a in stored)


def test_the_kernel_input_of_original_and_copy_carries_equal_coordinates(
    airfoils_dir, factory, session, airfoils_not_in_table
):
    airfoils_not_in_table("naca0009")
    plane = v_tail_plane(session)
    original = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    created = put(original, "copy")
    copy_plane = session.query(AeroplaneModel).filter_by(name="copy").one()
    assert str(copy_plane.uuid) == created["aircraft_id"]
    # the original keeps the designation for the kernel (it resolves it itself); the copy carries
    # the file with the same contour: both reach the solver as the same points
    kernel_original = canon_aeroplane_input.geometry_document(plane, session)
    kernel_copy = canon_aeroplane_input.geometry_document(copy_plane, session)
    assert kernel_original["wings"][TAIL]["x_secs"][0]["airfoil"] == "naca0009"
    contour = kernel_copy["wings"][TAIL]["x_secs"][0]["airfoil"]["coordinates"]
    assert np.array_equal(np.array(contour), np.array(designation_contour("naca0009")))


def test_a_string_that_is_neither_airfoil_nor_designation_is_an_error_naming_it(
    airfoils_dir, factory, session
):
    plane = v_tail_plane(session)
    plane.wings[1].x_secs[0].airfoil = "fantasy99"
    session.commit()
    # gh-1583: no document carries a name where the coordinates belong. The state hash is made
    # over the inline document, so the reference mode is refused as well.
    for mode in ("inline", "reference"):
        with pytest.raises(ToolError, match="fantasy99"):
            call("get_geometry", {"aircraft_id": str(plane.uuid), "airfoils": mode})


def test_put_geometry_still_refuses_a_string_that_is_neither_file_nor_designation(
    airfoils_dir, factory, session
):
    original = call("get_geometry", {"aircraft_id": str(v_tail_plane(session).uuid)})["geometry"]
    document = copy.deepcopy(original)
    document["name"] = "bad"
    document["wings"][TAIL]["x_secs"][0]["airfoil"] = "fantasy99"
    with pytest.raises(ToolError, match="unresolved_airfoil"):
        call("put_geometry", {"document": document})


def test_inline_airfoil_without_designations_leaves_the_name(airfoils_dir, airfoils_not_in_table):
    airfoils_not_in_table("naca0012")
    assert canon_aeroplane_input.inline_airfoil("naca0012") == "naca0012"
    inlined = canon_aeroplane_input.inline_airfoil("naca0012", designations=True)
    assert inlined == {"coordinates": designation_contour("naca0012")}

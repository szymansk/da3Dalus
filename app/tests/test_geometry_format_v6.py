"""Geometry format version 6: a hinge ahead of the leading edge (gh-1544).

``trailing_edge_device.rel_chord_root`` / ``rel_chord_tip`` may be negative: the section is all
control surface and turns about an axis ``|value|`` chords ahead of its leading edge. The oracle is
the round trip of the agent MCP: a document written with ``put_geometry`` reads back with
``get_geometry`` with the same values; below -5 it is refused at the field.
"""

from __future__ import annotations

import copy
from pathlib import Path

import jsonschema
import pytest
from fastmcp.exceptions import ToolError

from app import mcp_agent_server
from app.schemas.aeroplaneschema import AsbWingSchema
from app.services import create_wing_configuration, geometry_import_service
from app.services.cad_service import hinge_ahead_as_full_chord
from app.tests.test_mcp_agent_put_geometry import (
    SCHEMA,
    call,
    naca00xx,
    put,
    rich_plane,
    without_name,
    write_dat,
)


@pytest.fixture
def airfoils_dir(client_and_db, tmp_path, monkeypatch) -> Path:
    """An airfoil directory of its own, as in test_mcp_agent_put_geometry."""
    directory = tmp_path / "components" / "airfoils"
    directory.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(geometry_import_service, "AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_airfoil_map", None)
    write_dat(directory / "testfoil.dat", naca00xx(0.12))
    return directory


@pytest.fixture
def session(client_and_db):
    _, factory_ = client_and_db
    with factory_() as db:
        yield db


@pytest.fixture
def factory(client_and_db, monkeypatch):
    _, factory_ = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory_)
    return factory_


def with_rudder_ahead(document: dict, root: float, tip: float) -> dict:
    """The document with the hinge of its vertical tail's device set to ``root`` / ``tip``."""
    changed = copy.deepcopy(document)
    for wing in changed["wings"].values():
        if wing.get("surface_type") != "vertical_tail":
            continue
        for x_sec in wing["x_secs"]:
            device = x_sec.get("trailing_edge_device")
            if device is not None:
                device["rel_chord_root"] = root
                device["rel_chord_tip"] = tip
                if x_sec.get("control_surface") is not None:
                    # the aerodynamic projection: the whole chord deflects, hinge point 0
                    x_sec["control_surface"]["hinge_point"] = max(root, 0.0)
                return changed
    msg = "the test aircraft has no device on its vertical tail"
    raise AssertionError(msg)


def stored_document(session) -> dict:
    plane = rich_plane(session)
    return call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]


def test_a_negative_hinge_validates_against_the_version_6_schema(airfoils_dir, factory, session):
    document = with_rudder_ahead(stored_document(session), -0.74, -0.31)
    jsonschema.validate(document, SCHEMA)
    too_far = with_rudder_ahead(document, -5.5, -0.31)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(too_far, SCHEMA)


def test_a_hinge_ahead_of_the_leading_edge_round_trips(airfoils_dir, factory, session):
    document = with_rudder_ahead(stored_document(session), -0.74, -0.31)
    created = put(document, "ahead")
    out = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert out["format_version"] == 7  # the current version; gh-1535 step 3 added structure_mass
    geometry = out["geometry"]
    jsonschema.validate(geometry, SCHEMA)
    assert without_name(geometry) == without_name(document)
    copied = put(geometry, "ahead copy")
    again = call("get_geometry", {"aircraft_id": copied["aircraft_id"]})
    assert without_name(again["geometry"]) == without_name(geometry)


def test_a_hinge_more_than_five_chords_ahead_is_refused_at_its_field(
    airfoils_dir, factory, session
):
    document = with_rudder_ahead(stored_document(session), -6.0, -0.31)
    with pytest.raises(ToolError) as raised:
        put(document, "too far")
    message = str(raised.value)
    assert "rel_chord_root" in message
    assert "-6" in message


def test_the_cad_build_takes_a_hinge_ahead_as_the_full_chord_case_0():
    """cad_designer (read-only) knows hinge positions on the chord only: a negative value builds as 0
    does, the section that is all control surface; a value on the chord is not touched."""
    wing = AsbWingSchema.model_validate(
        {
            "name": "Fin",
            "surface_type": "vertical_tail",
            "symmetric": False,
            "x_secs": [
                {
                    "xyz_le": [0.0, 0.0, 0.0],
                    "chord": 0.12,
                    "twist": 0.0,
                    "airfoil": "naca0009",
                    "trailing_edge_device": {
                        "name": "rudder",
                        "role": "rudder",
                        "rel_chord_root": -0.5,
                        "rel_chord_tip": 0.3,
                    },
                },
                {"xyz_le": [0.02, 0.0, 0.12], "chord": 0.1, "twist": 0.0, "airfoil": "naca0009"},
            ],
        }
    )
    built = hinge_ahead_as_full_chord(wing)
    device = built.x_secs[0].trailing_edge_device
    assert device is not None
    assert (device.rel_chord_root, device.rel_chord_tip) == (0.0, 0.3)
    stored = wing.x_secs[0].trailing_edge_device
    assert stored is not None
    assert stored.rel_chord_root == -0.5  # the input is not changed
    plain = hinge_ahead_as_full_chord(AsbWingSchema.model_validate(wing.model_dump()))
    assert plain.x_secs[1] == wing.x_secs[1]

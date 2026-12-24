"""Geometry format version 7: the airframe masses, ``structure_mass`` (gh-1535, step 3).

``structure_mass`` lists the mass and centre of gravity of each assembly of the airframe (a whole
wing, a fuselage body, optionally a control surface of a wing on its own), as the construction
tool computes or the user weighs them. The oracle is again the round trip of the agent MCP: a
document written with ``put_geometry`` reads back with ``get_geometry`` unchanged apart from its
name, and the state hash covers the new member.
"""

from __future__ import annotations

import copy
from pathlib import Path

import jsonschema
import pytest
from sqlalchemy.orm import Session

from app import mcp_agent_server
from app.models.aeroplanemodel import AeroplaneModel
from app.services import aeroplane_clone_service
from app.services import agent_interface_service as svc
from app.services import create_wing_configuration, geometry_import_service
from app.tests.test_mcp_agent_put_geometry import (
    SCHEMA,
    _counts,
    _refusal,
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
def session(client_and_db) -> Session:
    _, factory_ = client_and_db
    with factory_() as db:
        yield db


@pytest.fixture
def factory(client_and_db, monkeypatch):
    _, factory_ = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory_)
    return factory_


def structure_mass() -> list[dict]:
    """One entry per wing and body of the rich plane, and the main wing's aileron on its own."""
    return [
        {
            "attached_to": "main_wing",
            "mass_kg": 0.312,
            "cg_m": [0.402, 0.0, 0.031],
            "status": "proposed",
            "source": "balsa-konstruktion",
        },
        {
            "attached_to": "main_wing",
            "device": "aileron",
            "mass_kg": 0.018,
            "cg_m": [0.47, 0.0, 0.02],
            "status": "proposed",
            "source": "balsa-konstruktion",
        },
        {
            "attached_to": "horizontal_tail",
            "mass_kg": 0.041,
            "cg_m": [1.012, 0.0, 0.01],
            "status": "measured",
            "source": "user",
        },
        {
            "attached_to": "Rumpf",
            "mass_kg": 0.24,
            "cg_m": [0.455, 0.0, 0.005],
            "status": "measured",
            "source": "user",
        },
    ]


def v7_document(session: Session, name: str = "v7") -> dict:
    """The rich plane's document with airframe masses added."""
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    return {**document, "structure_mass": structure_mass(), "name": name}


def _schema_errors(document: dict) -> list[str]:
    validator = jsonschema.Draft202012Validator(SCHEMA)
    return [
        "/".join(str(p) for p in e.absolute_path) + ": " + e.message
        for e in validator.iter_errors(document)
    ]


def _with_entry(**fields) -> dict:
    entry = {
        "attached_to": "w",
        "mass_kg": 0.1,
        "cg_m": [0.1, 0.0, 0.0],
        "status": "proposed",
        "source": "user",
        **fields,
    }
    return {"name": "doc", "structure_mass": [entry]}


# --- the schema ----------------------------------------------------------------------------------


def test_format_version_is_7():
    assert SCHEMA["x-format-version"] == 7
    svc.format_version.cache_clear()
    assert svc.format_version() == 7


def test_a_document_with_structure_mass_validates(airfoils_dir, factory, session):
    jsonschema.validate(v7_document(session), SCHEMA)


def test_a_version_6_document_stays_valid(airfoils_dir, factory, session):
    document = v7_document(session)
    del document["structure_mass"]
    jsonschema.validate(document, SCHEMA)


def test_a_minimal_entry_validates():
    assert _schema_errors(_with_entry()) == []


@pytest.mark.parametrize("missing", ["attached_to", "mass_kg", "cg_m", "status", "source"])
def test_every_required_field_is_required(missing):
    document = _with_entry()
    del document["structure_mass"][0][missing]
    assert any(f"'{missing}' is a required property" in e for e in _schema_errors(document))


@pytest.mark.parametrize(
    "fields",
    [
        {"mass_kg": 0.0},  # > 0
        {"mass_kg": -0.1},
        {"cg_m": [0.1, 0.0]},
        {"status": "fixed"},  # proposed | measured only
        {"source": "somebody"},
        {"device": "spoiler"},  # not a trailing-edge device role
        {"attached_to": ""},
        {"position_m": [0.1, 0.0, 0.0]},  # unknown field
    ],
)
def test_the_schema_refuses_a_malformed_entry(fields):
    assert _schema_errors(_with_entry(**fields))


# --- put_geometry: rule checks beyond the schema -------------------------------------------------


def test_rule_violations_are_all_listed_and_nothing_is_written(airfoils_dir, factory, session):
    document = v7_document(session)
    entries = document["structure_mass"]
    entries.append(copy.deepcopy(entries[0]))  # [4]: second entry for (main_wing, None)
    entries.append({**copy.deepcopy(entries[2]), "attached_to": "Nowhere"})  # [5]
    entries.append({**copy.deepcopy(entries[3]), "device": "rudder"})  # [6]: device on a body
    entries.append({**copy.deepcopy(entries[1]), "device": "rudder"})  # [7]: no rudder there
    before = _counts(session, airfoils_dir)
    message = _refusal(document)
    assert "[duplicate_structure_mass] structure_mass[4]" in message
    assert "[unknown_attachment] structure_mass[5].attached_to" in message
    assert "[device_on_fuselage] structure_mass[6].device" in message
    assert "[unknown_device] structure_mass[7].device" in message
    assert message.count("\n- ") == 4
    assert _counts(session, airfoils_dir) == before


def test_one_entry_per_wing_and_one_per_device_is_not_a_duplicate(airfoils_dir, factory, session):
    created = put(v7_document(session), "ok")
    assert created["aircraft_id"]


# --- storage, get_geometry and the round trip ----------------------------------------------------


def test_structure_mass_is_stored_per_aeroplane_as_given(airfoils_dir, factory, session):
    document = v7_document(session)
    call("put_geometry", {"document": document})
    session.expire_all()
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v7").one()
    assert plane.structure_mass == structure_mass()


def test_get_geometry_gives_back_what_was_put(airfoils_dir, factory, session):
    document = v7_document(session)
    created = call("put_geometry", {"document": document})
    out = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert out["format_version"] == 7
    jsonschema.validate(out["geometry"], SCHEMA)
    assert out["geometry"]["structure_mass"] == structure_mass()
    assert without_name(out["geometry"]) == without_name(document)


def test_round_trip_and_hash_of_a_version_7_aircraft(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v7_document(session)})
    original = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    copied = put(original["geometry"], "copy")
    again = call("get_geometry", {"aircraft_id": copied["aircraft_id"]})
    assert without_name(again["geometry"]) == without_name(original["geometry"])
    renamed = {**again["geometry"], "name": original["geometry"]["name"]}
    assert svc._state(renamed).geometry_sha256 == original["state"]["geometry_sha256"]


def test_the_state_hash_covers_structure_mass(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v7_document(session)})
    args = {"aircraft_id": created["aircraft_id"]}
    before = call("get_geometry", args)["state"]["geometry_sha256"]
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v7").one()
    changed = structure_mass()
    changed[0]["mass_kg"] = 0.3
    plane.structure_mass = changed
    session.commit()
    assert call("get_geometry", args)["state"]["geometry_sha256"] != before


def test_a_document_without_structure_mass_has_none(airfoils_dir, factory, session):
    document = v7_document(session)
    del document["structure_mass"]
    created = put(document, "plain")
    geometry = call("get_geometry", {"aircraft_id": created["aircraft_id"]})["geometry"]
    assert "structure_mass" not in geometry
    session.expire_all()
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "plain").one()
    assert plane.structure_mass is None


# --- cloning -------------------------------------------------------------------------------------


def test_cloning_carries_structure_mass(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v7_document(session)})
    source = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v7").one()
    clone = aeroplane_clone_service.clone_aeroplane_subgraph(
        session, source, immutable=False, branch_id=None, predecessor_id=None, root_id=None
    )
    session.commit()
    assert clone.structure_mass == source.structure_mass
    assert clone.structure_mass is not source.structure_mass
    cloned = call("get_geometry", {"aircraft_id": str(clone.uuid)})["geometry"]
    original = call("get_geometry", {"aircraft_id": created["aircraft_id"]})["geometry"]
    assert cloned["structure_mass"] == original["structure_mass"]


# --- the guide -----------------------------------------------------------------------------------


def test_the_guide_describes_version_7_and_structure_mass():
    text = svc.FORMAT_GUIDE.read_text(encoding="utf-8")
    assert "**Format version 7**" in text
    assert "### 10.7 Airframe masses (format version 7)" in text
    assert "duplicate_structure_mass" in text
    assert "device_on_fuselage" in text

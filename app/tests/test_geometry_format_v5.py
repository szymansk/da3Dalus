"""Geometry format version 5: installations, materials, design requirements (gh-1535, gh-1543).

Step 1 of three: the format, the storage (the component tree is the one store of positions,
ADR 0022) and the round trip through the agent MCP. The oracle is again the round trip: a stored
aircraft read with ``get_geometry`` and written back with ``put_geometry`` reads back as the same
document apart from its name.
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import jsonschema
import pytest
from fastmcp.exceptions import ToolError
from sqlalchemy.orm import Session

from app.converters.exact_units import scale_exact
from app.models.aeroplanemodel import AeroplaneModel
from app.models.component import ComponentModel
from app.models.component_tree import ComponentTreeNodeModel
from app.models.component_type import ComponentTypeModel
from app.services import aeroplane_clone_service
from app.services import agent_interface_service as svc
from app.services import installation_frame
from app import mcp_agent_server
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


TABLE = {
    "blocks": [
        {"rpm": 8000.0, "j": [0.0, 0.2, 0.4], "ct": [0.11, 0.09, 0.06], "cp": [0.05, 0.05, 0.04]},
        {"rpm": 10000.0, "j": [0.0, 0.3], "ct": [0.12, 0.08], "cp": [0.051, 0.047]},
    ]
}


def v5_parts() -> dict:
    """Every new part of format version 5, as a writer would send it."""
    return {
        "installations": [
            {
                "name": "battery",
                "kind": "battery",
                "part": "LiPo 3S 2200",
                "quantity": 1,
                "mass_kg": 0.185,
                "size_m": [0.105, 0.034, 0.024],
                "source": "da3dalus",
                "specs": {
                    "capacity_mah": 2200,
                    "cells": 3,
                    "c_rate": 30,
                    "chemistry": "lipo",
                    "lead_exit": "rear",
                },
            },
            {
                "name": "motor",
                "kind": "motor",
                "part": "A20-34 S EVO",
                "quantity": 1,
                "mass_kg": 0.052,
                "size_m": [0.035, 0.028, 0.028],
                "position_m": [0.02, 0.0, 0.0],
                "rotation_deg": [0.0, -2.0, -1.5],
                "placement": {"status": "fixed", "source": "plan"},
                "source": "plan",
                "attached_to": "Rumpf",
                "specs": {
                    "kv_rpm_per_volt": 1500,
                    "max_power_w": 180,
                    "io_no_load_a": 0.9,
                    "rm_ohm": 0.12,
                    "efficiency_pct": 82.5,
                },
            },
            {
                "name": "propeller",
                "kind": "propeller",
                "part": "APC 8x6E",
                "quantity": 1,
                "mass_kg": 0.012,
                "position_m": [-0.005, 0.0, 0.0],
                "rotation_deg": [0.0, -2.0, -1.5],
                "placement": {"status": "fixed", "source": "plan"},
                "source": "plan",
                "attached_to": "Rumpf",
                "specs": {
                    "diameter_in": 8.0,
                    "pitch_in": 6.0,
                    "blades": 2,
                    "table": copy.deepcopy(TABLE),
                },
            },
            {
                "name": "aileron_servo",
                "kind": "servo",
                "part": "AN-12",
                "quantity": 2,
                "mass_kg": 0.012,
                "size_m": [0.023, 0.012, 0.024],
                "position_m": [0.1237, 0.3, 0.004],
                "rotation_deg": [0.0, 0.0, 90.0],
                "placement": {"status": "proposed", "source": "balsa-konstruktion"},
                "source": "plan",
                "attached_to": "main_wing",
                "drives": {"wing": "main_wing", "role": "aileron"},
                "specs": {"torque_kg_cm": 2.2, "servo_length": 23.0, "connector": "jr"},
            },
            {
                "name": "ballast",
                "kind": "ballast",
                "quantity": 1,
                "mass_kg": 0.02,
                "position_m": [0.0, 0.0, 0.0],
                "rotation_deg": [0.0, 0.0, 0.0],
                "placement": {"status": "measured", "source": "user"},
                "source": "user",
                "attached_to": "Rumpf",
            },
        ],
        "materials": {"CFK tube": {"bending_strength_pa": 6.0e8, "source": "Datasheet X, tab. 2"}},
        "design_requirements": {
            "loads": {
                "load_factor_positive": 6.0,
                "load_factor_negative": -3.0,
                "design_speed_m_s": 30.0,
                "source": "user",
            },
            "cg_target": {"x_forward_m": 0.3557, "x_aft_m": 0.3842, "source": "da3dalus"},
        },
    }


def v5_document(session: Session, name: str = "v5") -> dict:
    """The rich plane's document with every version 5 part added."""
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    return {**document, **v5_parts(), "name": name}


def _nodes(session: Session, aircraft_id: str) -> list[ComponentTreeNodeModel]:
    session.expire_all()
    return (
        session.query(ComponentTreeNodeModel)
        .filter(
            ComponentTreeNodeModel.aeroplane_id == aircraft_id,
            ComponentTreeNodeModel.selection_source.is_not(None),
        )
        .order_by(ComponentTreeNodeModel.id)
        .all()
    )


# --- the rotation convention ---------------------------------------------------------------------


def test_downthrust_and_right_thrust_give_the_agreed_thrust_direction():
    """2 deg downthrust, 1.5 deg right thrust: rotation_deg [0, -2.0, -1.5] (da3Dalus-plugins#23)."""
    direction = installation_frame.thrust_direction([0.0, -2.0, -1.5])
    assert [round(c, 5) for c in direction] == [-0.99905, 0.02616, -0.03490]
    assert direction[1] > 0 and direction[2] < 0  # right (+y) and down (-z)


def test_the_announced_wrong_sign_points_up_and_left():
    direction = installation_frame.thrust_direction([0.0, 2.0, 1.5])
    assert [round(c, 5) for c in direction] == [-0.99905, -0.02616, 0.03490]


def test_rotation_order_is_x_then_y_then_z_about_fixed_axes():
    """R = Rz Ry Rx: rotating the x axis 90 deg about y then 90 deg about z ends on z."""
    rotation = installation_frame.rotation_matrix([0.0, 90.0, 90.0])
    x_axis = [row[0] for row in rotation]
    assert [round(c, 12) + 0.0 for c in x_axis] == [0.0, 0.0, -1.0]
    rotation = installation_frame.rotation_matrix([90.0, 0.0, 0.0])
    assert [round(rotation[i][1], 12) + 0.0 for i in range(3)] == [0.0, 0.0, 1.0]  # y -> z


def test_zero_rotation_is_the_identity_and_thrust_points_forward():
    assert installation_frame.thrust_direction([0, 0, 0]) == (-1.0, 0.0, 0.0)


# --- exact unit shifts ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [0.185, 0.1237, 0.0062, 6.0e8, 12345678.9, 0.3557, 1e-05, 0.0])
def test_a_decimal_shift_and_back_is_exact(value):
    for power in (3, -3, 6, -6):
        assert scale_exact(scale_exact(value, power), -power) == value


def test_a_decimal_shift_is_the_decimal_value():
    assert scale_exact(0.1237, 3) == 123.7
    assert scale_exact(6.0e8, -6) == 600.0
    assert scale_exact(0.0062, 3) == 6.2  # 0.0062 * 1000 is 6.200000000000001


# --- the schema ----------------------------------------------------------------------------------


def test_format_version_is_7_and_a_version_4_document_stays_valid(airfoils_dir, factory, session):
    # gh-1544 widened the hinge positions (6), gh-1535 step 3 added structure_mass (7)
    assert SCHEMA["x-format-version"] == 7
    svc.format_version.cache_clear()
    assert svc.format_version() == 7
    plane = rich_plane(session)
    reference = call("get_geometry", {"aircraft_id": str(plane.uuid), "airfoils": "reference"})
    assert not {"installations", "materials", "design_requirements"} & set(reference["geometry"])
    jsonschema.validate(reference["geometry"], SCHEMA)


def test_a_document_with_every_version_5_part_validates(airfoils_dir, factory, session):
    jsonschema.validate(v5_document(session), SCHEMA)


def _schema_errors(document: dict) -> list[str]:
    validator = jsonschema.Draft202012Validator(SCHEMA)
    return [
        "/".join(str(p) for p in e.absolute_path) + ": " + e.message
        for e in validator.iter_errors(document)
    ]


def _with_installation(**fields) -> dict:
    entry = {"name": "x", "kind": "battery", "source": "user", **fields}
    return {"name": "doc", "installations": [entry]}


@pytest.mark.parametrize(
    "fields",
    [
        {"position_m": [0.1, 0, 0]},  # placement missing
        {"placement": {"status": "fixed", "source": "plan"}},  # position missing
        {"source": "somebody"},
        {"kind": "receiver", "specs": {"channels": 6}},  # receiver carries no specs
        {"kind": "battery", "specs": {"capacity": 2200}},  # unknown spec field
        {"kind": "battery", "specs": {"lead_exit": "side"}},
        {"kind": "motor", "drives": {"wing": "w", "role": "rudder"}},  # drives only for servo
        {"kind": "servo", "drives": {"wing": "w"}},
        {"placement": {"status": "moved", "source": "plan"}, "position_m": [0, 0, 0]},
        {"quantity": 0},
        {"size_m": [0.1, -0.01, 0.02]},
        {"kind": "propeller", "specs": {"table": {"blocks": [{"rpm": 1, "j": [0], "ct": [0]}]}}},
    ],
)
def test_the_schema_refuses_a_malformed_installation(fields):
    document = _with_installation(**fields)
    if "source" not in fields:
        document["installations"][0]["source"] = "user"
    assert _schema_errors(document)


def test_a_missing_source_is_refused():
    document = {"name": "doc", "installations": [{"name": "x", "kind": "battery"}]}
    assert any("'source' is a required property" in e for e in _schema_errors(document))


@pytest.mark.parametrize(
    "requirements",
    [
        {"loads": {"load_factor_positive": -1.0}},
        {"loads": {"load_factor_negative": 2.0}},
        {"loads": {"design_speed": 30.0}},
        {"cg_target": {"x_forward_m": 0.3}},
        {"other": {}},
    ],
)
def test_the_schema_refuses_malformed_design_requirements(requirements):
    assert _schema_errors({"name": "doc", "design_requirements": requirements})


def test_the_schema_refuses_a_material_without_strength():
    assert _schema_errors({"name": "doc", "materials": {"Kiefer": {"source": "DIN"}}})


def test_installation_specs_of_esc_and_servo_are_the_app_component_type_fields():
    """The spec fields of esc and servo are those the application's component types define."""
    from app.services.component_type_service import DEFAULT_SEED_TYPES

    by_name = {t["name"]: {p["name"] for p in t["schema"]} for t in DEFAULT_SEED_TYPES}
    assert set(SCHEMA["$defs"]["EscSpecs"]["properties"]) == by_name["esc"]
    assert set(SCHEMA["$defs"]["ServoSpecs"]["properties"]) == by_name["servo"]


# --- put_geometry: rule checks beyond the schema -------------------------------------------------


def test_rule_violations_are_all_listed_and_nothing_is_written(airfoils_dir, factory, session):
    document = v5_document(session)
    installations = document["installations"]
    installations[1]["name"] = "battery"  # duplicate
    installations[2]["attached_to"] = "Nowhere"
    installations[3]["drives"] = {"wing": "no_wing", "role": "aileron"}
    installations[2]["specs"]["table"]["blocks"][0]["cp"] = [0.05]
    document["design_requirements"]["cg_target"] = {"x_forward_m": 0.4, "x_aft_m": 0.3}
    document["materials"]["Unused"] = {"bending_strength_pa": 1.0e8}
    before = _counts(session, airfoils_dir)
    components_before = session.query(ComponentModel).count()
    message = _refusal(document)
    assert "[duplicate_name] installations[1].name" in message
    assert "[unknown_attachment] installations[2].attached_to" in message
    assert "[unknown_wing] installations[3].drives.wing" in message
    assert "[table_length_mismatch] installations[2].specs.table.blocks[0]" in message
    assert "[cg_target_order] design_requirements.cg_target" in message
    assert '[material_unused] materials["Unused"]' in message
    assert message.count("\n- ") == 6
    assert _counts(session, airfoils_dir) == before
    assert session.query(ComponentModel).count() == components_before


def test_a_material_of_that_name_with_another_strength_is_refused(airfoils_dir, factory, session):
    session.add(
        ComponentModel(
            name="CFK tube",
            component_type="material",
            specs={"bending_strength_mpa": 500.0, "bending_strength_source": "Datasheet X, tab. 2"},
        )
    )
    session.commit()
    message = _refusal(v5_document(session))
    assert '[material_conflict] materials["CFK tube"]' in message
    stored = session.query(ComponentModel).filter(ComponentModel.name == "CFK tube").one()
    assert stored.specs["bending_strength_mpa"] == 500.0


# --- storage -------------------------------------------------------------------------------------


def test_installations_are_cots_nodes_of_the_component_tree(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v5_document(session)})
    nodes = _nodes(session, created["aircraft_id"])
    assert [n.name for n in nodes] == ["battery", "motor", "propeller", "aileron_servo", "ballast"]
    assert {n.node_type for n in nodes} == {"cots"}
    battery, motor, propeller, servo, ballast = nodes
    # unplaced: no placement, and the position columns are left at their default
    assert battery.placement_status is None and battery.placement_source is None
    assert battery.selection_source == "da3dalus"
    assert battery.parent_id is None
    # placed: mm and degrees in the aeroplane frame, parent is the synced group
    assert (motor.pos_x, motor.pos_y, motor.pos_z) == (20.0, 0.0, 0.0)
    assert (motor.rot_x, motor.rot_y, motor.rot_z) == (0.0, -2.0, -1.5)
    assert (servo.pos_x, servo.placement_status, servo.placement_source) == (
        123.7,
        "proposed",
        "balsa-konstruktion",
    )
    assert (servo.drives_wing, servo.drives_role, servo.quantity) == ("main_wing", "aileron", 2)
    assert ballast.placement_status == "measured"  # placed at 0, 0, 0 and still placed
    parents = {
        n.id: n.synced_from
        for n in session.query(ComponentTreeNodeModel).filter(
            ComponentTreeNodeModel.id.in_([motor.parent_id, servo.parent_id])
        )
    }
    assert parents[motor.parent_id] == "fuselage:Rumpf"
    assert parents[servo.parent_id] == "wing:main_wing"


def test_parts_are_library_components_in_millimetres_and_grams(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v5_document(session)})
    battery, motor, propeller, servo, ballast = _nodes(session, created["aircraft_id"])
    part = session.get(ComponentModel, battery.component_id)
    assert (part.name, part.component_type, part.mass_g) == ("LiPo 3S 2200", "battery", 185.0)
    assert (part.bbox_x_mm, part.bbox_y_mm, part.bbox_z_mm) == (105.0, 34.0, 24.0)
    assert part.specs["lead_exit"] == "rear" and part.specs["capacity_mah"] == 2200
    assert session.get(ComponentModel, motor.component_id).component_type == "brushless_motor"
    assert session.get(ComponentModel, propeller.component_id).specs["table"] == TABLE
    unnamed = session.get(ComponentModel, ballast.component_id)
    assert (unnamed.name, unnamed.component_type, unnamed.specs) == ("ballast", "ballast", {})


def test_an_equal_part_is_reused_and_a_different_one_never_overwritten(
    airfoils_dir, factory, session
):
    document = v5_document(session)
    first = call("put_geometry", {"document": document})
    battery_id = _nodes(session, first["aircraft_id"])[0].component_id
    count = session.query(ComponentModel).count()
    second = call("put_geometry", {"document": {**document, "name": "v5-b"}})
    assert _nodes(session, second["aircraft_id"])[0].component_id == battery_id
    assert session.query(ComponentModel).count() == count  # every part reused
    changed = copy.deepcopy(document)
    changed["name"] = "v5-c"
    changed["installations"][0]["specs"]["capacity_mah"] = 2600
    third = call("put_geometry", {"document": changed})
    new_id = _nodes(session, third["aircraft_id"])[0].component_id
    assert new_id != battery_id
    assert session.get(ComponentModel, battery_id).specs["capacity_mah"] == 2200
    assert session.get(ComponentModel, new_id).name == "LiPo 3S 2200"


def test_a_material_goes_to_the_library_in_mpa(airfoils_dir, factory, session):
    call("put_geometry", {"document": v5_document(session)})
    material = (
        session.query(ComponentModel)
        .filter(ComponentModel.component_type == "material", ComponentModel.name == "CFK tube")
        .one()
    )
    assert material.specs == {
        "bending_strength_mpa": 600.0,
        "bending_strength_source": "Datasheet X, tab. 2",
    }


def test_an_equal_material_of_the_instance_is_reused(airfoils_dir, factory, session):
    document = v5_document(session)
    call("put_geometry", {"document": document})
    call("put_geometry", {"document": {**document, "name": "v5-b"}})
    assert session.query(ComponentModel).filter(ComponentModel.name == "CFK tube").count() == 1


def test_design_requirements_are_stored_per_aeroplane(airfoils_dir, factory, session):
    document = v5_document(session)
    call("put_geometry", {"document": document})
    session.expire_all()
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v5").one()
    assert plane.design_requirements == document["design_requirements"]


def test_landing_gear_and_ballast_are_seeded_component_types(client_and_db):
    _, factory_ = client_and_db
    with factory_() as db:
        names = {
            r.name: r.deletable
            for r in db.query(ComponentTypeModel).filter(
                ComponentTypeModel.name.in_(["landing_gear", "ballast"])
            )
        }
    assert names == {"landing_gear": False, "ballast": False}


# --- get_geometry and the round trip -------------------------------------------------------------


def test_get_geometry_gives_back_what_was_put(airfoils_dir, factory, session):
    document = v5_document(session)
    created = call("put_geometry", {"document": document})
    out = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert out["format_version"] == 7 and out["state"]["format_version"] == 7
    geometry = out["geometry"]
    jsonschema.validate(geometry, SCHEMA)
    expected = v5_parts()
    expected["installations"][4]["part"] = "ballast"  # the documented naming of an unnamed part
    for key in ("installations", "materials", "design_requirements"):
        assert geometry[key] == expected[key], key
    assert without_name(geometry) == without_name({**document, **expected})


def test_round_trip_of_a_version_5_aircraft(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v5_document(session)})
    original = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    copied = put(original["geometry"], "copy")
    again = call("get_geometry", {"aircraft_id": copied["aircraft_id"]})
    assert without_name(again["geometry"]) == without_name(original["geometry"])
    renamed = {**again["geometry"], "name": original["geometry"]["name"]}
    assert svc._state(renamed).geometry_sha256 == original["state"]["geometry_sha256"]
    assert copied["state"] == again["state"]


def test_the_state_hash_covers_installations_and_requirements(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v5_document(session)})
    args = {"aircraft_id": created["aircraft_id"]}
    before = call("get_geometry", args)["state"]["geometry_sha256"]
    node = _nodes(session, created["aircraft_id"])[0]
    node.placement_status, node.placement_source = "proposed", "balsa-konstruktion"
    node.pos_x = 215.0
    session.commit()
    after_placement = call("get_geometry", args)["state"]["geometry_sha256"]
    assert after_placement != before
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v5").one()
    plane.design_requirements = {"loads": {"load_factor_positive": 8.0}}
    session.commit()
    assert call("get_geometry", args)["state"]["geometry_sha256"] != after_placement


def test_placed_battery_reads_back_with_its_placement(airfoils_dir, factory, session):
    """The unplaced da3Dalus battery, once placed by the plugin, keeps both sources."""
    document = v5_document(session)
    document["installations"][0] |= {
        "position_m": [0.215, 0.0, 0.012],
        "placement": {"status": "proposed", "source": "balsa-konstruktion"},
        "attached_to": "Rumpf",
    }
    created = call("put_geometry", {"document": document})
    battery = call("get_geometry", {"aircraft_id": created["aircraft_id"]})["geometry"][
        "installations"
    ][0]
    assert battery["source"] == "da3dalus"
    assert battery["placement"] == {"status": "proposed", "source": "balsa-konstruktion"}
    assert battery["position_m"] == [0.215, 0.0, 0.012]
    assert battery["rotation_deg"] == [0.0, 0.0, 0.0]


def test_synced_ted_servo_nodes_are_not_installations(airfoils_dir, factory, session):
    """The wing servo lives in its trailing-edge device; its synced tree node is not exported."""
    plane = rich_plane(session)
    session.add(
        ComponentTreeNodeModel(
            aeroplane_id=str(plane.uuid),
            node_type="cots",
            name="TED servo",
            synced_from="servo:main_wing:0",
        )
    )
    session.add(ComponentTreeNodeModel(aeroplane_id=str(plane.uuid), node_type="cots", name="ui"))
    session.commit()
    geometry = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    assert "installations" not in geometry


def test_a_material_the_instance_does_not_know_by_strength_is_not_emitted(
    airfoils_dir, factory, session
):
    """The rich plane's spar names 'CFK tube'; an instance material without a published strength
    or no such material gives no `materials` entry."""
    plane = rich_plane(session)
    session.add(ComponentModel(name="CFK tube", component_type="material", specs={}))
    session.commit()
    geometry = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    assert "materials" not in geometry


def test_a_material_the_instance_knows_is_emitted_in_pa(airfoils_dir, factory, session):
    plane = rich_plane(session)
    session.add(
        ComponentModel(
            name="CFK tube",
            component_type="material",
            specs={
                "density_kg_m3": 1600.0,
                "bending_strength_mpa": 1234.5678,
                "bending_strength_basis": "mean",
                "bending_strength_source": "Handbook p. 3",
            },
        )
    )
    session.commit()
    geometry = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    assert geometry["materials"] == {
        "CFK tube": {"bending_strength_pa": 1234567800.0, "source": "Handbook p. 3 [mean]"}
    }
    copied = put(geometry, "copy")  # the instance's own material is reused, not refused
    assert copied["aircraft_id"]


# --- cloning -------------------------------------------------------------------------------------


def test_cloning_carries_installations_and_design_requirements(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v5_document(session)})
    source = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v5").one()
    clone = aeroplane_clone_service.clone_aeroplane_subgraph(
        session, source, immutable=False, branch_id=None, predecessor_id=None, root_id=None
    )
    session.commit()
    assert clone.design_requirements == source.design_requirements

    def fields(nodes):
        return [
            (
                n.name,
                n.selection_source,
                n.placement_status,
                n.placement_source,
                n.drives_wing,
                n.drives_role,
                n.pos_x,
            )
            for n in nodes
        ]

    assert fields(_nodes(session, str(clone.uuid))) == fields(
        _nodes(session, created["aircraft_id"])
    )
    original = call("get_geometry", {"aircraft_id": created["aircraft_id"]})["geometry"]
    cloned = call("get_geometry", {"aircraft_id": str(clone.uuid)})["geometry"]
    # the version 5 members; the rest of the document is the clone's own matter (the rib
    # dihedral is not cloned today: bug #1549)
    for key in ("installations", "materials", "design_requirements"):
        assert cloned[key] == original[key], key


# --- the guide -----------------------------------------------------------------------------------


def test_the_guide_states_the_frame_and_the_worked_rotation_example():
    text = svc.FORMAT_GUIDE.read_text(encoding="utf-8")
    assert "format version 5" in text
    assert "R = Rz·Ry·Rx" in text
    assert "rot_y = −downthrust" in text and "rot_z = −right thrust" in text
    assert "[0, -2.0, -1.5]" in text
    assert "(−0.99905, +0.02616, −0.03490)" in text


def test_the_thrust_example_in_the_schema_is_the_corrected_one():
    description = SCHEMA["$defs"]["Installation"]["properties"]["rotation_deg"]["description"]
    assert "[0, -2.0, -1.5]" in description
    assert math.isclose(
        installation_frame.thrust_direction([0, -2.0, -1.5])[1],
        math.cos(math.radians(2.0)) * math.sin(math.radians(1.5)),
    )


def test_the_document_is_json(airfoils_dir, factory, session):
    """Guard: the v5 parts survive the MCP JSON transport unchanged."""
    document = v5_document(session)
    assert json.loads(json.dumps(document)) == document


def test_a_put_without_version_5_parts_writes_no_installation(airfoils_dir, factory, session):
    plane = rich_plane(session)
    document = call("get_geometry", {"aircraft_id": str(plane.uuid)})["geometry"]
    created = put(document, "copy")
    assert _nodes(session, created["aircraft_id"]) == []
    with pytest.raises(ToolError):
        put(document, "copy")  # the name rule still applies

"""Geometry format version 5, step 2: the kernel reads what step 1 stored (gh-1535, gh-1543).

The fitted motor, battery and propeller of a stored aeroplane become the kernel's components
(contract ``schema_version`` 3), the spar materials of an imported document reach the spar
capacity, and what the kernel cannot express is left out with a declared warning (ADR 0020).
"""

from __future__ import annotations

import asyncio
import copy
from pathlib import Path

import pytest
from aero_kernel.components import Material
from aero_kernel.errors import ErrorCategory, FormulaError, KernelError
from aero_kernel.schema import DefaultUsed, QuantityResult, QuantityStatus
from aero_kernel.spar_capacity import BendingCapacity, bending_capacity
from sqlalchemy.orm import Session

from app import mcp_agent_server
from app.models.aeroplanemodel import AeroplaneModel
from app.models.component import ComponentModel
from app.models.component_tree import ComponentTreeNodeModel
from app.models.prop_polar import PropellerPolarModel, PropellerPolarSampleModel
from app.schemas.canon import CanonAeroplaneRef, CanonComputeRequest
from app.services import canon_aeroplane_input, canon_design_load_check, canon_service
from app.services import create_wing_configuration, geometry_import_service
from app.tests.test_geometry_format_v5 import TABLE, v5_document
from app.tests.test_mcp_agent_put_geometry import call, naca00xx, write_dat
from app.tests.test_mcp_agent_slice3 import Kernel, _ok


@pytest.fixture
def airfoils_dir(client_and_db, tmp_path, monkeypatch) -> Path:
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


def _put(document: dict) -> str:
    return call("put_geometry", {"document": document})["aircraft_id"]


def _kind(document: dict, kind: str) -> dict:
    return next(e for e in document["installations"] if e["kind"] == kind)


def _stored(session: Session, aircraft_id: str) -> canon_aeroplane_input.StoredAircraft:
    session.expire_all()
    return canon_aeroplane_input.stored_aircraft(session, aircraft_id, {})


def _codes(stored: canon_aeroplane_input.StoredAircraft) -> list[str]:
    return [w.code for w in stored.warnings]


def _add_polar(session: Session, name: str, diameter_in: float, model_ref: str | None = None):
    polar = PropellerPolarModel(
        manufacturer="APC", name=name, model_ref=model_ref, diameter_in=diameter_in, pitch_in=6.0
    )
    session.add(polar)
    session.flush()
    # written out of order: the table must come back by rpm, then by J
    for rpm, j, ct, cp in [
        (9000, 0.3, 0.07, 0.045),
        (6000, 0.2, 0.09, 0.049),
        (6000, 0.0, 0.11, 0.05),
        (9000, 0.0, 0.12, 0.052),
    ]:
        session.add(PropellerPolarSampleModel(propeller_id=polar.id, rpm=rpm, J=j, Ct=ct, Cp=cp))
    session.commit()
    return polar


POLAR_TABLE = {
    "blocks": [
        {"rpm": 6000.0, "j": [0.0, 0.2], "ct": [0.11, 0.09], "cp": [0.05, 0.049]},
        {"rpm": 9000.0, "j": [0.0, 0.3], "ct": [0.12, 0.07], "cp": [0.052, 0.045]},
    ]
}


def _without_table(document: dict, part: str = "APC 8x6E") -> dict:
    changed = copy.deepcopy(document)
    propeller = _kind(changed, "propeller")
    propeller["part"] = part
    del propeller["specs"]["table"]
    return changed


# --- the powertrain: installation -> components, field by field ----------------------------------


def test_motor_battery_and_propeller_reach_the_kernel_name_for_name(airfoils_dir, factory, session):
    components = _stored(session, _put(v5_document(session))).aircraft.components
    assert components.motor.model_dump() == {
        "kv_rpm_per_volt": 1500.0,
        "max_power_w": 180.0,
        "io_no_load_a": 0.9,
        "rm_ohm": 0.12,
        "efficiency_pct": 82.5,
    }
    # mass_g is the installation's mass; lead_exit is no field of the contract
    assert components.battery.model_dump() == {
        "capacity_mah": 2200.0,
        "cells": 3.0,
        "mass_g": 185.0,
        "c_rate": 30.0,
        "cell_voltage_v": None,
        "chemistry": "lipo",
    }
    # pitch_in and blades are no fields of the contract; the document's table is pushed
    assert components.propeller.diameter_in == 8.0
    assert components.propeller.table.model_dump(mode="json") == TABLE
    assert components.materials["CFK tube"].bending_strength_pa == 6.0e8


def test_a_document_table_is_pushed_without_a_warning(airfoils_dir, factory, session):
    assert _codes(_stored(session, _put(v5_document(session)))) == []


def test_an_aeroplane_without_installations_gets_only_its_materials(airfoils_dir, factory, session):
    document = v5_document(session)
    del document["installations"]
    stored = _stored(session, _put(document))
    components = stored.aircraft.components
    assert (components.motor, components.battery, components.propeller) == (None, None, None)
    assert list(components.materials) == ["CFK tube"]
    assert stored.warnings == []


def test_a_part_without_a_battery_installation_pushes_no_battery(airfoils_dir, factory, session):
    document = v5_document(session)
    document["installations"] = [e for e in document["installations"] if e["kind"] != "battery"]
    stored = _stored(session, _put(document))
    assert stored.aircraft.components.battery is None
    assert stored.aircraft.components.motor is not None
    assert stored.warnings == []


def test_design_loads_are_not_injected_as_input_values(airfoils_dir, factory, session):
    """load-factor and flight-speed are shared with level-flight and cruise quantities."""
    values = _stored(session, _put(v5_document(session))).aircraft.values
    assert "load-factor" not in values and "flight-speed" not in values


# --- what the kernel cannot express --------------------------------------------------------------


def test_two_motors_push_no_motor_and_say_so(airfoils_dir, factory, session):
    document = v5_document(session)
    second = copy.deepcopy(_kind(document, "motor"))
    second["name"] = "motor_right"
    document["installations"].append(second)
    stored = _stored(session, _put(document))
    assert stored.aircraft.components.motor is None
    assert stored.aircraft.components.battery is not None  # the others are still pushed
    (warning,) = stored.warnings
    assert (warning.code, warning.severity) == ("powertrain_part_not_expressible", "warning")
    assert warning.context["installations"] == ["motor", "motor_right"]
    assert "'motor'" not in warning.message and "motor, motor_right" in warning.message
    assert "missing_input" in warning.message


def test_a_battery_with_quantity_two_is_not_pushed(airfoils_dir, factory, session):
    document = v5_document(session)
    _kind(document, "battery")["quantity"] = 2
    stored = _stored(session, _put(document))
    assert stored.aircraft.components.battery is None
    (warning,) = stored.warnings
    assert warning.code == "powertrain_part_not_expressible"
    assert "'battery' with quantity 2" in warning.message


def test_a_motor_without_kv_is_not_pushed_and_the_field_is_named(airfoils_dir, factory, session):
    document = v5_document(session)
    del _kind(document, "motor")["specs"]["kv_rpm_per_volt"]
    stored = _stored(session, _put(document))
    assert stored.aircraft.components.motor is None
    (warning,) = stored.warnings
    assert warning.code == "powertrain_part_incomplete"
    assert "kv_rpm_per_volt" in warning.message and "'Example Motor 2826'" in warning.message


# --- the propeller table from the library --------------------------------------------------------


def test_a_propeller_without_table_takes_the_polar_named_exactly_like_it(
    airfoils_dir, factory, session
):
    _add_polar(session, "APC 8x6E", 8.0)
    _add_polar(session, "APC 8x6", 8.0)  # a similar name is no match
    stored = _stored(session, _put(_without_table(v5_document(session))))
    assert stored.aircraft.components.propeller.table.model_dump(mode="json") == POLAR_TABLE
    (notice,) = stored.warnings
    assert (notice.code, notice.severity) == ("propeller_table_from_library", "notice")
    assert "name 'APC 8x6E'" in notice.message


def test_the_model_ref_link_of_the_library_component_finds_the_polar(
    airfoils_dir, factory, session
):
    _add_polar(session, "APC 8x6E (catalogue)", 8.0, model_ref="apc/8x6e")
    aircraft_id = _put(_without_table(v5_document(session)))
    node = (
        session.query(ComponentTreeNodeModel)
        .filter(
            ComponentTreeNodeModel.aeroplane_id == aircraft_id,
            ComponentTreeNodeModel.name == "propeller",
        )
        .one()
    )
    session.get(ComponentModel, node.component_id).model_ref = "apc/8x6e"
    session.commit()
    stored = _stored(session, aircraft_id)
    assert stored.aircraft.components.propeller.table.model_dump(mode="json") == POLAR_TABLE
    assert "model_ref 'apc/8x6e'" in stored.warnings[0].message


def test_a_polar_of_another_diameter_is_not_used(airfoils_dir, factory, session):
    _add_polar(session, "APC 8x6E", 9.0)
    stored = _stored(session, _put(_without_table(v5_document(session))))
    assert stored.aircraft.components.propeller.table is None
    (warning,) = stored.warnings
    assert warning.code == "propeller_table_diameter_mismatch"


def test_no_table_anywhere_pushes_the_propeller_without_one(airfoils_dir, factory, session):
    stored = _stored(session, _put(_without_table(v5_document(session), part="Plan prop 8x4")))
    propeller = stored.aircraft.components.propeller
    assert (propeller.diameter_in, propeller.table) == (8.0, None)
    (warning,) = stored.warnings
    assert (warning.code, warning.severity) == ("propeller_table_not_found", "warning")


def test_the_kernel_answers_missing_input_for_a_table_less_propeller(
    airfoils_dir, factory, session
):
    """The kernel's own answer, no stub: with motor and battery complete, the propeller table is
    the one input missing, and the kernel names components.propeller.table."""
    from aero_kernel import compute
    from aero_kernel.schema import ComputeRequest

    document = _without_table(v5_document(session), part="Plan prop 8x4")
    _kind(document, "battery")["specs"]["cell_voltage_v"] = 3.7
    aircraft_id = _put(document)
    session.expire_all()
    aircraft = canon_aeroplane_input.stored_aircraft_input(
        session, aircraft_id, {"aircraft-mass": 1.2}
    )
    request = ComputeRequest(quantities=("static-thrust-to-weight",))
    (quantity,) = asyncio.run(compute(aircraft, request)).quantities
    assert quantity.status.value == "error"
    assert quantity.error.code == "missing_input"
    assert quantity.error.message == (
        "propeller-table-lookup needs `components.propeller.table`, which the pushed components "
        "do not carry."
    )


# --- materials -----------------------------------------------------------------------------------


def test_an_imported_material_gives_the_spar_its_strength(airfoils_dir, factory, session):
    """The instance's library lacks 'CFK tube'; the document brings it, the capacity has it."""
    assert not session.query(ComponentModel).filter(ComponentModel.name == "CFK tube").count()
    aircraft = _stored(session, _put(v5_document(session))).aircraft
    wing = aircraft.airplane.wings["main_wing"]
    capacity = bending_capacity(wing, 0.01, aircraft.components.materials)
    assert isinstance(capacity, BendingCapacity) and capacity.moment_nm > 0
    # M_cap = W * strength: the document's strength is the one used
    doubled = {"CFK tube": Material(name="CFK tube", bending_strength_pa=1.2e9)}
    assert bending_capacity(wing, 0.01, doubled).moment_nm == pytest.approx(2 * capacity.moment_nm)


def test_an_unknown_material_is_declared_by_the_spar_capacity(airfoils_dir, factory, session):
    """No material in the document and none in the library: nothing is substituted, and the
    kernel declares spar_material_unknown naming the material and the spar."""
    document = v5_document(session)
    del document["materials"]
    aircraft = _stored(session, _put(document)).aircraft
    assert aircraft.components.materials == {}
    with pytest.raises(FormulaError) as caught:
        bending_capacity(aircraft.airplane.wings["main_wing"], 0.01, aircraft.components.materials)
    assert caught.value.code == "spar_material_unknown"
    assert "'CFK tube'" in caught.value.message and "main_wing" in caught.value.message


# --- the answers ---------------------------------------------------------------------------------


def test_compute_hands_the_parts_to_the_kernel_and_returns_values(
    airfoils_dir, factory, session, monkeypatch
):
    aircraft_id = _put(v5_document(session))
    kernel = Kernel([_ok("max-level-speed"), _ok("motor-torque")])
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    out = call(
        "compute",
        {"aircraft_id": aircraft_id, "quantities": ["max-level-speed", "motor-torque"]},
    )
    assert [(q["slug"], q["status"], q["value"]) for q in out["quantities"]] == [
        ("max-level-speed", "ok", 1.0),
        ("motor-torque", "ok", 1.0),
    ]
    assert out["warnings"] == []
    components = kernel.seen[0][0].components
    assert components.schema_version == 3
    assert components.motor.kv_rpm_per_volt == 1500.0
    assert components.motor.rm_ohm == 0.12
    assert components.motor.io_no_load_a == 0.9
    assert components.motor.max_power_w == 180.0
    assert components.motor.efficiency_pct == 82.5
    assert components.battery.capacity_mah == 2200.0
    assert components.battery.cells == 3.0
    assert components.battery.c_rate == 30.0
    assert components.battery.chemistry == "lipo"
    assert components.battery.mass_g == 185.0
    assert components.propeller.diameter_in == 8.0
    assert components.propeller.table.model_dump(mode="json") == TABLE
    assert set(components.materials) == {"CFK tube"}


def test_compute_declares_a_part_left_out(airfoils_dir, factory, session, monkeypatch):
    document = v5_document(session)
    _kind(document, "motor")["quantity"] = 2
    aircraft_id = _put(document)
    monkeypatch.setattr(canon_service, "KERNEL", Kernel([_ok("motor-torque")]))
    out = call("compute", {"aircraft_id": aircraft_id, "quantities": ["motor-torque"]})
    (warning,) = out["warnings"]
    assert warning["code"] == "warning:powertrain_part_not_expressible"
    assert "'motor' with quantity 2" in warning["message"]


def test_the_expert_view_response_carries_the_input_warnings(
    airfoils_dir, factory, session, monkeypatch
):
    document = v5_document(session)
    _kind(document, "battery")["quantity"] = 3
    _put(document)
    session.expire_all()
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v5").one()
    monkeypatch.setattr(canon_service, "KERNEL", Kernel([_ok("battery-mass")]))
    request = CanonComputeRequest(
        aircraft=CanonAeroplaneRef(aeroplane=plane.uuid), quantities=["battery-mass"]
    )
    response = asyncio.run(canon_service.compute_canon(request, session))
    assert [w.code for w in response.input_warnings] == ["powertrain_part_not_expressible"]


# --- the design load case: declared, never injected (gh-1543, option C) --------------------------

LOAD_FACTOR_DEFAULT = DefaultUsed(slug="load-factor", value=1.0, unit="1", source="definition")


def _compute(aircraft_id: str, slugs: list[str], values: dict, kernel: Kernel, monkeypatch):
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    return call("compute", {"aircraft_id": aircraft_id, "quantities": slugs, "values": values})


def test_the_load_quantities_are_the_outputs_of_the_two_load_formulas():
    quantities = canon_design_load_check.load_quantities()
    assert {"spanwise-bending-moment", "spanwise-shear-force", "hinge-moment"} <= quantities
    assert not {"motor-torque", "sink-rate", "lift-coefficient"} & quantities


def test_a_load_at_the_default_load_factor_gets_the_design_case_notice(
    airfoils_dir, factory, session, monkeypatch
):
    aircraft_id = _put(v5_document(session))
    kernel = Kernel([_ok("spanwise-bending-moment")], defaults=[LOAD_FACTOR_DEFAULT])
    out = _compute(
        aircraft_id, ["spanwise-bending-moment"], {"flight-speed": 30.0}, kernel, monkeypatch
    )
    assert "load-factor" not in kernel.seen[0][0].values  # nothing injected
    (notice,) = out["warnings"]
    assert notice["code"] == "notice:design_load_case_not_used"
    assert notice["message"] == (
        "spanwise-bending-moment computed at load-factor = 1.0 (canon_default), not at the "
        "aircraft's design load case (design_requirements.loads: load_factor_positive 6.0, "
        'design_speed_m_s 30.0). For the design case pass values {"load-factor": 6.0, '
        '"flight-speed": 30.0}.'
    )


def test_a_caller_speed_other_than_the_design_speed_is_named(
    airfoils_dir, factory, session, monkeypatch
):
    aircraft_id = _put(v5_document(session))
    kernel = Kernel([_ok("hinge-moment")])
    out = _compute(
        aircraft_id,
        ["hinge-moment"],
        {"flight-speed": 15.0, "load-factor": 6.0},
        kernel,
        monkeypatch,
    )
    (notice,) = out["warnings"]
    assert "hinge-moment computed at flight-speed = 15.0 (caller)" in notice["message"]
    assert "load-factor =" not in notice["message"]


def test_no_notice_when_the_caller_passes_the_design_case(
    airfoils_dir, factory, session, monkeypatch
):
    aircraft_id = _put(v5_document(session))
    kernel = Kernel([_ok("spanwise-bending-moment"), _ok("hinge-moment")])
    out = _compute(
        aircraft_id,
        ["spanwise-bending-moment", "hinge-moment"],
        {"load-factor": 6.0, "flight-speed": 30.0},
        kernel,
        monkeypatch,
    )
    assert out["warnings"] == []


def test_only_the_requirement_fields_that_are_set_are_compared(
    airfoils_dir, factory, session, monkeypatch
):
    document = v5_document(session)
    del document["design_requirements"]["loads"]["load_factor_positive"]
    aircraft_id = _put(document)
    kernel = Kernel([_ok("spanwise-bending-moment")], defaults=[LOAD_FACTOR_DEFAULT])
    out = _compute(
        aircraft_id, ["spanwise-bending-moment"], {"flight-speed": 30.0}, kernel, monkeypatch
    )
    assert out["warnings"] == []


def test_motor_torque_does_not_trigger_the_notice(airfoils_dir, factory, session, monkeypatch):
    aircraft_id = _put(v5_document(session))
    out = _compute(
        aircraft_id,
        ["motor-torque"],
        {"flight-speed": 15.0},
        Kernel([_ok("motor-torque")]),
        monkeypatch,
    )
    assert out["warnings"] == []


def _missing_speed(slug: str) -> QuantityResult:
    return QuantityResult(
        slug=slug,
        status=QuantityStatus.ERROR,
        error=KernelError(
            code="missing_input",
            category=ErrorCategory.INVALID_INPUT,
            message=f"`{slug}` needs `flight-speed`, which was not supplied.",
            hint="Supply `flight-speed` in `values`.",
            detail={"inputs": ["flight-speed"]},
        ),
    )


def test_a_load_missing_the_speed_names_the_design_case_in_the_hint(
    airfoils_dir, factory, session, monkeypatch
):
    aircraft_id = _put(v5_document(session))
    kernel = Kernel([_missing_speed("spanwise-bending-moment"), _missing_speed("motor-torque")])
    out = _compute(
        aircraft_id, ["spanwise-bending-moment", "motor-torque"], {}, kernel, monkeypatch
    )
    load, torque = (q["error"] for q in out["quantities"])
    assert (
        load["message"] == "`spanwise-bending-moment` needs `flight-speed`, which was not supplied."
    )
    assert load["hint"] == (
        "Supply `flight-speed` in `values`. The aircraft's design load case "
        '(design_requirements.loads) is values {"load-factor": 6.0, "flight-speed": 30.0}.'
    )
    assert torque["hint"] == "Supply `flight-speed` in `values`."  # not a load quantity


def test_the_expert_view_response_declares_the_design_case(
    airfoils_dir, factory, session, monkeypatch
):
    _put(v5_document(session))
    session.expire_all()
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v5").one()
    kernel = Kernel([_ok("spanwise-shear-force")], defaults=[LOAD_FACTOR_DEFAULT])
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    request = CanonComputeRequest(
        aircraft=CanonAeroplaneRef(aeroplane=plane.uuid),
        quantities=["spanwise-shear-force"],
        values={"flight-speed": 30.0},
    )
    response = asyncio.run(canon_service.compute_canon(request, session))
    (notice,) = response.input_warnings
    assert (notice.code, notice.severity) == ("design_load_case_not_used", "notice")
    assert notice.context["design_case_values"] == {"load-factor": 6.0, "flight-speed": 30.0}

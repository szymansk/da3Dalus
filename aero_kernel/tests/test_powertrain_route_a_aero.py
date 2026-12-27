"""Route A of the drive train through ``compute()`` with real AeroBuildup (aero tier, gh-1575 slice 1).

Two real drive trains from the maintainer's component library, each value as the library holds it
(nothing padded):

- **(b) a motor that publishes only a limit**: Spektrum Avian 4250-800Kv (``kv_rpm_per_volt`` 800,
  ``max_power_w`` 1000; Spektrum Avian Spec Chart 326912.1, 2022; no ``R_m``, no ``I_0``, no
  efficiency) with the library's Generic LiPo 4S 5000 30C (480 g, 3.7 V per cell) and the APC 13x8E
  (APC's PER3 table) on the Avistar Elite. Route A runs with the canon's efficiency default 0.75.
- **(a) BRYAN's recommended drive train** (plan sheet 1): Pichler Pulsar Micro 1510 2000 KV (the
  library holds ``max_power_w`` 45 from the Pichler page; no ``R_m``, ``I_0``, current or efficiency),
  APC 6x4E, 2S 450 mAh LiPo (the library holds capacity, cells, chemistry and 30 g; **no cell
  voltage**). Slice 3 of #1575: the pack takes the cell voltage of its chemistry from the canon
  (LiPo 3.7 V, SkyRC 2024), declared by the ``catalogue_default_used`` notice.

The values are regression goldens (recorded 2026-12-25 on this branch), not a validation.
"""

from typing import Any

import pytest
from aero_kernel.build import shipped_build
from aero_kernel.components import Components
from aero_kernel.engine import evaluate
from aero_kernel.reference_fleet import FleetMember, aircraft_input
from aero_kernel.schema import AircraftInput, ComputeResult, QuantityResult, QuantityStatus
from aero_kernel.tests.components_builders import apc_13x8e_table, apc_table_from_snapshot
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.formula_builders import close, solvers_with

pytestmark = [pytest.mark.aero, pytest.mark.asyncio]

# Library rows (db components, read 2026-12-25), as the app feed pushes them.
AVIAN_4250_800 = {"kv_rpm_per_volt": 800.0, "max_power_w": 1000.0}
GENERIC_4S_5000 = {
    "capacity_mah": 5000.0,
    "cells": 4.0,
    "c_rate": 30.0,
    "cell_voltage_v": 3.7,
    "chemistry": "lipo",
    "mass_g": 480.0,
}
PULSAR_MICRO_1510 = {"kv_rpm_per_volt": 2000.0, "max_power_w": 45.0}
LIPO_2S_450 = {"capacity_mah": 450.0, "cells": 2.0, "chemistry": "lipo", "mass_g": 30.0}

ENDURANCE = "endurance-estimate"
GOLDEN_AVISTAR_ENDURANCE_S = 4153.581391315709  # regression, recorded 2026-12-25
GOLDEN_AVISTAR_RANGE_M = 59837.03578784993
GOLDEN_BRYAN_ENDURANCE_S = 4992.5485371956565  # regression, recorded 2026-12-27 (gh-1575 slice 3)


def _with(
    member: FleetMember,
    motor: dict[str, Any],
    battery: dict[str, Any],
    diameter_in: float,
    table: dict[str, Any],
) -> AircraftInput:
    components = Components.model_validate(
        {
            "schema_version": 3,
            "motor": motor,
            "battery": battery,
            "propeller": {"diameter_in": diameter_in, "table": table},
        }
    )
    base = aircraft_input(member, {"altitude": 0.0})
    return base.model_copy(update={"components": components})


async def _compute(aircraft: AircraftInput, *slugs: str) -> ComputeResult:
    return await evaluate(shipped_build(), aircraft, request(*slugs), solvers=solvers_with())


def _by_slug(result: ComputeResult) -> dict[str, QuantityResult]:
    return {q.slug: q for q in result.quantities}


async def test_a_motor_with_only_a_limit_computes_the_endurance_on_route_a() -> None:
    aircraft = _with(
        FleetMember.AVISTAR_ELITE, AVIAN_4250_800, GENERIC_4S_5000, 13.0, apc_13x8e_table()
    )
    result = await _compute(aircraft, ENDURANCE, "range-estimate")
    by = _by_slug(result)
    endurance = by[ENDURANCE]
    assert endurance.status is QuantityStatus.OK, endurance
    assert endurance.value is not None
    codes = [w.code for w in endurance.warnings]
    assert "powertrain_route_winding_resistance" not in codes
    [route] = [w for w in endurance.warnings if w.code == "powertrain_route_power_limit"]
    assert route.detail["route"] == "A"
    assert route.detail["p_mot_max_w"] == 1000.0
    assert route.detail["eta_mot"] == 0.75
    [default] = [w for w in endurance.warnings if w.code == "catalogue_default_used"]
    assert default.detail["datum"] == "components.motor.efficiency_pct"
    used = {d.slug: d.value for d in result.provenance.defaults_used}
    assert used["motor-efficiency"] == 0.75
    assert close(endurance.value, GOLDEN_AVISTAR_ENDURANCE_S, 1e-6)
    range_ = by["range-estimate"]
    assert range_.value is not None
    assert close(range_.value, GOLDEN_AVISTAR_RANGE_M, 1e-6)


async def test_bryans_lipo_pack_without_cell_voltage_computes_with_the_chemistry_default() -> None:
    table = apc_table_from_snapshot("APC 6x4E")
    aircraft = _with(FleetMember.BRYAN, PULSAR_MICRO_1510, LIPO_2S_450, 6.0, table)
    result = await _compute(aircraft, ENDURANCE, "battery-voltage", "motor-max-power")
    by = _by_slug(result)
    assert by["motor-max-power"].value == 45.0
    # requested directly, the voltage is still the datum that is not given (ARCHITECTURE ch. 8.5)
    assert by["battery-voltage"].status is QuantityStatus.NOT_APPLICABLE
    endurance = by[ENDURANCE]
    assert endurance.status is QuantityStatus.OK, endurance
    assert endurance.value is not None
    assert close(endurance.value, GOLDEN_BRYAN_ENDURANCE_S, 1e-6)
    # the same pack with the datasheet value stated gives the same number: the default is 3.7 V (LiPo)
    stated = _with(
        FleetMember.BRYAN, PULSAR_MICRO_1510, LIPO_2S_450 | {"cell_voltage_v": 3.7}, 6.0, table
    )
    reference = _by_slug(await _compute(stated, ENDURANCE))[ENDURANCE]
    assert reference.value is not None
    assert close(endurance.value, reference.value, 1e-9)
    [default] = [
        w
        for w in endurance.warnings
        if w.code == "catalogue_default_used" and w.detail["quantity"] == "cell-voltage-nominal"
    ]
    assert default.detail["datum"] == "components.battery.cell_voltage_v"
    assert (default.detail["key"], default.detail["value"]) == ("lipo", 3.7)
    used = {d.slug: d.value for d in result.provenance.defaults_used}
    assert used["cell-voltage-nominal"] == 3.7

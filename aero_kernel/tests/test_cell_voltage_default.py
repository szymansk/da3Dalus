"""The nominal cell voltage by chemistry as a keyed default (gh-1575 slice 3, #1245).

A battery without ``cell_voltage_v`` takes the value of its ``chemistry`` from ``defaults.yaml``
(SkyRC, 2024-12-26); a battery with neither takes the unkeyed LiPo value. The reader that uses the
pack voltage takes it through ``ctx.default`` (ARCHITECTURE ch. 8.11), declared by the
``catalogue_default_used`` notice and in ``provenance.defaults_used`` with the value actually taken.
A battery that states ``cell_voltage_v`` takes nothing.
"""

from collections.abc import Mapping
from typing import Any, get_args

import pytest
from aero_kernel.build import shipped_build
from aero_kernel.components import Chemistry, Components
from aero_kernel.context import KEY_MARK, Context, OfferedDefault
from aero_kernel.engine import evaluate
from aero_kernel.formulas.propulsion import battery_voltage_of, rated_energy_of
from aero_kernel.schema import AircraftInput, ComputeResult, QuantityResult, QuantityStatus
from aero_kernel.tests.components_builders import complete_components_with_table
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.formula_builders import close, solvers_with
from aero_kernel.tests.wing_builders import airplane_document

# SkyRC, "RC Battery Lineup: Voltage Ranges by Chemistry Types", 2024-12-26 (nominal per cell).
SKYRC = {"lipo": 3.7, "lihv": 3.8, "life": 3.2, "li_ion": 3.6, "nimh": 1.2}
DATUM = "components.battery.cell_voltage_v"
SLUG = "cell-voltage-nominal"
CELLS, CAPACITY_MAH = 4.0, 6000.0  # the fixture pack (4S 6000 mAh)


def test_the_canon_default_is_keyed_by_chemistry_with_the_skyrc_values() -> None:
    default = shipped_build().model.namespaces["calc"].defaults[SLUG]
    assert default.keyed_by == "chemistry"
    assert default.by_key == SKYRC
    assert set(default.by_key) == set(get_args(Chemistry))
    assert "SkyRC" in default.source


# --- through the engine -------------------------------------------------------------------------


def _aircraft(chemistry: str | None, *, cell_voltage_v: float | None) -> AircraftInput:
    components: dict[str, Any] = complete_components_with_table().model_dump()
    battery = components["battery"]
    del battery["cell_voltage_v"]
    if cell_voltage_v is not None:
        battery["cell_voltage_v"] = cell_voltage_v
    if chemistry is not None:
        battery["chemistry"] = chemistry
    return AircraftInput.model_validate(
        {
            "airplane": airplane_document(),
            "values": {"aircraft-mass": 2.5, "altitude": 0.0, "gravity": 9.80665},
            "components": Components.model_validate(components).model_dump(),
        }
    )


async def _compute(aircraft: AircraftInput, *slugs: str) -> ComputeResult:
    return await evaluate(shipped_build(), aircraft, request(*slugs), solvers=solvers_with())


def _by_slug(result: ComputeResult) -> Mapping[str, QuantityResult]:
    return {q.slug: q for q in result.quantities}


@pytest.mark.asyncio
@pytest.mark.parametrize("chemistry", sorted(SKYRC))
async def test_a_battery_without_cell_voltage_takes_the_value_of_its_chemistry(
    chemistry: str,
) -> None:
    got = await _compute(_aircraft(chemistry, cell_voltage_v=None), "static-thrust-to-weight")
    stated = await _compute(
        _aircraft(chemistry, cell_voltage_v=SKYRC[chemistry]), "static-thrust-to-weight"
    )
    thrust = got.quantities[0]
    assert thrust.status is QuantityStatus.OK, thrust
    assert thrust.value is not None
    assert stated.quantities[0].value is not None
    assert close(thrust.value, stated.quantities[0].value, 1e-9)
    [notice] = [w for w in thrust.warnings if w.code == "catalogue_default_used"]
    assert notice.detail["datum"] == DATUM
    assert notice.detail["value"] == SKYRC[chemistry]
    assert notice.detail["key"] == chemistry
    [used] = got.provenance.defaults_used
    assert (used.slug, used.value, used.unit) == (SLUG, SKYRC[chemistry], "V")
    assert stated.provenance.defaults_used == ()


@pytest.mark.asyncio
async def test_a_battery_with_neither_value_nor_chemistry_takes_the_unkeyed_lipo_default() -> None:
    got = await _compute(_aircraft(None, cell_voltage_v=None), "static-thrust-to-weight")
    stated = await _compute(_aircraft(None, cell_voltage_v=3.7), "static-thrust-to-weight")
    thrust = got.quantities[0]
    assert thrust.status is QuantityStatus.OK, thrust
    assert thrust.value is not None
    assert stated.quantities[0].value is not None
    assert close(thrust.value, stated.quantities[0].value, 1e-9)
    [notice] = [w for w in thrust.warnings if w.code == "catalogue_default_used"]
    assert notice.detail["value"] == 3.7
    assert "key" not in notice.detail
    [used] = got.provenance.defaults_used
    assert (used.slug, used.value) == (SLUG, 3.7)


@pytest.mark.asyncio
async def test_a_stated_cell_voltage_wins_over_the_chemistry_and_claims_no_default() -> None:
    got = await _compute(_aircraft("lihv", cell_voltage_v=3.7), "static-thrust-to-weight")
    assert got.quantities[0].status is QuantityStatus.OK
    assert "catalogue_default_used" not in [w.code for w in got.quantities[0].warnings]
    assert got.provenance.defaults_used == ()


@pytest.mark.asyncio
async def test_requested_directly_the_absent_cell_voltage_stays_not_given() -> None:
    result = await _compute(_aircraft("lihv", cell_voltage_v=None), SLUG, "battery-voltage")
    by = _by_slug(result)
    for slug in (SLUG, "battery-voltage"):
        assert by[slug].status is QuantityStatus.NOT_APPLICABLE, slug
        reason = by[slug].reason
        assert reason is not None
        assert f"`{DATUM}`" in reason.message
    assert result.provenance.defaults_used == ()


# --- the readers of the pack voltage and of the rated energy ------------------------------------


def _context(chemistry: str | None) -> Context:
    default = shipped_build().model.namespaces["calc"].defaults[SLUG]
    return Context(
        origin="t",
        solvers=solvers_with(),
        defaults={"u_cell": OfferedDefault(f"calc:{SLUG}", default, DATUM)},
    )


def _x(chemistry: str | None, **given: float | None) -> dict[str, Any]:
    battery: dict[str, Any] = {"capacity_mah": CAPACITY_MAH, "cells": CELLS}
    if chemistry is not None:
        battery["chemistry"] = chemistry
    components = Components.model_validate(
        complete_components_with_table().model_dump() | {"battery": battery}
    )
    return {"components": components, "u_bat": None, "u_cell": None, "e_bat": None} | given


@pytest.mark.parametrize("chemistry", sorted(SKYRC))
def test_the_pack_voltage_is_cells_times_the_chemistry_value(chemistry: str) -> None:
    ctx = _context(chemistry)
    assert close(battery_voltage_of(_x(chemistry), ctx), CELLS * SKYRC[chemistry], 1e-12)
    assert ctx.defaults_taken == (f"u_cell{KEY_MARK}{chemistry}",)


def test_a_given_pack_voltage_is_used_as_it_is_and_takes_no_default() -> None:
    ctx = _context("lihv")
    assert battery_voltage_of(_x("lihv", u_bat=11.1), ctx) == 11.1
    assert ctx.defaults_taken == ()


@pytest.mark.parametrize("chemistry", sorted(SKYRC))
def test_the_rated_energy_is_charge_times_the_pack_voltage(chemistry: str) -> None:
    ctx = _context(chemistry)
    expected = CAPACITY_MAH / 1000.0 * CELLS * SKYRC[chemistry]
    assert close(rated_energy_of(_x(chemistry), ctx), expected, 1e-12)


def test_a_given_energy_is_used_as_it_is_and_takes_no_default() -> None:
    ctx = _context("lihv")
    assert rated_energy_of(_x("lihv", e_bat=80.0), ctx) == 80.0
    assert ctx.defaults_taken == ()

"""The two drive-train routes, chosen by the data the manufacturer publishes (gh-1575 slice 1, Q-PT-6).

Route B (the torque balance) where ``R_m`` is published; route A (free-run speed, limited by the
motor's power) otherwise. Route A needs a published limit, ``max_power_w``; without it and without
``R_m`` the result is ``missing_input`` naming both data. Its efficiency is the published
``efficiency_pct`` or, absent, the canon default 0.75 (``defaults.yaml``, #1290), taken only by
route A and declared.

Independent computations (``powertrain_reference``, plain Python on the published APC 13x8E table):
the T-Motor AT2814 KV900 on 14.8 V turns free-running at 13 320 rpm. At ``V = 0`` the 13x8E
absorbs far more than 0.8 x 650 W there, so the limit binds; with a 20 kW limit it does not.
"""

import math
from collections.abc import Mapping
from typing import Any

import pytest
from aero_kernel.build import shipped_build
from aero_kernel.canon.model import Default
from aero_kernel.components import Components
from aero_kernel.context import Context, OfferedDefault
from aero_kernel.engine import evaluate
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.formulas.motor_propeller_equilibrium import (
    equilibrium,
    motor_propeller_equilibrium,
)
from aero_kernel.formulas.motor_propeller_part_load import motor_propeller_part_load, part_load
from aero_kernel.formulas.propulsion import (
    PowerLimitRoute,
    WindingResistanceRoute,
    drive_of,
)
from aero_kernel.schema import AircraftInput, ComputeResult, QuantityResult, QuantityStatus
from aero_kernel.tests import powertrain_reference as reference
from aero_kernel.tests.components_builders import complete_components_with_table
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.formula_builders import close, solvers_with
from aero_kernel.tests.test_motor_propeller_part_load import LinearOpti
from aero_kernel.tests.test_motor_propeller_part_load import bound_inputs as part_load_inputs
from aero_kernel.tests.test_motor_propeller_part_load import context as part_load_context
from aero_kernel.tests.test_powertrain_chain import bound_inputs, context_for
from aero_kernel.tests.wing_builders import airplane_document

RHO, D_PROP, U_BAT, KV = 1.225, 13 * 0.0254, 14.8, 900.0
P_MAX, ETA = 650.0, 0.8
ETA_DEFAULT = 0.75
EFFICIENCY_DATUM = "components.motor.efficiency_pct"
EQUILIBRIUM = "motor-propeller-equilibrium"


def offered_efficiency() -> dict[str, OfferedDefault]:
    """What the engine offers for an absent efficiency: the shipped canon default (#1290)."""
    default = shipped_build().model.namespaces["calc"].defaults["motor-efficiency"]
    return {"eta_mot": OfferedDefault("calc:motor-efficiency", default, EFFICIENCY_DATUM)}


def x_of(**values: float | None) -> dict[str, float | None]:
    motor: dict[str, float | None] = {
        "k_v": KV,
        "u_bat": U_BAT,
        "i_0": 1.2,
        "r_m": 0.082,
        "p_mot_max": P_MAX,
        "eta_mot": ETA,
    }
    return motor | values


def with_defaults(ctx: Context) -> Context:
    return Context(
        origin="t",
        solvers=ctx.solvers,
        relations={item: ctx.embedded(item) for item in _embeds(EQUILIBRIUM)},
        defaults=offered_efficiency(),
    )


def _embeds(slug: str) -> tuple[str, ...]:
    formula = shipped_build().model.formula(slug)
    assert formula is not None
    return formula.embeds_closure


# --- the route selection table ----------------------------------------------------------------


def test_a_published_winding_resistance_selects_route_b_and_nothing_else_is_read() -> None:
    ctx = with_defaults(context_for(EQUILIBRIUM))
    drive = drive_of(x_of(p_mot_max=None, eta_mot=None), ctx)
    assert drive == WindingResistanceRoute(k_v=KV, u_bat=U_BAT, i_0=1.2, r_m=0.082)
    assert ctx.defaults_taken == ()  # route B uses no efficiency: no default is claimed
    assert ctx.warnings == ()


def test_without_r_m_the_power_limit_selects_route_a() -> None:
    ctx = with_defaults(context_for(EQUILIBRIUM))
    drive = drive_of(x_of(r_m=None, i_0=None), ctx)
    assert drive == PowerLimitRoute(k_v=KV, u_bat=U_BAT, p_mot_max=P_MAX, eta_mot=ETA)
    assert ctx.defaults_taken == ()


def test_route_a_without_a_published_efficiency_takes_the_canon_default_and_declares_it() -> None:
    ctx = with_defaults(context_for(EQUILIBRIUM))
    drive = drive_of(x_of(r_m=None, eta_mot=None), ctx)
    assert drive == PowerLimitRoute(k_v=KV, u_bat=U_BAT, p_mot_max=P_MAX, eta_mot=ETA_DEFAULT)
    assert ctx.defaults_taken == ("eta_mot",)
    [notice] = ctx.warnings
    assert notice.code == "catalogue_default_used"
    assert notice.severity == "notice"
    assert f"`{EFFICIENCY_DATUM}`" in notice.message
    assert "0.75" in notice.message
    assert "Roxxy" in notice.message  # the source of defaults.yaml
    assert notice.detail["datum"] == EFFICIENCY_DATUM
    assert notice.detail["quantity"] == "motor-efficiency"
    assert notice.detail["value"] == ETA_DEFAULT


def test_neither_r_m_nor_a_limit_is_missing_input_naming_both_data() -> None:
    with pytest.raises(FormulaError) as caught:
        drive_of(x_of(r_m=None, p_mot_max=None), with_defaults(context_for(EQUILIBRIUM)))
    error = caught.value
    assert (error.category, error.code, error.parameter) == (
        ErrorCategory.INVALID_INPUT,
        "missing_input",
        "p_mot_max",
    )
    assert error.detail["inputs"] == ["components.motor.max_power_w", "components.motor.rm_ohm"]
    assert "`components.motor.max_power_w`" in error.message
    assert "`components.motor.rm_ohm`" in error.message


def test_route_b_without_the_no_load_current_is_still_missing_input() -> None:
    """Slice 2 decides the I_0 default; until then route B fails as before."""
    with pytest.raises(FormulaError) as caught:
        drive_of(x_of(i_0=None), with_defaults(context_for(EQUILIBRIUM)))
    assert (caught.value.code, caught.value.parameter) == ("missing_input", "i_0")
    assert caught.value.detail["inputs"] == ["components.motor.io_no_load_a"]


# --- route A of the torque balance ------------------------------------------------------------


@pytest.mark.parametrize("v", [0.0, 10.0])
def test_route_a_at_the_power_limit_matches_the_independent_solution(v: float) -> None:
    expected = reference.power_limited(v, P_MAX, ETA)
    assert expected.rpm < KV * U_BAT  # the limit binds
    got = equilibrium(
        context_for(EQUILIBRIUM),
        complete_components_with_table(),
        v,
        RHO,
        PowerLimitRoute(k_v=KV, u_bat=U_BAT, p_mot_max=P_MAX, eta_mot=ETA),
        D_PROP,
    )
    assert close(got.n_prop * 60, expected.rpm, 1e-7)
    assert close(got.q_m, expected.torque, 1e-6)
    # at the limit the shaft power is eta P_max
    assert close(2 * math.pi * got.n_prop * got.q_m, ETA * P_MAX, 1e-6)


def test_route_a_below_the_power_limit_runs_at_the_free_run_speed() -> None:
    expected = reference.power_limited(0.0, 20000.0, ETA)
    assert math.isclose(expected.rpm, KV * U_BAT)
    got = equilibrium(
        context_for(EQUILIBRIUM),
        complete_components_with_table(),
        0.0,
        RHO,
        PowerLimitRoute(k_v=KV, u_bat=U_BAT, p_mot_max=20000.0, eta_mot=ETA),
        D_PROP,
    )
    assert close(got.n_prop * 60, KV * U_BAT, 1e-12)
    assert close(got.q_m, expected.torque, 1e-9)


def test_route_a_with_a_free_run_speed_above_the_table_is_the_declared_failure() -> None:
    with pytest.raises(FormulaError) as caught:
        equilibrium(
            context_for(EQUILIBRIUM),
            complete_components_with_table(),
            0.0,
            RHO,
            PowerLimitRoute(k_v=1500.0, u_bat=U_BAT, p_mot_max=1e6, eta_mot=ETA),
            D_PROP,
        )
    assert caught.value.code == "outside_propeller_table"


@pytest.mark.asyncio
async def test_the_formula_runs_route_a_and_names_the_route_and_the_limit() -> None:
    x = bound_inputs(EQUILIBRIUM, **{"flight-speed": 0.0})
    x["r_m"] = None
    x["i_0"] = None
    ctx = context_for(EQUILIBRIUM)
    got = await motor_propeller_equilibrium(x, ctx)
    expected = reference.power_limited(0.0, P_MAX, ETA)
    assert close(got["n_prop"] * 60, expected.rpm, 1e-7)
    [notice] = ctx.warnings
    assert notice.code == "powertrain_route_power_limit"
    assert notice.severity == "notice"
    assert notice.detail == {
        "route": "A",
        "limit": "max_power_w",
        "p_mot_max_w": P_MAX,
        "eta_mot": ETA,
    }
    assert "Route A" in notice.message
    assert "650 W" in notice.message
    assert "max_power_w" in notice.message


# --- route A at part load ---------------------------------------------------------------------


def test_route_a_part_load_matches_the_independent_solution() -> None:
    drag = 3.0898
    expected = reference.part_load_route_a(10.0, drag, P_MAX, ETA)
    ctx = part_load_context(LinearOpti())
    got = part_load(
        ctx,
        complete_components_with_table(),
        10.0,
        RHO,
        PowerLimitRoute(k_v=KV, u_bat=U_BAT, p_mot_max=P_MAX, eta_mot=ETA),
        D_PROP,
        drag,
    )
    assert close(got.n_pl, expected.n_pl, 1e-7)
    assert close(got.p_bat, expected.p_bat, 1e-6)
    assert close(got.i_bat, expected.p_bat / U_BAT, 1e-6)
    assert close(got.r_t, expected.r_t, 1e-6)


@pytest.mark.asyncio
async def test_the_part_load_formula_takes_the_default_only_on_route_a() -> None:
    x = part_load_inputs()
    x["r_m"] = None
    x["eta_mot"] = None
    base = part_load_context(LinearOpti())
    ctx = Context(
        origin="t",
        solvers=base.solvers,
        relations={item: base.embedded(item) for item in _embeds("motor-propeller-part-load")},
        defaults=offered_efficiency(),
    )
    got = await motor_propeller_part_load(x, ctx)
    expected = reference.part_load_route_a(10.0, 3.0898, P_MAX, ETA_DEFAULT)
    assert close(got["p_bat"], expected.p_bat, 1e-4)
    codes = [w.code for w in ctx.warnings]
    assert codes.count("catalogue_default_used") == 1
    assert codes.count("powertrain_route_power_limit") == 1
    assert ctx.defaults_taken == ("eta_mot",)


# --- through the engine: absent catalogue values reach the routes ------------------------------


def _aircraft(**removed: tuple[str, ...]) -> AircraftInput:
    components: dict[str, Any] = complete_components_with_table().model_dump()
    for part, names in removed.items():
        for name in names:
            del components[part][name]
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
async def test_static_thrust_without_r_m_and_efficiency_runs_route_a_with_the_default() -> None:
    aircraft = _aircraft(motor=("rm_ohm", "io_no_load_a", "efficiency_pct"))
    result = await _compute(aircraft, "static-thrust-to-weight", "motor-efficiency")
    by = _by_slug(result)
    efficiency = by["motor-efficiency"]
    assert efficiency.status is QuantityStatus.NOT_APPLICABLE
    assert efficiency.reason is not None
    assert f"`{EFFICIENCY_DATUM}`" in efficiency.reason.message
    got = by["static-thrust-to-weight"]
    assert got.status is QuantityStatus.OK, got
    expected = reference.power_limited(0.0, P_MAX, ETA_DEFAULT)
    assert got.value is not None
    assert close(got.value, expected.thrust / (2.5 * 9.80665), 1e-6)
    codes = [w.code for w in got.warnings]
    assert "powertrain_route_power_limit" in codes
    assert "catalogue_default_used" in codes
    assert "powertrain_route_winding_resistance" not in codes
    [used] = result.provenance.defaults_used
    assert (used.slug, used.value) == ("motor-efficiency", ETA_DEFAULT)


@pytest.mark.asyncio
async def test_with_a_published_efficiency_no_default_is_claimed() -> None:
    result = await _compute(_aircraft(motor=("rm_ohm",)), "static-thrust-to-weight")
    got = result.quantities[0]
    assert got.status is QuantityStatus.OK, got
    expected = reference.power_limited(0.0, P_MAX, ETA)
    assert got.value is not None
    assert close(got.value, expected.thrust / (2.5 * 9.80665), 1e-6)
    assert result.provenance.defaults_used == ()


@pytest.mark.asyncio
async def test_neither_r_m_nor_a_limit_through_the_engine_points_at_the_power_datum() -> None:
    result = await _compute(_aircraft(motor=("rm_ohm", "max_power_w")), "static-thrust-to-weight")
    error = result.quantities[0].error
    assert error is not None
    assert error.code == "missing_input"
    assert error.input_path == "components.motor.max_power_w"
    assert "`components.motor.rm_ohm`" in error.message
    assert result.provenance.defaults_used == ()


@pytest.mark.asyncio
async def test_route_b_with_complete_data_is_unchanged_and_claims_no_default() -> None:
    complete = await _compute(_aircraft(), "static-thrust-to-weight")
    no_limit = await _compute(
        _aircraft(motor=("max_power_w", "efficiency_pct")), "static-thrust-to-weight"
    )
    assert complete.quantities[0].value == no_limit.quantities[0].value
    assert [w.code for w in no_limit.quantities[0].warnings] == [
        "powertrain_route_winding_resistance"
    ]
    assert no_limit.provenance.defaults_used == ()


@pytest.mark.asyncio
async def test_a_battery_without_cell_voltage_is_read_with_the_declared_chemistry_default() -> None:
    # Superseded by gh-1575 slice 3: the reader no longer fails with missing_input; it takes the
    # cell voltage of the pack's chemistry (here none stated: the plain LiPo 3.7 V, which is the
    # fixture's stated value), declared by the notice. Other chemistries: test_cell_voltage_default.
    got = await _compute(_aircraft(battery=("cell_voltage_v",)), "static-thrust-to-weight")
    stated = await _compute(_aircraft(), "static-thrust-to-weight")
    result = got.quantities[0]
    assert result.status is QuantityStatus.OK, result
    assert result.value is not None
    assert stated.quantities[0].value is not None
    assert close(result.value, stated.quantities[0].value, 1e-9)
    [notice] = [w for w in result.warnings if w.code == "catalogue_default_used"]
    assert notice.detail["datum"] == "components.battery.cell_voltage_v"
    assert notice.detail["value"] == 3.7


def test_the_offered_default_is_the_canon_value() -> None:
    offered = offered_efficiency()["eta_mot"]
    assert isinstance(offered.default, Default)
    assert offered.default.value == ETA_DEFAULT

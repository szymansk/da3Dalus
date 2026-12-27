"""elevator-trim and elevator-reserve through the engine on the shipped canon, with a stub AVL (gh-1619)."""

import math
from typing import Any

import pytest
from aero_kernel.context import Context, Value
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.formulas.elevator_reserve import deflection_up_not_zero, elevator_reserve
from aero_kernel.formulas.elevator_trim import elevator_trim
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.schema import (
    KernelWarning,
    QuantityResult,
    QuantityStatus,
    ReasonCode,
    WarningSeverity,
)
from aero_kernel.solvers.air import AirState
from aero_kernel.tests.asb_fakes import stand_in_main_wing_properties
from aero_kernel.tests.chain_builders import (
    C_MAC,
    SM_TARGET,
    WORLD_X_NP,
    ChainRun,
    document,
    fin,
    run_chain,
)
from aero_kernel.tests.formula_builders import (
    STUB_SPEED_OF_SOUND,
    STUB_VISCOSITY,
    StubAtmosphere,
    StubGeometry,
    all_near,
    close,
    solvers_with,
)
from aero_kernel.tests.np_builders import StubAvl, stub_trim_angle, surface
from aero_kernel.tests.stall_stubs import UPRIGHT_PEAK, consistent_glide
from aero_kernel.tests.test_neutral_point import MASS, RHO, X_NP_AVL

pytestmark = pytest.mark.asyncio

GRAVITY = 9.80665
AIR = AirState(density=RHO, dynamic_viscosity=STUB_VISCOSITY, speed_of_sound=STUB_SPEED_OF_SOUND)
S_REF = 0.28
CL_MAX = UPRIGHT_PEAK[1]
V_CRUISE = 16.0
X_CG_MEASURED = 0.118
TOUCHDOWN_MARGIN = 1.1  # the canon default of touchdown-speed-margin-target
DESIGN = {
    "touchdown": "elevator-deflection-trim-touchdown",
    "md": "elevator-deflection-trim-md",
    "cruise": "elevator-deflection-trim-cruise",
}
MEASURED = {point: f"{slug}-measured" for point, slug in DESIGN.items()}
ELEVATOR = {"name": "elevator", "role": "elevator", "rel_chord_root": 0.6, "rel_chord_tip": 0.6}
FLAP = {"name": "flap", "role": "flap", "rel_chord_root": 0.8, "rel_chord_tip": 0.8}


def plane(
    *, elevator: bool = True, flap: bool = False, extra: tuple[dict[str, Any], ...] = ()
) -> AirplaneGeometry:
    """The chain fixture (wing, horizontal tail, fin) with an elevator on the tail."""
    dumped = document(fin(), *extra).model_dump(mode="json", exclude_none=True)
    if elevator:
        dumped["wings"]["htail"]["x_secs"][0]["trailing_edge_device"] = ELEVATOR
    if flap:
        dumped["wings"]["main"]["x_secs"][0]["trailing_edge_device"] = FLAP
    return AirplaneGeometry.model_validate(dumped)


def speeds() -> dict[str, float]:
    """The speed of each point as the stub solvers answer it."""
    area = stand_in_main_wing_properties(plane()).s_ref
    v_s = math.sqrt(2.0 * MASS * GRAVITY / (RHO * area * CL_MAX))
    return {
        "touchdown": TOUCHDOWN_MARGIN * v_s,
        "md": consistent_glide(plane(), MASS, GRAVITY, 1.0, AIR).v_md,
        "cruise": V_CRUISE,
    }


def lift_coefficient(point: str) -> float:
    return MASS * GRAVITY / (0.5 * RHO * speeds()[point] ** 2 * S_REF)


async def run(*slugs: str, **kwargs: Any) -> ChainRun:
    """The chain with the elevator fixture and the cruise-speed target given."""
    extra = {"cruise-speed-target": V_CRUISE, **kwargs.pop("extra", {})}
    return await run_chain(*slugs, airplane=kwargs.pop("airplane", plane()), extra=extra, **kwargs)


def design_cg(world: str) -> float:
    return WORLD_X_NP[world] - SM_TARGET * C_MAC


@pytest.mark.parametrize("point", ["touchdown", "md", "cruise"])
async def test_the_trimmed_deflection_at_the_design_cg_is_an_interval_over_the_neutral_point_worlds(
    point: str,
) -> None:
    quantity = (await run(DESIGN[point])).quantity(DESIGN[point])
    assert quantity.status is QuantityStatus.OK, quantity
    assert quantity.unit == "deg"
    assert quantity.tool == "AVL"
    assert quantity.interval is not None
    assert set(quantity.interval.worlds) == set(WORLD_X_NP)
    for world, value in quantity.interval.worlds.items():
        assert close(value, stub_trim_angle(lift_coefficient(point), design_cg(world)), 1e-9)


@pytest.mark.parametrize("point", ["touchdown", "md", "cruise"])
async def test_avl_trims_at_the_lift_of_the_point_about_each_worlds_design_cg(point: str) -> None:
    found = await run(DESIGN[point])
    calls = found.avl.trim_calls
    assert len(calls) == len(WORLD_X_NP)
    assert all_near(sorted(x for _, _, x in calls), sorted(map(design_cg, WORLD_X_NP)), 1e-12)
    for _, cl, _ in calls:
        assert close(cl, lift_coefficient(point), 1e-9)


@pytest.mark.parametrize("point", ["touchdown", "md", "cruise"])
async def test_the_measured_cg_is_its_own_quantity_with_one_value(point: str) -> None:
    found = await run(MEASURED[point], extra={"centre-of-gravity-measured": X_CG_MEASURED})
    quantity = found.quantity(MEASURED[point])
    assert quantity.status is QuantityStatus.OK, quantity
    assert quantity.interval is None
    assert close(quantity.value, stub_trim_angle(lift_coefficient(point), X_CG_MEASURED), 1e-9)
    ((_, called_cl, called_x),) = found.avl.trim_calls
    assert close(called_cl, lift_coefficient(point), 1e-9)
    assert called_x == X_CG_MEASURED


async def test_both_centres_of_gravity_are_computed_side_by_side() -> None:
    found = await run(
        DESIGN["md"], MEASURED["md"], extra={"centre-of-gravity-measured": X_CG_MEASURED}
    )
    assert found.quantity(DESIGN["md"]).interval is not None
    assert found.quantity(MEASURED["md"]).value is not None
    assert len(found.avl.trim_calls) == len(WORLD_X_NP) + 1


async def test_without_a_measured_cg_only_the_design_quantities_exist() -> None:
    found = await run(DESIGN["md"], MEASURED["md"], "elevator-reserve-touchdown-measured")
    assert found.quantity(DESIGN["md"]).status is QuantityStatus.OK
    measured = found.quantity(MEASURED["md"])
    assert measured.status is QuantityStatus.NOT_APPLICABLE
    assert measured.reason is not None
    assert measured.reason.code is ReasonCode.NOT_GIVEN
    reserve = found.quantity("elevator-reserve-touchdown-measured")
    assert reserve.status is QuantityStatus.NOT_APPLICABLE


async def test_the_cruise_point_exists_only_with_a_cruise_speed_target() -> None:
    found = await run_chain(DESIGN["cruise"], DESIGN["md"], airplane=plane())
    cruise = found.quantity(DESIGN["cruise"])
    assert cruise.status is QuantityStatus.NOT_APPLICABLE
    assert cruise.reason is not None
    assert cruise.reason.code is ReasonCode.NOT_GIVEN
    assert found.quantity(DESIGN["md"]).status is QuantityStatus.OK


async def test_a_nose_up_trim_is_negative_and_a_nose_down_trim_positive() -> None:
    """The adapter's angle is passed on with its sign: trailing edge down positive."""
    for delta in (-6.5, 2.25):
        avl = StubAvl(X_NP_AVL)
        avl.trim_delta = delta
        quantity = (await run(DESIGN["md"], avl=avl)).quantity(DESIGN["md"])
        assert quantity.interval is not None
        assert set(quantity.interval.worlds.values()) == {delta}


async def test_the_touchdown_point_is_trimmed_on_the_landing_configuration() -> None:
    found = await run(
        DESIGN["touchdown"],
        DESIGN["md"],
        airplane=plane(flap=True),
        extra={"flap-deflection-landing": 30.0},
    )
    by_lift: dict[float, set[float | None]] = {}
    for airplane, cl, _ in found.avl.trim_calls:
        device = (airplane.wings or {})["main"].x_secs[0].trailing_edge_device
        assert device is not None
        by_lift.setdefault(round(cl, 9), set()).add(device.deflection_deg)
    assert by_lift == {
        round(lift_coefficient("touchdown"), 9): {30.0},
        round(lift_coefficient("md"), 9): {0.0},
    }


async def test_the_declared_limits_travel_with_every_value() -> None:
    found = await run(
        *DESIGN.values(),
        *MEASURED.values(),
        extra={"centre-of-gravity-measured": X_CG_MEASURED},
    )
    for slug in (*DESIGN.values(), *MEASURED.values()):
        declared = {w.code: w.severity for w in found.quantity(slug).warnings}
        for code in ("trim_thrust_neglected", "trim_inviscid_linear", "trim_no_stall"):
            assert declared[code] is WarningSeverity.NOTICE, (slug, code)
        assert "trim_lift_coefficient_above_maximum" not in declared, slug


async def test_a_lift_coefficient_above_the_maximum_of_the_configuration_is_a_notice() -> None:
    """Below the stall speed the linear run still returns an angle; the value says so."""
    slow = 0.8 * speeds()["touchdown"] / TOUCHDOWN_MARGIN
    found = await run(
        MEASURED["cruise"],
        extra={"centre-of-gravity-measured": X_CG_MEASURED, "cruise-speed-target": slow},
    )
    quantity = found.quantity(MEASURED["cruise"])
    assert quantity.status is QuantityStatus.OK
    demanded = MASS * GRAVITY / (0.5 * RHO * slow**2 * S_REF)
    assert demanded > CL_MAX
    assert close(quantity.value, stub_trim_angle(demanded, X_CG_MEASURED), 1e-9)
    (notice,) = [w for w in quantity.warnings if w.code == "trim_lift_coefficient_above_maximum"]
    assert notice.severity is WarningSeverity.NOTICE
    assert close(float(notice.detail["cl"]), demanded, 1e-9)  # pyright: ignore[reportArgumentType]
    assert notice.detail["cl_max"] == CL_MAX


async def test_the_adapters_caveats_are_forwarded() -> None:
    caveat = KernelWarning.of("avl_body_equivalent_round", "round body", detail={"bodies": []})
    avl = StubAvl(X_NP_AVL, warnings=(caveat,))
    quantity = (await run(DESIGN["md"], avl=avl)).quantity(DESIGN["md"])
    assert "avl_body_equivalent_round" in [w.code for w in quantity.warnings]


async def test_an_all_fixed_model_has_no_trim_quantity() -> None:
    found = await run(
        *DESIGN.values(),
        MEASURED["md"],
        "elevator-reserve-touchdown",
        airplane=plane(elevator=False),
        extra={"centre-of-gravity-measured": X_CG_MEASURED, "elevator-deflection-up": -20.0},
    )
    for quantity in found.result.quantities:
        assert quantity.status is QuantityStatus.NOT_APPLICABLE, quantity.slug
        assert quantity.reason is not None
        assert quantity.reason.code is ReasonCode.CONDITION_NOT_MET, quantity.slug
    assert found.avl.trim_calls == []


def canard_plane() -> AirplaneGeometry:
    """A main wing with a canard that carries the elevator: a layout the trim does not cover."""
    canard = surface("canard", "canard", 0.2, 0.1, -0.4)
    canard["x_secs"][0]["trailing_edge_device"] = ELEVATOR
    return plane(elevator=False, extra=(canard,))


async def test_a_canard_is_an_unsupported_layout_at_the_measured_cg() -> None:
    found = await run(
        MEASURED["md"],
        airplane=canard_plane(),
        extra={"centre-of-gravity-measured": X_CG_MEASURED},
    )
    quantity = found.quantity(MEASURED["md"])
    assert quantity.status is QuantityStatus.ERROR
    assert quantity.error is not None
    assert quantity.error.code == "unsupported_layout"
    assert quantity.error.category is ErrorCategory.UNSUPPORTED_CONFIGURATION
    assert found.avl.trim_calls == []


async def test_a_canard_fails_the_design_cg_quantities_through_the_neutral_point() -> None:
    quantity = (await run(DESIGN["md"], airplane=canard_plane())).quantity(DESIGN["md"])
    assert quantity.status is QuantityStatus.ERROR
    assert quantity.error is not None
    assert quantity.error.category is ErrorCategory.UPSTREAM_FAILED


async def test_two_pitch_surfaces_are_an_unsupported_layout() -> None:
    second = surface("htail2", "horizontal_tail", 0.2, 0.1, 0.8)
    found = await run(
        MEASURED["md"],
        airplane=plane(extra=(second,)),
        extra={"centre-of-gravity-measured": X_CG_MEASURED},
    )
    error = found.quantity(MEASURED["md"]).error
    assert error is not None
    assert error.code == "unsupported_layout"


@pytest.mark.parametrize("code", ["avl_trim_not_converged", "avl_trim_branch_inconsistent"])
async def test_a_trim_that_does_not_converge_is_an_error_never_a_value(code: str) -> None:
    avl = StubAvl(X_NP_AVL)
    avl.trim_failure = FormulaError(ErrorCategory.NOT_CONVERGED, code, "no trim", "none")
    found = await run(MEASURED["md"], avl=avl, extra={"centre-of-gravity-measured": X_CG_MEASURED})
    quantity = found.quantity(MEASURED["md"])
    assert quantity.status is QuantityStatus.ERROR
    assert quantity.value is None
    assert quantity.error is not None
    assert quantity.error.code == code
    assert quantity.error.category is ErrorCategory.NOT_CONVERGED


def inputs(**overrides: float) -> dict[str, Value | None]:
    given: dict[str, Value | None] = {
        "airplane": plane(),
        "m": MASS,
        "g": GRAVITY,
        "rho": RHO,
        "x_cg": 0.12,
        "v": 12.0,
        "cl_max": CL_MAX,
    }
    given.update(overrides)
    return given


def context(avl: StubAvl) -> Context:
    return Context(
        origin="t",
        solvers=solvers_with(atmosphere=StubAtmosphere({}), avl=avl, geometry=StubGeometry()),
    )


async def test_the_formula_returns_the_adapters_angle_at_the_lift_balance() -> None:
    avl = StubAvl(X_NP_AVL)
    found = await elevator_trim(inputs(), context(avl))
    cl = MASS * GRAVITY / (0.5 * RHO * 12.0**2 * S_REF)
    assert found == {"delta_e_trim": stub_trim_angle(cl, 0.12)}
    ((_, called_cl, called_x),) = avl.trim_calls
    assert close(called_cl, cl, 1e-12)
    assert called_x == 0.12


@pytest.mark.parametrize("overrides", [{"m": 0.0}, {"m": -1.0}, {"rho": float("nan")}])
async def test_a_lift_coefficient_that_is_not_positive_is_invalid_input(
    overrides: dict[str, float],
) -> None:
    avl = StubAvl(X_NP_AVL)
    with pytest.raises(FormulaError) as raised:
        await elevator_trim(inputs(**overrides), context(avl))
    assert raised.value.category is ErrorCategory.INVALID_INPUT
    assert avl.trim_calls == []


def reserve_of(found: ChainRun, slug: str = "elevator-reserve-touchdown") -> QuantityResult:
    return found.quantity(slug)


async def test_the_reserve_is_one_minus_the_share_of_the_given_deflection() -> None:
    """Hand value: trimmed at -12 deg with -20 deg given leaves 1 - 12/20 = 0.40."""
    avl = StubAvl(X_NP_AVL)
    avl.trim_delta = -12.0
    reserve = reserve_of(
        await run("elevator-reserve-touchdown", avl=avl, extra={"elevator-deflection-up": -20.0})
    )
    assert reserve.status is QuantityStatus.OK, reserve
    assert reserve.unit == "1"
    assert reserve.interval is not None
    assert set(reserve.interval.worlds) == set(WORLD_X_NP)
    for value in reserve.interval.worlds.values():
        assert close(value, 0.40, 1e-12)


async def test_the_reserve_follows_the_trim_of_each_world() -> None:
    found = await run(
        "elevator-reserve-touchdown",
        DESIGN["touchdown"],
        extra={"elevator-deflection-up": -25.0},
    )
    reserve, trim = reserve_of(found), found.quantity(DESIGN["touchdown"])
    assert reserve.interval is not None
    assert trim.interval is not None
    for world, value in reserve.interval.worlds.items():
        assert close(value, 1.0 - trim.interval.worlds[world] / -25.0, 1e-12)


async def test_a_nose_down_trim_gives_a_reserve_above_one() -> None:
    """Trimmed at +5 deg (trailing edge down) with -20 deg given: 1 - 5/(-20) = 1.25."""
    avl = StubAvl(X_NP_AVL)
    avl.trim_delta = 5.0
    reserve = reserve_of(
        await run("elevator-reserve-touchdown", avl=avl, extra={"elevator-deflection-up": -20.0})
    )
    assert reserve.interval is not None
    assert reserve.interval.min == reserve.interval.max == 1.25


async def test_a_trim_beyond_the_given_deflection_gives_a_negative_reserve() -> None:
    avl = StubAvl(X_NP_AVL)
    avl.trim_delta = -30.0
    reserve = reserve_of(
        await run("elevator-reserve-touchdown", avl=avl, extra={"elevator-deflection-up": -20.0})
    )
    assert reserve.interval is not None
    assert close(reserve.interval.min, -0.5, 1e-12)


async def test_without_the_given_deflection_there_is_no_reserve_but_the_angle_stands() -> None:
    found = await run("elevator-reserve-touchdown", DESIGN["touchdown"])
    reserve = reserve_of(found)
    assert reserve.status is QuantityStatus.NOT_APPLICABLE
    assert reserve.reason is not None
    assert reserve.reason.code is ReasonCode.NOT_GIVEN
    assert found.quantity(DESIGN["touchdown"]).status is QuantityStatus.OK


async def test_the_reserve_at_the_measured_cg_is_its_own_quantity() -> None:
    avl = StubAvl(X_NP_AVL)
    avl.trim_delta = -12.0
    found = await run(
        "elevator-reserve-touchdown-measured",
        avl=avl,
        extra={"elevator-deflection-up": -20.0, "centre-of-gravity-measured": X_CG_MEASURED},
    )
    reserve = reserve_of(found, "elevator-reserve-touchdown-measured")
    assert reserve.status is QuantityStatus.OK, reserve
    assert close(reserve.value, 0.40, 1e-12)
    assert [x for _, _, x in found.avl.trim_calls] == [X_CG_MEASURED]


async def test_a_given_deflection_of_zero_is_refused() -> None:
    found = await run("elevator-reserve-touchdown", extra={"elevator-deflection-up": 0.0})
    reserve = reserve_of(found)
    assert reserve.status is QuantityStatus.ERROR
    assert reserve.error is not None
    assert reserve.error.code == "precondition_violated"
    assert deflection_up_not_zero({"delta_e_up": 0.0}).state == "violated"
    assert deflection_up_not_zero({"delta_e_up": -20.0}).state == "held"


async def test_the_reserve_formula_is_the_plain_ratio() -> None:
    ctx = context(StubAvl(X_NP_AVL))
    found = await elevator_reserve({"delta_e_trim": -12.0, "delta_e_up": -20.0}, ctx)
    assert set(found) == {"r_e"}
    assert close(found["r_e"], 0.40, 1e-12)


def plane_with_fuselage() -> AirplaneGeometry:
    dumped = plane().model_dump(mode="json", exclude_none=True)
    dumped["fuselages"] = {
        "body": {
            "name": "body",
            "x_secs": [
                {"xyz": [-0.1, 0.0, 0.0], "a": 0.0, "b": 0.0, "n": 2.0},
                {"xyz": [0.2, 0.0, 0.0], "a": 0.03, "b": 0.03, "n": 2.0},
                {"xyz": [0.7, 0.0, 0.0], "a": 0.0, "b": 0.0, "n": 2.0},
            ],
        }
    }
    return AirplaneGeometry.model_validate(dumped)


async def test_a_fuselage_left_out_of_the_trim_is_declared() -> None:
    """The trim run has no body, as the neutral-point run: the same notice says so."""
    given = {"centre-of-gravity-measured": X_CG_MEASURED}
    found = await run(MEASURED["md"], airplane=plane_with_fuselage(), extra=given)
    quantity = found.quantity(MEASURED["md"])
    assert quantity.status is QuantityStatus.OK, quantity
    (notice,) = [
        w
        for w in quantity.warnings
        if w.code == "fuselage_not_modelled" and w.origin == MEASURED["md"]
    ]
    assert notice.severity is WarningSeverity.NOTICE
    assert "avl_body_equivalent_round" not in {w.code for w in quantity.warnings}


async def test_an_airplane_without_a_fuselage_declares_no_missing_fuselage_at_the_trim() -> None:
    found = await run(MEASURED["md"], extra={"centre-of-gravity-measured": X_CG_MEASURED})
    codes = {w.code for w in found.quantity(MEASURED["md"]).warnings}
    assert "fuselage_not_modelled" not in codes

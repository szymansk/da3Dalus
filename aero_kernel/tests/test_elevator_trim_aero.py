"""The elevator trim against the real AVL binary (aero tier, gh-1619).

The checks are internal: the trimmed angle against AVL's own moment and control derivative at the
trimmed angle of attack, against Sadraey Eq. 12.90 evaluated with AVL's derivatives at zero angle
of attack, the signs, and the public ``compute()`` on a tailed aircraft, a V-tail and a tailless
wing with elevons. No published trim deflection of an RC aircraft exists to compare with.
"""

import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from aero_kernel.api import compute
from aero_kernel.geometry import Airfoil, AirplaneGeometry
from aero_kernel.runtime import SolverRuntime
from aero_kernel.schema import (
    AircraftInput,
    ComputeRequest,
    ComputeResult,
    QuantityResult,
    QuantityStatus,
    ReasonCode,
)
from aero_kernel.solvers.asb_airplane import main_wing_properties
from aero_kernel.solvers.avl import (
    CORE_RATIO,
    N_CHORD,
    N_SPAN,
    SPLIT_N_CHORD,
    AvlAdapter,
    AvlTrim,
)
from aero_kernel.solvers.avl_hinge import trim_mesh
from aero_kernel.tests.formula_builders import close
from aero_kernel.tests.hinge_builders import conventional, device, v_tail_plane, wing_document

pytestmark = [pytest.mark.aero, pytest.mark.asyncio]

CL = 0.5
X_CG = 0.05
FIGURE = (
    Path(__file__).resolve().parents[2]
    / "_reversa_sdd"
    / "calculations"
    / "canon"
    / "figures"
    / "elevator_trim.py"
)


def cambered() -> AirplaneGeometry:
    """The conventional fixture with a cambered wing section, so ``C_Lo`` and ``C_mo`` are not zero."""
    dumped = conventional().model_dump(mode="json", exclude_none=True)
    for section in dumped["wings"]["Main"]["x_secs"]:
        section["airfoil"] = "naca2412"
    return AirplaneGeometry.model_validate(dumped)


def elevon_wing() -> AirplaneGeometry:
    """A swept tailless wing with elevons on its outer panel and a fin without a rudder."""
    wings = {
        "Main": wing_document(
            "Main wing",
            "main_wing",
            [(0.0, 0.0, 0.0, 0.25), (0.08, 0.3, 0.0, 0.22), (0.16, 0.6, 0.0, 0.18)],
            {1: device("elevon", "elevon", 0.75)},
        ),
        "Fin": wing_document(
            "Fin",
            "vertical_tail",
            [(0.2, 0.0, 0.0, 0.12), (0.24, 0.0, 0.12, 0.08)],
            {},
            symmetric=False,
        ),
    }
    return AirplaneGeometry.model_validate({"name": "elevon wing", "wings": wings})


async def trim(airplane: AirplaneGeometry, cl: float = CL, x_cg: float = X_CG) -> AvlTrim:
    async with SolverRuntime(max_workers=1) as runtime:
        return await AvlAdapter(runtime).trim(airplane, cl, x_cg)


def value_of(text: str, key: str) -> float:
    """The last ``key = number`` AVL printed."""
    found = re.findall(rf"\b{re.escape(key)}\s*=\s*(-?\d+\.\d+)", text)
    assert found, key
    return float(found[-1])


async def state_at(airplane: AirplaneGeometry, alpha_deg: float, x_cg: float) -> dict[str, float]:
    """AVL's own state at a fixed angle of attack with the pitch control at zero, on the trim mesh."""
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    async with SolverRuntime(max_workers=1) as runtime:
        adapter = AvlAdapter(runtime)
        mesh = trim_mesh(
            airplane,
            N_SPAN,
            number,
            join_tolerance_m=adapter.join_tolerance_m(),
            joint_gap_per_chord=adapter.joint_gap_per_chord(),
            axis_tolerance=adapter.axis_tolerance(),
            split_n_chord=SPLIT_N_CHORD,
        )
        contours = await adapter._contours(tuple(numbers))  # pyright: ignore[reportPrivateUsage]
        stdout = await adapter._execute(  # pyright: ignore[reportPrivateUsage]
            mesh.surfaces,
            contours,
            (N_CHORD, N_SPAN),
            f"oper\no\nc\n{CORE_RATIO}\n\na a {alpha_deg!r}\nd1 d1 0\nx\nst\n\n\nquit\n",
            main_wing_properties(airplane),
            (x_cg, airplane.xyz_ref[1], airplane.xyz_ref[2]),
        )
    keys = {
        "cl": "CLtot",
        "cm": "Cmtot",
        "cl_alpha": "CLa",
        "cm_alpha": "Cma",
        "cl_delta": "CLd01",
        "cm_delta": "Cmd01",
    }
    return {name: value_of(stdout, key) for name, key in keys.items()}


@pytest.mark.parametrize("build", [conventional, cambered])
async def test_the_trimmed_angle_is_the_moment_without_deflection_over_the_control_derivative(
    build: Any,
) -> None:
    """At the trimmed angle of attack AVL is linear in the deflection: ``delta = -C_m(delta = 0) /
    C_m,delta`` with both from AVL's own output of that state (five and six decimals printed)."""
    airplane = build()
    found = await trim(airplane)
    rest = await state_at(airplane, found.alpha_deg, X_CG)
    assert close(found.delta_deg, -rest["cm"] / rest["cm_delta"], 2e-3)


@pytest.mark.parametrize("build", [conventional, cambered])
async def test_the_trimmed_angle_is_sadraeys_closed_form_with_avls_derivatives(build: Any) -> None:
    """Sadraey Eq. 12.90 with the thrust moment zero: ``C_Lo`` and ``C_mo`` at zero angle of attack
    and deflection, the four derivatives of that state. AVL's forces are not exactly linear in the
    angle of attack, hence the tolerance."""
    airplane = build()
    found = await trim(airplane)
    zero = await state_at(airplane, 0.0, X_CG)
    closed_form = -(zero["cm"] * zero["cl_alpha"] + (CL - zero["cl"]) * zero["cm_alpha"]) / (
        zero["cl_alpha"] * zero["cm_delta"] - zero["cm_alpha"] * zero["cl_delta"]
    )
    assert close(found.delta_deg, closed_form, 2e-2)


async def test_a_centre_of_gravity_ahead_of_the_neutral_point_needs_a_nose_up_trim() -> None:
    found = await trim(conventional())
    assert found.cm_alpha < 0.0  # stable about this centre of gravity
    assert found.delta_deg < 0.0  # trailing edge up


async def test_moving_the_centre_of_gravity_forward_makes_the_angle_more_negative() -> None:
    aft, forward = await trim(conventional(), x_cg=0.05), await trim(conventional(), x_cg=0.03)
    assert forward.delta_deg < aft.delta_deg < 0.0


async def test_a_higher_lift_coefficient_needs_more_nose_up_trim() -> None:
    slow, fast = await trim(conventional(), cl=0.8), await trim(conventional(), cl=0.3)
    assert slow.delta_deg < fast.delta_deg < 0.0


async def test_ruddervators_act_together_as_the_pitch_control() -> None:
    """Both halves deflect the same way: trailing edge down adds lift and a nose-down moment. Were
    the halves opposed, neither derivative would be there."""
    found = await trim(v_tail_plane())
    elevator = await trim(conventional())
    assert found.cl_delta > 0.0
    assert found.cm_delta < 0.0
    assert found.delta_deg < 0.0
    # the same order as the elevator of the conventional tail of similar size
    assert 0.3 < found.cm_delta / elevator.cm_delta < 3.0


async def test_the_figures_example_is_what_avl_prints(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hand example of the canon figure ``elevator-trim`` is this fixture at this state."""
    # the script imports _svg beside it
    monkeypatch.setattr(sys, "path", [str(FIGURE.parent), *sys.path])
    spec = importlib.util.spec_from_file_location("canon_figure_elevator_trim_aero", FIGURE)
    assert spec is not None
    assert spec.loader is not None
    figure: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(figure)
    found = await trim(conventional(), figure.CL, figure.X_CG)
    printed = (found.cm_rest, found.cl_alpha, found.cm_alpha, found.cl_delta, found.cm_delta)
    stated = (
        figure.CM_REST,
        figure.CL_ALPHA,
        figure.CM_ALPHA,
        figure.CL_DELTA,
        figure.CM_DELTA,
    )
    assert printed == stated
    assert close(figure.delta_trim(), found.delta_deg, 5e-3)


VALUES = {
    "aircraft-mass": 0.6,
    "altitude": 0.0,
    "cruise-speed-target": 14.0,
    "elevator-deflection-up": -20.0,
}
REQUESTED = (
    "elevator-deflection-trim-touchdown",
    "elevator-deflection-trim-md",
    "elevator-deflection-trim-cruise",
    "elevator-deflection-trim-cruise-measured",
    "elevator-reserve-touchdown",
)
NOTICES = {"trim_thrust_neglected", "trim_inviscid_linear", "trim_no_stall"}


async def computed(airplane: AirplaneGeometry, x_cg: float) -> ComputeResult:
    aircraft = AircraftInput.model_validate(
        {"airplane": airplane, "values": {**VALUES, "centre-of-gravity-measured": x_cg}}
    )
    return await compute(aircraft, ComputeRequest(quantities=REQUESTED), max_workers=1)


def numbers_of(quantity: QuantityResult) -> list[float]:
    if quantity.interval is not None:
        return list(quantity.interval.worlds.values())
    assert quantity.value is not None
    return [quantity.value]


@pytest.mark.parametrize(
    ("build", "x_cg"),
    [(conventional, 0.05), (v_tail_plane, 0.05), (elevon_wing, 0.09)],
    ids=["tailed", "v_tail", "tailless_elevons"],
)
async def test_the_quantities_compute_through_the_public_interface(build: Any, x_cg: float) -> None:
    result = await computed(build(), x_cg)
    assert result.input_errors == ()
    by_slug = {q.slug: q for q in result.quantities}
    for slug in REQUESTED:
        quantity = by_slug[slug]
        assert quantity.status is QuantityStatus.OK, (slug, quantity.error)
        assert {w.code for w in quantity.warnings} >= NOTICES, slug
    for slug in REQUESTED[:3]:
        assert by_slug[slug].interval is not None, slug  # one value per neutral-point world
        assert by_slug[slug].unit == "deg"
    measured = by_slug["elevator-deflection-trim-cruise-measured"]
    assert measured.value is not None
    assert measured.value < 0.0  # the measured CG is ahead of the neutral point: nose-up trim
    touchdown = by_slug["elevator-deflection-trim-touchdown"]
    reserve = by_slug["elevator-reserve-touchdown"]
    assert reserve.interval is not None
    assert touchdown.interval is not None
    for world, value in reserve.interval.worlds.items():
        assert close(value, 1.0 - touchdown.interval.worlds[world] / -20.0, 1e-12)
    # slower flight at the same centre of gravity needs more nose-up trim
    assert max(numbers_of(touchdown)) < min(numbers_of(by_slug["elevator-deflection-trim-cruise"]))


async def test_an_all_fixed_model_is_not_applicable_through_the_public_interface() -> None:
    result = await computed(conventional(main={}, tail={}, fin={}), 0.05)
    assert result.input_errors == ()
    for quantity in result.quantities:
        assert quantity.status is QuantityStatus.NOT_APPLICABLE, quantity.slug
        assert quantity.reason is not None
        assert quantity.reason.code is ReasonCode.CONDITION_NOT_MET

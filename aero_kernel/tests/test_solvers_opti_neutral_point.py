"""AeroBuildup's neutral point of the OPT adapter: the ``aerobuildup`` world of a tailless aircraft (#1206).

Fast tier, AeroSandbox faked at the solver boundary, as the other OPT adapter tests do: the worker with
the closed-form lift stand-in of ``test_solvers_opti_level`` and a recording ``evaluate_neutral_point``;
the adapter with a canned worker; ``evaluate_neutral_point`` with a fake ``load_aerosandbox``.
"""

import math
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from aero_kernel.config import config
from aero_kernel.context import Context
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.formulas.neutral_point import neutral_point
from aero_kernel.runtime import WorkerDiagnostics, WorkerOutcome
from aero_kernel.solvers import aerobuildup as aerobuildup_module
from aero_kernel.solvers import opti as opti_module
from aero_kernel.solvers.aerobuildup import evaluate_neutral_point
from aero_kernel.solvers.opti import (
    NeutralPointRequest,
    NeutralPointSolution,
    OptiAdapter,
    level_point_worker,
    neutral_point_worker,
)
from aero_kernel.tests.formula_builders import StubAtmosphere, close, solvers_with
from aero_kernel.tests.np_builders import CONVENTIONAL, airplane_with
from aero_kernel.tests.solver_builders import AIR, K_E_D0, InProcessRuntime, airplane
from aero_kernel.tests.test_solvers_opti_level import (
    AREA,
    GRAVITY,
    MASS,
    TOLERANCE,
    installed,
    stand_in_cl,
)
from aero_kernel.tests.test_solvers_opti_level_point import point_request

pytestmark = pytest.mark.asyncio

X_NP = 0.42  # m, the recording evaluate_neutral_point's answer
SOLUTION = NeutralPointSolution(x_np=0.4, alpha_deg=3.0, cl=0.5)


def np_request(v_ms: float) -> NeutralPointRequest:
    return NeutralPointRequest(
        airplane=airplane(),
        mass_kg=MASS,
        gravity=GRAVITY,
        air=AIR,
        v_ms=v_ms,
        k_e_d0=K_E_D0,
        lift_tolerance=TOLERANCE,
    )


def recording_x_np(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    """Replace ``evaluate_neutral_point`` in the worker's module; returns its calls."""
    calls: list[tuple[object, ...]] = []

    def evaluate(*args: object) -> float:
        calls.append(args)
        return X_NP

    monkeypatch.setattr(opti_module, "evaluate_neutral_point", evaluate)
    return calls


def speed_of(cl: float) -> float:
    """The speed at which the stand-in's weight needs the lift coefficient ``cl``."""
    return math.sqrt(2.0 * MASS * GRAVITY / (AIR.density * AREA * cl))


# --- the worker ---------------------------------------------------------------------------------------


async def test_the_worker_reads_x_np_at_the_level_flight_angle_of_the_speed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The angle is where the stand-in's lift carries m g at V (C_L = 0.6); x_np is asked there, in
    the same air, at the same speed, with the kernel's NeuralFoil model size."""
    installed(monkeypatch)
    calls = recording_x_np(monkeypatch)
    speed = speed_of(0.6)
    found = neutral_point_worker(np_request(speed)).value
    assert found.x_np == X_NP
    assert close(found.cl, 0.6, 1e-6)
    assert close(stand_in_cl(found.alpha_deg), 0.6, 1e-6)
    ((converted, air, v_ms, alpha, model_size),) = calls
    assert isinstance(converted, SimpleNamespace)  # the converted airplane of the stand-in
    assert converted.s_ref == AREA
    assert (air, v_ms, alpha) == (AIR, speed, found.alpha_deg)
    assert model_size == opti_module.NEURALFOIL_MODEL_SIZE


async def test_the_worker_flies_the_angle_of_the_level_point_of_the_same_speed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One lift-equals-weight solve in the kernel: the same angle as level_point_worker at n = 1."""
    installed(monkeypatch)
    recording_x_np(monkeypatch)
    speed = speed_of(0.4)
    found = neutral_point_worker(np_request(speed)).value
    point = level_point_worker(point_request(speed)).value
    assert close(found.alpha_deg, point.alpha_deg, 1e-12)
    assert close(found.cl, point.cl, 1e-12)


async def test_a_speed_the_wing_cannot_fly_at_is_not_converged_and_asks_no_x_np(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed(monkeypatch)
    calls = recording_x_np(monkeypatch)
    with pytest.raises(FormulaError) as caught:
        neutral_point_worker(np_request(speed_of(2.0)))  # C_L = 2 > the stand-in's peak 1.25
    assert (caught.value.category, caught.value.code) == (
        ErrorCategory.NOT_CONVERGED,
        "not_converged",
    )
    assert calls == []


# --- the adapter --------------------------------------------------------------------------------------


def canned(seen: list[NeutralPointRequest] | None = None) -> object:
    def worker(request: NeutralPointRequest) -> WorkerOutcome[NeutralPointSolution]:
        if seen is not None:
            seen.append(request)
        return WorkerOutcome(value=SOLUTION, diagnostics=WorkerDiagnostics(duration_s=0.0))

    return worker


async def test_the_adapter_hands_the_worker_the_operating_point(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[NeutralPointRequest] = []
    monkeypatch.setattr(opti_module, "neutral_point_worker", canned(seen))
    plane = airplane()
    result = await OptiAdapter(InProcessRuntime()).neutral_point(plane, MASS, GRAVITY, AIR, 9.6)
    (request,) = seen
    assert (request.airplane, request.mass_kg, request.gravity, request.air, request.v_ms) == (
        plane,
        MASS,
        GRAVITY,
        AIR,
        9.6,
    )
    assert request.k_e_d0 == K_E_D0
    assert request.lift_tolerance == config().opt_level_lift_tolerance.value
    assert result == SOLUTION


@pytest.mark.parametrize("device", [("flap", 10.0), ("aileron", 4.0)])
async def test_a_deflected_device_is_refused_flap_included(
    monkeypatch: pytest.MonkeyPatch, device: tuple[str, float]
) -> None:
    """The neutral point is that of the clean airplane, as in the AVL world: unlike evaluate, a
    deflected flap is not mapped but refused, and the worker never runs."""
    seen: list[NeutralPointRequest] = []
    monkeypatch.setattr(opti_module, "neutral_point_worker", canned(seen))
    plane = airplane(device=device, hinge=0.75)
    with pytest.raises(FormulaError) as raised:
        await OptiAdapter(InProcessRuntime()).neutral_point(plane, MASS, GRAVITY, AIR, 9.6)
    assert raised.value.category is ErrorCategory.UNSUPPORTED_CONFIGURATION
    assert seen == []


@pytest.mark.parametrize(
    ("mass", "gravity", "speed", "parameter"),
    [
        (0.0, GRAVITY, 9.6, "m"),
        (math.nan, GRAVITY, 9.6, "m"),
        (MASS, -1.0, 9.6, "g"),
        (MASS, GRAVITY, 0.0, "v"),
        (MASS, GRAVITY, math.inf, "v"),
    ],
)
async def test_an_inadmissible_input_is_invalid_input(
    monkeypatch: pytest.MonkeyPatch, mass: float, gravity: float, speed: float, parameter: str
) -> None:
    monkeypatch.setattr(opti_module, "neutral_point_worker", canned())
    with pytest.raises(FormulaError) as raised:
        await OptiAdapter(InProcessRuntime()).neutral_point(airplane(), mass, gravity, AIR, speed)
    assert raised.value.category is ErrorCategory.INVALID_INPUT
    assert raised.value.parameter == parameter


async def test_a_missing_aerosandbox_is_tool_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(OptiAdapter, "requirements", {"no-such-distribution": "no_such_xyz"})
    with pytest.raises(FormulaError) as raised:
        await OptiAdapter(InProcessRuntime()).neutral_point(airplane(), MASS, GRAVITY, AIR, 9.6)
    assert raised.value.category is ErrorCategory.TOOL_UNAVAILABLE


# --- evaluate_neutral_point ---------------------------------------------------------------------------


async def test_evaluate_neutral_point_asks_the_alpha_derivatives_with_every_flag_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One AeroBuildup run at the given point; only the alpha derivatives, every flag explicit (no
    library default); x_np read from the result as a float."""
    runs: list[dict[str, Any]] = []

    def aerobuildup(airplane: object, op_point: Any, **kwargs: object) -> SimpleNamespace:
        run: dict[str, Any] = {"airplane": airplane, "op": op_point, **kwargs}
        runs.append(run)

        def with_derivatives(**flags: bool) -> dict[str, Any]:
            run["flags"] = flags
            return {"x_np": np.array([0.4282]), "CL": 0.5}

        return SimpleNamespace(run_with_stability_derivatives=with_derivatives)

    def operating_point(**kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(**kwargs)

    fake = SimpleNamespace(AeroBuildup=aerobuildup, OperatingPoint=operating_point)
    monkeypatch.setattr(aerobuildup_module, "load_aerosandbox", lambda: fake)
    plane = object()
    x_np = evaluate_neutral_point(plane, AIR, 9.6, 2.5, "xlarge")
    assert x_np == 0.4282
    assert isinstance(x_np, float)
    (run,) = runs
    assert (run["airplane"], run["model_size"]) == (plane, "xlarge")
    assert run["flags"] == {"alpha": True, "beta": False, "p": False, "q": False, "r": False}
    assert (run["op"].velocity, run["op"].alpha) == (9.6, 2.5)
    assert run["op"].atmosphere.density() == AIR.density


# --- the formula: a world outside the layout's set is a kernel defect, never a value ------------------


@pytest.mark.parametrize(
    ("layout", "world"),
    [(("main_wing",), "pappas"), (CONVENTIONAL, "aerobuildup")],
    ids=["tailless-pappas", "tailed-aerobuildup"],
)
async def test_a_world_outside_the_set_of_the_layout_is_a_type_error(
    layout: tuple[str, ...], world: str
) -> None:
    """The graph chooses the set (ADR 0031); the formula never maps a foreign world to a value."""
    context = Context(
        origin="neutral-point", solvers=solvers_with(atmosphere=StubAtmosphere({})), world=world
    )
    inputs = {
        "airplane": airplane_with(*layout),
        "m": MASS,
        "g": GRAVITY,
        "rho": AIR.density,
        "mu": AIR.dynamic_viscosity,
        "a": AIR.speed_of_sound,
        "v_md": 9.6,
        "eta_h": 0.65,
    }
    with pytest.raises(TypeError, match=world):
        await neutral_point(inputs, context)

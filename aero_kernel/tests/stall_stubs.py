"""A stub OPT adapter that answers the stall problem from a closed-form lift curve."""

import math
from collections.abc import Callable, Sequence

from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.runtime import SolverRuntime
from aero_kernel.schema import FlowConditions, KernelWarning, Polar
from aero_kernel.solvers.air import AirState
from aero_kernel.solvers.opti import (
    BestGlide,
    BestGlideSolution,
    DeflectionDiagnostics,
    DeviceConfidence,
    Evaluation,
    Forces,
    LevelFlight,
    LevelPolar,
    MinSink,
    MinSinkSolution,
    NeutralPointSolution,
    OptiAdapter,
    SectionConfidence,
    Stall,
    StallSolution,
    SteadyRoll,
    ZeroLift,
    ZeroLiftSolution,
)
from aero_kernel.tests.asb_fakes import stand_in_main_wing_properties

STEP = 0.25


def flap_confidence(value: float) -> DeflectionDiagnostics:
    """The diagnostics of a deflected run whose one flap (on Main) has the confidence ``value``."""
    section = SectionConfidence(area_m2=0.05, span_m=0.2, confidence=value, at_m=(0.0, 0.3, 0.0))
    return DeflectionDiagnostics(
        min_confidence=value,
        min_confidence_wing="Main",
        max_effective_alpha_deg=10.0,
        max_effective_alpha_wing="Main",
        devices=(DeviceConfidence(wing="Main", device="flap", sections=(section,)),),
    )


CD0, K = 0.03, 0.05  # the parabolic polar of the best-glide stub
GLIDE_ALPHA = 5.7  # deg
SINK_ALPHA = 9.0  # deg, the stub's angle of attack at the minimum sink
UPRIGHT_PEAK = (15.75, 1.19)  # alpha_S in deg, C_L,max
INVERTED_TROUGH = (-10.0, -0.70)
LIFT_N, DRAG_N = 14.7, 0.98  # the forces of the stub's AeroBuildup evaluation


def stub_zero_lift(v_ms: float) -> ZeroLiftSolution:
    """The stub's root and slope, linear in V so that each application's speed is visible."""
    return ZeroLiftSolution(alpha_0_deg=-0.25 * v_ms, cl_alpha_per_rad=5.0 + 0.01 * v_ms)


def lift_curve(peak: tuple[float, float], upright: bool) -> Polar:
    """A sweep -15..25 deg with a first extremum at ``peak`` and a second branch behind it."""
    return lift_curve_at(peak, upright, [-15.0 + k * STEP for k in range(161)])


def lift_curve_at(peak: tuple[float, float], upright: bool, alphas: Sequence[float]) -> Polar:
    """The stub's lift curve sampled at ``alphas``: linear up to ``peak``, 0.2 per degree down."""
    at, top = peak

    def cl(alpha: float) -> float:
        if upright:
            return top - 0.04 * (at - alpha) if alpha <= at else max(top - 0.2 * (alpha - at), 0.8)
        return top + 0.04 * (alpha - at) if alpha >= at else min(top + 0.2 * (at - alpha), -0.4)

    return Polar(
        alpha_deg=tuple(alphas),
        cl=tuple(cl(a) for a in alphas),
        cd=(0.05,) * len(alphas),
    )


def consistent_stall(
    airplane: AirplaneGeometry, mass: float, gravity: float, n_load: float, air: AirState
) -> StallSolution:
    """The self-consistent answer: V_S from the closed form with the lift curve's extremum."""
    upright = n_load > 0.0
    alpha_s, cl_max = UPRIGHT_PEAK if upright else INVERTED_TROUGH
    area = stand_in_main_wing_properties(airplane).s_ref
    v_s = math.sqrt(2.0 * abs(n_load) * mass * gravity / (air.density * area * abs(cl_max)))
    flow = FlowConditions(
        v_ms=v_s,
        density=air.density,
        dynamic_viscosity=air.dynamic_viscosity,
        speed_of_sound=air.speed_of_sound,
    )
    polar = lift_curve((alpha_s, cl_max), upright).model_copy(update={"conditions": flow})
    return StallSolution(v_s=v_s, cl_max=cl_max, alpha_s=alpha_s, polar=polar)


def consistent_glide(
    airplane: AirplaneGeometry, mass: float, gravity: float, n_load: float, air: AirState
) -> BestGlideSolution:
    """The closed-form answers of a parabolic polar CD = CD0 + k CL^2 (hand values).

    V_md = sqrt(2 n m g / (rho S)) (k / CD0)^(1/4); CL_md = sqrt(CD0 / k); (L/D)max = 1 / (2 sqrt(CD0 k)).
    """
    area = stand_in_main_wing_properties(airplane).s_ref
    v_md = math.sqrt(2.0 * n_load * mass * gravity / (air.density * area)) * (K / CD0) ** 0.25
    return BestGlideSolution(
        v_md=v_md,
        e_max=1.0 / (2.0 * math.sqrt(CD0 * K)),
        alpha_md=GLIDE_ALPHA,
        cl_md=math.sqrt(CD0 / K),
    )


def consistent_min_sink(
    airplane: AirplaneGeometry, mass: float, gravity: float, n_load: float, air: AirState
) -> MinSinkSolution:
    """The closed-form answers of a parabolic polar CD = CD0 + k CL^2 (hand values).

    The sink rate V D / W is least where the induced drag is three times the parasite drag:
    CL_mp = sqrt(3 CD0 / k) and V_mp = sqrt(2 n m g / (rho S)) (k / (3 CD0))^(1/4) = V_md / 3^(1/4).
    """
    area = stand_in_main_wing_properties(airplane).s_ref
    v_mp = (
        math.sqrt(2.0 * n_load * mass * gravity / (air.density * area)) * (K / (3.0 * CD0)) ** 0.25
    )
    return MinSinkSolution(v_mp=v_mp, alpha_mp=SINK_ALPHA, cl_mp=math.sqrt(3.0 * CD0 / K))


class StubOpti(OptiAdapter):
    """Records its calls and answers consistently, or with a given solution."""

    def __init__(self, answer: StallSolution | None = None, delay_s: float = 0.0) -> None:
        super().__init__(SolverRuntime())
        self.answer = answer
        self.glide_answer: BestGlideSolution | None = None
        self.sink_answer: MinSinkSolution | None = None
        self.sink_calls: list[tuple[AirplaneGeometry, float, float, float, AirState]] = []
        self.glide_calls: list[tuple[AirplaneGeometry, float, float, float, AirState]] = []
        self.sweep_answer: Callable[[Sequence[float]], Polar] | None = None
        self.sweep_calls: list[tuple[AirplaneGeometry, AirState, float, tuple[float, ...]]] = []
        self.roll_rad_s = 3.0  # |p| of the stub's steady roll, signed by the command
        self.roll_failure: Exception | None = None
        self.roll_confidence: DeflectionDiagnostics | None = None
        self.roll_calls: list[tuple[AirplaneGeometry, float, float, AirState, float, float]] = []
        self.forces = Forces(lift_n=LIFT_N, drag_n=DRAG_N)
        self.level_answer: Callable[[Sequence[float]], LevelPolar] | None = None
        self.level_warnings: tuple[KernelWarning, ...] = ()
        self.level_calls: list[
            tuple[AirplaneGeometry, float, float, AirState, tuple[float, ...]]
        ] = []
        self.evaluate_calls: list[tuple[AirplaneGeometry, AirState, float, float]] = []
        self.zero_lift_calls: list[tuple[AirplaneGeometry, AirState, float]] = []
        self.neutral_point_x = 0.135  # m, the stub AeroBuildup's neutral point (tailless world)
        self.neutral_point_failure: Exception | None = None
        self.neutral_point_calls: list[tuple[AirplaneGeometry, float, float, AirState, float]] = []
        self.delay_s = delay_s
        self.calls: list[tuple[AirplaneGeometry, float, float, float, AirState]] = []
        self.cancelled = False

    async def stall(
        self,
        airplane: AirplaneGeometry,
        mass_kg: float,
        gravity: float,
        n_load: float,
        air: AirState,
    ) -> Stall:
        """Answer without a solver."""
        import asyncio

        self.calls.append((airplane, mass_kg, gravity, n_load, air))
        try:
            await asyncio.sleep(self.delay_s)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        solution = self.answer or consistent_stall(airplane, mass_kg, gravity, n_load, air)
        return Stall(solution=solution, warnings=())

    async def best_glide(
        self,
        airplane: AirplaneGeometry,
        mass_kg: float,
        gravity: float,
        n_load: float,
        air: AirState,
    ) -> BestGlide:
        """Answer the best-glide problem without a solver."""
        import asyncio

        self.glide_calls.append((airplane, mass_kg, gravity, n_load, air))
        try:
            await asyncio.sleep(self.delay_s)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        solution = self.glide_answer or consistent_glide(airplane, mass_kg, gravity, n_load, air)
        return BestGlide(solution=solution, warnings=())

    async def sweep(
        self, airplane: AirplaneGeometry, air: AirState, v_ms: float, alphas_deg: Sequence[float]
    ) -> Polar:
        """Answer an alpha sweep without a solver: the stub's own lift curve, or ``sweep_answer``."""
        self.sweep_calls.append((airplane, air, v_ms, tuple(alphas_deg)))
        if self.sweep_answer is not None:
            return self.sweep_answer(alphas_deg)
        return lift_curve_at(UPRIGHT_PEAK, True, alphas_deg)

    async def min_sink(
        self,
        airplane: AirplaneGeometry,
        mass_kg: float,
        gravity: float,
        n_load: float,
        air: AirState,
    ) -> MinSink:
        """Answer the minimum-sink problem without a solver."""
        import asyncio

        self.sink_calls.append((airplane, mass_kg, gravity, n_load, air))
        try:
            await asyncio.sleep(self.delay_s)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        solution = self.sink_answer or consistent_min_sink(airplane, mass_kg, gravity, n_load, air)
        return MinSink(solution=solution, warnings=())

    async def steady_roll(
        self,
        airplane: AirplaneGeometry,
        mass_kg: float,
        gravity: float,
        air: AirState,
        v_ms: float,
        delta_a_deg: float,
    ) -> SteadyRoll:
        """Answer the steady roll without a solver: ``roll_rad_s`` with the sign of the command."""
        self.roll_calls.append((airplane, mass_kg, gravity, air, v_ms, delta_a_deg))
        if self.roll_failure is not None:
            raise self.roll_failure
        return SteadyRoll(
            p_rad_s=math.copysign(self.roll_rad_s, delta_a_deg),
            alpha_deg=4.0,
            warnings=(),
            confidence=self.roll_confidence,
        )

    async def evaluate(
        self, airplane: AirplaneGeometry, air: AirState, v_ms: float, alpha_deg: float
    ) -> Evaluation:
        """Answer the AeroBuildup evaluation without a solver: ``forces``."""
        self.evaluate_calls.append((airplane, air, v_ms, alpha_deg))
        return Evaluation(forces=self.forces, warnings=())

    async def zero_lift(self, airplane: AirplaneGeometry, air: AirState, v_ms: float) -> ZeroLift:
        """Answer the zero-lift root without a solver: :func:`stub_zero_lift` at the speed."""
        self.zero_lift_calls.append((airplane, air, v_ms))
        return ZeroLift(solution=stub_zero_lift(v_ms), warnings=())

    async def neutral_point(
        self,
        airplane: AirplaneGeometry,
        mass_kg: float,
        gravity: float,
        air: AirState,
        v_ms: float,
    ) -> NeutralPointSolution:
        """Answer AeroBuildup's neutral point without a solver: ``neutral_point_x``, or the failure."""
        self.neutral_point_calls.append((airplane, mass_kg, gravity, air, v_ms))
        if self.neutral_point_failure is not None:
            raise self.neutral_point_failure
        return NeutralPointSolution(x_np=self.neutral_point_x, alpha_deg=3.0, cl=0.5)

    async def level_polar(
        self,
        airplane: AirplaneGeometry,
        mass_kg: float,
        gravity: float,
        air: AirState,
        cl_levels: Sequence[float],
    ) -> LevelFlight:
        """Answer the level-flight polar without a solver: the stub's parabola, or ``level_answer``."""
        levels = tuple(cl_levels)
        self.level_calls.append((airplane, mass_kg, gravity, air, levels))
        if self.level_answer is not None:
            return LevelFlight(polar=self.level_answer(levels), warnings=self.level_warnings)
        return LevelFlight(polar=parabolic_level_polar(levels), warnings=self.level_warnings)


def parabolic_level_polar(levels: Sequence[float], cd0: float = CD0, k: float = K) -> LevelPolar:
    """A level-flight polar that is exactly the parabola ``cd0 + k C_L^2`` (speed and angle are fillers)."""
    return LevelPolar(
        v_ms=tuple(10.0 for _ in levels),
        alpha_deg=tuple(5.0 for _ in levels),
        cl=tuple(levels),
        cd=tuple(cd0 + k * level * level for level in levels),
    )

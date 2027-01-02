"""Builders for the neutral-point tests: a conventional airplane of known planform and a stub AVL."""

import math
from typing import Any

from aero_kernel.build import shipped_build
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.rules import Rules
from aero_kernel.runtime import SolverRuntime
from aero_kernel.schema import KernelWarning
from aero_kernel.solvers.air import AirState
from aero_kernel.solvers.avl import (
    AvlAdapter,
    AvlHinge,
    AvlLateral,
    AvlLoads,
    AvlNeutralPoint,
    AvlRoll,
    AvlTrim,
)
from aero_kernel.solvers.avl_hinge import hinge_mesh
from aero_kernel.tests.mesh_helpers import JOINT_GAP_PER_CHORD

# Hand fixture: main wing half span 0.7 m, chord 0.2 m, leading edge x = 0.05 m (S = 0.28 m^2,
# AR = 7, c_MAC = 0.2 m, x_ac = 0.10 m); tail half span 0.2 m, chord 0.1 m, leading edge x = 0.60 m
# (S_h = 0.04 m^2, AR_h = 4, x_ac = 0.625 m).
MAIN = {"half_span": 0.7, "chord": 0.2, "x_le": 0.05}
TAIL = {"half_span": 0.2, "chord": 0.1, "x_le": 0.60}


def surface(name: str, surface_type: str, half_span: float, chord: float, x_le: float) -> Any:
    """A mirrored rectangular surface from y = 0 to ``half_span``."""
    sections = [
        {"xyz_le": [x_le, y, 0.0], "chord": chord, "twist": 0.0, "airfoil": "naca0012"}
        for y in (0.0, half_span)
    ]
    return {"name": name, "symmetric": True, "surface_type": surface_type, "x_secs": sections}


def airplane_with(*types: str) -> AirplaneGeometry:
    """An airplane whose wings have the given surface types, the first being the main wing.

    The main wing and a ``horizontal_tail`` have the fixture planforms; any other type gets the tail's.
    """
    wings: dict[str, Any] = {}
    for index, surface_type in enumerate(types):
        geometry = MAIN if surface_type == "main_wing" else TAIL
        name = f"{surface_type}-{index}"
        wings[name] = surface(name, surface_type, **geometry)
    return AirplaneGeometry.model_validate({"name": "np", "wings": wings})


CONVENTIONAL = ("main_wing", "horizontal_tail")


def stub_trim_angle(cl: float, x_cg: float) -> float:
    """The trimmed deflection in degrees :class:`StubAvl` answers: more nose-up with lift and a forward CG."""
    return -8.0 * cl - 40.0 * (0.2 - x_cg)


class StubAvl(AvlAdapter):
    """An AVL adapter that records the lift coefficient it is asked for and answers a canned x_NP."""

    def __init__(self, x_np: float = 0.14, warnings: tuple[KernelWarning, ...] = ()) -> None:
        super().__init__(SolverRuntime())
        self.x_np = x_np
        self.canned_warnings = warnings
        self.calls: list[tuple[AirplaneGeometry, float]] = []
        self.failure: Exception | None = None
        self.p_hat = (
            0.08  # |p'b/2V| of the stub's steady roll (inside AVL's range), signed by the command
        )
        self.roll_calls: list[tuple[AirplaneGeometry, float, float]] = []
        self.roll_failure: Exception | None = None
        # AVL's stability-axis derivatives of a conventional, spirally unstable airplane
        self.lateral = AvlLateral(
            c_l_beta=-0.05, c_n_beta=0.07, c_l_p=-0.55, c_n_p=-0.04, c_l_r=0.11, c_n_r=-0.06
        )
        self.lateral_calls: list[tuple[AirplaneGeometry, float, float]] = []
        self.lateral_failure: Exception | None = None
        # a half wing of two strips: the loads per q of AVL's rows (root, strip centres, tip)
        self.loads = AvlLoads(
            y_strip=(0.175, 0.525),
            c_cl=(0.14, 0.10),
            y_station=(0.0, 0.175, 0.525, 0.7),
            shear=(0.05, 0.04, 0.01, 0.0),
            moment=(0.012, 0.009, 0.001, 0.0),
        )
        self.loads_calls: list[tuple[AirplaneGeometry, float]] = []
        self.loads_failure: Exception | None = None
        self.hinge_calls: list[dict[str, Any]] = []
        self.hinge_failure: Exception | None = None
        self.hinge_answer: dict[str, float] | None = None  # replaces the derived moments
        self.trim_calls: list[tuple[AirplaneGeometry, float, float]] = []
        self.trim_failure: Exception | None = None
        self.trim_delta: float | None = None  # replaces stub_trim_angle

    async def spanwise_loads(self, airplane: AirplaneGeometry, cl: float) -> AvlLoads:
        """Answer the canned loads without AVL, and record the call."""
        self.loads_calls.append((airplane, cl))
        if self.loads_failure is not None:
            raise self.loads_failure
        return self.loads.model_copy(update={"warnings": self.canned_warnings})

    async def neutral_point(self, airplane: AirplaneGeometry, cl: float) -> AvlNeutralPoint:
        """Answer without AVL."""
        self.calls.append((airplane, cl))
        if self.failure is not None:
            raise self.failure
        return AvlNeutralPoint(x_np=self.x_np, warnings=self.canned_warnings)

    async def steady_roll(
        self, airplane: AirplaneGeometry, cl: float, delta_a_deg: float
    ) -> AvlRoll:
        """Answer the steady roll without AVL: ``p_hat`` with the sign of the command."""
        self.roll_calls.append((airplane, cl, delta_a_deg))
        if self.roll_failure is not None:
            raise self.roll_failure
        return AvlRoll(p_hat=math.copysign(self.p_hat, delta_a_deg), warnings=self.canned_warnings)

    async def lateral_derivatives(
        self, airplane: AirplaneGeometry, cl: float, x_cg: float
    ) -> AvlLateral:
        """Answer the lateral derivatives without AVL: the canned ones, and record the call."""
        self.lateral_calls.append((airplane, cl, x_cg))
        if self.lateral_failure is not None:
            raise self.lateral_failure
        return self.lateral.model_copy(update={"warnings": self.canned_warnings})

    async def trim(self, airplane: AirplaneGeometry, cl: float, x_cg: float) -> AvlTrim:
        """Answer the trim without AVL: :func:`stub_trim_angle` or the fixed angle, and record the call."""
        self.trim_calls.append((airplane, cl, x_cg))
        if self.trim_failure is not None:
            raise self.trim_failure
        delta = stub_trim_angle(cl, x_cg) if self.trim_delta is None else self.trim_delta
        return AvlTrim(
            delta_deg=delta,
            alpha_deg=5.0,
            cm_rest=-0.05,
            cl_alpha=4.5,
            cm_alpha=-0.7,
            cl_delta=0.009,
            cm_delta=-0.026,
            warnings=self.canned_warnings,
        )

    async def hinge_moments(
        self,
        airplane: AirplaneGeometry,
        *,
        cl: float,
        role: str,
        delta_deg: float,
        speed_ms: float,
        air: AirState,
    ) -> AvlHinge:
        """Answer the hinge moments without AVL: 1e-3 N*m per degree, signed by the side, and record the call."""
        self.hinge_calls.append(
            {
                "airplane": airplane,
                "cl": cl,
                "role": role,
                "delta": delta_deg,
                "speed": speed_ms,
                "air": air,
            }
        )
        if self.hinge_failure is not None:
            raise self.hinge_failure
        rules = Rules(shipped_build().model)
        mesh = hinge_mesh(
            airplane,
            role,
            4,
            lambda _airfoil: 0,
            join_tolerance_m=rules.value("hinge-line-continuity", "join_tolerance"),
            joint_gap_per_chord=JOINT_GAP_PER_CHORD,
            axis_tolerance=rules.value("hinge-moment-axis-straight", "axis_tolerance"),
            split_n_chord=(2, 2),
        )
        if not mesh.controls and self.hinge_answer is None:
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "no_control_in_role",
                "no control surface acts in the role",
                "the stub follows the adapter",
            )
        return AvlHinge(
            moments=self.hinge_answer
            if self.hinge_answer is not None
            else {c.key: 1e-3 * c.sign * delta_deg for c in mesh.controls},
            warnings=self.canned_warnings,
        )

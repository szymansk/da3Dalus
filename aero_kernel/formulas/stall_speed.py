"""Canon formula ``stall-speed``: the stall problem and its checks (ARCHITECTURE ch. 8.5, 8.12).

The formula passes the airplane, the mass, the load factor and the ISA air state to the OPT adapter,
which runs the sweep, IPOPT and the re-sweep in the process pool (canon K32).

The postconditions read the polar the formula returns (the sweep at ``V_S``, with ``alpha_S`` among
its samples); only the Probe also reads ``S_ref`` (AeroSandbox's, of the main wing). Tolerances are numeric consistency of the solve (A10:
they decide whether the solver's own answer is self-consistent, not whether the aircraft is good).
"""

import math
from collections.abc import Mapping

from aero_kernel.config import config
from aero_kernel.context import Context, Inputs
from aero_kernel.formulas.flap_validity import warn_flap_validity
from aero_kernel.formulas.values import air_state, airplane_of, forward_warnings, number
from aero_kernel.registry import CheckResult, formula, postcondition
from aero_kernel.schema import Polar
from aero_kernel.solvers.asb_airplane import main_wing_properties
from aero_kernel.solvers.opti import ALPHA_STEP_DEG, stall_template
from aero_kernel.solvers.stall_math import local_extrema_from_zero, main_extremum_from_zero

__all__ = [
    "alpha_range_past_inverted_stall",
    "cl_max_at_stall_reynolds_number",
    "main_extremum_check",
    "optimum_at_main_cl_peak",
    "optimum_at_main_cl_trough",
    "stall_speed",
    "sweep_grid",
]


@formula("stall-speed")
async def stall_speed(x: Inputs, ctx: Context) -> dict[str, float | Polar]:
    """The smallest speed at which the airplane still carries ``n m g``, and where it stalls.

    Args:
        x: ``airplane`` the geometry as configured for the application, ``m`` the mass in kg,
            ``g`` the gravity in m/s^2, ``n_load`` the load factor, and the ISA air state
            ``rho`` in kg/m^3, ``mu`` in Pa s, ``a`` in m/s.
        ctx: The formula context; ``ctx.solvers.opti`` solves the problem.

    Returns:
        ``v_s`` in m/s, ``cl_max`` the lift coefficient at the optimum, ``alpha_s`` the optimum
        angle of attack in degrees and ``polar`` the sweep at ``v_s`` (the application exposes
        only what the canon binds).

    Raises:
        TypeError: If ``airplane`` is not the geometry or a number is not a number.
        FormulaError: From the adapter, unchanged (``tool_unavailable``, ``not_converged``).
    """
    stall = await ctx.solvers.opti.stall(
        airplane_of(x), number(x, "m"), number(x, "g"), number(x, "n_load"), air_state(x)
    )
    forward_warnings(ctx, stall.warnings)
    solution = stall.solution
    warn_flap_validity(ctx, airplane_of(x), solution.diagnostics)
    return {
        "v_s": solution.v_s,
        "cl_max": solution.cl_max,
        "alpha_s": solution.alpha_s,
        "polar": solution.polar,
    }


def _polar(y: Mapping[str, object]) -> Polar | None:
    polar = y["polar"]
    return polar if isinstance(polar, Polar) else None


def _unchecked(what: str) -> CheckResult:
    return CheckResult(state="unchecked", message=f"{what}: the polar is not available")


@postcondition("stall-speed", "cl_max_at_stall_reynolds_number")
def cl_max_at_stall_reynolds_number(
    x: Mapping[str, object], y: Mapping[str, object]
) -> CheckResult:
    """The Probe: C_L,max is the polar's value at ``alpha_S`` and closes the lift balance at ``V_S``.

    The polar is the sweep at ``V_S``, so its sample at ``alpha_S`` is AeroBuildup re-run at
    (``V_S``, ``alpha_S``) in the stall Reynolds number. ``V_S`` must equal
    ``sqrt(2 |n| m g / (rho S_ref |C_L|))`` with that ``C_L`` and the kernel's ``S_ref``.
    """
    polar = _polar(y)
    if polar is None:
        return _unchecked("the Probe needs the sweep at V_S")
    alpha_s, cl_max, v_s = number(y, "alpha_s"), number(y, "cl_max"), number(y, "v_s")
    if alpha_s not in polar.alpha_deg:
        return CheckResult(
            state="violated", message=f"alpha_S = {alpha_s} deg is not a sample of the sweep at V_S"
        )
    cl_sample = polar.cl[polar.alpha_deg.index(alpha_s)]
    if cl_sample != cl_max:
        return CheckResult(
            state="violated",
            message=f"C_L,max = {cl_max} differs from the sweep's C_L = {cl_sample} at alpha_S",
        )
    area = main_wing_properties(airplane_of(x)).s_ref
    weight = abs(number(x, "n_load")) * number(x, "m") * number(x, "g")
    probe = math.sqrt(2.0 * weight / (number(x, "rho") * area * abs(cl_sample)))
    deviation = abs(v_s - probe) / v_s
    if deviation > config().opt_probe_tolerance.value:
        return CheckResult(
            state="violated",
            message=(
                f"V_S = {v_s:.6g} m/s differs from the closed form {probe:.6g} m/s with the "
                f"C_L = {cl_sample:.6g} of the sweep at alpha_S by {deviation:.2e}"
            ),
        )
    return CheckResult(state="held", message="V_S closes the lift balance at the sweep's C_L")


def sweep_grid(polar: Polar, alpha_s: float) -> tuple[list[float], list[float]]:
    """Return the sweep's angles and lift coefficients on its grid: without the sample added at ``alpha_S``.

    The published polar is the sweep grid plus ``alpha_S`` (K32). The stall template counts samples
    of the grid, as it does on the sweep that bracketed the solve, so a sample lying between two
    neighbours one sweep step apart is left out; an ``alpha_S`` on the grid stays.
    """
    alphas, cl = list(polar.alpha_deg), list(polar.cl)
    if alpha_s in alphas:
        k = alphas.index(alpha_s)
        added = 0 < k < len(alphas) - 1 and (
            alphas[k + 1] - alphas[k - 1] <= ALPHA_STEP_DEG + config().opt_alpha_margin_deg.value
        )
        if added:
            del alphas[k], cl[k]
    return alphas, cl


def main_extremum_check(
    polar: Polar, alpha_s: float, cl_max: float, *, upright: bool
) -> CheckResult:
    """The optimum is at the main sampled C_L peak (trough) of the sweep at ``V_S``.

    The main peak is the one :func:`main_extremum_from_zero` picks with the kernel's stall template
    (maintainer 2026-11-27, 2026-12-01 and 2026-12-07, gh-1423: of the candidate local maxima above
    alpha = 0, higher than every one before them or climbing back the recovery fraction of the dip
    behind a higher one, the one that matches "rise, maximum, sharp fall" best; neither the first
    local maximum nor always the highest), on
    the grid of the sweep (:func:`sweep_grid`): the function and the template of the solver's
    bracket. The check holds when ``alpha_S`` lies within one
    sweep step of that extremum, or of another local extremum of the same height to
    ``opt_peak_tolerance`` (two maxima of equal height are one lift value, and the sweep that
    bracketed the solve and this one may each name the other), and ``C_L,max`` is not short of the
    main extremum by more than that tolerance.

    The one implementation of the check ``optimum_at_main_cl_peak`` / ``_trough``: ``stall-speed``
    runs it on its polar, ``butterfly-approach`` on the polar of each crow mix (K32).
    """
    what = "peak" if upright else "trough"
    alphas, lift = sweep_grid(polar, alpha_s)
    index = main_extremum_from_zero(alphas, lift, upright=upright, template=stall_template())
    if index is None:
        return CheckResult(
            state="violated", message=f"the sweep at V_S has no C_L {what} inside its range"
        )
    peak_alpha, peak_cl = alphas[index], lift[index]
    window = ALPHA_STEP_DEG + config().opt_alpha_margin_deg.value
    tolerance = config().opt_peak_tolerance.value
    turning = local_extrema_from_zero(alphas, lift, upright=upright)
    near = [k for k in turning if abs(alphas[k] - alpha_s) <= window]
    if not near:
        return CheckResult(
            state="violated",
            message=(
                f"alpha_S = {alpha_s} deg is not at a C_L {what} of the sweep (the main one is at "
                f"{peak_alpha} deg): the optimum is on another branch"
            ),
        )
    if index not in near and all(abs(lift[k] - peak_cl) > tolerance for k in near):
        return CheckResult(
            state="violated",
            message=(
                f"C_L = {cl_max} at alpha_S = {alpha_s} deg is not the main sampled {what} "
                f"{peak_cl} at {peak_alpha} deg: the optimum is on another {what}"
            ),
        )
    beyond = (peak_cl - cl_max) if upright else (cl_max - peak_cl)
    if beyond > tolerance:
        return CheckResult(
            state="violated",
            message=f"C_L = {cl_max} lies {beyond:.2e} short of the main sampled {what} {peak_cl}",
        )
    return CheckResult(state="held", message=f"the optimum is the main C_L {what}")


def _main_extremum_check(y: Mapping[str, object], *, upright: bool) -> CheckResult:
    polar = _polar(y)
    if polar is None:
        what = "peak" if upright else "trough"
        return _unchecked(f"the main C_L {what} is read off the sweep")
    return main_extremum_check(polar, number(y, "alpha_s"), number(y, "cl_max"), upright=upright)


@postcondition("stall-speed", "optimum_at_main_cl_peak")
def optimum_at_main_cl_peak(x: Mapping[str, object], y: Mapping[str, object]) -> CheckResult:
    """For n > 0: ``alpha_S`` is at the main sampled C_L peak of the sweep (K32, gh-1423)."""
    return _main_extremum_check(y, upright=True)


@postcondition("stall-speed", "optimum_at_main_cl_trough")
def optimum_at_main_cl_trough(x: Mapping[str, object], y: Mapping[str, object]) -> CheckResult:
    """For n < 0: ``alpha_S`` is at the main sampled C_L trough of the sweep (K32 mirrored)."""
    return _main_extremum_check(y, upright=False)


@postcondition("stall-speed", "alpha_range_past_inverted_stall")
def alpha_range_past_inverted_stall(
    x: Mapping[str, object], y: Mapping[str, object]
) -> CheckResult:
    """The inverted sweep reaches past the trough: the trough lies strictly inside the range.

    A boundary sample is never passed off as C_L,min (ADR 0020).
    """
    polar = _polar(y)
    if polar is None:
        return _unchecked("the sweep range is read off the polar")
    if not local_extrema_from_zero(polar.alpha_deg, polar.cl, upright=False):
        return CheckResult(
            state="violated",
            message=(
                f"the C_L of the inverted sweep ({polar.alpha_deg[0]} to {polar.alpha_deg[-1]} deg) "
                "has no trough inside its range"
            ),
        )
    return CheckResult(state="held", message="the trough lies inside the sampled range")

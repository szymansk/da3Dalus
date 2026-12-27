"""Canon formula ``motor-propeller-equilibrium``: the propeller speed at full throttle.

Two routes, selected by the published motor data (Q-PT-6, :func:`propulsion.drive_of`):

Route B (the manufacturer publishes ``R_m``): Drela's three-parameter DC motor (``motor1`` 1.1)
against the ``C_P(J)`` table of the fitted propeller. With ``K_v' = 2 pi K_v / 60`` (rad/(V s)) and
the speed ``n`` in 1/s the balance is

    motor:      I(n) = (U_bat - 2 pi n / K_v') / R_m,   Q_m(n) = (I(n) - I_0) / K_v'
    propeller:  Q_p(n) = C_P(J, n) rho n^2 D^5 / (2 pi),   J = V / (n D)
    balance:    Q_m(n) = Q_p(n)

Route A (no ``R_m``; gh-1575): the free-run speed ``K_v U_bat / 60``, unless the propeller would
absorb more than ``eta_mot P_mot,max`` there; then the speed where ``C_P(J) rho n^3 D^5 = eta_mot
P_mot,max`` (maintainer O11, 2026-10-01).

The residual (``Q_m - Q_p`` on route B, ``eta_mot P_mot,max - P_shaft`` on route A) is evaluated at the
rpm blocks of the table (the grid) that lie below the motor's free-run speed and that the table
covers at this airspeed, and at the coverage edge between a covered and an uncovered grid speed (the
speed at which the advance ratio enters the interpolated table, located by bisection on coverage,
gh-1417); the highest neighbouring pair of covered points with a sign change and a covered stretch
between its ends is bisected. A root where the table has no data is not found: the failure says so.
"""

from collections.abc import Callable

from aero_kernel.components import Components
from aero_kernel.context import Context, Inputs
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.formulas.propeller_table_lookup import components_of, table_of
from aero_kernel.formulas.propulsion import (
    RPM_PER_HZ,
    Balance,
    Drive,
    GridPoint,
    PowerLimitRoute,
    WindingResistanceRoute,
    advance_ratio_of,
    balance_tolerance,
    bisect_root,
    covered_pairs,
    current_at_speed,
    drive_of,
    motor_torque,
    propeller_torque,
    scan_grid,
    table_lookup_of,
)
from aero_kernel.formulas.values import number
from aero_kernel.registry import formula, relation
from pydantic import JsonValue

__all__ = ["declare_route", "equilibrium", "motor_propeller_equilibrium"]


def declare_route(ctx: Context, drive: Drive, rated_energy_wh: float | None = None) -> None:
    """Declare the route that ran and what it leaves out (ADR 0020, canon ``Q-PT-6``).

    Route B gives ``powertrain_route_winding_resistance``, route A ``powertrain_route_power_limit``
    with the limit it used (``detail``: ``route``, ``limit``, ``p_mot_max_w``, ``eta_mot``). An
    efficiency taken from the canon default is declared separately, by ``catalogue_default_used``.

    Args:
        ctx: The formula context that collects the warning.
        drive: The route that ran, with its values.
        rated_energy_wh: Given by the formulas that turn the battery power into a flight time or a
            range: the pack energy they used, in Wh. The same notice then also says that this is the
            rated energy (capacity times nominal voltage), with no usable fraction, no reserve and no
            sag, and carries it in ``detail`` (``energy_basis``, ``e_bat_wh``).
    """
    if isinstance(drive, WindingResistanceRoute):
        code = "powertrain_route_winding_resistance"
        message = (
            "Route B ran (Q-PT-6): the manufacturer's winding resistance R_m and no-load current "
            "I_0 balance the torque. R_m is the winding only; ESC and cable resistance are not in "
            "it, so the voltage loss is slightly under-estimated, and the nominal pack voltage is "
            "used (no sag under load)."
        )
        detail: dict[str, JsonValue] = {"route": "B"}
    else:
        code = "powertrain_route_power_limit"
        limit = drive.eta_mot * drive.p_mot_max
        message = (
            "Route A ran (Q-PT-6): the manufacturer publishes no winding resistance R_m, so the "
            "propeller turns at the motor's free-run speed K_v U_bat, limited where it would "
            f"absorb more than eta_mot P_mot,max = {drive.eta_mot:.4g} x {drive.p_mot_max:.4g} W = "
            f"{limit:.4g} W (the published limit max_power_w). Below the limit the rpm drop under "
            "load is not modelled, so rpm, thrust and torque are upper estimates; at part load the "
            "battery power is the shaft power over eta_mot, one efficiency for the whole load range "
            "without the ESC's loss; the nominal pack voltage is used (no sag under load)."
        )
        detail = {
            "route": "A",
            "limit": "max_power_w",
            "p_mot_max_w": drive.p_mot_max,
            "eta_mot": drive.eta_mot,
        }
    if rated_energy_wh is not None:
        message += (
            f" The pack energy {rated_energy_wh:.4g} Wh is the rated energy (capacity times nominal "
            "voltage): no usable fraction and no reserve are taken off."
        )
        detail |= {"energy_basis": "rated", "e_bat_wh": rated_energy_wh}
    ctx.warn(code, message, detail)


def _no_balance(points: list[GridPoint], v: float) -> FormulaError:
    """The declared failure of a scan that found no sign change between covered grid points."""
    grid = [p for p in points if not p.edge]
    covered = [p for p in points if p.residual is not None]
    covered_grid = [p for p in grid if p.residual is not None]
    windmilling = [p for p in covered if p.c_p is not None and p.c_p < 0.0]
    detail: dict[str, JsonValue] = {
        "v_ms": v,
        "grid_points": len(grid),
        "covered_grid_points": len(covered_grid),
        "coverage_edges": len(points) - len(grid),
    }
    if windmilling:
        return FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "propeller_windmilling",
            f"motor-propeller-equilibrium: at {v:.4g} m/s the propeller's power coefficient is "
            f"negative on {len(windmilling)} of {len(covered)} covered grid points (the airstream "
            "drives the propeller), so the torque balance of a driven propeller has no solution; "
            "windmilling is not modelled.",
            "Give a speed at which the propeller is driven by the motor.",
            detail=detail,
        )
    return FormulaError(
        ErrorCategory.UNSUPPORTED_CONFIGURATION,
        "outside_propeller_table",
        "motor-propeller-equilibrium: no balance found where the table covers the advance ratio at "
        f"{v:.4g} m/s ({len(covered_grid)} of {len(grid)} grid points covered, "
        f"{len(points) - len(grid)} coverage edge(s) located, below the motor's free-run speed): the "
        "motor torque (route B), or the motor's power limit (route A), never crosses what the "
        "propeller absorbs between two covered points or between a "
        "coverage edge and the covered grid point next to it, so a balance, if there is one, lies "
        "where the table has no data.",
        "Use a propeller whose table covers the speed this motor turns it at; the kernel does not "
        "extrapolate.",
        detail=detail,
    )


def _shaft_power(c_p: float, rho: float, n: float, d_prop: float) -> float:
    """The power the propeller absorbs, ``C_P rho n^3 D^5`` in W (Brandt & Selig 2011 II.F)."""
    return c_p * rho * n**3 * d_prop**5


@relation("motor-propeller-equilibrium")
def equilibrium(
    ctx: Context,
    components: Components,
    v: float,
    rho: float,
    drive: Drive,
    d_prop: float,
) -> Balance:
    """The full-throttle speed of the propeller at the airspeed, by the route of the data.

    The relation embedded by the propulsion embedders and called by the formula below (ADR 0022).
    It reaches the advance ratio and the table lookup through ``ctx.embedded``, so the context must
    belong to a formula whose canon entry embeds them (this one, or an embedder of this one).

    Args:
        ctx: The formula context that hands out the embedded relations.
        components: The pushed components (the propeller table).
        v: Flight speed in m/s (zero for the static point).
        rho: Air density in kg/m^3.
        drive: The route the motor data selected (:func:`propulsion.drive_of`).
        d_prop: Propeller diameter in m.

    Returns:
        The propeller speed and the torque the propeller absorbs there.

    Raises:
        FormulaError: ``outside_propeller_table`` if no covered grid points bracket the speed;
            ``propeller_windmilling`` if the propeller is driven by the airstream there.
    """
    advance, lookup = advance_ratio_of(ctx), table_lookup_of(ctx)

    def coefficient_power(n: float) -> float:
        return lookup(components, advance(v, n, d_prop), n).c_p

    def residual(n: float) -> float:
        c_p = coefficient_power(n)
        if isinstance(drive, PowerLimitRoute):
            return drive.eta_mot * drive.p_mot_max - _shaft_power(c_p, rho, n, d_prop)
        current = current_at_speed(n, drive.k_v, drive.u_bat, drive.r_m)
        return motor_torque(current, drive.i_0, drive.k_v) - propeller_torque(c_p, rho, n, d_prop)

    def state(n: float) -> tuple[float, float]:
        return residual(n), coefficient_power(n)

    blocks = table_of(components).blocks
    n_free = drive.k_v * drive.u_bat / RPM_PER_HZ
    n_table = blocks[-1].rpm / RPM_PER_HZ
    n_top = min(n_table, n_free)
    grid = [b.rpm / RPM_PER_HZ for b in blocks if b.rpm / RPM_PER_HZ < n_top] + [n_top]
    points = scan_grid(state, grid)
    n_balance = _highest_root(residual, points)
    if n_balance is None and isinstance(drive, PowerLimitRoute):
        n_balance = _free_run(points, free_run_in_table=n_free <= n_table)
    if n_balance is None:
        raise _no_balance(points, v)
    return Balance(
        n_balance, propeller_torque(coefficient_power(n_balance), rho, n_balance, d_prop)
    )


def _highest_root(residual: Callable[[float], float], points: list[GridPoint]) -> float | None:
    """The root of the highest covered pair with a sign change (positive below, not above)."""
    for low, high in reversed(covered_pairs(points)):
        if low.residual is None or high.residual is None or not low.residual > 0.0 >= high.residual:
            continue
        return bisect_root(residual, low.n, high.n, balance_tolerance())
    return None


def _free_run(points: list[GridPoint], *, free_run_in_table: bool) -> float | None:
    """Route A below its limit: the free-run speed, if the table covers it and it is driven there.

    The last scan point is the free-run speed when that lies within the table's blocks. A positive
    residual there means the propeller absorbs less than the limit; a negative ``C_P`` means the
    airstream drives it (windmilling, declared by the caller's failure).
    """
    top = points[-1]
    if not free_run_in_table or top.residual is None or top.c_p is None:
        return None
    if top.residual > 0.0 and top.c_p > 0.0:
        return top.n
    return None


@formula("motor-propeller-equilibrium")
async def motor_propeller_equilibrium(x: Inputs, ctx: Context) -> dict[str, float]:
    """Solve the full-throttle speed of the motor and the fitted propeller at the flight speed.

    Args:
        x: ``components``, ``v`` in m/s, ``rho`` in kg/m^3, ``k_v`` in rpm/V, ``i_0`` in A,
            ``r_m`` in ohm, ``u_bat`` in V, ``d_prop`` in m, ``p_mot_max`` in W and ``eta_mot``;
            ``r_m``, ``i_0``, ``p_mot_max`` and ``eta_mot`` are optional and select the route.
        ctx: The formula context; it declares the route with a ``notice``.

    Returns:
        ``n_prop`` in 1/s and ``q_m`` in N m.

    Raises:
        TypeError: If ``components`` is not the components document.
        FormulaError: From :func:`propulsion.drive_of` and :func:`equilibrium`, unchanged.
    """
    drive = drive_of(x, ctx)
    balance = equilibrium(
        ctx, components_of(x), number(x, "v"), number(x, "rho"), drive, number(x, "d_prop")
    )
    declare_route(ctx, drive)
    return {"n_prop": balance.n_prop, "q_m": balance.q_m}

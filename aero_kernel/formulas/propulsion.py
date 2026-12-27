"""What the powertrain formulas share: unit constants, the motor circuit, the typed relation accessors.

The embedders never import a relation function to call it: they obtain it from the context
(``ctx.embedded``, ARCHITECTURE ch. 8.12) through the accessors below, which only give the item its
type. The result types of the relations live here so that the formulas need not import each other.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Protocol, cast

from aero_kernel.components import Battery, Components
from aero_kernel.config import config
from aero_kernel.context import Context, Inputs
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.formulas.values import air_state, airplane_of, number
from aero_kernel.solvers.opti import LevelFlightPoint
from pydantic import JsonValue

LEVEL_FLIGHT = 1.0  # the load factor of level flight: L = W (definition of n = L / W)

__all__ = [
    "LEVEL_FLIGHT",
    "RPM_PER_HZ",
    "Balance",
    "Coefficients",
    "Drive",
    "GridPoint",
    "PartLoad",
    "PowerLimitRoute",
    "WindingResistanceRoute",
    "advance_ratio_of",
    "balance_tolerance",
    "battery_voltage_of",
    "bisect_root",
    "covered_pairs",
    "current_at_speed",
    "current_for_torque",
    "drive_of",
    "equilibrium_of",
    "full_throttle_thrust",
    "level_flight_at",
    "motor_torque",
    "optional",
    "part_load_of",
    "propeller_torque",
    "rated_energy_of",
    "scan_grid",
    "table_lookup_of",
    "terminal_voltage",
    "thrust_of",
]

RPM_PER_HZ = 60.0  # rev/min per rev/s: a unit conversion
_ADVANCE_RATIO = "calc:advance-ratio-from-speed.default"
_TABLE_LOOKUP = "calc:propeller-table-lookup.default"
_THRUST = "calc:thrust-at-airspeed-from-coefficient.default"
_EQUILIBRIUM = "calc:motor-propeller-equilibrium.default"
_PART_LOAD = "calc:motor-propeller-part-load.default"


@dataclass(frozen=True)
class Coefficients:
    """The propeller coefficients at one point of the table.

    Attributes:
        c_t: Thrust coefficient (1).
        c_p: Power coefficient (1).
    """

    c_t: float
    c_p: float


# Where the motor values a route needs are in the input (the catalogue fields of the pushed motor).
RM_DATUM = "components.motor.rm_ohm"
I0_DATUM = "components.motor.io_no_load_a"
POWER_DATUM = "components.motor.max_power_w"


@dataclass(frozen=True)
class WindingResistanceRoute:
    """Route B of the drive train: the torque balance with the published ``R_m`` (Q-PT-6).

    Attributes:
        k_v: Voltage constant in rpm/V.
        u_bat: Nominal pack voltage in V.
        i_0: No-load current in A.
        r_m: Winding resistance in ohm (the manufacturer's, winding only).
    """

    k_v: float
    u_bat: float
    i_0: float
    r_m: float


@dataclass(frozen=True)
class PowerLimitRoute:
    """Route A of the drive train: the free-run speed, limited by the motor's power (Q-PT-6, O11).

    Attributes:
        k_v: Voltage constant in rpm/V.
        u_bat: Nominal pack voltage in V.
        p_mot_max: The published power limit ``max_power_w`` in W.
        eta_mot: Motor efficiency (1): the published one or the canon default.
    """

    k_v: float
    u_bat: float
    p_mot_max: float
    eta_mot: float


# The drive train as the data select it: route B where R_m is published, route A otherwise.
Drive = PowerLimitRoute | WindingResistanceRoute


def _missing_motor_value(parameter: str, data: list[str], why: str) -> FormulaError:
    """``missing_input`` for motor values a route needs and the components do not carry."""
    names = " and ".join(f"`{datum}`" for datum in data)
    return FormulaError(
        ErrorCategory.INVALID_INPUT,
        "missing_input",
        f"The drive train needs {names}: {why}",
        "Push the manufacturer's value with the components; the kernel does not estimate it.",
        detail={"inputs": list[JsonValue](data)},
        parameter=parameter,
    )


_MAH_PER_AH = 1000.0  # the charge is held in mAh, the energy in Wh


def battery_voltage_of(x: Inputs, ctx: Context) -> float:
    """The nominal pack voltage in V: the read ``u_bat``, or the cells times the keyed cell default.

    ``u_bat`` is absent where the battery states no ``cell_voltage_v``. Then the pack voltage is
    ``cells * U_cell`` with ``U_cell`` the canon default of ``cell-voltage-nominal`` for the battery's
    ``chemistry`` (``defaults.yaml``), or its plain value where the battery names none; taken through
    ``ctx.default`` and so declared (ADR 0020, ARCHITECTURE ch. 8.11).

    Args:
        x: The formula inputs: ``components``, ``u_bat``, ``u_cell``.
        ctx: The formula context (for the default).

    Returns:
        The nominal pack voltage in V.
    """
    u_bat = optional(x, "u_bat")
    if u_bat is not None:
        return u_bat
    battery = _battery_of(x)
    return battery.cells * ctx.default("u_cell", key=battery.chemistry)


def rated_energy_of(x: Inputs, ctx: Context) -> float:
    """The rated pack energy in Wh: the read ``e_bat``, or the charge times the pack voltage.

    Args:
        x: The formula inputs: ``components``, ``e_bat``, ``u_bat``, ``u_cell``.
        ctx: The formula context (for the default of the cell voltage).

    Returns:
        ``E_bat = Q_bat / 1000 * U_bat`` in Wh.
    """
    e_bat = optional(x, "e_bat")
    if e_bat is not None:
        return e_bat
    return _battery_of(x).capacity_mah / _MAH_PER_AH * battery_voltage_of(x, ctx)


def _battery_of(x: Inputs) -> Battery:
    """The pushed battery, bound through the parameter ``components``."""
    components = x["components"]
    if not isinstance(components, Components) or components.battery is None:
        msg = "an absent pack voltage needs the pushed components with a battery"
        raise TypeError(msg)
    return components.battery


def drive_of(x: Inputs, ctx: Context) -> Drive:
    """The route the published motor data select, in the fixed order of Q-PT-6 (gh-1575).

    Route B where the manufacturer publishes ``R_m`` (it also needs ``I_0``; its default is a later
    step). Otherwise route A, which needs the published power limit ``max_power_w``; its efficiency
    is the published one or, absent, the canon default of ``motor-efficiency``, taken here through
    ``ctx.default`` (declared with a notice) and only on this route. Routes are not method worlds:
    the data make them exclusive.

    Args:
        x: The formula inputs: ``k_v``, ``u_bat``, ``r_m``, ``i_0``, ``p_mot_max``, ``eta_mot`` and,
            for an absent ``u_bat``, ``components`` and ``u_cell``.
        ctx: The formula context (for the defaults of the cell voltage and the efficiency).

    Returns:
        The selected route with the values it uses.

    Raises:
        FormulaError: ``missing_input`` naming ``max_power_w`` and ``rm_ohm`` when neither is
            published, or ``io_no_load_a`` when route B lacks it.
    """
    k_v, u_bat, r_m = number(x, "k_v"), battery_voltage_of(x, ctx), optional(x, "r_m")
    if r_m is not None:
        i_0 = optional(x, "i_0")
        if i_0 is None:
            raise _missing_motor_value(
                "i_0",
                [I0_DATUM],
                "route B (the published winding resistance) also needs the no-load current, and "
                "its default is not built yet.",
            )
        return WindingResistanceRoute(k_v=k_v, u_bat=u_bat, i_0=i_0, r_m=r_m)
    p_mot_max = optional(x, "p_mot_max")
    if p_mot_max is None:
        raise _missing_motor_value(
            "p_mot_max",
            [POWER_DATUM, RM_DATUM],
            "route A needs the published power limit, route B the published winding resistance, "
            "and the motor publishes neither.",
        )
    eta_mot = optional(x, "eta_mot")
    if eta_mot is None:
        eta_mot = ctx.default("eta_mot")
    return PowerLimitRoute(k_v=k_v, u_bat=u_bat, p_mot_max=p_mot_max, eta_mot=eta_mot)


@dataclass(frozen=True)
class Balance:
    """The solved balance point.

    Attributes:
        n_prop: Propeller speed in 1/s.
        q_m: Torque at the balance in N m (motor torque, equal to the propeller torque).
    """

    n_prop: float
    q_m: float


@dataclass(frozen=True)
class PartLoad:
    """The part-load point of level flight at one speed.

    Attributes:
        n_pl: Propeller speed in 1/s.
        i_bat: Battery current in A.
        p_bat: Battery power in W.
        r_t: Thrust demand ratio, the drag over the full-throttle thrust (1).
    """

    n_pl: float
    i_bat: float
    p_bat: float
    r_t: float


class PartLoadRelation(Protocol):
    """The signature of the ``motor-propeller-part-load`` relation: the drive train at a given drag."""

    def __call__(
        self,
        ctx: Context,
        components: Components,
        v: float,
        rho: float,
        drive: Drive,
        d_prop: float,
        drag: float,
    ) -> PartLoad:
        """Solve the part-load point at the airspeed ``v`` against the drag ``drag`` in N."""
        ...


class EquilibriumRelation(Protocol):
    """The signature of the ``motor-propeller-equilibrium`` relation."""

    def __call__(
        self,
        ctx: Context,
        components: Components,
        v: float,
        rho: float,
        drive: Drive,
        d_prop: float,
    ) -> Balance:
        """Solve the balance at the airspeed ``v``."""
        ...


def advance_ratio_of(ctx: Context) -> Callable[[float, float, float], float]:
    """The embedded ``advance-ratio-from-speed`` relation: ``(v, n_prop, d_prop) -> J``."""
    return cast("Callable[[float, float, float], float]", ctx.embedded(_ADVANCE_RATIO))


def table_lookup_of(ctx: Context) -> Callable[[Components, float, float], Coefficients]:
    """The embedded ``propeller-table-lookup`` relation: ``(components, j, n_prop) -> coefficients``."""
    return cast("Callable[[Components, float, float], Coefficients]", ctx.embedded(_TABLE_LOOKUP))


def thrust_of(ctx: Context) -> Callable[[float, float, float, float], float]:
    """The embedded thrust relation: ``(c_t, rho, n_prop, d_prop) -> T``."""
    return cast(
        "Callable[[float, float, float, float], float]",
        ctx.embedded(_THRUST),
    )


def equilibrium_of(ctx: Context) -> EquilibriumRelation:
    """The embedded ``motor-propeller-equilibrium`` relation."""
    return cast("EquilibriumRelation", ctx.embedded(_EQUILIBRIUM))


def full_throttle_thrust(
    ctx: Context,
    components: Components,
    v: float,
    rho: float,
    drive: Drive,
    d_prop: float,
) -> float:
    """The thrust in N the drive train gives at full throttle at the airspeed ``v``.

    The one composition of the four embedded relations: the torque balance of the motor and the
    propeller at ``v`` (``motor-propeller-equilibrium``), the advance ratio there, the table's thrust
    coefficient and the thrust from it. ``static-thrust-to-weight`` (``v = 0``),
    ``motor-propeller-part-load`` and the powered-performance formulas call it (ADR 0022).

    Raises:
        FormulaError: The failures of the relations, unchanged (``outside_propeller_table``;
            ``propeller_windmilling``).
    """
    balance = equilibrium_of(ctx)(ctx, components, v, rho, drive, d_prop)
    j = advance_ratio_of(ctx)(v, balance.n_prop, d_prop)
    c_t = table_lookup_of(ctx)(components, j, balance.n_prop).c_t
    return thrust_of(ctx)(c_t, rho, balance.n_prop, d_prop)


def part_load_of(ctx: Context) -> PartLoadRelation:
    """The embedded ``motor-propeller-part-load`` relation."""
    return cast("PartLoadRelation", ctx.embedded(_PART_LOAD))


async def level_flight_at(x: Inputs, ctx: Context, v: float) -> LevelFlightPoint:
    """The level-flight point at the speed ``v``: the kernel's one lift-equals-weight solve.

    ``OptiAdapter.level_flight_point`` (the machinery of the level-flight polar: an alpha sweep plus
    secant steps bounded by the first lift peak, tolerance and step limit ``opt_level_*`` in
    ``config.yaml``). The caveats stay in the result: the caller forwards those of the answer only.

    Args:
        x: ``airplane``, ``m`` in kg, ``g`` in m/s^2, ``rho`` in kg/m^3, ``mu`` in Pa s, ``a`` in m/s.
        ctx: The formula context that holds the solver adapters.
        v: The speed in m/s.

    Returns:
        The point (angle, drag, lift) and its caveats.

    Raises:
        FormulaError: ``not_converged`` from the adapter if the weight is not carried before the
            first lift peak at this speed.
    """
    return await ctx.solvers.opti.level_flight_point(
        airplane_of(x), number(x, "m"), number(x, "g"), air_state(x), v, LEVEL_FLIGHT
    )


def balance_tolerance() -> float:
    """The relative interval width at which the balance searches stop (``config.yaml``)."""
    return config().powertrain_balance_tolerance.value


def optional(x: Inputs, name: str) -> float | None:
    """The value of an ``optional`` parameter, ``None`` if absent."""
    return None if x[name] is None else number(x, name)


def propeller_torque(c_p: float, rho: float, n_prop: float, d_prop: float) -> float:
    """``Q = C_P rho n^2 D^5 / (2 pi)`` in N m."""
    return c_p * rho * n_prop**2 * d_prop**5 / (2.0 * math.pi)


def _k_v_rad(k_v: float) -> float:
    """The speed constant ``K_v' = 2 pi K_v / 60`` in rad/(V s) of ``K_v`` in rpm/V."""
    return 2.0 * math.pi * k_v / RPM_PER_HZ


def current_at_speed(n_prop: float, k_v: float, u_bat: float, r_m: float) -> float:
    """The motor current in A at the speed: ``(U - 2 pi n / K_v') / R_m``."""
    return (u_bat - 2.0 * math.pi * n_prop / _k_v_rad(k_v)) / r_m


def motor_torque(current: float, i_0: float, k_v: float) -> float:
    """The motor shaft torque in N m at a current: ``Q_m = (I - I_0) / K_v'``."""
    return (current - i_0) / _k_v_rad(k_v)


def current_for_torque(q: float, i_0: float, k_v: float) -> float:
    """The motor current in A for a shaft torque: ``I = I_0 + Q K_v'`` (Drela ``motor1`` 1.1)."""
    return i_0 + q * _k_v_rad(k_v)


def terminal_voltage(current: float, r_m: float, n_prop: float, k_v: float) -> float:
    """The motor terminal voltage in V: ``I R_m + 2 pi n / K_v'``."""
    return current * r_m + 2.0 * math.pi * n_prop / _k_v_rad(k_v)


@dataclass(frozen=True)
class GridPoint:
    """The residual and the power coefficient at one search speed; ``None`` where uncovered.

    Attributes:
        n: The speed in 1/s.
        residual: The residual of the balance there, or ``None`` if the table does not cover it.
        c_p: The power coefficient there, or ``None`` if the table does not cover it.
        edge: Whether the point is a coverage edge found between a covered and an uncovered grid
            speed (gh-1417), not a grid speed of the table.
        gap_before: Whether the stretch from the previous point to this one is not covered: the
            lookup at a grid speed checks that block's advance-ratio range only, so a covered grid
            speed can have an uncovered interior next to it (the neighbour block's range ends sooner).
    """

    n: float
    residual: float | None
    c_p: float | None
    edge: bool = False
    gap_before: bool = False


def _coverage_edge(
    state: Callable[[float], tuple[float, float]], covered: float, uncovered: float
) -> GridPoint | None:
    """The covered speed nearest the uncovered one, by bisection on coverage; ``None`` if there is none.

    Between two neighbouring table speeds one end is covered and the other is not. The advance ratio
    ``J = V / (n D)`` falls with the speed, so the covered speeds are those from an edge on (or up to
    one); the edge is located to the relative width ``powertrain_balance_tolerance``. If the covered
    end is itself the nearest covered speed (the interpolated table covers nothing between), the edge
    is that end and nothing is added.
    """
    tolerance = balance_tolerance()
    while abs(covered - uncovered) > tolerance * max(covered, uncovered):
        middle = 0.5 * (covered + uncovered)
        try:
            state(middle)
        except FormulaError as error:
            if error.code != "outside_propeller_table":
                raise
            uncovered = middle
        else:
            covered = middle
    residual, c_p = state(covered)
    return GridPoint(covered, residual, c_p, edge=True)


def scan_grid(state: Callable[[float], tuple[float, float]], grid: list[float]) -> list[GridPoint]:
    """The (residual, ``C_P``) at the grid speeds, plus the coverage edges between them.

    A speed the table does not cover is kept as such. Where a covered and an uncovered grid speed
    are neighbours, the edge of the coverage between them is located and added as a covered point
    (gh-1417), so that a balance between the edge and the covered speed is found: the table does
    contain it. The points are in increasing speed.
    """
    found: list[GridPoint] = []
    for n in grid:
        try:
            residual, c_p = state(n)
        except FormulaError as error:
            if error.code != "outside_propeller_table":
                raise
            found.append(GridPoint(n, None, None))
        else:
            found.append(GridPoint(n, residual, c_p))
    return _with_edges(state, found)


def _is_covered(state: Callable[[float], tuple[float, float]], n: float) -> bool:
    """Whether the table covers the speed ``n`` (the lookup does not raise)."""
    try:
        state(n)
    except FormulaError as error:
        if error.code != "outside_propeller_table":
            raise
        return False
    return True


def _between(
    state: Callable[[float], tuple[float, float]], low: GridPoint, high: GridPoint
) -> tuple[list[GridPoint], bool]:
    """The coverage edge to insert between two neighbouring points, and whether ``high`` has a gap.

    Covered speeds within a pair are those from an edge on (the advance ratio falls with the speed).
    An uncovered ``low`` with a covered ``high`` gets the edge. A covered ``low`` is probed just
    inside the pair: if that is uncovered the interior starts at an edge (the neighbour block's range
    ends sooner), and the stretch up to it is a gap; a covered ``low`` with an uncovered ``high`` gets
    the edge the other way round.
    """
    if low.residual is None:
        if high.residual is None:
            return [], False
        edge = _coverage_edge(state, high.n, low.n)
        return ([edge] if edge is not None and edge.n != high.n else []), False
    probe = low.n * (1.0 + balance_tolerance())
    if _is_covered(state, probe):
        if high.residual is not None:
            return [], False
        edge = _coverage_edge(state, probe, high.n)
        return ([edge] if edge is not None and edge.n != probe else []), False
    if high.residual is None:
        return [], True  # nothing in the pair is covered
    edge = _coverage_edge(state, high.n, probe)
    if edge is None or edge.n == high.n:
        return [], True
    return [replace(edge, gap_before=True)], False


def _with_edges(
    state: Callable[[float], tuple[float, float]], points: list[GridPoint]
) -> list[GridPoint]:
    """The points with the coverage edge inserted where a pair needs one, gaps marked (gh-1417)."""
    extended: list[GridPoint] = [points[0]]
    for low, high in pairwise(points):
        inserted, gap = _between(state, low, high)
        extended.extend(inserted)
        extended.append(replace(high, gap_before=True) if gap else high)
    return extended


def covered_pairs(points: list[GridPoint]) -> list[tuple[GridPoint, GridPoint]]:
    """The neighbouring pairs whose both ends are covered and whose stretch between them is covered.

    Only these can be bisected: a pair across a gap would evaluate an uncovered midpoint. The pairs
    are in increasing speed.
    """
    return [
        (low, high)
        for low, high in pairwise(points)
        if low.residual is not None and high.residual is not None and not high.gap_before
    ]


def bisect_root(
    residual: Callable[[float], float], low: float, high: float, tolerance: float
) -> float:
    """The root of a residual that is positive at ``low`` and not positive at ``high``.

    Stops when the interval is narrower than ``tolerance`` of ``high`` (the configured
    ``powertrain_balance_tolerance``).
    """
    while high - low > tolerance * high:
        middle = 0.5 * (low + high)
        if residual(middle) > 0.0:
            low = middle
        else:
            high = middle
    return 0.5 * (low + high)

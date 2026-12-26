"""Canon formula ``airplane-components``: the properties of the fitted motor, battery and propeller.

A plain read of ``AircraftInput.components`` (tool ``KAT``, ARCHITECTURE ch. 8.8, 8.11) with the unit
conversions and the three derivations of the canonical form. The kernel holds no catalogue: the caller
pushes the parts. A catalogue field the part does not carry makes the outputs read from it **absent**
(``Absent``, gh-1575): not zero, not an error, never estimated, and the other outputs are unaffected.
The entry lists those outputs in ``optional:``; a reader decides what an absent value means for it.
A missing part (motor, battery or propeller) fails the formula as before: its required fields are
then absent too.
"""

from aero_kernel.components import Battery, Components, Motor
from aero_kernel.context import Absent, Context, Inputs
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.registry import formula
from pydantic import JsonValue

__all__ = ["airplane_components"]


# Unit conversions of the read (canon entry): the catalogue's grams, inches and percent to the
# canon's kg, m and 1. The inch is exactly 25.4 mm (international yard and pound agreement, 1959).
_G_PER_KG = 1000.0
_M_PER_INCH = 0.0254
_PERCENT = 100.0
_MAH_PER_AH = 1000.0

_PART_PATHS = ("components.motor", "components.battery", "components.propeller")


def _components_of(x: Inputs) -> Components:
    """The pushed components bound to the parameter ``components``."""
    value = x["components"]
    if not isinstance(value, Components):
        msg = f"parameter 'components' must be the components, got {type(value).__name__}"
        raise TypeError(msg)
    return value


def _read(value: float | None, datum: str, divisor: float = 1.0) -> float | Absent:
    """A catalogue value over ``divisor`` (a unit conversion), or the absent outcome naming its datum."""
    return Absent(datum=datum) if value is None else value / divisor


def _battery_outputs(battery: Battery) -> dict[str, float | Absent]:
    """The battery's outputs; each one read from an absent field is absent."""
    capacity_ah = battery.capacity_mah / _MAH_PER_AH
    cell = _read(battery.cell_voltage_v, "components.battery.cell_voltage_v")
    c_rate = _read(battery.c_rate, "components.battery.c_rate")
    u_bat = cell if isinstance(cell, Absent) else battery.cells * cell
    return {
        "m_bat": _read(battery.mass_g, "components.battery.mass_g", _G_PER_KG),
        "q_bat": battery.capacity_mah,
        "e_bat": u_bat if isinstance(u_bat, Absent) else capacity_ah * u_bat,
        "c_rate": c_rate,
        "i_bat_max": (
            c_rate if isinstance(c_rate, Absent) else c_rate * battery.capacity_mah / _MAH_PER_AH
        ),
        "u_cell": cell,
        "u_bat": u_bat,
    }


def _motor_outputs(motor: Motor) -> dict[str, float | Absent]:
    """The motor's outputs; each one read from an absent field is absent."""
    return {
        "k_v": motor.kv_rpm_per_volt,
        "i_0": _read(motor.io_no_load_a, "components.motor.io_no_load_a"),
        "r_m": _read(motor.rm_ohm, "components.motor.rm_ohm"),
        "eta_mot": _read(motor.efficiency_pct, "components.motor.efficiency_pct", _PERCENT),
        "p_mot_max": _read(motor.max_power_w, "components.motor.max_power_w"),
    }


@formula("airplane-components")
async def airplane_components(x: Inputs, ctx: Context) -> dict[str, float | Absent]:
    """Read the fitted components in the canon's units.

    ``m_bat = mass_g / 1000``, ``D_prop = diameter_in * 0.0254``, ``eta_mot = efficiency_pct / 100``,
    ``U_bat = cells * U_cell``, ``E_bat = Q_bat / 1000 * U_bat``, ``I_bat,max = C_rate * Q_bat / 1000``.

    Args:
        x: ``components``, the pushed fitted parts.
        ctx: The formula context (no warning is raised here: nothing is substituted).

    Returns:
        ``m_bat`` in kg, ``q_bat`` in mAh, ``e_bat`` in Wh, ``c_rate`` in 1/h, ``i_bat_max`` in A,
        ``u_cell`` and ``u_bat`` in V, ``k_v`` in rpm/V, ``i_0`` in A, ``r_m`` in ohm, ``eta_mot``
        as a fraction, ``p_mot_max`` in W and ``d_prop`` in m. An output read from a field the
        part does not carry is ``Absent`` naming the field (``e_bat`` and ``u_bat`` that of the
        cell voltage, ``i_bat_max`` that of the C-rate).

    Raises:
        TypeError: If ``components`` is not the components document.
        FormulaError: ``missing_input`` if a whole part is missing; the message and
            ``detail.inputs`` name every missing part.
    """
    del ctx  # no warning: the entry substitutes nothing
    components = _components_of(x)
    motor, battery, propeller = components.motor, components.battery, components.propeller
    if motor is None or battery is None or propeller is None:
        absent = [
            path
            for path, part in zip(_PART_PATHS, (motor, battery, propeller), strict=True)
            if part is None
        ]
        names = ", ".join(f"`{path}`" for path in absent)
        # Components that carry no powertrain part at all (only the materials table, gh-1428) are
        # absent for the powertrain: the hint is the one of an unsupplied `components` (engine).
        hint = (
            "Push the fitted motor, battery and propeller as AircraftInput.components."
            if len(absent) == len(_PART_PATHS)
            else "Push the missing part with the components; the kernel does not estimate it."
        )
        raise FormulaError(
            ErrorCategory.INVALID_INPUT,
            "missing_input",
            f"airplane-components needs {names}, which the pushed components do not carry.",
            hint,
            detail={"inputs": list[JsonValue](absent)},
            parameter="components",
        )
    return {
        **_battery_outputs(battery),
        **_motor_outputs(motor),
        "d_prop": propeller.diameter_in * _M_PER_INCH,
    }

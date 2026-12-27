"""Canon formula ``elevator-trim``: the elevator deflection that trims level flight (gh-1619).

One AVL solution per application (ARCHITECTURE ch. 8.5, 8.8): the lift coefficient of the point
``m g / (q S_ref)`` and zero pitching moment about the bound centre of gravity fix the angle of
attack and the one symmetric deflection of every surface acting as elevator. The applications bind
the point (touchdown on the landing configuration, minimum-drag speed, cruise-speed target) and the
centre of gravity (design or measured); the formula sees neither.
"""

import math

from aero_kernel.context import Context, Inputs
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.formulas.layout import pitch_layout
from aero_kernel.formulas.values import airplane_of, forward_warnings, number
from aero_kernel.registry import formula

__all__ = ["elevator_trim"]


@formula("elevator-trim")
async def elevator_trim(x: Inputs, ctx: Context) -> dict[str, float]:
    """The deflection in degrees of the pitch control that trims steady level flight.

    AVL runs at ``C_L = m g / (1/2 rho V^2 S_ref)`` with the kernel's ``S_ref``, the moment
    reference at ``x_cg`` and the flaps of the configuration held, without the fuselage (as the
    neutral point the design centre of gravity is placed by; declared as ``fuselage_not_modelled``
    for an airplane that has one); the pitch control is constrained by ``C_m = 0``. The sign is that of ``deflection_deg``: trailing
    edge down positive, so a nose-up trim is negative. A number, no verdict (A10): the limits of
    the method are declared as notices, and a lift coefficient above ``cl_max`` is one of them.

    Args:
        x: ``airplane`` the geometry in the configuration of the point, ``m`` in kg, ``g`` in
            m/s^2, ``rho`` in kg/m^3, ``x_cg`` the centre of gravity in m (geometry frame, aft
            positive), ``v`` the speed of the point in m/s and ``cl_max`` the maximum lift
            coefficient of that configuration.
        ctx: The formula context; ``ctx.solvers.avl`` and ``ctx.solvers.geometry`` are the adapters.

    Returns:
        ``delta_e_trim`` in degrees.

    Raises:
        TypeError: If a number is not a number.
        FormulaError: ``unsupported_configuration`` (``unsupported_layout``) for a canard, a tandem
            wing or more than one pitch surface; ``invalid_input`` for a lift coefficient that is
            not positive; from the adapter, unchanged (``not_converged`` for a trim AVL does not
            reach).
    """
    airplane = airplane_of(x)
    pitch_layout(airplane, "the elevator trim")
    speed = number(x, "v")
    reference = await ctx.solvers.geometry.main_wing_reference(airplane)
    cl = number(x, "m") * number(x, "g") / (0.5 * number(x, "rho") * speed**2 * reference.s_ref)
    if math.isnan(cl) or cl <= 0.0:
        raise FormulaError(
            ErrorCategory.INVALID_INPUT,
            "invalid_input",
            f"the lift coefficient {cl} of the lift balance is not positive",
            "give a positive mass, gravity, density, speed and reference area",
            parameter="m",
        )
    found = await ctx.solvers.avl.trim(airplane, cl, number(x, "x_cg"))
    forward_warnings(ctx, found.warnings)
    if airplane.fuselages:
        ctx.warn(
            "fuselage_not_modelled",
            "The fuselage is not included in the trim (a declared simplification), as it is not "
            "included in the neutral point: the trimmed deflection is that of the wings alone "
            "about the given centre of gravity. A fuselage is destabilising (it moves the neutral "
            "point forward), so the real trim is typically less nose-up than the computed one.",
        )
    ctx.warn(
        "trim_thrust_neglected",
        "The thrust is not in the trim balance: the moment of the thrust line about the centre of "
        "gravity and the propeller's normal force and slipstream at the tail are neglected (the "
        "geometry has no thrust line). The deflection is that of the gliding aircraft, or of one "
        "whose thrust acts through the centre of gravity.",
    )
    ctx.warn(
        "trim_inviscid_linear",
        "The trimmed deflection is AVL's: inviscid, attached flow and linear in the deflection. "
        "Real control effectiveness is lower, so the real deflection is larger in magnitude; at a "
        "chord Reynolds number below 7e4 or with flow separation behind the hinge the difference "
        "is unbounded.",
    )
    ctx.warn(
        "trim_no_stall",
        "The lift coefficient of the point is met on a linear lift curve without stall: near the "
        "maximum lift coefficient the real angle of attack is higher than the computed one, and "
        "the tail may be stalled.",
    )
    cl_max = number(x, "cl_max")
    if cl > cl_max:
        ctx.warn(
            "trim_lift_coefficient_above_maximum",
            f"The point demands the lift coefficient {cl:.4g}, above the maximum lift coefficient "
            f"{cl_max:.4g} of this configuration: the aircraft does not fly this point. The linear "
            "method still returns a deflection.",
            {"cl": cl, "cl_max": cl_max},
        )
    return {"delta_e_trim": found.delta_deg}

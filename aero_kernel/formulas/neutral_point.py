"""Canon formula ``neutral-point``: x_NP over three method worlds (ARCHITECTURE ch. 8.5, 8.13; ADR 0027).

One coroutine, switching on ``ctx.world`` (worlds are runs of one implementation, A7). The world set
depends on the layout and is chosen by the graph before the run (``worlds_by_fact`` on
``has_horizontal_tail``, ADR 0031): a tailed aircraft has textbook, Pappas and AVL, a tailless one
textbook, AeroBuildup and AVL (#1206). The textbook and Pappas worlds are the barycentre of the wing
and the tail (without a tail: the wing's quarter-chord MAC point); the AVL and AeroBuildup worlds ask
the solvers at the same operating point. All are incompressible (Mach 0) and model no fuselage.
"""

from collections import Counter

from aero_kernel.context import Context, Inputs
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.formulas.values import air_state, airplane_of, forward_warnings, number
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.geometry_properties import SurfaceProperties
from aero_kernel.registry import formula
from aero_kernel.solvers.asb_airplane import AC_FRACTION

__all__ = ["neutral_point"]

# Pappas, "If It Flies", Model Aviation 10/2009: the downwash factor 1 - 3.24 / AR_w (after von Mises,
# Prager, Kuerti).
PAPPAS_DOWNWASH = 3.24
# The surface types allowed beside the one main wing and the pitch surface, if any (any number).
_BESIDE = frozenset({"vertical_tail", "winglet"})
# The pitch surfaces: a V-tail counts as the horizontal tail (maintainer 2026-10-27, #1208).
_PITCH = ("horizontal_tail", "v_tail")


def _layout(airplane: AirplaneGeometry) -> tuple[str, str | None]:
    """The keys of the main wing and of the pitch surface, ``None`` for a tailless aircraft.

    Decided from ``surface_type`` only (#1187), never from the planform.

    Raises:
        FormulaError: ``unsupported_configuration`` (``unsupported_layout``) unless there is exactly
            one ``main_wing`` and at most one ``horizontal_tail`` or ``v_tail`` (any ``vertical_tail``
            and ``winglet``): a canard, a tandem wing or two pitch surfaces (#1207).
    """
    wings = list((airplane.wings or {}).items())
    types = Counter(wing.surface_type for _, wing in wings)
    others = set(types) - {"main_wing", *_PITCH} - _BESIDE
    if types["main_wing"] != 1 or sum(types[kind] for kind in _PITCH) > 1 or others:
        found = sorted(str(wing.surface_type) for _, wing in wings)
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "unsupported_layout",
            "the neutral point is defined here for one main wing with one horizontal tail or V-tail, "
            f"or with none (tailless); this airplane has the surfaces {', '.join(found)}",
            "a canard and a tandem wing are not covered yet (#1207)",
            detail={"surface_types": list(found)},
            parameter="airplane",
        )
    main = next(key for key, wing in wings if wing.surface_type == "main_wing")
    tail = next((key for key, wing in wings if wing.surface_type in _PITCH), None)
    return main, tail


def _quarter_point(main: SurfaceProperties) -> float:
    """``x_le,MAC + 0.25 c_MAC`` of the main wing: the barycentre without a tail (tailless textbook)."""
    return main.x_le_mac + AC_FRACTION * main.c_mac


def _barycentre(main: SurfaceProperties, tail: SurfaceProperties, weight: float) -> float:
    """``(S_w x_ac,w + K S_h x_ac,h) / (S_w + K S_h)`` with the tail weight ``K``."""
    x_main = _quarter_point(main)
    x_tail = tail.x_le_mac + AC_FRACTION * tail.c_mac
    return (main.area * x_main + weight * tail.area * x_tail) / (main.area + weight * tail.area)


def _lift_slope_ratio(main: SurfaceProperties, tail: SurfaceProperties) -> float:
    """``[AR_h / (AR_h + 2)] / [AR_w / (AR_w + 2)]``: the tail's lift slope over the wing's."""
    return (tail.aspect_ratio / (tail.aspect_ratio + 2.0)) / (
        main.aspect_ratio / (main.aspect_ratio + 2.0)
    )


@formula("neutral-point")
async def neutral_point(x: Inputs, ctx: Context) -> dict[str, float]:
    """The neutral point of the airplane in the world of ``ctx.world``.

    - ``textbook``: ``K = eta (1 - 4/(AR_w + 2)) [AR_h/(AR_h + 2)] / [AR_w/(AR_w + 2)]``, ``eta`` the input
      ``tail-efficiency``, derived from Sadraey Eq. 6.67 (§6.7.12) with the lift slopes ``2 pi AR / (AR + 2)`` and the
      downwash ``2 a_w / (pi AR_w)``.
    - ``pappas``: ``K = (1 - 3.24/AR_w) [1/(1 + 2/AR_h)] / [1/(1 + 2/AR_w)]`` (Pappas 10/2009).
      Pappas and AVL imply ``eta = 1``: part of the textbook-Pappas gap is the choice of ``eta``.
    - ``avl``: the vortex lattice at the lift coefficient ``m g / (1/2 rho V_md^2 S_ref)`` with the
      kernel's ``S_ref``. It adds no regime warning: those come with ``V_md`` and are inherited.
    - Tailless (no ``horizontal_tail``, no ``v_tail``; ADR 0031, #1206): ``textbook`` is the quarter
      point of the main wing's MAC from the GEO adapter, ``aerobuildup`` AeroBuildup's ``x_np`` at the
      angle where its lift carries ``m g`` at ``V_md`` (the AVL world's operating point, the air's
      density, viscosity and speed of sound), ``avl`` as above. ``pappas`` is not a world there.

    The textbook and Pappas worlds take the area, aspect ratio, MAC and MAC leading edge of the main wing
    and of the tail from the GEO adapter, i.e. AeroSandbox (#1253). A V-tail is the horizontal tail with
    the effective area ``S_h,eff = sum S_i cos^2(nu_i)`` and the aspect ratio of its true panels
    (maintainer 2026-10-27, #1208); the AVL world models its geometry as it is.

    The layout is checked first, in every world, from ``surface_type`` only; AVL is never started
    for a refused layout. Every world declares ``fuselage_not_modelled``.

    Args:
        x: ``airplane`` the geometry, ``m`` the mass in kg, ``g`` the gravity in m/s^2, ``rho`` the
            air density in kg/m^3, ``mu`` its dynamic viscosity in Pa s and ``a`` its speed of sound
            in m/s (the AeroBuildup world only), ``v_md`` the minimum-drag speed in m/s and ``eta_h``
            the tail efficiency (1, used by the tailed textbook world only).
        ctx: The formula context; ``ctx.world`` is the world, ``ctx.solvers.avl`` the AVL adapter and
            ``ctx.solvers.opti`` the AeroBuildup one.

    Returns:
        ``x_np`` in m, in the geometry frame, aft positive.

    Raises:
        TypeError: If a number is not a number, or ``ctx.world`` is not a world of this formula for
            the layout (the graph chooses the set, so this is a kernel defect, never an input error).
        FormulaError: ``unsupported_layout``; from the adapter, unchanged.
    """
    airplane = airplane_of(x)
    main_key, tail_key = _layout(airplane)
    ctx.warn(
        "fuselage_not_modelled",
        "The fuselage is not included in the neutral point (a declared simplification). The fuselage "
        "moves the neutral point forward, typically by a few percent MAC, so the computed static "
        "margin is optimistic; choose the CG rather forward for the first flight.",
    )
    world = ctx.world
    if tail_key is None:
        return {"x_np": await _tailless(x, ctx, airplane, main_key)}
    if world in ("textbook", "pappas"):
        main = await ctx.solvers.geometry.surface_reference(airplane, main_key)
        tail = await ctx.solvers.geometry.surface_reference(airplane, tail_key)
        if world == "textbook":
            weight = (
                number(x, "eta_h")
                * (1.0 - 4.0 / (main.aspect_ratio + 2.0))
                * _lift_slope_ratio(main, tail)
            )
        else:
            weight = (1.0 - PAPPAS_DOWNWASH / main.aspect_ratio) * _lift_slope_ratio(main, tail)
        return {"x_np": _barycentre(main, tail, weight)}
    if world == "avl":
        return {"x_np": await _avl(x, ctx, airplane)}
    msg = f"neutral-point has no world {world!r} for a tailed aircraft"
    raise TypeError(msg)


async def _avl(x: Inputs, ctx: Context, airplane: AirplaneGeometry) -> float:
    """The AVL world: the vortex lattice at ``C_L = m g / (1/2 rho V_md^2 S_ref)``, any layout."""
    dynamic_pressure = 0.5 * number(x, "rho") * number(x, "v_md") ** 2
    reference = await ctx.solvers.geometry.main_wing_reference(airplane)
    cl = number(x, "m") * number(x, "g") / (dynamic_pressure * reference.s_ref)
    found = await ctx.solvers.avl.neutral_point(airplane, cl)
    forward_warnings(ctx, found.warnings)
    return found.x_np


async def _tailless(x: Inputs, ctx: Context, airplane: AirplaneGeometry, main_key: str) -> float:
    """The worlds of a tailless aircraft (ADR 0031, #1206): textbook, AeroBuildup and AVL.

    Raises:
        TypeError: If ``ctx.world`` is not one of them (``pappas`` has no meaning without a tail).
    """
    world = ctx.world
    if world == "textbook":
        return _quarter_point(await ctx.solvers.geometry.surface_reference(airplane, main_key))
    if world == "aerobuildup":
        found = await ctx.solvers.opti.neutral_point(
            airplane, number(x, "m"), number(x, "g"), air_state(x), number(x, "v_md")
        )
        return found.x_np
    if world == "avl":
        return await _avl(x, ctx, airplane)
    msg = f"neutral-point has no world {world!r} for a tailless aircraft"
    raise TypeError(msg)

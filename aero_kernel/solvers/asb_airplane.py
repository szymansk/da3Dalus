"""The one conversion of the geometry format to an AeroSandbox airplane (ARCHITECTURE ch. 8.8).

Every adapter that needs an AeroSandbox airplane (the GEO properties, later AeroBuildup) calls
:func:`to_asb_airplane`; there is no second conversion (ADR 0022). The reference values of the
main wing are AeroSandbox's own, read from the wing this conversion builds (:func:`main_wing_properties`).
"""

import importlib
import logging
import math
from itertools import pairwise
from typing import Any

import numpy as np
from aero_kernel.body_axis import aerobuildup_bodies
from aero_kernel.config import config
from aero_kernel.devices import FLAP_ROLES
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import (
    Airfoil,
    AirplaneGeometry,
    Fuselage,
    FuselageXSecSuperEllipse,
    InlineAirfoil,
    Wing,
)
from aero_kernel.geometry_properties import MainWingProperties, SurfaceProperties
from aero_kernel.graph import AILERON_ROLES
from aero_kernel.solvers.devices import flap_segments, roll_deflection, roll_segments
from aero_kernel.solvers.regime import SurfaceSections
from aero_kernel.superellipse import equivalent_exponent
from aero_kernel.surface_chain import ChainPoint, on_chord, oriented_chain
from aero_kernel.validate import is_naca_designation

logger = logging.getLogger(__name__)

# The flags of every ASB area and span call: set here, never left to ASB's defaults (gh-1262).
# ``area`` measures the lofted planform and ``span`` the y-z extent, both carried to the centreline
# plane: a root off y = 0 is extruded to it with the wing's geometric chord, as the reference wing
# runs through the fuselage (Scholz, Wing Design 7.1).
AREA_TYPE = "planform"
SPAN_TYPE = "yz"
INCLUDE_CENTRELINE = True

# The aerodynamic centre of a surface lies at a quarter of its mean aerodynamic chord.
AC_FRACTION = 0.25

# The flags of the fin area (canon ``vertical-tail-volume``, maintainer 2026-10-26): ``planform`` is the
# true area of the mean camber surface, unprojected, which is right for a vertical surface (the ``xy``
# projection of a fin is nearly zero); a fin has no centreline gap to count.
FIN_AREA_TYPE = "planform"
FIN_INCLUDE_CENTRELINE = False

# The flags of the horizontal tail area (canon ``horizontal-tail-volume``, maintainer 2026-10-25, #1262):
# the gross planform through the fuselage, the same convention as the reference wing.
TAIL_AREA_TYPE = "planform"
TAIL_INCLUDE_CENTRELINE = True

# The flags of the panels of a V-tail (canon ``neutral-point``, ``horizontal-tail-volume``, maintainer
# 2026-10-27, #1208): each panel is measured as a wing of its own two ribs, on the true lofted surface
# (``planform``) and the true y-z length (``yz``). The gap between the root and the centreline is not
# left to ASB's flag (a straight extrusion would be flat): an extension panel at the root angle carries
# the root to the centreline (:func:`_root_extension`, maintainer 2026-10-28), so the flag stays False.
V_TAIL_AREA_TYPE = "planform"
V_TAIL_SPAN_TYPE = "yz"
V_TAIL_INCLUDE_CENTRELINE = False

__all__ = [
    "AC_FRACTION",
    "designation_contour",
    "fin_area",
    "horizontal_tail_area",
    "load_aerosandbox",
    "main_wing_properties",
    "quarter_chord_mac_x",
    "surface_properties",
    "surface_sections",
    "to_asb_airplane",
]

# ``Any`` is the boundary to AeroSandbox, which ships no type information.


def load_aerosandbox() -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """Return the ``aerosandbox`` module, typed as the untyped boundary it is.

    Callers import it off the event loop first (ch. 8.10), or run in a pool worker, so this is a
    lookup.
    """
    return importlib.import_module("aerosandbox")


def _airfoil(asb: Any, airfoil: Airfoil) -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """Convert a NACA designation or inline coordinates (Selig order, chord 1)."""
    if isinstance(airfoil, InlineAirfoil):
        return asb.Airfoil(name="inline", coordinates=np.array(airfoil.coordinates, dtype=float))
    return asb.Airfoil(name=airfoil)


def designation_contour(designation: str) -> list[list[float]] | None:
    """The contour the kernel flies for a NACA 4-digit designation, or ``None`` for any other string.

    The same call as the conversion's (:func:`_airfoil`: ``asb.Airfoil(name=designation)``), so the
    points are AeroSandbox's own, in Selig order, chord 1, as ``[x, y]`` lists (ADR 0022: the one
    producer of the contour of a designation).
    """
    if not is_naca_designation(designation):
        return None
    contour = _airfoil(load_aerosandbox(), designation).coordinates
    return [[float(x), float(y)] for x, y in contour]


def _flap_state(point: ChainPoint, drive_flaps: bool) -> tuple[float, float] | None:
    """The deflection and the mean hinge of the flap on the strip that starts at ``point``, if any."""
    device = point.device
    if not (drive_flaps and device is not None and device.role in FLAP_ROLES):
        return None
    if not device.deflection_deg:
        return None
    if device.hinge_start is None or device.hinge_end is None:
        msg = "a driven device without a hinge: flap_segments must have refused it"
        raise ValueError(msg)
    return device.deflection_deg, (on_chord(device.hinge_start) + on_chord(device.hinge_end)) / 2.0


def _deflected(
    asb: Any,  # noqa: ANN401  # untyped aerosandbox boundary
    airfoil: Any,  # noqa: ANN401  # untyped aerosandbox boundary
    flap: tuple[float, float],
) -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """The airfoil with its trailing edge rotated about the hinge: the geometry of a plain flap.

    ``Airfoil.add_control_surface`` rotates the contour behind the hinge (trailing edge down
    positive). The result is rebuilt as a plain airfoil from those coordinates, so that
    AeroBuildup's NeuralFoil call normalises the deflected contour to its leading-edge to
    trailing-edge chord and corrects the angle of attack by the rotation (a deflected contour is no
    control surface: its ``ControlSurface.deflection`` stays 0, so the Hoerner drag factor is 1 and
    nothing is counted twice).
    """
    deflection, hinge = flap
    shaped = airfoil.add_control_surface(deflection=deflection, hinge_point_x=hinge)
    return asb.Airfoil(name=f"{airfoil.name} flap {deflection:g}", coordinates=shaped.coordinates)


def _xsec(
    asb: Any,  # noqa: ANN401  # untyped aerosandbox boundary
    point: ChainPoint,
    flap: tuple[float, float] | None,
    *,
    starts_strip: bool,
    roll_deg: float,
    label: str,
) -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """Convert one rib of an oriented chain.

    The geometry's ``dihedral`` field and the aerodynamic view's deflection are not passed:
    ``xyz_le`` already carries the dihedral. A deflected flap (``flap``) is the airfoil's geometry
    (:func:`_deflected`), not a control surface. The roll command makes the only control surface: on
    the rib that starts a roll segment, one antisymmetric surface at the mean of the segment's hinge
    positions, ASB's convention for the strip a -> a+1 (``tau * delta``). A flaperon has both: the
    flap deflection is the geometric symmetric bias and the roll command comes on top. A mirrored
    surface is written on the positive side, root first, as the AVL writer writes it, so the sign of
    the deflection is that of side +1 in both tools.
    """
    airfoil = _airfoil(asb, point.airfoil)
    if flap is not None:
        airfoil = _deflected(asb, airfoil, flap)
    kwargs: dict[str, Any] = {
        "xyz_le": [point.x, point.y, point.z],
        "chord": point.chord,
        "twist": point.twist,
        "airfoil": airfoil,
    }
    device = point.device
    if starts_strip and roll_deg and device is not None and device.role in AILERON_ROLES:
        if device.hinge_start is None or device.hinge_end is None:
            msg = "a driven device without a hinge: roll_segments must have refused it"
            raise ValueError(msg)
        kwargs["control_surfaces"] = [
            asb.ControlSurface(
                name=device.name or label,
                symmetric=False,
                hinge_point=(on_chord(device.hinge_start) + on_chord(device.hinge_end)) / 2.0,
                deflection=roll_deflection(1, roll_deg),
            )
        ]
    return asb.WingXSec(**kwargs)


def _xsecs(
    asb: Any,  # noqa: ANN401  # untyped aerosandbox boundary
    key: str,
    chain: list[ChainPoint],
    roll_deg: float,
    drive_flaps: bool,
) -> list[Any]:
    """The cross-sections of a chain; a rib between two strips of different flap state is two.

    AeroBuildup blends the airfoil of the two bounding sections linearly over a strip and takes a
    section's control surfaces for the strip that starts there. A deflected airfoil must therefore
    sit on both sections of its strip and on no section of the next one: the rib where the flap
    state changes is written twice at the same place, first as the end of the strip before and then
    as the start of the strip after (a strip of zero width between them).
    """
    last = len(chain) - 1
    xsecs: list[Any] = []
    for index, point in enumerate(chain):
        label = f"{key} device {index}"
        starting = _flap_state(point, drive_flaps) if index < last else None
        ending = _flap_state(chain[index - 1], drive_flaps) if index else None
        if 0 < index < last and starting != ending:
            xsecs.append(
                _xsec(asb, point, ending, starts_strip=False, roll_deg=roll_deg, label=label)
            )
            later = point.model_copy(update={"y": point.y + config().opt_flap_rib_gap.value})
            xsecs.append(
                _xsec(asb, later, starting, starts_strip=True, roll_deg=roll_deg, label=label)
            )
        else:
            xsecs.append(
                _xsec(
                    asb,
                    point,
                    starting if index < last else ending,
                    starts_strip=index < last,
                    roll_deg=roll_deg,
                    label=label,
                )
            )
    return xsecs


def _wing(
    asb: Any,  # noqa: ANN401  # untyped aerosandbox boundary
    key: str,
    wing: Wing,
    roll_deg: float,
    drive_flaps: bool = False,
) -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """Convert one lifting surface.

    A mirrored surface is built from the oriented chain (root first, y >= 0), the one orientation
    rule of the kernel: ASB mirrors a surface stored on the other side or tip first into a
    different wing (BRYAN: C_D 0.246 against 0.070). An unmirrored surface keeps its stored order.
    """
    if wing.symmetric:
        chain = oriented_chain(wing, 1)
    else:
        chain = [
            ChainPoint(
                x=s.xyz_le[0],
                y=s.xyz_le[1],
                z=s.xyz_le[2],
                chord=s.chord,
                twist=s.twist,
                airfoil=s.airfoil,
            )
            for s in wing.x_secs
        ]
    return asb.Wing(
        name=wing.name,
        xsecs=_xsecs(asb, key, chain, roll_deg, drive_flaps),
        symmetric=wing.symmetric,
    )


def _unsupported(message: str, hint: str, name: str) -> FormulaError:
    """The error of a fuselage ASB cannot represent without a silent substitution (ADR 0020)."""
    return FormulaError(
        ErrorCategory.UNSUPPORTED_CONFIGURATION,
        "unsupported_configuration",
        message,
        hint,
        detail={"fuselage": name},
        parameter="airplane",
    )


def _fuselage_section(asb: Any, section: FuselageXSecSuperEllipse) -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """Convert one super-ellipse section: width ``2a``, height ``2b``, one shape exponent.

    A section with two exponents becomes the symmetric section of the same width, height and centre
    whose exponent keeps the cross-section area (:func:`equivalent_exponent`, gh-1307); input
    validation declares the substitution (``fuselage_section_equivalent``).
    """
    shape = section.n
    if section.n_lower is not None:
        shape = equivalent_exponent(section.n, section.n_lower)
    return asb.FuselageXSec(
        xyz_c=list(section.xyz),
        width=2.0 * section.a,
        height=2.0 * section.b,
        shape=shape,
    )


def _fuselage(asb: Any, fuselage: Fuselage) -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """Convert one fuselage: super-ellipse sections, ``a`` and ``b`` as half width and height.

    ASB takes the full width and height, one shape exponent per section and no mirrored body, so a
    ``symmetric`` body is refused rather than approximated; a section with ``n_lower`` different
    from ``n`` is mapped to its equivalent symmetric section (:func:`_fuselage_section`).
    A section of size 0 (the nose or tail point of a lofted body) is accepted by ASB.
    """
    if fuselage.symmetric:
        raise _unsupported(
            f"the fuselage {fuselage.name!r} is mirrored; AeroSandbox has no mirrored body",
            "give both halves as separate fuselages, or one body on the centreline",
            fuselage.name,
        )
    sections = [_fuselage_section(asb, section) for section in fuselage.x_secs]
    return asb.Fuselage(name=fuselage.name, xsecs=sections)


def _main_wing_key(airplane: AirplaneGeometry) -> str:
    """Key of the one wing with ``surface_type`` ``main_wing``, never the first wing in the list.

    Raises:
        ValueError: If the document does not have exactly one main wing (a defect: validation
            reports ``main_wing_count`` as the user-facing error).
    """
    keys = [k for k, w in (airplane.wings or {}).items() if w.surface_type == "main_wing"]
    if len(keys) != 1:
        msg = f"validated input has exactly one main wing, got {len(keys)}"
        raise ValueError(msg)
    return keys[0]


def _surface(wing: Any, aerodynamic_center_x: float) -> SurfaceProperties:  # noqa: ANN401  # untyped aerosandbox boundary
    """AeroSandbox's planform values of a wing, as ``asb.Airplane`` takes them for its reference.

    Area and span both include the centreline gap, with ``type`` and ``include_centerline_distance``
    passed explicitly (gh-1262). This holds for every surface that goes through here, the main wing
    and the tail alike: a mirrored surface is a reference surface carried through the fuselage to
    the centreline, and for a root on y = 0 the flag changes nothing. The aspect ratio is
    ``span^2 / area`` of those two, and the leading edge of the MAC is the aerodynamic centre less
    a quarter of the MAC (the same MAC definition, gh-1253); ``mean_aerodynamic_chord()`` and
    ``aerodynamic_center()`` take no flag.

    Raises:
        FormulaError: ``unsupported_configuration`` if area, span or MAC is not a positive finite
            number (a wing with no planform, e.g. all its sections at one y).
    """
    area = float(wing.area(type=AREA_TYPE, include_centerline_distance=INCLUDE_CENTRELINE))
    span = float(wing.span(type=SPAN_TYPE, include_centerline_distance=INCLUDE_CENTRELINE))
    c_mac = float(wing.mean_aerodynamic_chord())
    if not all(math.isfinite(v) and v > 0.0 for v in (area, span, c_mac)):
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "unsupported_configuration",
            f"the wing {wing.name!r} has no planform: AeroSandbox gives area {area}, span {span}, "
            f"mean aerodynamic chord {c_mac}",
            "a wing needs sections at different y; a vertical surface has no planform",
            detail={"wing": str(wing.name)},
            parameter="airplane",
        )
    return SurfaceProperties(
        area=area,
        span=span,
        aspect_ratio=span**2 / area,
        c_mac=c_mac,
        x_le_mac=aerodynamic_center_x - AC_FRACTION * c_mac,
    )


def _reference(wing: Any) -> MainWingProperties:  # noqa: ANN401  # untyped aerosandbox boundary
    """AeroSandbox's reference values of a wing: what ``asb.Airplane`` infers from its first wing."""
    surface = _surface(wing, 0.0)
    return MainWingProperties(s_ref=surface.area, b_ref=surface.span, c_mac=surface.c_mac)


def _v_tail_surface(asb: Any, wing: Any) -> SurfaceProperties:  # noqa: ANN401  # untyped aerosandbox boundary
    """The V-tail as the horizontal tail of the neutral point (maintainer 2026-10-27, #1208).

    ``area`` is the effective area ``S_h,eff = sum S_i cos^2(nu_i)``; ``span`` and ``aspect_ratio``
    are the true ones of the panels, ``(sum b_i)^2 / (sum S_i)`` from the true y-z lengths and the
    true planform areas, never the projected ones, so the lift slope is that of the panel. The MAC
    and the aerodynamic centre are ASB's of the whole surface, the same route as a horizontal tail.

    Raises:
        FormulaError: ``unsupported_configuration`` if the V-tail has no horizontal share, no true
            area or no MAC (a vertical V-tail, a surface with no planform).
    """
    panels = _v_tail_panels(asb, wing)
    true_area = sum(area for area, _span, _cos2 in panels)
    span = sum(span for _area, span, _cos2 in panels)
    effective = sum(area * cos2 for area, _span, cos2 in panels)
    c_mac = float(wing.mean_aerodynamic_chord())
    centre_x = float(wing.aerodynamic_center()[0])
    if not all(math.isfinite(v) and v > 0.0 for v in (effective, true_area, span, c_mac)):
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "unsupported_configuration",
            f"the V-tail {wing.name!r} has no horizontal planform: effective area {effective}, "
            f"true area {true_area}, true span {span}, mean aerodynamic chord {c_mac}",
            "a V-tail needs sections at different y and a non-zero chord",
            detail={"wing": str(wing.name)},
            parameter="airplane",
        )
    return SurfaceProperties(
        area=effective,
        span=span,
        aspect_ratio=span**2 / true_area,
        c_mac=c_mac,
        x_le_mac=centre_x - AC_FRACTION * c_mac,
    )


def surface_properties(airplane: AirplaneGeometry, key: str) -> SurfaceProperties:
    """Return AeroSandbox's planform values of the wing stored under ``key``.

    The wing is converted like in :func:`to_asb_airplane`; ``x_le_MAC`` is
    ``Wing.aerodynamic_center()[0] - 0.25 c_MAC`` (gh-1253).

    Args:
        airplane: The validated geometry document.
        key: The key of the wing in ``airplane.wings``.

    Returns:
        Area, span, aspect ratio, MAC and the MAC's leading edge, in m^2, m, 1, m, m.

    Raises:
        FormulaError: As :func:`_wing` and :func:`_surface`.
    """
    asb = load_aerosandbox()
    document = (airplane.wings or {})[key]
    wing = _wing(asb, key, document, 0.0)
    if document.surface_type == "v_tail":
        return _v_tail_surface(asb, wing)
    return _surface(wing, float(wing.aerodynamic_center()[0]))


def surface_sections(airplane: AirplaneGeometry) -> dict[str, SurfaceSections]:
    """Return the sections of every wing for the regime check, with AeroSandbox's MAC (#1342).

    The mean aerodynamic chord is ``Wing.mean_aerodynamic_chord()`` of the wing converted like in
    :func:`to_asb_airplane` (the one producer of the MAC, gh-1253); chords, spans and devices are the
    stored sections' (:meth:`SurfaceSections.of`).

    Args:
        airplane: The validated geometry document.

    Returns:
        The sections by wing key, in document order.
    """
    asb = load_aerosandbox()
    return {
        key: SurfaceSections.of(wing, float(_wing(asb, key, wing, 0.0).mean_aerodynamic_chord()))
        for key, wing in (airplane.wings or {}).items()
    }


def quarter_chord_mac_x(airplane: AirplaneGeometry, key: str) -> float:
    """Return x of the quarter-chord MAC of the wing stored under ``key``, as AeroSandbox measures it.

    ``Wing.aerodynamic_center(chord_fraction=0.25)[0]`` of the wing converted like in
    :func:`to_asb_airplane` (gh-1272). Unlike :func:`surface_properties` it asks for no area or
    span, so it also serves a vertical surface, whose projected planform is empty.

    Args:
        airplane: The validated geometry document.
        key: The key of the wing in ``airplane.wings``.

    Returns:
        x in m, in the geometry frame, aft positive.

    Raises:
        FormulaError: As :func:`_wing`; ``unsupported_configuration`` if ASB gives no finite x.
    """
    wing = _wing(load_aerosandbox(), key, (airplane.wings or {})[key], 0.0)
    x = float(wing.aerodynamic_center(chord_fraction=AC_FRACTION)[0])
    if not math.isfinite(x):
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "unsupported_configuration",
            f"the wing {wing.name!r} has no aerodynamic centre: AeroSandbox gives x = {x}",
            "a wing needs sections with a non-zero area; check its chords and positions",
            detail={"wing": str(wing.name)},
            parameter="airplane",
        )
    return x


def _fin_planform(wing: Any) -> float:  # noqa: ANN401  # untyped aerosandbox boundary
    """``Wing.area`` of a fin with both flags passed explicitly (never ASB's defaults)."""
    return float(wing.area(type=FIN_AREA_TYPE, include_centerline_distance=FIN_INCLUDE_CENTRELINE))


def _panel_measures(panel: Any) -> tuple[float, float]:  # noqa: ANN401  # untyped aerosandbox boundary
    """True planform area and true y-z span of one V-tail panel, both flags passed explicitly."""
    area = float(
        panel.area(type=V_TAIL_AREA_TYPE, include_centerline_distance=V_TAIL_INCLUDE_CENTRELINE)
    )
    span = float(
        panel.span(type=V_TAIL_SPAN_TYPE, include_centerline_distance=V_TAIL_INCLUDE_CENTRELINE)
    )
    return area, span


def _root_extension(asb: Any, wing: Any) -> tuple[float, float, float] | None:  # noqa: ANN401  # untyped aerosandbox boundary
    """The panel that carries the root of a mirrored V-tail to the centreline, at the root panel's angle.

    ``(area, span, cos^2 nu)`` of a panel from the centreline to the root section with the root chord
    and the angle ``nu`` of the first panel (maintainer 2026-10-28, #1208): the V-tail is carried
    through the fuselage like a horizontal tail and the reference wing (#1262), and for ``nu = 0``
    this is ASB's ``include_centerline_distance=True`` strip. ``None`` for an unmirrored V-tail, a root
    on the centreline, or a root panel that rises without running in y (it never reaches the centreline).
    """
    root, neighbour = wing.xsecs[0], wing.xsecs[1]
    root_y = float(root.xyz_le[1])
    run = float(neighbour.xyz_le[1]) - root_y
    if not wing.symmetric or root_y <= 0.0 or abs(run) <= 0.0:
        return None
    rise = float(neighbour.xyz_le[2]) - float(root.xyz_le[2])
    inner = asb.WingXSec(
        xyz_le=[
            float(root.xyz_le[0]),
            0.0,
            float(root.xyz_le[2]) - root_y * rise / run,
        ],
        chord=root.chord,
        twist=root.twist,
        airfoil=root.airfoil,
    )
    panel = asb.Wing(name=wing.name, symmetric=wing.symmetric, xsecs=[inner, root])
    area, span = _panel_measures(panel)
    return area, span, run**2 / (run**2 + rise**2)


def _v_tail_panels(asb: Any, wing: Any) -> list[tuple[float, float, float]]:  # noqa: ANN401  # untyped aerosandbox boundary
    """The panels of a V-tail as ``(area, span, cos^2 nu)``, ``nu`` the panel angle to the horizontal.

    Each panel is a wing of its own two ribs, so its area and span are ASB's of that panel;
    ``cos^2(nu)`` is ``dy^2 / (dy^2 + dz^2)`` of the panel's leading-edge line (ASB has no panel
    angle accessor, so the angle comes from the rib positions ``xyz_le``). A panel with no extent in
    y and z has no area and is left out. The first entry is the root extension to the centreline
    (:func:`_root_extension`) when there is one.
    """
    panels: list[tuple[float, float, float]] = []
    extension = _root_extension(asb, wing)
    if extension is not None:
        panels.append(extension)
    for lower, upper in pairwise(wing.xsecs):
        rise = float(upper.xyz_le[2] - lower.xyz_le[2])
        run = float(upper.xyz_le[1] - lower.xyz_le[1])
        extent = run**2 + rise**2
        if extent <= 0.0:
            continue
        panel = asb.Wing(name=wing.name, symmetric=wing.symmetric, xsecs=[lower, upper])
        area, span = _panel_measures(panel)
        panels.append((area, span, run**2 / extent))
    return panels


def _v_tail_fin_share(asb: Any, wing: Any) -> float:  # noqa: ANN401  # untyped aerosandbox boundary
    """The fin share of a V-tail: ``sum S_i sin^2(nu_i)`` over its panels (McCombs, Model Aviation 7/1996)."""
    return sum(area * (1.0 - cos2) for area, _span, cos2 in _v_tail_panels(asb, wing))


def _v_tail_horizontal_share(asb: Any, wing: Any) -> float:  # noqa: ANN401  # untyped aerosandbox boundary
    """The horizontal share of a V-tail: ``S_h,eff = sum S_i cos^2(nu_i)`` over its panels (#1208)."""
    return sum(area * cos2 for area, _span, cos2 in _v_tail_panels(asb, wing))


def fin_area(airplane: AirplaneGeometry, key: str) -> float:
    """Return the fin area ``S_V`` of the wing stored under ``key`` (canon ``vertical-tail-volume``).

    AeroSandbox's ``Wing.area(type="planform", include_centerline_distance=False)`` of the surface
    converted like in :func:`to_asb_airplane`; for a ``v_tail`` the fin share, the sum over its
    panels of that area times ``sin^2`` of the panel angle to the horizontal. Both flags are passed
    explicitly (maintainer 2026-10-26).

    Args:
        airplane: The validated geometry document.
        key: The key of the one ``vertical_tail`` or ``v_tail`` wing in ``airplane.wings``.

    Returns:
        The area in m^2.

    Raises:
        FormulaError: As :func:`_wing`; ``unsupported_configuration`` if the area is not a positive
            finite number (a surface with no planform).
    """
    asb = load_aerosandbox()
    document = (airplane.wings or {})[key]
    wing = _wing(asb, key, document, 0.0)
    area = (
        _v_tail_fin_share(asb, wing) if document.surface_type == "v_tail" else _fin_planform(wing)
    )
    if not (math.isfinite(area) and area > 0.0):
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "unsupported_configuration",
            f"the surface {wing.name!r} has no fin area: AeroSandbox gives {area}",
            "a fin needs sections at different heights and a non-zero chord",
            detail={"wing": str(wing.name)},
            parameter="airplane",
        )
    return area


def _tail_planform(wing: Any) -> float:  # noqa: ANN401  # untyped aerosandbox boundary
    """``Wing.area`` of a horizontal tail with both flags passed explicitly (never ASB's defaults)."""
    return float(
        wing.area(type=TAIL_AREA_TYPE, include_centerline_distance=TAIL_INCLUDE_CENTRELINE)
    )


def horizontal_tail_area(airplane: AirplaneGeometry, key: str) -> float:
    """Return the area ``S_H`` of the horizontal tail stored under ``key`` (canon ``horizontal-tail-volume``).

    AeroSandbox's ``Wing.area(type="planform", include_centerline_distance=True)`` of the surface
    converted like in :func:`to_asb_airplane`: the gross planform through the fuselage, the same
    convention as the reference wing (maintainer 2026-10-25, #1262). Both flags are passed explicitly.
    For a ``v_tail`` the effective horizontal area ``S_h,eff = sum S_i cos^2(nu_i)`` over its panels,
    each panel on its own, with the root carried to the centreline at its angle (maintainer
    2026-10-27 and 2026-10-28, #1208).

    Args:
        airplane: The validated geometry document.
        key: The key of the one ``horizontal_tail`` or ``v_tail`` wing in ``airplane.wings``.

    Returns:
        The area in m^2.

    Raises:
        FormulaError: As :func:`_wing`; ``unsupported_configuration`` if the area is not a positive
            finite number (a surface with no planform).
    """
    asb = load_aerosandbox()
    document = (airplane.wings or {})[key]
    wing = _wing(asb, key, document, 0.0)
    area = (
        _v_tail_horizontal_share(asb, wing)
        if document.surface_type == "v_tail"
        else _tail_planform(wing)
    )
    if not (math.isfinite(area) and area > 0.0):
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "unsupported_configuration",
            f"the surface {wing.name!r} has no horizontal tail area: AeroSandbox gives {area}",
            "a horizontal tail needs sections at different spans and a non-zero chord",
            detail={"wing": str(wing.name)},
            parameter="airplane",
        )
    return area


def main_wing_properties(airplane: AirplaneGeometry) -> MainWingProperties:
    """Return AeroSandbox's ``S_ref``, ``b_ref`` and ``c_MAC`` of the one wing of type ``main_wing``.

    The wing is converted like in :func:`to_asb_airplane` and measured with
    ``Wing.area(type="planform", include_centerline_distance=True)``,
    ``Wing.span(type="yz", include_centerline_distance=True)`` and ``Wing.mean_aerodynamic_chord()``
    (maintainer, 2026-10-25, gh-1262).

    Args:
        airplane: The validated geometry document, which has exactly one main wing.

    Returns:
        The three reference values in m^2, m and m.

    Raises:
        ValueError: If the document does not have exactly one main wing.
        FormulaError: As :func:`_wing` and :func:`_surface`.
    """
    asb = load_aerosandbox()
    key = _main_wing_key(airplane)
    return _reference(_wing(asb, key, (airplane.wings or {})[key], 0.0))


def to_asb_airplane(airplane: AirplaneGeometry, roll_deg: float = 0.0) -> Any:  # noqa: ANN401  # untyped aerosandbox boundary
    """Convert a geometry document to an ``asb.Airplane``.

    Metres and degrees as parsed (ch. 8.11). The reference area, span and chord of the airplane
    are AeroSandbox's own values of the main wing (:func:`main_wing_properties`), chosen by
    ``surface_type`` and not by list position as ASB's default would, so ASB normalises its
    coefficients by the one reference area the canon names (ADR 0022). AeroSandbox is imported here; callers import it off the event
    loop first (ch. 8.10), so this import is a lookup.

    Args:
        airplane: The validated geometry document (exactly one main wing).
        roll_deg: The aileron command in degrees, positive = roll to the right (ch. 8.8). Zero
            adds no roll surface; otherwise every segment with a roll device gets one
            antisymmetric control surface (:func:`roll_segments`). The airplane's deflected flaps
            (:func:`flap_segments`) are always built in, as the deflected contour of the flapped
            strip's airfoils (:func:`_xsecs`); an airplane with every device at rest and no command
            is the clean airplane, bit for bit.

    Returns:
        The ``asb.Airplane``, wings and fuselages in document order; each canopy merged into the
        body it sits on (:func:`~aero_kernel.solver_bodies.solver_bodies`, #1355) and each body's
        section centres placed in z on its least-squares axis
        (:func:`~aero_kernel.body_axis.aerobuildup_bodies`, #1358).

    Raises:
        ValueError: If the document does not have exactly one main wing.
        FormulaError: ``unsupported_configuration`` for a fuselage ASB cannot represent, a roll
            device or a deflected flap on an unmirrored wing, or a mirrored wing whose sections fold
            back along y (the oriented chain refuses it); ``invalid_input`` for a roll device or a
            deflected flap without a hinge.
    """
    asb = load_aerosandbox()
    main_key = _main_wing_key(airplane)
    if roll_deg:
        roll_segments(airplane)  # the shared rules: mirrored surface, hinge given
    flaps = flap_segments(airplane)  # the same rules for a deflected flap
    built = {
        key: _wing(asb, key, wing, roll_deg, drive_flaps=True)
        for key, wing in (airplane.wings or {}).items()
    }
    # the reference is the planform of the wing without the extra ribs of a flap
    reference = _reference(
        _wing(asb, main_key, (airplane.wings or {})[main_key], 0.0) if flaps else built[main_key]
    )
    wings = list(built.values())
    # every canopy merged into the body it sits on (#1355), then each body's section centres put
    # in z on its least-squares axis (#1358): the one producer of the AeroBuildup bodies
    fuselages = [_fuselage(asb, fuselage) for fuselage in aerobuildup_bodies(airplane).bodies]
    logger.debug(
        "converted airplane %s: %d wings, %d fuselages", airplane.name, len(wings), len(fuselages)
    )
    return asb.Airplane(
        name=airplane.name,
        xyz_ref=list(airplane.xyz_ref),
        wings=wings,
        fuselages=fuselages,
        s_ref=reference.s_ref,
        b_ref=reference.b_ref,
        c_ref=reference.c_mac,
    )

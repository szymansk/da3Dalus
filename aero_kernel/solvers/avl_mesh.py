"""The aligned AVL strip mesh of an airplane (ARCHITECTURE ch. 8.8; AVL_CONVERGENCE.md).

Every surface is resampled at explicit stations, one strip per station pair. The horizontal tail's
strip boundaries lie on the main wing's stations over the tail span, and a fin uses the wing's strip
width along z. Unaligned strips between wing and tail make AVL's neutral point mesh-dependent by
several percent of the mean chord; aligned ones converge (BRYAN: NP 38.1 / 38.1 / 37.8 % MAC for
5/12, 10/24, 20/48 strips). No control surface is meshed: the devices are at rest.

The stations are uniform: the section positions of the airplane are not stations, the geometry is
interpolated linearly between them. Meshing a surface at its own section breaks gives strips of very
different widths, and AVL's neutral point then depends on them (BRYAN: a root section stored 0.25 mm
off the centreline gave a strip across its own mirror image and moved the neutral point by 3 % MAC).

The one exception is a run that drives the roll devices (``drive_roll``) or holds deflected flaps
(``drive_flaps``): the ends of every driven device are stations then, because AVL controls a strip
only if both bounding sections declare the control (``amake.f:397-399``), and the uniform stations
that would leave a sliver next to such an end are dropped. The tail takes the wing's stations inside
its span as always, so a break on the wing is a station on the tail too and the wing's trailing
vortex there never meets a tail control point.

The other exception is a joint: where an end station of another surface meets a fin or a winglet,
that surface gets a station there (gh-1637, :func:`joint_stations`).
"""

import math
from bisect import bisect_right
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import NamedTuple

from aero_kernel.devices import FLAP_ROLES
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import Airfoil, AirplaneGeometry, Wing
from aero_kernel.graph import AILERON_ROLES
from aero_kernel.solvers.devices import (
    flap_segments,
    roll_deflection,
    roll_segments,
)
from aero_kernel.surface_chain import ChainPoint, on_chord, oriented_chain
from pydantic import BaseModel, ConfigDict

__all__ = [
    "FLAP_CONTROL",
    "JOINT_OFFSET_STEPS",
    "MESH_DECIMALS",
    "MIN_REST_STRIPS",
    "ROLL_CONTROL",
    "SLIVER_STEPS",
    "MeshControl",
    "MeshJoint",
    "MeshSection",
    "MeshSurface",
    "OmittedFront",
    "SurfaceJoint",
    "components_like",
    "join_components",
    "joint_stations",
    "mesh_surfaces",
    "root_station",
    "section_at",
    "sine_to_tip",
    "split_at_hinge",
    "split_at_hinge_runs",
    "surface_joints",
    "uniform_stations",
    "wing_axis",
    "with_breaks",
]

# A tail station closer to the tail tip than this many wing strip widths would leave a sliver strip.
SLIVER_STEPS = 0.3
# How far from a station of a surface, in widths of the strip it lies in, another surface may meet it
# and still be joined to it there (gh-1637). Inside a component a trailing leg has no finite core, so
# a leg inside a strip of the other surface runs towards that strip's control point at mid-strip.
# Source: measured with AVL 3.40 on the kernel's 24-strip mesh, lateral run, C_L 0.61, surfaces in
# one component. HANG_150, winglet root moved inboard of the wing tip by 0.3 / 3 / 16 / 33 % of the
# tip strip (30.7 mm): C_l,beta +0.1 / +1.4 / +9 / +31 % against the winglet on the tip; with separate
# components the value is 5.5 % off at every offset. HANG_150_CROSS, fin moved beside the centreline
# by 0.3 / 3 / 16 / 32 % of the tail's root strip (31 mm): C_n,beta 0.0 / -0.1 / -3.1 / -9.7 %. At a
# tenth of a strip the joined value is about as far off as the separate one in the worse of the two
# cases, and at half a strip the leg is on the control point. Regime: a ratio of lattice lengths,
# independent of the flow; it holds for the kernel's meshes (uniform strips, one control point per
# strip at mid-strip).
JOINT_OFFSET_STEPS = 0.1
# The least number of uniform strips over a surface of the hinge-moment mesh that is neither the main
# wing nor a horizontal tail (a fin): its resolution follows the accuracy needed, not the wing's strip
# width. Source: the measurement in gh-1538 (real AVL, cl 0.4, rudder 5 deg, 20 m/s, sea level, wing
# N_SPAN 24): the rudder hinge moment at 16 strips is within 3 % of the 32-strip value on
# SUPER_TRIDENT, RV7, AERONCA_CHAMP and DARDO (the wing-width rule gave up to 11.8 %). The 32-strip
# value is not proven converged. The neutral-point mesh (``mesh_surfaces``) is not changed by this.
MIN_REST_STRIPS = 16
# A flap control is the deflection itself: the variable is the angle, the gain one.
FLAP_GAIN = 1.0
# Stations are merged when they agree to this many decimals (metres).
MESH_DECIMALS = 9


# The two control variables of a run. The roll control is one name for every device acting as
# aileron, driven antisymmetrically (SgnDup -1 makes the mirrored half deflect the other way,
# avl_doc.txt:755-757); the flap control is one name for every deflected flap, symmetric (SgnDup +1).
ROLL_CONTROL = "aileron"
FLAP_CONTROL = "flap"
ROLL_SGN_DUP = -1
FLAP_SGN_DUP = 1


class MeshControl(BaseModel):
    """A control declared on a station (AVL ``CONTROL``).

    Attributes:
        gain: Deflection per unit of the control variable, on the side as written (+y).
        x_hinge: Hinge position as a fraction of the local chord.
        name: The control variable's name: :data:`ROLL_CONTROL` or :data:`FLAP_CONTROL`.
        sgn_dup: The sign of the mirrored half's deflection relative to the written one.
        hinge_vector: The hinge axis ``(x, y, z)`` of a positive deflection (right-hand rule);
            ``(0, 0, 0)`` puts it along the hinge line in the direction the sections run.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    gain: float
    x_hinge: float
    name: str = ROLL_CONTROL
    sgn_dup: int = ROLL_SGN_DUP
    hinge_vector: tuple[float, float, float] = (0.0, 0.0, 0.0)


class MeshSection(BaseModel):
    """One station of a surface: leading edge, chord, twist and the airfoil in force there.

    Attributes:
        x: x of the leading edge in m.
        y: y of the leading edge in m.
        z: z of the leading edge in m.
        chord: Chord in m.
        twist: Twist in degrees.
        airfoil: Index of the airfoil, as numbered by the caller's callback.
        control: The roll control declared here, if the station lies on a driven device.
        flap: The flap control declared here, if the station lies on a deflected flap.
        others: Further controls declared here (the per-surface controls of a hinge-moment run).
        chord_range: The part of the airfoil this piece of a split surface carries, as fractions
            of the chord (AVL ``AFIL x_min x_max``); ``None`` for the whole contour.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    x: float
    y: float
    z: float
    chord: float
    twist: float
    airfoil: int
    control: MeshControl | None = None
    flap: MeshControl | None = None
    others: tuple[MeshControl, ...] = ()
    chord_range: tuple[float, float] | None = None

    def controls(self) -> tuple[MeshControl, ...]:
        """The controls declared here, the roll control first (the order they are written in)."""
        return (*(c for c in (self.control, self.flap) if c is not None), *self.others)


class MeshSurface(BaseModel):
    """One surface of the mesh.

    Attributes:
        name: Surface name.
        symmetric: Whether AVL mirrors it about y = 0.
        sections: Stations, root first, one strip per neighbouring pair.
        n_chord: Chordwise vortices of this surface; ``None`` takes the run's count.
        component: AVL ``COMPONENT``: surfaces of one component share their wake and the strips
            of their stations (the pieces of a split surface); ``None`` for a surface of its own.
        wing: Name of the wing of the document this surface is, or is a piece or a half of;
            ``None`` for a surface that was not meshed from a document.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    symmetric: bool
    sections: tuple[MeshSection, ...]
    n_chord: int | None = None
    component: int | None = None
    wing: str | None = None


def _interp(position: Sequence[float], values: Sequence[float], at: float) -> float:
    """Linear interpolation of ``values`` over increasing ``position``, held at the ends."""
    if at <= position[0]:
        return values[0]
    if at >= position[-1]:
        return values[-1]
    upper = bisect_right(position, at)
    lower = upper - 1
    fraction = (at - position[lower]) / (position[upper] - position[lower])
    return values[lower] + fraction * (values[upper] - values[lower])


def wing_axis(wing: Wing) -> int:
    """1 (y) for a surface that spreads sideways, 2 (z) for one that stands up."""
    secs = wing.x_secs
    y_extent = abs(secs[-1].xyz_le[1] - secs[0].xyz_le[1])
    z_extent = abs(secs[-1].xyz_le[2] - secs[0].xyz_le[2])
    return 1 if y_extent >= z_extent else 2


def root_station(wing: Wing, chain: Sequence[ChainPoint]) -> float:
    """Y of the first station: the centreline for a mirrored surface (centreline convention).

    A root section stored slightly off the centreline would give a strip that crosses its own
    mirror image (BRYAN, -0.25 mm: 3 % MAC), or a slit between the halves (JAGUAR, +1.1 mm: a neutral
    point that drifts with every span doubling); the section values at y = 0 are interpolated, or held
    if the root lies beyond it.
    """
    return 0.0 if wing.symmetric else chain[0].y


def uniform_stations(start: float, end: float, count: int) -> list[float]:
    """``count`` equal strips from ``start`` to ``end``: the ``count + 1`` stations."""
    return [round(start + k * (end - start) / count, MESH_DECIMALS) for k in range(count + 1)]


def section_at(
    chain: Sequence[ChainPoint], axis: int, at: float, airfoil_index: Callable[[Airfoil], int]
) -> MeshSection:
    """The section of an oriented chain at the station ``at`` along ``axis``."""
    position = [p.y if axis == 1 else p.z for p in chain]
    inside = min(max(bisect_right(position, at) - 1, 0), len(chain) - 2)
    return MeshSection(
        x=_interp(position, [p.x for p in chain], at),
        y=at if axis == 1 else _interp(position, [p.y for p in chain], at),
        z=at if axis == 2 else _interp(position, [p.z for p in chain], at),
        chord=_interp(position, [p.chord for p in chain], at),
        twist=_interp(position, [p.twist for p in chain], at),
        airfoil=airfoil_index(chain[inside].airfoil),
    )


def sine_to_tip(start: float, end: float, count: int, breaks: Sequence[float]) -> list[float]:
    """The ``count + 1`` stations of a driven surface: one sine-to-tip distribution, breaks exact.

    ``y = start + (end - start) sin(pi/2 t)``, ``t`` in [0, 1]: a cosine distribution over the whole
    half span, AVL's ``Sspace`` -2 from root to tip, which Drela recommends for a wing without a
    chord break at the centreline (``avl_doc.txt:1043-1048``). Uniform strips have an O(1/N) error
    at the tip that shows in the roll damping (``Clp`` halves its error on every doubling). A break
    (a device end) is a station exactly: its ``t`` is rounded to the nearest strip count and ``t``
    runs evenly inside each piece between breaks, so the strip widths stay continuous
    (``avl_doc.txt:1100``). The distribution does not depend on the number of breaks inside a piece.

    Args:
        start: Y of the root station.
        end: Y of the tip station.
        count: Strips over the half span.
        breaks: Ys of the stations that must exist, between the ends.

    Returns:
        The stations, root first.
    """
    span = end - start
    inner = sorted({round(b, MESH_DECIMALS) for b in breaks if start < b < end})
    # t of the breaks, exact; the strips a piece gets are the rounded difference of their cumulative
    # counts, at least one
    t_edges = [0.0, *(2.0 / math.pi * math.asin((b - start) / span) for b in inner), 1.0]
    cuts = [0, *(round(count * t) for t in t_edges[1:-1]), count]
    stations = [round(start, MESH_DECIMALS)]
    for (low, high), (t_low, t_high) in zip(pairwise(cuts), pairwise(t_edges), strict=True):
        n = max(high - low, 1)
        for k in range(1, n + 1):
            t = t_low + (t_high - t_low) * k / n
            stations.append(round(start + span * math.sin(0.5 * math.pi * t), MESH_DECIMALS))
    return stations


class _Span(BaseModel):
    """One driven segment of the oriented main-wing chain, with its hinge line."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    y_start: float
    y_end: float
    x_start: float
    x_end: float


def _driven_spans(
    wing_key: str,
    chain: Sequence[ChainPoint],
    join_tolerance_m: float,
    roles: frozenset[str],
    *,
    deflected_only: bool = False,
) -> list[_Span]:
    """The driven segments of the oriented chain with the absolute hinge line of each.

    The hinge line of a segment runs straight from ``x_le + h c`` at its start to the same at its
    end (AVL interpolates the same line between sections, ``amake.f:415-419``). Two positions closer
    than ``join_tolerance_m`` (canon rule ``hinge-line-continuity``) are the same rib.

    Args:
        wing_key: Key of the wing, for the message.
        chain: The oriented chain of the main wing.
        join_tolerance_m: The canon rule's join tolerance.
        roles: The roles of the devices that make a span.
        deflected_only: Only devices off their rest position make a span (the flaps).

    Raises:
        FormulaError: ``unsupported_configuration`` (``hinge_line_discontinuous``) if two driven
            segments meet at a rib with different hinge lines: AVL holds one value per section.
    """
    spans: list[_Span] = []
    for start, end in pairwise(chain):
        device = start.device
        if device is None or device.role not in roles:
            continue
        if deflected_only and not device.deflection_deg:
            continue
        if device.hinge_start is None or device.hinge_end is None:
            msg = "a driven device without a hinge: roll_segments must have refused it"
            raise ValueError(msg)
        spans.append(
            _Span(
                y_start=start.y,
                y_end=end.y,
                # a hinge ahead of the leading edge deflects the whole chord, as 0 (on_chord)
                x_start=start.x + on_chord(device.hinge_start) * start.chord,
                x_end=end.x + on_chord(device.hinge_end) * end.chord,
            )
        )
    for before, after in pairwise(spans):
        joined = math.isclose(before.y_end, after.y_start, abs_tol=join_tolerance_m)
        if joined and not math.isclose(before.x_end, after.x_start, abs_tol=join_tolerance_m):
            jump = abs(after.x_start - before.x_end)
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "hinge_line_discontinuous",
                f"the driven device of the wing {wing_key!r} has a hinge line with a jump of "
                f"{jump:.3g} m at y = {before.y_end:.6g} m, above the join tolerance "
                f"{join_tolerance_m:g} m (rule hinge-line-continuity)",
                "AVL holds one hinge position per section: make the hinge line continuous",
                detail={
                    "wing": wing_key,
                    "y_m": before.y_end,
                    "jump_m": jump,
                    "join_tolerance_m": join_tolerance_m,
                },
                parameter="airplane",
            )
    return spans


def _device_ends(spans: Sequence[_Span], join_tolerance_m: float) -> list[float]:
    """The spanwise ends of the devices: the two ends of every run of joined driven segments.

    The ribs inside a device are not breaks; like all ribs they are interpolated between stations.
    """
    ends: list[float] = []
    for index, span in enumerate(spans):
        previous = spans[index - 1] if index else None
        if previous is None or not math.isclose(
            previous.y_end, span.y_start, abs_tol=join_tolerance_m
        ):
            ends.append(span.y_start)
        following = spans[index + 1] if index + 1 < len(spans) else None
        if following is None or not math.isclose(
            span.y_end, following.y_start, abs_tol=join_tolerance_m
        ):
            ends.append(span.y_end)
    return ends


def _control_at(
    y: float,
    spans: Sequence[_Span],
    section: MeshSection,
    join_tolerance_m: float,
    control: tuple[str, int],
) -> MeshControl | None:
    """The control of a station: on a driven span (ends inclusive), hinge from its line.

    Args:
        y: The station.
        spans: The driven spans of the control.
        section: The mesh section at the station.
        join_tolerance_m: The canon rule's join tolerance.
        control: The control's name and the sign of its mirrored half.
    """
    name, sgn_dup = control
    for span in spans:
        if span.y_start - join_tolerance_m <= y <= span.y_end + join_tolerance_m:
            fraction = (y - span.y_start) / (span.y_end - span.y_start)
            x_line = span.x_start + min(max(fraction, 0.0), 1.0) * (span.x_end - span.x_start)
            # a hinge line closer to the trailing edge than the join tolerance meets it (gh-1561)
            on_edge = abs(section.x + section.chord - x_line) <= join_tolerance_m
            return MeshControl(
                gain=roll_deflection(1, 1.0) if name == ROLL_CONTROL else FLAP_GAIN,
                x_hinge=1.0 if on_edge else (x_line - section.x) / section.chord,
                name=name,
                sgn_dup=sgn_dup,
            )
    return None


def _refuse_driven_device_off(
    wings: dict[str, Wing], main_key: str, roles: frozenset[str], *, deflected_only: bool = False
) -> None:
    """Refuse a driven device outside the main wing: nothing would drive it in the AVL file."""
    for key, wing in wings.items():
        if key == main_key:
            continue
        for index, section in enumerate(wing.x_secs):
            device = section.trailing_edge_device
            if device is None or device.role not in roles:
                continue
            if deflected_only and not device.deflection_deg:
                continue
            label = device.name or f"device {index}"
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "unsupported_layout",
                f"the driven device {label!r} (role {device.role}) sits on {key!r}, not on the "
                "main wing",
                "the steady roll is driven, and flaps are deflected, on the main wing only",
                detail={"wing": key, "device": label, "role": device.role},
                parameter="airplane",
            )


def _split_sections(surface: MeshSurface) -> tuple[list[MeshSection], list[MeshSection]]:
    """The front and aft stations of a driven surface cut at its hinge line (see :func:`split_at_hinge`)."""

    def cut_of(section: MeshSection) -> float | None:
        """The split fraction a controlled station asks for: its most forward hinge."""
        return min((c.x_hinge for c in section.controls()), default=None)

    controlled = [(s.y, cut) for s in surface.sections if (cut := cut_of(s)) is not None]
    # off the devices the cut of a station that has a control chord: a cut at the trailing edge
    # (a control tapering to zero chord, gh-1561) would leave the aft piece without chord there
    open_cuts = [c for c in controlled if c[1] < 1.0] or controlled

    def split_of(section: MeshSection) -> float:
        own = cut_of(section)
        if own is not None:
            return own
        return min(open_cuts, key=lambda c: abs(c[0] - section.y))[1]

    def moved(control: MeshControl | None, cut: float) -> MeshControl | None:
        """The control on the aft piece: its hinge measured from the cut (0 where the cut is it).

        A cut at the trailing edge leaves the aft piece without chord at the station; the control
        then spans that (empty) section from its leading edge.
        """
        if control is None:
            return None
        if cut >= 1.0:
            return control.model_copy(update={"x_hinge": 0.0})
        return control.model_copy(update={"x_hinge": (control.x_hinge - cut) / (1.0 - cut)})

    front: list[MeshSection] = []
    aft: list[MeshSection] = []
    for section in surface.sections:
        cut = split_of(section)
        front.append(
            section.model_copy(
                update={
                    "chord": cut * section.chord,
                    "control": None,
                    "flap": None,
                    "others": (),
                    "chord_range": (0.0, cut),
                }
            )
        )
        aft.append(
            section.model_copy(
                update={
                    "x": section.x + cut * section.chord,
                    "chord": (1.0 - cut) * section.chord,
                    "control": moved(section.control, cut),
                    "flap": moved(section.flap, cut),
                    "others": tuple(
                        c for other in section.others if (c := moved(other, cut)) is not None
                    ),
                    # no range where the aft piece has no chord: AVL would normalise a camber
                    # line of zero length (NRMLIZ, sgutil.f:224); the section's camber and CLAF
                    # enter its strips with the weight chord / strip chord = 0 (amake.f:487-528)
                    "chord_range": None if cut >= 1.0 else (cut, 1.0),
                }
            )
        )
    return front, aft


def split_at_hinge(
    surface: MeshSurface, n_chord: tuple[int, int]
) -> tuple[MeshSurface, MeshSurface]:
    """Split a driven surface at its hinge line into a front and an aft surface (Drela's rule 3).

    Both pieces have the same stations, so the strips agree (``avl_doc.txt:1110-1117``: same
    component, same spanwise spacing). The split fraction of a station is the hinge position of its
    control (the most forward one where a roll control and a flap meet; the other is then measured
    from the cut); a station off the devices takes the one of the nearest controlled station, a cut that
    is continuous and otherwise immaterial. The aft piece starts at the hinge with the leading-edge
    z unchanged (AVL tilts the normals by the incidence, it does not rotate the lattice,
    ``amake.f:497-511``) and carries the control with its hinge at its own leading edge, so the
    deflected part is the whole aft strip (``amake.f:418-423``).

    Args:
        surface: The driven surface with controls on its device stations.
        n_chord: Chordwise vortices of the front and the aft surface.

    Returns:
        The front and the aft surface.
    """
    front, aft = _split_sections(surface)
    return (
        MeshSurface(
            name=f"{surface.name} front",
            symmetric=surface.symmetric,
            sections=tuple(front),
            n_chord=n_chord[0],
            component=1,
            wing=surface.wing,
        ),
        MeshSurface(
            name=f"{surface.name} aft",
            symmetric=surface.symmetric,
            sections=tuple(aft),
            n_chord=n_chord[1],
            component=1,
            wing=surface.wing,
        ),
    )


class OmittedFront(BaseModel):
    """A strip of the fixed surface ahead of the hinge that the lattice leaves out (gh-1541).

    Attributes:
        start: ``(y, z)`` of the first station of the strip in m, in the order the surface is written.
        end: ``(y, z)`` of the second station.
        area_m2: Planform area left out: the mean front chord times the length of the strip.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    start: tuple[float, float]
    end: tuple[float, float]
    area_m2: float


def _front_runs(front: Sequence[MeshSection]) -> tuple[list[list[MeshSection]], list[OmittedFront]]:
    """The front runs and the front strips they leave out.

    The runs are those of adjacent stations that have a chord (at least two stations each); the
    omitted strips are those with a chord at one end at least that no run contains.
    """
    runs: list[list[MeshSection]] = [[]]
    for section in front:
        if section.chord > 0.0:
            runs[-1].append(section)
        elif runs[-1]:
            runs.append([])
    kept = [run for run in runs if len(run) >= 2]
    written = {id(section) for run in kept for section in run}
    omitted = [
        OmittedFront(
            start=(a.y, a.z),
            end=(b.y, b.z),
            area_m2=0.5 * (a.chord + b.chord) * math.hypot(b.y - a.y, b.z - a.z),
        )
        for a, b in pairwise(front)
        if (a.chord > 0.0 or b.chord > 0.0) and not (id(a) in written and id(b) in written)
    ]
    return kept, omitted


def split_at_hinge_runs(
    surface: MeshSurface, n_chord: tuple[int, int]
) -> tuple[tuple[MeshSurface, ...], tuple[OmittedFront, ...]]:
    """Split a driven surface at its hinge line as :func:`split_at_hinge`, where a hinge may be at 0.

    Where the hinge is at the leading edge (``x_hinge`` 0: the section turns as a whole) the front
    piece has no chord. A station without a front chord ends the front piece; the front is written as
    one surface per run of adjacent stations that have one, and a run of a single station spans
    nothing and is not written. The strips of the front that this leaves out (those with a chord at
    one end and none at the other, and those of a single-station run) are returned, so that the
    caller declares them (ADR 0020). The aft piece is one surface over every station and carries the
    control wherever the device is, so the deflected part is unchanged. Each front surface and the
    aft one are of one component, so that the strips of the neighbouring pieces agree.

    Args:
        surface: The driven surface with controls on its device stations.
        n_chord: Chordwise vortices of the front and the aft surface.

    Returns:
        The surfaces (the front surfaces, none if the hinge is at the leading edge everywhere, then
        the aft one) and the omitted front strips.
    """
    front, aft = _split_sections(surface)
    runs, omitted = _front_runs(front)
    fronts = tuple(
        MeshSurface(
            name=f"{surface.name} front" if len(runs) == 1 else f"{surface.name} front {number}",
            symmetric=surface.symmetric,
            sections=tuple(run),
            n_chord=n_chord[0],
            component=1,
            wing=surface.wing,
        )
        for number, run in enumerate(runs, start=1)
    )
    aft_surface = MeshSurface(
        name=f"{surface.name} aft",
        symmetric=surface.symmetric,
        sections=tuple(aft),
        n_chord=n_chord[1],
        component=1,
        wing=surface.wing,
    )
    return (*fronts, aft_surface), tuple(omitted)


def _refuse_undrivable(
    airplane: AirplaneGeometry, main_key: str, *, drive_roll: bool, drive_flaps: bool
) -> None:
    """Apply the shared device rules of a driven run and refuse a driven device off the main wing."""
    if drive_roll:
        roll_segments(airplane)  # the shared rules: mirrored surface, hinge given
        _refuse_driven_device_off(airplane.wings or {}, main_key, AILERON_ROLES)
    if drive_flaps:
        flap_segments(airplane)  # the same rules for a deflected flap
        _refuse_driven_device_off(airplane.wings or {}, main_key, FLAP_ROLES, deflected_only=True)


def _main_spans(
    main_key: str,
    chain: Sequence[ChainPoint],
    join_tolerance_m: float,
    *,
    drive_roll: bool,
    drive_flaps: bool,
) -> tuple[list[_Span], list[_Span]]:
    """The roll spans and the flap spans of the main wing's chain (empty where not driven)."""
    roll = _driven_spans(main_key, chain, join_tolerance_m, AILERON_ROLES) if drive_roll else []
    flap = (
        _driven_spans(main_key, chain, join_tolerance_m, FLAP_ROLES, deflected_only=True)
        if drive_flaps
        else []
    )
    return roll, flap


def mesh_surfaces(
    airplane: AirplaneGeometry,
    n_wing: int,
    airfoil_index: Callable[[Airfoil], int],
    *,
    join_tolerance_m: float,
    joint_gap_per_chord: float,
    drive_roll: bool = False,
    drive_flaps: bool = False,
) -> tuple[MeshSurface, ...]:
    """The aligned mesh: main wing, horizontal tail, then the other surfaces by name.

    Args:
        airplane: A geometry of a supported layout (one main wing).
        n_wing: Strips over the main wing's span.
        airfoil_index: Numbers an airfoil for the adapter's coordinate files.
        join_tolerance_m: Two positions closer than this (m) are the same rib: the station of a
            device end and the rib it was read from agree to rounding (canon rule
            ``hinge-line-continuity``).
        joint_gap_per_chord: The largest gap between two surfaces that is still a joint, per
            metre of the larger chord there (:func:`join_components`). Where an end station of
            another surface meets a surface other than the main wing and the horizontal tail (a
            fin, a winglet), that surface gets a station there (:func:`surface_joints`).
        drive_roll: Whether the devices acting as aileron are driven in this run: their ends
            become stations of the main wing (and, inside its span, of the tail) and every station
            on a device carries a control. ``False`` is the clean mesh. The main wing is the first
            surface; :func:`split_at_hinge` splits it for the run.
        drive_flaps: Whether the deflected flaps are held in this run: like ``drive_roll`` for the
            devices of role ``flap`` or ``flaperon`` that are off their rest position, with the
            symmetric control :data:`FLAP_CONTROL`. A flaperon carries both controls.

    Returns:
        The surfaces with their stations.

    Raises:
        ValueError: If there is no ``main_wing``.
        FormulaError: ``unsupported_configuration`` for a driven device off the main wing or with
            a discontinuous hinge line (``drive_roll`` or ``drive_flaps`` only); the errors of
            :func:`aero_kernel.solvers.devices.roll_segments` and
            :func:`aero_kernel.solvers.devices.flap_segments`.
    """
    main, tails, rest = _layout(airplane)
    main_key = next(key for key, wing in (airplane.wings or {}).items() if wing is main)
    _refuse_undrivable(airplane, main_key, drive_roll=drive_roll, drive_flaps=drive_flaps)
    joints = surface_joints(
        airplane, join_tolerance_m=join_tolerance_m, gap_per_chord=joint_gap_per_chord
    )

    main_chain = oriented_chain(main, 1)
    y_root, y_tip = root_station(main, main_chain), main_chain[-1].y
    step = (y_tip - y_root) / n_wing
    main_stations = uniform_stations(y_root, y_tip, n_wing)
    roll_spans, flap_spans = _main_spans(
        main_key, main_chain, join_tolerance_m, drive_roll=drive_roll, drive_flaps=drive_flaps
    )
    if drive_roll or drive_flaps:
        breaks = [
            *_device_ends(roll_spans, join_tolerance_m),
            *_device_ends(flap_spans, join_tolerance_m),
        ]
        main_stations = sine_to_tip(y_root, y_tip, n_wing, breaks)

    def main_section(y: float) -> MeshSection:
        section = section_at(main_chain, 1, y, airfoil_index)
        control = _control_at(
            y, roll_spans, section, join_tolerance_m, (ROLL_CONTROL, ROLL_SGN_DUP)
        )
        flap = _control_at(y, flap_spans, section, join_tolerance_m, (FLAP_CONTROL, FLAP_SGN_DUP))
        return section.model_copy(update={"control": control, "flap": flap})

    surfaces = [
        MeshSurface(
            name=main.name,
            symmetric=bool(main.symmetric),
            sections=tuple(main_section(y) for y in main_stations),
            wing=main.name,
        )
    ]
    for tail in tails:
        chain = oriented_chain(tail, 1)
        root, tip = root_station(tail, chain), chain[-1].y
        inside = [y for y in main_stations if root < y < tip - SLIVER_STEPS * step]
        stations = [root, *inside, tip]
        surfaces.append(
            MeshSurface(
                name=tail.name,
                symmetric=bool(tail.symmetric),
                sections=tuple(section_at(chain, 1, y, airfoil_index) for y in stations),
                wing=tail.name,
            )
        )
    for wing in rest:
        axis = wing_axis(wing)
        chain = oriented_chain(wing, axis)
        along = [p.y if axis == 1 else p.z for p in chain]
        start, end = along[0], along[-1]
        count = max(2, round(abs(end - start) / abs(step)))
        stations = with_breaks(
            uniform_stations(start, end, count),
            joint_stations(joints, wing, (end - start) / count),
            SLIVER_STEPS * abs(step),
        )
        surfaces.append(
            MeshSurface(
                name=wing.name,
                symmetric=bool(wing.symmetric),
                sections=tuple(section_at(chain, axis, t, airfoil_index) for t in stations),
                wing=wing.name,
            )
        )
    return tuple(surfaces)


class MeshJoint(BaseModel):
    """Where two surfaces meet, and whether they share a component there (gh-1637).

    Attributes:
        first: Name of the surface whose end station (root or tip) meets the other; for a crossing,
            the surface that comes first in the file.
        second: Name of the surface it meets.
        gap_m: Distance in the y-z plane between the end station and the other surface, in m; the
            geometry is written as stored, the gap is not closed.
        tolerance_m: The largest gap that still counts as a joint here, in m.
        on_station: Whether the meeting point lies on a station of both surfaces, or no farther
            from one than ``JOINT_OFFSET_STEPS`` of the strip it lies in. Only then can the two
            share a component: without the finite core a trailing leg must not pass a control
            point closely (``avl_doc.txt:1090-1098``).
        offset_m: Distance in m of the meeting point from the nearest station, along the axis of
            the surface where it is larger; like the gap it stays in the lattice.
        joined: Whether the two share a component. An on-station joint is not joined if it would
            put the main wing and a horizontal tail into one component.
        crossing: Whether the two cross away from their ends (twin fins running through a tail);
            such surfaces are never joined.
        axis: The axis the stations of ``second`` run along: 1 (y) or 2 (z).
        at_m: Position of the meeting point along that axis of ``second``, in m.
        station_below_m: The nearest station of ``second`` below ``at_m``, in m, if there is one.
        station_above_m: The nearest station of ``second`` above ``at_m``, in m, if there is one.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    first: str
    second: str
    gap_m: float
    tolerance_m: float
    on_station: bool
    offset_m: float
    joined: bool
    crossing: bool
    axis: int
    at_m: float
    station_below_m: float | None
    station_above_m: float | None


class SurfaceJoint(BaseModel):
    """A place where two surfaces meet, on the geometry (gh-1637).

    Attributes:
        first: Name of the surface whose end station (root or tip) meets the other; for a crossing,
            the surface that comes first in the file.
        second: Name of the surface it meets.
        gap_m: Distance in the y-z plane between the end station and the other surface, in m.
        tolerance_m: The largest gap that still counts as a joint here, in m.
        axis: The axis the stations of ``second`` run along: 1 (y) or 2 (z).
        at: Position of the meeting point along that axis of ``second``, in m.
        first_axis: The axis the stations of ``first`` run along: 1 (y) or 2 (z).
        first_at: Position of the meeting point along that axis of ``first``, in m; beyond its
            end station if the two do not overlap there.
        crossing: Whether the two cross away from their ends instead of meeting at an end station.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    first: str
    second: str
    gap_m: float
    tolerance_m: float
    axis: int
    at: float
    first_axis: int
    first_at: float
    crossing: bool = False


class _Point(NamedTuple):
    """A station of a surface as the joint search reads it: leading edge and chord, in m."""

    x: float
    y: float
    z: float
    chord: float


class _Foot(NamedTuple):
    """The point of a station line nearest to an end station, in the y-z plane.

    Attributes:
        gap: Distance of the end station from the line in the y-z plane, in m.
        at: The line at the foot (leading edge and chord interpolated between its stations).
    """

    gap: float
    at: _Point


def _foot(end: _Point, line: Sequence[_Point]) -> _Foot:
    """The nearest point of ``line`` to ``end`` in the y-z plane."""
    best: _Foot | None = None
    for near, far in pairwise(line):
        dy, dz = far.y - near.y, far.z - near.z
        length_sq = dy * dy + dz * dz
        t = 0.0
        if length_sq > 0.0:
            t = min(max(((end.y - near.y) * dy + (end.z - near.z) * dz) / length_sq, 0.0), 1.0)
        at = _Point(*(a + t * (b - a) for a, b in zip(near, far, strict=True)))
        found = _Foot(gap=math.hypot(end.y - at.y, end.z - at.z), at=at)
        if best is None or found.gap < best.gap:
            best = found
    if best is None:
        msg = "a station line needs two stations"
        raise ValueError(msg)
    return best


def _station_line(wing: Wing, *, centred: bool) -> tuple[int, list[_Point]]:
    """The axis and the line of a surface from its first to its last station, on the geometry.

    Args:
        wing: One surface.
        centred: Whether the surface is meshed along y from the centreline (the main wing and a
            horizontal tail, :func:`root_station`); otherwise along its own axis between its ends.
    """
    axis = 1 if centred else wing_axis(wing)
    chain = oriented_chain(wing, axis)
    position = [p.y if axis == 1 else p.z for p in chain]
    start = root_station(wing, chain) if centred else position[0]
    root = _Point(
        x=_interp(position, [p.x for p in chain], start),
        y=start if axis == 1 else chain[0].y,
        z=_interp(position, [p.z for p in chain], start) if axis == 1 else start,
        chord=_interp(position, [p.chord for p in chain], start),
    )
    rest = [
        _Point(p.x, p.y, p.z, p.chord) for p, at in zip(chain, position, strict=True) if at > start
    ]
    return axis, [root, *rest]


def _mirrored(line: Sequence[_Point]) -> list[_Point]:
    """The mirror image of a station line about y = 0."""
    return [p._replace(y=-p.y) for p in line]


class _Layout(NamedTuple):
    """The wings of an airplane as the meshes order them.

    Attributes:
        main: The main wing.
        tails: The horizontal tails.
        rest: Every other surface (fins, winglets, a V-tail), by name.
    """

    main: Wing
    tails: list[Wing]
    rest: list[Wing]

    def centred(self, wing: Wing) -> bool:
        """Whether the wing is meshed along y from the centreline (main wing, horizontal tail)."""
        return wing is self.main or any(wing is tail for tail in self.tails)

    def wings(self) -> list[Wing]:
        """Every wing, in file order."""
        return [self.main, *self.tails, *self.rest]


def _layout(airplane: AirplaneGeometry) -> _Layout:
    """The main wing, the horizontal tails and the other surfaces of an airplane.

    Raises:
        ValueError: If there is no ``main_wing``.
    """
    wings = list((airplane.wings or {}).values())
    mains = [w for w in wings if w.surface_type == "main_wing"]
    if not mains:
        msg = "the aligned mesh needs a main_wing"
        raise ValueError(msg)
    main = mains[0]
    tails = [w for w in wings if w.surface_type == "horizontal_tail"]
    rest = sorted((w for w in wings if w is not main and w not in tails), key=lambda w: w.name)
    return _Layout(main=main, tails=tails, rest=rest)


def _along(point: _Point, axis: int, wing: Wing) -> float:
    """The position of a point along the axis of a wing, as its stations count it.

    The stations of a mirrored wing along y are those of its right half, so a point on either
    side counts by its distance from the centreline; an unmirrored wing keeps its sign.
    """
    if axis != 1:
        return point.z
    return abs(point.y) if wing.symmetric else point.y


def _meetings(
    first: Wing, second: Wing, layout: _Layout, join_tolerance_m: float, gap_per_chord: float
) -> list[SurfaceJoint]:
    """Every place where an end station of ``first`` meets ``second``.

    An end station meets a surface if its distance in the y-z plane is no larger than the finite
    core AVL would put between the two (``gap_per_chord`` times the larger of the two chords
    there; at least ``join_tolerance_m``) and the two chords overlap in x.
    """
    first_axis, line_a = _station_line(first, centred=layout.centred(first))
    axis, line_b = _station_line(second, centred=layout.centred(second))
    ends = [line_a[0], line_a[-1]]
    if first.symmetric:
        ends += _mirrored(ends)
    images = [line_b, _mirrored(line_b)] if second.symmetric else [line_b]
    found: list[SurfaceJoint] = []
    for end in ends:
        for line in images:
            foot = _foot(end, line)
            tolerance = max(join_tolerance_m, gap_per_chord * max(end.chord, foot.at.chord))
            if foot.gap > tolerance or _overlap(end, foot.at) <= join_tolerance_m:
                continue
            found.append(
                SurfaceJoint(
                    first=first.name,
                    second=second.name,
                    gap_m=foot.gap,
                    tolerance_m=tolerance,
                    axis=axis,
                    at=_along(foot.at, axis, second),
                    first_axis=first_axis,
                    first_at=_along(foot.at, first_axis, first),
                )
            )
    return found


def _overlap(a: _Point, b: _Point) -> float:
    """The length in x that the chords at two stations share, in m (negative: none)."""
    return min(a.x + a.chord, b.x + b.chord) - max(a.x, b.x)


def _crossing(a: tuple[_Point, _Point], b: tuple[_Point, _Point]) -> tuple[_Point, _Point] | None:
    """The point where two station segments cross in the y-z plane, on each of them."""
    ay, az = a[1].y - a[0].y, a[1].z - a[0].z
    by, bz = b[1].y - b[0].y, b[1].z - b[0].z
    det = ay * bz - az * by
    if det == 0.0:
        return None
    dy, dz = b[0].y - a[0].y, b[0].z - a[0].z
    t, u = (dy * bz - dz * by) / det, (dy * az - dz * ay) / det
    if not (0.0 <= t <= 1.0 and 0.0 <= u <= 1.0):
        return None
    on_a = _Point(*(p + t * (q - p) for p, q in zip(a[0], a[1], strict=True)))
    on_b = _Point(*(p + u * (q - p) for p, q in zip(b[0], b[1], strict=True)))
    return on_a, on_b


def _crossings(
    first: Wing, second: Wing, layout: _Layout, join_tolerance_m: float, gap_per_chord: float
) -> list[SurfaceJoint]:
    """Every place where the two surfaces cross in the y-z plane with their chords overlapping."""
    first_axis, line_a = _station_line(first, centred=layout.centred(first))
    axis, line_b = _station_line(second, centred=layout.centred(second))
    images_a = [line_a, _mirrored(line_a)] if first.symmetric else [line_a]
    images_b = [line_b, _mirrored(line_b)] if second.symmetric else [line_b]
    found: dict[float, SurfaceJoint] = {}
    for image_a in images_a:
        for image_b in images_b:
            for segment_a in pairwise(image_a):
                for segment_b in pairwise(image_b):
                    crossed = _crossing(segment_a, segment_b)
                    if crossed is None or _overlap(*crossed) <= join_tolerance_m:
                        continue
                    on_a, on_b = crossed
                    at = _along(on_b, axis, second)
                    found.setdefault(
                        round(at, MESH_DECIMALS),
                        SurfaceJoint(
                            first=first.name,
                            second=second.name,
                            gap_m=0.0,
                            tolerance_m=max(
                                join_tolerance_m, gap_per_chord * max(on_a.chord, on_b.chord)
                            ),
                            axis=axis,
                            at=at,
                            first_axis=first_axis,
                            first_at=_along(on_a, first_axis, first),
                            crossing=True,
                        ),
                    )
    return list(found.values())


def surface_joints(
    airplane: AirplaneGeometry, *, join_tolerance_m: float, gap_per_chord: float
) -> tuple[SurfaceJoint, ...]:
    """Every place where two surfaces of an airplane meet, found on its geometry (gh-1637).

    Two surfaces meet where an end station (root or tip) of one lies no farther from the other,
    in the y-z plane, than the finite core AVL would put between them (``gap_per_chord`` times
    the larger of the two chords there) and the two chords overlap in x. A pair can meet in more
    than one way: a fin standing on a tail 0.1 mm beside the centreline has its root inside a
    strip of the tail, and the tail's root 0.1 mm beside the fin's own end station. All of them
    are returned, the closest first; which one joins the two is decided on the mesh
    (:func:`join_components`). A pair without such a meeting whose station lines cross (twin
    fins running through a tail) is returned as one crossing per crossing point. The search reads
    the sections of the document, not a mesh: a mesh interpolates between its stations and would
    see a tail on a fin whose outline is cut out around it (WIESEL), and differently on every
    mesh.

    Args:
        airplane: A geometry with one main wing.
        join_tolerance_m: Two positions closer than this (m) are the same point (canon rule
            ``hinge-line-continuity``).
        gap_per_chord: The largest gap that is still a joint, per metre of the larger chord at
            the joint (canon rule ``avl-surface-joint`` times AVL's core ratio); 0 joins only
            surfaces that touch.

    Returns:
        The meetings, by pair of surfaces in file order and by gap within a pair.

    Raises:
        ValueError: If there is no ``main_wing``.
    """
    layout = _layout(airplane)
    wings = layout.wings()
    joints: list[SurfaceJoint] = []
    for i, a in enumerate(wings):
        for b in wings[i + 1 :]:
            found = [
                *_meetings(a, b, layout, join_tolerance_m, gap_per_chord),
                *_meetings(b, a, layout, join_tolerance_m, gap_per_chord),
            ]
            if not found:
                found = _crossings(a, b, layout, join_tolerance_m, gap_per_chord)
            unique: dict[tuple[str, float, float], SurfaceJoint] = {}
            for joint in sorted(found, key=lambda joint: joint.gap_m):
                key = (
                    joint.first,
                    round(joint.at, MESH_DECIMALS),
                    round(joint.gap_m, MESH_DECIMALS),
                )
                unique.setdefault(key, joint)
            joints.extend(unique.values())
    return tuple(joints)


def joint_stations(joints: Sequence[SurfaceJoint], wing: Wing, strip: float) -> list[float]:
    """The positions along the axis of ``wing`` where end stations of other surfaces meet it.

    A tail that crosses a fin has its root inside a strip of the fin; the tail's centre trailing
    leg then lies in the fin's plane next to the fin's control points, and with the two in one
    component nothing damps it (D520_DEWOITINE: ``C_n,beta`` fell by 14 % where it rises by 12 %
    with a station there). With a station of the fin at the joint the leg runs along a strip edge.
    A crossing makes no station: the surfaces are not joined there (:func:`join_components`).
    Nor does a meeting within ``JOINT_OFFSET_STEPS`` of the uniform strip width ``strip`` (m) of
    an end of the wing: it is joined to the end station, and a station there would only add a
    strip thinner than that (WINDFREAK's tip plate had one of 0.5 mm).
    """
    axis = wing_axis(wing)
    chain = oriented_chain(wing, axis)
    ends = [(p.y if axis == 1 else p.z) for p in (chain[0], chain[-1])]
    return [
        joint.at
        for joint in joints
        if joint.second == wing.name
        and not joint.crossing
        and all(abs(joint.at - end) > JOINT_OFFSET_STEPS * abs(strip) for end in ends)
    ]


def with_breaks(stations: Sequence[float], breaks: Sequence[float], sliver: float) -> list[float]:
    """The stations with the breaks added and every station within ``sliver`` of one dropped."""
    first, last = stations[0], stations[-1]
    inner = sorted({round(b, MESH_DECIMALS) for b in breaks if first < b < last})
    kept = [s for s in stations if s in (first, last) or all(abs(s - b) >= sliver for b in inner)]
    return sorted({*kept, *inner})


def _stations(wing: Wing, axis: int, surfaces: Sequence[MeshSurface]) -> list[float]:
    """The stations of a meshed wing along ``axis``, ascending.

    A mirrored wing is read on its right half: a mesh may carry it once (AVL mirrors it) or as
    two halves. An unmirrored wing keeps its sign: it may lie at y < 0.
    """
    found = {
        round(
            (abs(section.y) if wing.symmetric else section.y) if axis == 1 else section.z,
            MESH_DECIMALS,
        )
        for surface in surfaces
        for section in surface.sections
    }
    return sorted(found)


def _offset(stations: Sequence[float], at: float) -> tuple[float, float]:
    """How far ``at`` is from the nearest station, and the width of the strip it lies in, in m.

    A position at or beyond an end station is on no strip: its offset is 0.
    """
    if not stations[0] < at < stations[-1]:
        return 0.0, 0.0
    near, far = next((lo, hi) for lo, hi in pairwise(stations) if lo <= at <= hi)
    return min(at - near, far - at), far - near


def _mesh_joint(
    joint: SurfaceJoint,
    stations: Sequence[float],
    first_stations: Sequence[float],
    join_tolerance_m: float,
) -> MeshJoint:
    """A meeting as the meshes of the two surfaces see it; not joined yet."""
    offsets = [_offset(stations, joint.at), _offset(first_stations, joint.first_at)]
    on_station = not joint.crossing and all(
        offset <= max(join_tolerance_m, JOINT_OFFSET_STEPS * strip) for offset, strip in offsets
    )
    below = [s for s in stations if s < joint.at - join_tolerance_m]
    above = [s for s in stations if s > joint.at + join_tolerance_m]
    return MeshJoint(
        first=joint.first,
        second=joint.second,
        gap_m=joint.gap_m,
        tolerance_m=joint.tolerance_m,
        on_station=on_station,
        offset_m=max(offset for offset, _ in offsets),
        joined=False,
        crossing=joint.crossing,
        axis=joint.axis,
        at_m=joint.at,
        station_below_m=below[-1] if below else None,
        station_above_m=above[0] if above else None,
    )


def components_like(
    declared: Sequence[MeshSurface], surfaces: Sequence[MeshSurface]
) -> tuple[MeshSurface, ...]:
    """The surfaces with the components of the same surfaces of another mesh (gh-1637).

    The refinement check compares one model on two meshes. Whether a joint is a station depends
    on the mesh (a fin on the wing between two stations of the declared mesh stands on a station
    of the refined one), so the refined mesh takes the grouping the declared mesh was given.

    Raises:
        ValueError: If the two meshes do not list the same surfaces in the same order.
    """
    if [s.name for s in declared] != [s.name for s in surfaces]:
        msg = "the two meshes do not list the same surfaces"
        raise ValueError(msg)
    return tuple(
        surface.model_copy(update={"component": like.component})
        for like, surface in zip(declared, surfaces, strict=True)
    )


def join_components(
    airplane: AirplaneGeometry,
    surfaces: Sequence[MeshSurface],
    join_tolerance_m: float,
    gap_per_chord: float,
) -> tuple[tuple[MeshSurface, ...], tuple[MeshJoint, ...]]:
    """Give joined surfaces one AVL ``COMPONENT`` and every other surface its own (gh-1637).

    AVL applies a finite vortex core to the influence between surfaces of different components
    (``aic.f:96-99``: the larger of the core ratio times the chord and twice the core ratio times
    the strip width) and "this would seriously corrupt the calculation" for a T-tail or a winglet
    (``avl_doc.txt:403-416``). The meetings are those of :func:`surface_joints`. A pair is
    joined if every one of its meetings lies on a station of both surfaces, or within
    ``JOINT_OFFSET_STEPS`` of a strip from one; the closest meeting is its joint then. If one
    does not, an end station of one surface sheds its trailing leg inside a strip of the other:
    the closest such meeting is reported and the two stay apart (:class:`MeshJoint`). A fin or a
    winglet gets a station at a meeting from the mesh (:func:`joint_stations`), the main wing and
    the horizontal tail keep the stations of the wing span.

    The main wing and a horizontal tail never share a component, neither directly nor through a
    fin between them: the joints that do not involve the main wing are made first, and a joint
    with the main wing is made only if no horizontal tail comes with it. Measured on
    HANG_150_CROSS with a dorsal fin over the wing, and with its fin on the wing root carrying a
    T-tail (``C_n,beta``): fin and tail joined 0.0642 / 0.0235, the wing joined too 0.0644 /
    0.0243, wing and fin joined without the tail 0.0338 / 0.0206, all separate 0.0360 / 0.0199.
    The link between fin and tail carries the result; the one to the wing is worth 0.3 % and
    3.4 %, so that one is cut. Surfaces that already share a component (the pieces of a surface
    split at its hinge, the halves of a wing) keep sharing one. The components are numbered from
    1 in the order the groups first appear, so no surface takes AVL's default (its index).

    Args:
        airplane: The geometry the surfaces were meshed from.
        surfaces: The mesh in file order; a surface belongs to the wing it names in ``wing``.
        join_tolerance_m: Two positions closer than this (m) are the same point (canon rule
            ``hinge-line-continuity``).
        gap_per_chord: The largest gap that is still a joint, per metre of the larger chord at
            the joint (:func:`surface_joints`).

    Returns:
        The surfaces with their components set, and one joint per pair of wings that meet (or
        one per crossing point), joined or not.

    Raises:
        ValueError: If there is no ``main_wing``.
    """
    parent = list(range(len(surfaces)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        parent[max(find(i), find(j))] = min(find(i), find(j))

    layout = _layout(airplane)
    by_name = {wing.name: wing for wing in layout.wings()}
    tails = {tail.name for tail in layout.tails}
    first_with: dict[int, int] = {}
    of_wing: dict[str, list[int]] = {}
    for i, surface in enumerate(surfaces):
        if surface.component is not None:
            union(i, first_with.setdefault(surface.component, i))
        if surface.wing is not None:
            of_wing.setdefault(surface.wing, []).append(i)

    def with_a_tail(name: str) -> bool:
        group = find(of_wing[name][0])
        return any(find(i) == group for tail in tails for i in of_wing.get(tail, []))

    chosen: dict[tuple[str, str], list[MeshJoint]] = {}
    for meeting in surface_joints(
        airplane, join_tolerance_m=join_tolerance_m, gap_per_chord=gap_per_chord
    ):
        if meeting.first not in of_wing or meeting.second not in of_wing:
            continue
        stations, first_stations = (
            _stations(by_name[name], axis, [surfaces[i] for i in of_wing[name]])
            for name, axis in ((meeting.second, meeting.axis), (meeting.first, meeting.first_axis))
        )
        found = _mesh_joint(meeting, stations, first_stations, join_tolerance_m)
        pair = (min(found.first, found.second), max(found.first, found.second))
        kept = chosen.setdefault(pair, [])
        if found.crossing or not kept:
            kept.append(found)
        elif kept[0].on_station and not found.on_station:
            kept[0] = found
    joints = [joint for kept in chosen.values() for joint in kept]
    main = layout.main.name
    with_main = [main in (joint.first, joint.second) for joint in joints]
    for main_pass in (False, True):
        for index, joint in enumerate(joints):
            if not joint.on_station or with_main[index] is not main_pass:
                continue
            other = joint.second if joint.first == main else joint.first
            if main_pass and (other in tails or with_a_tail(other)):
                continue
            firsts = of_wing[joint.first]
            for i in (*firsts[1:], *of_wing[joint.second]):
                union(firsts[0], i)
            joints[index] = joint.model_copy(update={"joined": True})
    numbers: dict[int, int] = {}
    joined = tuple(
        surface.model_copy(update={"component": numbers.setdefault(find(i), len(numbers) + 1)})
        for i, surface in enumerate(surfaces)
    )
    return joined, tuple(joints)

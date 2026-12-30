"""The AVL model of the hinge-moment procedure (canon ``control-surface-hinge-moments``, ch. 8.8).

One AVL run per role. Every surface acting in the role is its own AVL control at gain 1 under a short
internal name (``c01``, ``c02``, ...), because AVL's ``HM`` sums all surfaces that share a control
name (``aero.f:411-420``, ``amake.f:545-549``); the key of the surface (``<wing>.<device>[_left|_right]``)
is kept beside the name and the name never leaves this module's caller. Every half of a mirrored wing
is its own explicit ``SURFACE``, without ``YDUPLICATE``: the image of a duplicated surface keeps the
control index, so ``HM`` would sum both sides (``amake.f:812-822``). A left half runs tip to root
like every AVL surface (``avl_doc.txt:615-625``); its hinge vector is the mirror image of the right
half's, so a positive deflection means the same on both sides: trailing edge down on a surface that
spreads in y, the trailing edge towards +y on one that stands up. Every wing of the airplane is
meshed, so that the tail's downwash and the fin's sidewash act on the surface that is read.

A surface is a run of adjacent segments of one wing that carry a device of the same name and role. The
ends of a run are stations; the half is split at its hinge line into a front and an aft surface of
one component (Drela's rule, ``avl_doc.txt:1110-1119``), the aft one carrying the control, so that
the deflected part is whole panels.

A negative hinge position (geometry format version 6, gh-1544) is a section that is all control
surface and turns about an axis ahead of its leading edge. AVL cannot place a hinge ahead of the
leading edge (a negative ``Xhinge`` is a leading-edge flap, ``amake.f:420-427``), so such a station
carries the control with ``Xhinge = 0`` and the hinge vector of the real axis, and the adapter
moves the moment to the real axis with the strip forces (:func:`axis_transfer`). The real axis must
be one straight line (canon rule ``hinge-moment-axis-straight``).
"""

import math
from collections.abc import Callable, Mapping, Sequence
from itertools import pairwise
from operator import itemgetter
from typing import Literal

from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import Airfoil, AirplaneGeometry, Wing
from aero_kernel.graph import AILERON_ROLES, ELEVATOR_ROLES, FLAP_ROLES, RUDDER_ROLES
from aero_kernel.solvers.avl_mesh import (
    FLAP_CONTROL,
    MIN_REST_STRIPS,
    SLIVER_STEPS,
    MeshControl,
    MeshSection,
    MeshSurface,
    SurfaceJoint,
    joint_stations,
    root_station,
    section_at,
    sine_to_tip,
    split_at_hinge_runs,
    surface_joints,
    uniform_stations,
    wing_axis,
    with_breaks,
)
from aero_kernel.solvers.devices import roll_deflection
from aero_kernel.surface_chain import ChainDevice, ChainPoint, oriented_chain
from pydantic import BaseModel, ConfigDict

__all__ = [
    "COMMAND_SIGNS",
    "PITCH_CONTROL",
    "ROLE_CODES",
    "ROLE_DEVICE_ROLES",
    "AxisAtLeadingEdge",
    "HingeControl",
    "HingeMesh",
    "HingeOmission",
    "HingeTransfer",
    "TrimMesh",
    "at_trailing_edge",
    "axis_transfer",
    "hinge_class",
    "hinge_mesh",
    "surface_key",
    "trim_mesh",
]

# The device roles that act in each role of the canon entry ("Roles by function"): a dual-role
# surface is evaluated once per role.
ROLE_DEVICE_ROLES: Mapping[str, frozenset[str]] = {
    "aileron": AILERON_ROLES,
    "elevator": ELEVATOR_ROLES,
    "rudder": RUDDER_ROLES,
    "flap": FLAP_ROLES,
}
# The role codes the canon applications bind (``role`` input of the entry): its own coding.
ROLE_CODES: Mapping[int, str] = {1: "aileron", 2: "elevator", 3: "rudder", 4: "flap"}
# The sign of the control value of a role on the right (or only) half and on the left half, in the
# sense of a positive deflection of that half. Aileron: right trailing edge up for a positive command
# (``aileron-deflection``), the left one down. Elevator and flap: both down. Rudder: yaw to the right
# for a positive command (trailing edge towards +y on a fin; right half down, left half up on a
# V-tail); the canon fixes no sense for the rudder, this is the one of the entry's remark on it.
COMMAND_SIGNS: Mapping[str, tuple[int, int]] = {
    # the one rule of the roll's mapping (``roll_deflection``): the right half goes up, the left down
    "aileron": (round(roll_deflection(1, 1.0)), round(roll_deflection(-1, 1.0))),
    "elevator": (1, 1),
    "rudder": (1, -1),
    "flap": (1, 1),
}
# The one control variable of a trim run that every surface acting as elevator shares, at gain 1 on
# both halves ("the same control variable can be used on more than one surface", avl_doc.txt:737-780).
PITCH_CONTROL = "pitch"
# The hinge vector of a half; zero puts it along the hinge line in the direction the sections run.
_MIRRORED_FIN_HINGE = (0.0, 0.0, -1.0)
# Every surface of the mesh declares its component, so that none takes AVL's default (the surface
# index), which could collide with a declared one.
_FIRST_COMPONENT = 1


class HingeControl(BaseModel):
    """One AVL control of the run: one half of one surface.

    Attributes:
        name: The internal control name written to the file (at most 16 characters).
        key: The surface key ``<wing>.<device>[_left|_right]``.
        sign: The sign of the control value for a positive command of the role.
        device_role: The role of the device in the geometry (``elevon``, ``flap``, ...).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    key: str
    sign: int
    device_role: str


class HingeOmission(BaseModel):
    """A strip of the fixed surface ahead of the hinge that the mesh leaves out (ADR 0020).

    Attributes:
        wing: The wing name.
        side: ``right`` or ``left`` for a mirrored wing, else ``None``.
        axis: ``y`` or ``z``: the coordinate the surface spreads in.
        start: The coordinate of the first station of the strip in m.
        end: The coordinate of the second station in m.
        area_m2: The planform area left out.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    wing: str
    side: str | None
    axis: str
    start: float
    end: float
    area_m2: float


class HingeTransfer(BaseModel):
    """What moves the hinge moment of one control from the strips' leading edges to its real axis.

    Where a station turns about an axis ahead of its leading edge, AVL is given ``Xhinge = 0`` and
    the hinge vector of the real axis, so it reports the moment about the parallel line through
    the strip's leading edge. The moment about the real axis adds, per strip ``j``, the moment of
    the strip's force about that line: ``-arm_j * N_j``, with ``N_j`` the strip's normal force
    (along AVL's strip normal) and ``arm_j = dx_j * (h . s_j)``, ``dx_j`` the distance in x from
    the axis to the strip's leading edge at mid strip, ``h`` the hinge vector, ``s_j`` the unit
    spanwise direction of the strip (its y-z part) (:func:`axis_transfer`).

    Attributes:
        control: The internal control name.
        surface: The index of the written surface in :attr:`HingeMesh.surfaces` (the aft piece).
        arms_m: ``arm_j`` in m for every strip of that surface in file order; 0 where the control
            is absent or its hinge lies on the chord.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    control: str
    surface: int
    arms_m: tuple[float, ...]


class AxisAtLeadingEdge(BaseModel):
    """A control surface whose axis is taken at the leading edge of a section (ADR 0020).

    A hinge at exactly 0 is the leading edge; a document written before geometry format
    version 6 cannot say whether the real axis lies ahead of it, and then the moment is an
    underestimate (gh-1544).

    Attributes:
        wing: The wing name.
        device: The device name.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    wing: str
    device: str


class HingeMesh(BaseModel):
    """The AVL surfaces of a hinge-moment run and the controls they declare.

    Attributes:
        surfaces: The surfaces in file order.
        controls: The controls in the order they are created (not AVL's numbering: use
            :func:`aero_kernel.solvers.avl_writer.control_order`).
        omitted: The strips of the fixed surface ahead of a hinge at 0 that are not meshed.
        transfers: Per control with an axis ahead of the leading edge, the strip arms that move
            its moment to the real axis.
        axis_at_leading_edge: The devices with a hinge at exactly 0 and none ahead of the leading
            edge, once per device (not per half).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    surfaces: tuple[MeshSurface, ...]
    controls: tuple[HingeControl, ...]
    omitted: tuple[HingeOmission, ...] = ()
    transfers: tuple[HingeTransfer, ...] = ()
    axis_at_leading_edge: tuple[AxisAtLeadingEdge, ...] = ()


def axis_transfer(arms_m: Sequence[float], normal_forces_m2: Sequence[float]) -> float:
    """The moment per dynamic pressure that moves a hinge moment to the real axis, in m^3.

    ``-sum(arm_j * N_j)`` (:class:`HingeTransfer`): the moment, about the parallel line through
    each strip's leading edge, of the strip force, whose normal part ``N_j`` (m^2 per ``q``) is
    the only part with an arm. With the force ``F_j = N_j n_j``, ``n_j = x x s_j``, and the leading
    edge ``dx_j`` behind the axis, ``(dx_j x x F_j) . h = -dx_j N_j (h . s_j)``.

    Args:
        arms_m: ``arm_j`` per strip in m.
        normal_forces_m2: ``N_j / q`` per strip in m^2, in the same order.

    Returns:
        The moment to add to the moment about the leading edges, per ``q``, in m^3.

    Raises:
        ValueError: If the two sequences differ in length (a defect of the caller).
    """
    if len(arms_m) != len(normal_forces_m2):
        msg = f"{len(arms_m)} strip arms against {len(normal_forces_m2)} strip forces"
        raise ValueError(msg)
    return -math.fsum(arm * force for arm, force in zip(arms_m, normal_forces_m2, strict=True))


HingeClass = Literal["ahead", "leading_edge", "chord"]


def hinge_class(hinge: float) -> HingeClass:
    """Where a hinge position puts the axis of a section, by ordered comparison with 0.

    ``ahead``: below 0, the axis lies ahead of the leading edge (format version 6, gh-1544);
    ``chord``: above 0, the hinge is on the chord, however close to the leading edge (1e-12 is a
    front piece of 1e-12 chords, as the mesh writes it); ``leading_edge``: neither, the value the
    document wrote as 0, an axis at the leading edge, which a document before version 6 cannot
    tell from one ahead of it.

    Args:
        hinge: The hinge position as a fraction of the chord.

    Returns:
        The class of the position.
    """
    if hinge < 0.0:
        return "ahead"
    if hinge > 0.0:
        return "chord"
    return "leading_edge"


def at_trailing_edge(hinge: float) -> bool:
    """Whether a hinge position is the trailing edge: the control has no chord there (gh-1561).

    Values above 1 are refused before (:func:`_check_device`), so the ordered comparison holds
    exactly the value 1.

    Args:
        hinge: The hinge position as a fraction of the chord.

    Returns:
        ``True`` for 1 (and above).
    """
    return hinge >= 1.0


class _Span(BaseModel):
    """One segment of a run along the surface's spreading coordinate, with its hinge line.

    ``x_start`` / ``x_end`` are the hinge line's x at the two ribs, ahead of the leading edge for
    a negative hinge; ``axis_start`` / ``axis_end`` the same points in space.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    start: float
    end: float
    x_start: float
    x_end: float
    hinges: tuple[float, float]
    axis_start: tuple[float, float, float]
    axis_end: tuple[float, float, float]
    chord: float


class _Run(BaseModel):
    """A surface: adjacent segments of one wing with a device of one name and role."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    role: str
    spans: tuple[_Span, ...]

    def _classes(self) -> set[HingeClass]:
        """The classes of the hinge positions of all ribs of the run."""
        return {hinge_class(h) for span in self.spans for h in span.hinges}

    @property
    def ahead(self) -> bool:
        """Whether a rib of the run turns about an axis ahead of its leading edge."""
        return "ahead" in self._classes()

    @property
    def at_leading_edge(self) -> bool:
        """Whether a rib has the hinge at the leading edge and none lies ahead (ADR 0020 notice)."""
        classes = self._classes()
        return "leading_edge" in classes and "ahead" not in classes

    def axis_points(self) -> list[tuple[float, float, float]]:
        """The axis points of the ribs, in oriented order."""
        return [*(span.axis_start for span in self.spans), self.spans[-1].axis_end]

    @property
    def tapers(self) -> bool:
        """Whether a rib of the run has its hinge at the trailing edge (zero control chord, gh-1561)."""
        return any(at_trailing_edge(h) for span in self.spans for h in span.hinges)

    def ribs(self) -> list[float]:
        """The spreading coordinates of all ribs of the run, in oriented order."""
        return [*(span.start for span in self.spans), self.spans[-1].end]


def surface_key(wing_name: str, device_name: str, side: str | None) -> str:
    """The key of a control surface: ``<wing>.<device>`` and ``_left`` / ``_right`` if mirrored."""
    return f"{wing_name}.{device_name}" + ("" if side is None else f"_{side}")


def _device_name(point: ChainPoint) -> str:
    """The name of the device of the segment that starts at a chain point: name, label or role.

    This is the derivation of the geometry format (``name`` omitted: the label, else the role), which
    the canon entry names for the surface key. The ``device {index}`` of other kernel messages is a
    positional fallback for a device without a role that matters; a surface key must not depend on a
    position, so it is not used here.
    """
    device = point.device
    assert device is not None  # callers pass a point with a device
    return device.name or device.label or device.role


def _along(point: ChainPoint, axis: int) -> float:
    """The spreading coordinate of a chain point."""
    return point.y if axis == 1 else point.z


def _refusal(
    category: ErrorCategory, code: str, message: str, hint: str, wing: Wing, point: ChainPoint
) -> FormulaError:
    """A refusal of a device of the airplane, with the wing and the device in ``detail``."""
    return FormulaError(
        category,
        code,
        message,
        hint,
        detail={"wing": wing.name, "device": _device_name(point)},
        parameter="airplane",
    )


def _check_device(wing: Wing, point: ChainPoint, axis: int) -> tuple[float, float]:
    """The hinge positions of the device at a chain point, after the rules a hinge moment needs.

    Raises:
        FormulaError: As :func:`_runs`.
    """
    device = point.device
    assert device is not None  # callers pass a point with a device
    label = f"the device {_device_name(point)!r} (role {device.role}) of the wing {wing.name!r}"
    if device.hinge_start is None or device.hinge_end is None:
        raise _refusal(
            ErrorCategory.INVALID_INPUT,
            "missing_hinge",
            f"{label} has no hinge position",
            "give rel_chord_root; the tool's default hinge is never used",
            wing,
            point,
        )
    hinges = (device.hinge_start, device.hinge_end)
    if any(h > 1.0 for h in hinges):
        raise _refusal(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "hinge_outside_chord",
            f"the hinge of {label} is at {hinges[0]:g} / {hinges[1]:g} of the chord, beyond the "
            "trailing edge",
            "a hinge position is a fraction of the chord: at most 1 (the trailing edge, a control "
            "that tapers to zero chord at the first or last rib of its device); 0 or a negative "
            "value turns the whole section about an axis at or ahead of its leading edge",
            wing,
            point,
        )
    if axis == 1 and not wing.symmetric:
        raise _refusal(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "hinge_device_on_unmirrored_surface",
            f"{label} sits on an unmirrored wing",
            "a control surface on a surface that spreads sideways is supported on a mirrored one only",
            wing,
            point,
        )
    return hinges


def _runs(
    wing: Wing,
    chain: Sequence[ChainPoint],
    axis: int,
    acts: Callable[[ChainDevice], bool],
) -> list[_Run]:
    """The runs of the chain's segments whose device ``acts`` in the run, in oriented order.

    Raises:
        FormulaError: ``invalid_input`` (``missing_hinge``) for a device without a hinge position;
            ``unsupported_configuration`` (``hinge_outside_chord``) for a hinge beyond the trailing
            edge, (``hinge_device_on_unmirrored_surface``) for a device on an unmirrored
            surface that spreads in y.
    """
    runs: list[_Run] = []
    last: tuple[str, str] | None = None
    for start, end in pairwise(chain):
        device = start.device
        if device is None or not acts(device):
            last = None
            continue
        hinge_start, hinge_end = _check_device(wing, start, axis)
        x_start = start.x + hinge_start * start.chord
        x_end = end.x + hinge_end * end.chord
        span = _Span(
            start=_along(start, axis),
            end=_along(end, axis),
            x_start=x_start,
            x_end=x_end,
            hinges=(hinge_start, hinge_end),
            axis_start=(x_start, start.y, start.z),
            axis_end=(x_end, end.y, end.z),
            chord=max(start.chord, end.chord),
        )
        identity = (_device_name(start), device.role)
        if last == identity:
            runs[-1] = runs[-1].model_copy(update={"spans": (*runs[-1].spans, span)})
        else:
            runs.append(_Run(name=identity[0], role=identity[1], spans=(span,)))
        last = identity
    return runs


def _check_joints(wing: Wing, runs: Sequence[_Run], join_tolerance_m: float) -> None:
    """Refuse a run whose hinge line jumps at a rib: AVL holds one hinge position per section."""
    for run in runs:
        for before, after in pairwise(run.spans):
            if not math.isclose(before.x_end, after.x_start, abs_tol=join_tolerance_m):
                jump = abs(after.x_start - before.x_end)
                raise FormulaError(
                    ErrorCategory.UNSUPPORTED_CONFIGURATION,
                    "hinge_line_discontinuous",
                    f"the device {run.name!r} of the wing {wing.name!r} has a hinge line with a "
                    f"jump of {jump:.3g} m at {before.end:.6g} m, above the join tolerance "
                    f"{join_tolerance_m:g} m (rule hinge-line-continuity)",
                    "AVL holds one hinge position per section: make the hinge line continuous",
                    detail={
                        "wing": wing.name,
                        "device": run.name,
                        "at_m": before.end,
                        "jump_m": jump,
                        "join_tolerance_m": join_tolerance_m,
                    },
                    parameter="airplane",
                )


def _zero_chord_refusal(wing: Wing, run: _Run, message: str, at_m: float | None) -> FormulaError:
    """The refusal of a device whose control chord is zero where a device cannot have none."""
    detail: dict[str, str | float] = {"wing": wing.name, "device": run.name}
    if at_m is not None:
        detail["at_m"] = at_m
    return FormulaError(
        ErrorCategory.UNSUPPORTED_CONFIGURATION,
        "hinge_outside_chord",
        f"the device {run.name!r} of the wing {wing.name!r} {message}",
        "a hinge at 1 (the trailing edge, zero control chord) is allowed at the first or the last "
        "rib of a device only, where the control tapers to a point: split a device that pinches "
        "to zero chord inside into two devices of their own names",
        detail=detail,
        parameter="airplane",
    )


def _check_zero_chord(wing: Wing, runs: Sequence[_Run]) -> None:
    """Refuse a run with zero control chord at every rib or at a rib inside it (gh-1561).

    A hinge at 1 at the first or the last rib of a device is a control that tapers to a point
    there; at an interior rib the control is two surfaces that touch at a point, and with zero
    chord at every rib nothing turns.

    Raises:
        FormulaError: ``unsupported_configuration`` (``hinge_outside_chord``).
    """
    for run in runs:
        if not run.tapers:
            continue
        hinges = [run.spans[0].hinges[0], *(span.hinges[1] for span in run.spans)]
        if all(at_trailing_edge(h) for h in hinges):
            raise _zero_chord_refusal(
                wing, run, "has zero control chord at every rib (hinge 1, the trailing edge)", None
            )
        for before, after in pairwise(run.spans):
            if at_trailing_edge(before.hinges[1]) or at_trailing_edge(after.hinges[0]):
                raise _zero_chord_refusal(
                    wing,
                    run,
                    f"has zero control chord (hinge 1) at the interior rib at {before.end:.6g} m",
                    before.end,
                )


def _distance_to_line(
    point: tuple[float, float, float],
    start: tuple[float, float, float],
    end: tuple[float, float, float],
) -> float:
    """The distance of a point from the straight line through two distinct points, in m.

    The two points are the first and the last axis point of a run, which lie at different
    positions along the oriented chain, so they never coincide.
    """
    line = [e - s for s, e in zip(start, end, strict=True)]
    rel = [p - s for s, p in zip(start, point, strict=True)]
    length = math.hypot(*line)
    cross = (
        rel[1] * line[2] - rel[2] * line[1],
        rel[2] * line[0] - rel[0] * line[2],
        rel[0] * line[1] - rel[1] * line[0],
    )
    return math.hypot(*cross) / length


def _check_axes(wing: Wing, runs: Sequence[_Run], axis_tolerance: float) -> None:
    """Refuse a run with an axis ahead of a leading edge whose axis is not one straight line.

    Args:
        wing: The wing of the runs.
        runs: Its runs.
        axis_tolerance: The canon rule's tolerance as a fraction of the run's largest chord.

    Raises:
        FormulaError: ``unsupported_configuration`` (``hinge_axis_kinked``).
    """
    for run in runs:
        if not run.ahead:
            continue
        points = run.axis_points()
        limit = axis_tolerance * max(span.chord for span in run.spans)
        worst, deviation = max(
            enumerate(_distance_to_line(p, points[0], points[-1]) for p in points),
            key=itemgetter(1),
        )
        if deviation > limit:
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "hinge_axis_kinked",
                f"the device {run.name!r} of the wing {wing.name!r} turns about an axis ahead of "
                f"a leading edge, and its hinge points do not lie on one straight line: the rib "
                f"{worst} of the device is {deviation:.3g} m off it",
                "a control surface turns about one straight axis: give hinge positions that lie "
                "on one line through all ribs of the device, or split it into devices of their "
                "own names",
                detail={
                    "wing": wing.name,
                    "device": run.name,
                    "rib": worst,
                    "deviation_m": deviation,
                    "tolerance_m": limit,
                },
                parameter="airplane",
            )


def _ends(runs: Sequence[_Run]) -> list[float]:
    """The stations that must exist: the two ends of every run, every rib of a tapering one.

    A run that tapers to zero control chord at an end declares its control on stations with a
    chord only if its ribs are stations: between two ends at the trailing edge no station would
    otherwise carry a control chord (gh-1561).
    """
    return [
        end
        for run in runs
        for end in (run.ribs() if run.tapers else (run.spans[0].start, run.spans[-1].end))
    ]


def _control_for(
    at: float,
    run: _Run,
    section: MeshSection,
    control: tuple[str, tuple[float, float, float]],
    join_tolerance_m: float,
) -> tuple[MeshControl, float] | None:
    """The control of a run at a station, if the station lies on the run (ends inclusive).

    Returns:
        The control and the distance in m by which the axis lies ahead of the station's leading
        edge (0 where the hinge is on the chord). Ahead of the leading edge the control has its
        hinge at 0: AVL cannot place it there (a negative ``Xhinge`` is a leading-edge flap).
    """
    name, hinge_vector = control
    for span in run.spans:
        if span.start - join_tolerance_m <= at <= span.end + join_tolerance_m:
            fraction = min(max((at - span.start) / (span.end - span.start), 0.0), 1.0)
            x_line = span.x_start + fraction * (span.x_end - span.x_start)
            ahead = max(section.x - x_line, 0.0)
            # a hinge line closer to the trailing edge than the canon's join tolerance meets it
            # (rule hinge-line-continuity): the station's rounding never leaves a sliver of chord
            on_edge = section.x + section.chord - x_line <= join_tolerance_m
            return (
                MeshControl(
                    gain=1.0,
                    x_hinge=1.0 if on_edge else max((x_line - section.x) / section.chord, 0.0),
                    name=name,
                    sgn_dup=1,
                    hinge_vector=hinge_vector,
                ),
                ahead,
            )
    return None


class _Half(BaseModel):
    """One written half of a wing: its controls by run index."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    suffix: str | None
    names: tuple[str, ...]
    hinge_vector: tuple[float, float, float]
    mirrored: bool


def _mirrored(section: MeshSection) -> MeshSection:
    """The section of the other side of the plane y = 0."""
    return section.model_copy(update={"y": -section.y})


def _axis_vector(run: _Run, half: _Half, axis: int) -> tuple[float, float, float]:
    """The hinge vector of a run on a half: the half's own, or the real axis if it lies ahead.

    The real axis runs from the first to the last axis point in the order the half is written,
    the sense AVL's default vector takes along a hinge line (``amake.f:436-446``); on the image of
    a mirrored fin, whose vector is reversed (:data:`_MIRRORED_FIN_HINGE`), it is reversed too.
    """
    if not run.ahead:
        return half.hinge_vector
    first, *_, last = run.axis_points()
    if half.mirrored:
        first, last = (first[0], -first[1], first[2]), (last[0], -last[1], last[2])
        if axis == 1:
            first, last = last, first  # the image of a wing is written tip to root
    direction = [e - s for s, e in zip(first, last, strict=True)]
    if half.hinge_vector == _MIRRORED_FIN_HINGE:
        direction = [-c for c in direction]
    length = math.hypot(*direction)
    return (direction[0] / length, direction[1] / length, direction[2] / length)


def _half_surface(
    wing: Wing,
    half: _Half,
    sections: Sequence[MeshSection],
    runs: Sequence[_Run],
    axis: int,
    join_tolerance_m: float,
) -> tuple[MeshSurface, list[dict[str, float]]]:
    """One half as a surface, controls on the stations of its runs; the left half runs tip to root.

    Returns:
        The surface and, per station in written order, the distance by which the axis of each of
        its controls lies ahead of the leading edge (by control name).
    """
    stations: list[MeshSection] = []
    aheads: list[dict[str, float]] = []
    vectors = [_axis_vector(run, half, axis) for run in runs]
    for section in sections:
        at = section.y if axis == 1 else section.z
        found = [
            c
            for run, name, vector in zip(runs, half.names, vectors, strict=True)
            if (c := _control_for(at, run, section, (name, vector), join_tolerance_m)) is not None
        ]
        stations.append(section.model_copy(update={"others": tuple(c for c, _ in found)}))
        aheads.append({c.name: ahead for c, ahead in found})
    if half.mirrored:
        image = [_mirrored(s) for s in stations]
        stations = image[::-1] if axis == 1 else image
        aheads = aheads[::-1] if axis == 1 else aheads
    surface = MeshSurface(
        name=wing.name if half.suffix is None else f"{wing.name} {half.suffix}",
        symmetric=False,
        sections=tuple(stations),
        wing=wing.name,
    )
    return surface, aheads


def _transfers(
    aft: MeshSurface, index: int, aheads: Sequence[dict[str, float]]
) -> list[HingeTransfer]:
    """The strip arms of every control on the aft piece whose axis lies ahead somewhere.

    A strip carries a control only if both its stations declare it (``amake.f:397-399``). Its arm
    is the mean of the two stations' distances (the axis and the written leading edge are straight
    between two stations) times ``h . s`` of the strip.
    """
    names = sorted({name for ahead in aheads for name, d in ahead.items() if d > 0.0})
    found: list[HingeTransfer] = []
    for name in names:
        arms: list[float] = []
        for (a, b), (da, db) in zip(pairwise(aft.sections), pairwise(aheads), strict=True):
            vector = next((c.hinge_vector for c in a.others if c.name == name), None)
            if vector is None or name not in db:
                arms.append(0.0)
                continue
            dy, dz = b.y - a.y, b.z - a.z
            spanwise = (vector[1] * dy + vector[2] * dz) / math.hypot(dy, dz)
            arms.append(0.5 * (da[name] + db[name]) * spanwise)
        found.append(HingeTransfer(control=name, surface=index, arms_m=tuple(arms)))
    return found


def _main_stations(
    wing: Wing, chain: Sequence[ChainPoint], n_wing: int, breaks: Sequence[float]
) -> list[float]:
    """The stations of the main wing: sine-to-tip with the breaks exact if driven, else uniform."""
    start, end = root_station(wing, chain), chain[-1].y
    return (
        sine_to_tip(start, end, n_wing, breaks) if breaks else uniform_stations(start, end, n_wing)
    )


def _tail_stations(
    wing: Wing,
    chain: Sequence[ChainPoint],
    main_stations: Sequence[float],
    step: float,
    breaks: Sequence[float],
) -> list[float]:
    """The stations of a horizontal tail: the main wing's inside its span, and its own breaks."""
    root, tip = root_station(wing, chain), chain[-1].y
    inside = [y for y in main_stations if root < y < tip - SLIVER_STEPS * abs(step)]
    return with_breaks([root, *inside, tip], breaks, SLIVER_STEPS * abs(step))


def _rest_stations(
    wing: Wing,
    chain: Sequence[ChainPoint],
    step: float,
    breaks: Sequence[float],
    meetings: Sequence[SurfaceJoint],
) -> list[float]:
    """The stations of any other surface (a fin).

    Uniform, at least ``MIN_REST_STRIPS`` strips and never wider than the main wing's strip width,
    and its own breaks (gh-1538): the ends of its devices and the joints with other surfaces
    (gh-1637).
    """
    axis = wing_axis(wing)
    start, end = _along(chain[0], axis), _along(chain[-1], axis)
    count = max(MIN_REST_STRIPS, round(abs(end - start) / abs(step)))
    stations = uniform_stations(start, end, count)
    joints = joint_stations(meetings, wing, (end - start) / count)
    return with_breaks(stations, [*breaks, *joints], SLIVER_STEPS * abs(step))


def _halves(
    wing: Wing,
    signs: tuple[int, int],
    runs: Sequence[_Run],
    axis: int,
    controls: list[HingeControl],
    keys: set[str],
) -> list[_Half]:
    """The halves a wing is written as, creating the controls of its runs (right half first).

    Raises:
        FormulaError: ``invalid_input`` (``duplicate_surface_key``) if a surface key repeats.
    """
    sides: list[str | None] = ["right", "left"] if wing.symmetric else [None]
    halves: list[_Half] = []
    for index, side in enumerate(sides):
        names: list[str] = []
        for run in runs:
            key = surface_key(wing.name, run.name, side)
            if key in keys:
                raise FormulaError(
                    ErrorCategory.INVALID_INPUT,
                    "duplicate_surface_key",
                    f"two control surfaces have the key {key!r}",
                    "give the devices of one wing different names",
                    detail={"key": key},
                    parameter="airplane",
                )
            keys.add(key)
            name = f"c{len(controls) + 1:02d}"
            names.append(name)
            controls.append(
                HingeControl(name=name, key=key, sign=signs[index], device_role=run.role)
            )
        halves.append(
            _Half(
                suffix=side,
                names=tuple(names),
                hinge_vector=_MIRRORED_FIN_HINGE if (index == 1 and axis == 2) else (0.0, 0.0, 0.0),
                mirrored=index == 1,
            )
        )
    return halves


def hinge_mesh(
    airplane: AirplaneGeometry,
    role: str,
    n_wing: int,
    airfoil_index: Callable[[Airfoil], int],
    *,
    join_tolerance_m: float,
    joint_gap_per_chord: float,
    axis_tolerance: float,
    split_n_chord: tuple[int, int],
) -> HingeMesh:
    """The mesh of one hinge-moment run: every wing, every half explicit, every role surface a control.

    Args:
        airplane: A geometry with one main wing and its devices at rest.
        role: ``aileron``, ``elevator``, ``rudder`` or ``flap``.
        n_wing: Strips over the main wing's half span.
        airfoil_index: Numbers an airfoil for the adapter's coordinate files.
        join_tolerance_m: Two positions closer than this (m) are the same rib (canon rule
            ``hinge-line-continuity``).
        joint_gap_per_chord: The largest gap between two surfaces that is still a joint, per
            metre of the larger chord there; a fin or winglet gets a station where another
            surface meets it (:func:`aero_kernel.solvers.avl_mesh.surface_joints`).
        axis_tolerance: The largest distance of an axis point from the straight axis of a run
            with an axis ahead of a leading edge, as a fraction of the run's largest chord
            (canon rule ``hinge-moment-axis-straight``).
        split_n_chord: Chordwise vortices of the front and the aft surface of a split half.

    Returns:
        The surfaces and their controls; the controls are empty if no device acts in the role.

    Raises:
        ValueError: If there is no ``main_wing`` or the role is unknown.
        FormulaError: ``invalid_input`` (``missing_hinge``, ``duplicate_surface_key``);
            ``unsupported_configuration`` (``hinge_outside_chord``,
            ``hinge_device_on_unmirrored_surface``, ``hinge_line_discontinuous``,
            ``hinge_axis_kinked``); see :func:`_runs`, :func:`_check_joints`,
            :func:`_check_zero_chord`, :func:`_check_axes` and :func:`_halves`. The mesh of a role that no
            segment carries is empty; the adapter refuses it (``no_control_in_role``).
    """
    roles = ROLE_DEVICE_ROLES[role]
    return _mesh(
        airplane,
        lambda device: device.role in roles,
        COMMAND_SIGNS[role],
        n_wing,
        airfoil_index,
        join_tolerance_m=join_tolerance_m,
        joint_gap_per_chord=joint_gap_per_chord,
        axis_tolerance=axis_tolerance,
        split_n_chord=split_n_chord,
    )


def _mesh(
    airplane: AirplaneGeometry,
    acts: Callable[[ChainDevice], bool],
    signs: tuple[int, int],
    n_wing: int,
    airfoil_index: Callable[[Airfoil], int],
    *,
    join_tolerance_m: float,
    joint_gap_per_chord: float,
    axis_tolerance: float,
    split_n_chord: tuple[int, int],
) -> HingeMesh:
    """Every wing as explicit halves, every surface whose device ``acts`` its own control.

    The mesh of :func:`hinge_mesh` and of :func:`trim_mesh`; ``signs`` are the signs of the control
    value on the right (or only) and on the left half.

    Raises:
        ValueError: If there is no ``main_wing``.
        FormulaError: As :func:`hinge_mesh`.
    """
    wings = list((airplane.wings or {}).values())
    mains = [w for w in wings if w.surface_type == "main_wing"]
    if not mains:
        msg = "the hinge-moment mesh needs a main_wing"
        raise ValueError(msg)
    main = mains[0]
    tails = [w for w in wings if w.surface_type == "horizontal_tail"]
    others = sorted((w for w in wings if w is not main and w not in tails), key=lambda w: w.name)
    main_chain = oriented_chain(main, 1)
    step = (main_chain[-1].y - root_station(main, main_chain)) / n_wing
    surfaces: list[MeshSurface] = []
    controls: list[HingeControl] = []
    omissions: list[HingeOmission] = []
    transfers: list[HingeTransfer] = []
    at_leading_edge: list[AxisAtLeadingEdge] = []
    keys: set[str] = set()
    main_stations: list[float] = []
    joints = surface_joints(
        airplane, join_tolerance_m=join_tolerance_m, gap_per_chord=joint_gap_per_chord
    )
    for component, wing in enumerate([main, *tails, *others], start=_FIRST_COMPONENT):
        axis = 1 if (wing is main or wing in tails) else wing_axis(wing)
        chain = main_chain if wing is main else oriented_chain(wing, axis)
        runs = _runs(wing, chain, axis, acts)
        _check_joints(wing, runs, join_tolerance_m)
        _check_zero_chord(wing, runs)
        _check_axes(wing, runs, axis_tolerance)
        at_leading_edge += [
            AxisAtLeadingEdge(wing=wing.name, device=run.name)
            for run in runs
            if run.at_leading_edge
        ]
        if wing is main:
            main_stations = _main_stations(wing, chain, n_wing, _ends(runs))
            stations = main_stations
        elif wing in tails:
            stations = _tail_stations(wing, chain, main_stations, step, _ends(runs))
        else:
            stations = _rest_stations(wing, chain, step, _ends(runs), joints)
        sections = [section_at(chain, axis, at, airfoil_index) for at in stations]
        for half in _halves(wing, signs, runs, axis, controls, keys):
            piece, aheads = _half_surface(wing, half, sections, runs, axis, join_tolerance_m)
            pieces, lost = split_at_hinge_runs(piece, split_n_chord) if runs else ((piece,), ())
            surfaces += [p.model_copy(update={"component": component}) for p in pieces]
            if runs:  # the aft piece is the last one (split_at_hinge_runs)
                transfers += _transfers(pieces[-1], len(surfaces) - 1, aheads)
            index = 0 if axis == 1 else 1  # y or z of a station
            omissions += [
                HingeOmission(
                    wing=wing.name,
                    side=half.suffix,
                    axis="y" if axis == 1 else "z",
                    start=strip.start[index],
                    end=strip.end[index],
                    area_m2=strip.area_m2,
                )
                for strip in lost
            ]
    return HingeMesh(
        surfaces=tuple(surfaces),
        controls=tuple(controls),
        omitted=tuple(omissions),
        transfers=tuple(transfers),
        axis_at_leading_edge=tuple(at_leading_edge),
    )


class TrimMesh(BaseModel):
    """The AVL surfaces of a trim run (canon ``elevator-trim``).

    Attributes:
        surfaces: The surfaces in file order; the surfaces acting as elevator declare
            :data:`PITCH_CONTROL`, the deflected flaps of the configuration
            :data:`aero_kernel.solvers.avl_mesh.FLAP_CONTROL`, both at gain 1.
        pitch: Whether a surface declares the pitch control.
        omitted: The strips of the fixed surface ahead of a hinge at 0 that are not meshed.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    surfaces: tuple[MeshSurface, ...]
    pitch: bool
    omitted: tuple[HingeOmission, ...] = ()


def trim_mesh(
    airplane: AirplaneGeometry,
    n_wing: int,
    airfoil_index: Callable[[Airfoil], int],
    *,
    join_tolerance_m: float,
    joint_gap_per_chord: float,
    axis_tolerance: float,
    split_n_chord: tuple[int, int],
) -> TrimMesh:
    """The mesh of one trim run: the hinge-moment mesh with one shared pitch control.

    Every surface acting as elevator (``elevator``, ``elevon``, ``ruddervator``, ``stabilator``)
    declares the one control :data:`PITCH_CONTROL` at gain +1 on both halves: the halves are
    explicit surfaces whose hinge vectors make a positive deflection the trailing edge down on
    each (module docstring), so one variable is the symmetric deflection. A flap off its rest
    position (``flap``, ``flaperon``) declares the flap control, to be held at its deflection; a
    flap at rest and every other device is a fixed surface.

    Args:
        airplane: A geometry with one main wing; flaps as configured, every other device at rest.
        n_wing: Strips over the main wing's half span.
        airfoil_index: Numbers an airfoil for the adapter's coordinate files.
        join_tolerance_m: As :func:`hinge_mesh`.
        joint_gap_per_chord: As :func:`hinge_mesh`.
        axis_tolerance: As :func:`hinge_mesh`.
        split_n_chord: As :func:`hinge_mesh`.

    Returns:
        The surfaces, and whether any of them carries the pitch control.

    Raises:
        ValueError: If there is no ``main_wing``.
        FormulaError: As :func:`hinge_mesh`.
    """

    def acts(device: ChainDevice) -> bool:
        return device.role in ELEVATOR_ROLES or (
            device.role in FLAP_ROLES and bool(device.deflection_deg)
        )

    mesh = _mesh(
        airplane,
        acts,
        COMMAND_SIGNS["elevator"],
        n_wing,
        airfoil_index,
        join_tolerance_m=join_tolerance_m,
        joint_gap_per_chord=joint_gap_per_chord,
        axis_tolerance=axis_tolerance,
        split_n_chord=split_n_chord,
    )
    shared = {
        control.name: PITCH_CONTROL if control.device_role in ELEVATOR_ROLES else FLAP_CONTROL
        for control in mesh.controls
    }
    surfaces = tuple(
        surface.model_copy(
            update={
                "sections": tuple(
                    section.model_copy(
                        update={
                            "others": tuple(
                                control.model_copy(update={"name": shared[control.name]})
                                for control in section.others
                            )
                        }
                    )
                    for section in surface.sections
                )
            }
        )
        for surface in mesh.surfaces
    )
    return TrimMesh(
        surfaces=surfaces,
        pitch=PITCH_CONTROL in shared.values(),
        omitted=mesh.omitted,
    )

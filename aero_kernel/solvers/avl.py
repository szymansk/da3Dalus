"""The AVL adapter: the neutral point and the steady roll of an airplane (ARCHITECTURE ch. 8.8).

One run of AVL at a lift coefficient on the aligned mesh of :mod:`aero_kernel.solvers.avl_mesh`, and a
second on a mesh refined by a fixed factor as the validity check: the adapter reports the declared
mesh's value and declares the disagreement as a ``warning`` (tool validity belongs to the
adapter). It adds no regime warning of its own: those come with the minimum-drag speed and are
inherited (#1203, M2). The steady roll drives the devices acting as aileron on the same mesh with
their ends as stations, about the airplane's own reference point, with the flaps of the
configuration held at their deflection (a symmetric control).
"""

import asyncio
import logging
import math
import time
from collections.abc import Mapping
from typing import ClassVar

from aero_kernel.config import config
from aero_kernel.errors import ErrorCategory, FormulaError, ToolRunTimeoutError
from aero_kernel.geometry import Airfoil, AirplaneGeometry, InlineAirfoil
from aero_kernel.geometry_properties import MainWingProperties
from aero_kernel.rules import Rules
from aero_kernel.runtime import SolverRuntime, WorkerDiagnostics, WorkerOutcome
from aero_kernel.schema import KernelWarning
from aero_kernel.solvers.air import AirState
from aero_kernel.solvers.asb_airplane import (
    load_aerosandbox,
    main_wing_properties,
    surface_sections,
)
from aero_kernel.solvers.avl_body import MeshBody, body_file_text, mesh_bodies
from aero_kernel.solvers.avl_contour import repanel
from aero_kernel.solvers.avl_hinge import (
    PITCH_CONTROL,
    AxisAtLeadingEdge,
    HingeMesh,
    HingeOmission,
    axis_transfer,
    hinge_mesh,
    trim_mesh,
)
from aero_kernel.solvers.avl_mesh import (
    JOINT_OFFSET_STEPS,
    MESH_DECIMALS,
    MIN_REST_STRIPS,
    ROLL_CONTROL,
    SLIVER_STEPS,
    MeshJoint,
    MeshSurface,
    components_like,
    join_components,
    mesh_surfaces,
    split_at_hinge,
)
from aero_kernel.solvers.avl_writer import (
    BODY_NODES,
    BODY_SPACING,
    CHORD_SPACING,
    GEOMETRY_FILE,
    HINGE_STRIPS_FILE,
    LOADS_FILES,
    AvlOutput,
    LoadsOutput,
    RollOutput,
    TrimOutput,
    airfoil_file,
    airfoil_file_name,
    avl_commands,
    avl_geometry,
    avl_hinge_commands,
    avl_lateral_commands,
    avl_loads_commands,
    avl_roll_commands,
    avl_trim_commands,
    body_file_name,
    control_order,
    parse_avl_output,
    parse_flap_echo,
    parse_hinge_output,
    parse_lateral_output,
    parse_loads_output,
    parse_roll_output,
    parse_strip_normal_forces,
    parse_trim_output,
)
from aero_kernel.solvers.base import SolverAdapter
from aero_kernel.solvers.devices import (
    FlapSegment,
    flap_segments,
    refuse_deflected_devices,
    roll_segments,
)
from aero_kernel.solvers.regime import RegimeBands, regime_by_surface
from pydantic import BaseModel, ConfigDict, JsonValue

logger = logging.getLogger(__name__)

__all__ = [
    "AvlAdapter",
    "AvlHinge",
    "AvlLateral",
    "AvlLoads",
    "AvlNeutralPoint",
    "AvlRoll",
    "AvlTrim",
    "Contour",
]

# Mesh and vortex core, from the BRYAN mesh study (scripts/sim_export/crrcsim/AVL_CONVERGENCE.md):
# aligned strips 10 chordwise / 24 spanwise converge to 0.3 % MAC against the next finer level;
# the core ratio 0.25 is AVL's default, set explicitly because it moves the neutral point by
# about 2.3 % MAC at 0.5.
N_CHORD = 10
N_SPAN = 24
CORE_RATIO = 0.25
# A steady roll splits the controlled wing at the hinge into a front and an aft surface (Drela's rule 3,
# avl_doc.txt:1110-1117): the discretisation error of the control derivative at the hinge falls like
# 1/N_chord otherwise (BRYAN and JAGUAR: 4.5 % and 7.5 % between the declared and the refined mesh), and
# aligning the hinge with a panel edge does not cure it. Chordwise vortices of the front and the aft piece.
SPLIT_N_CHORD = (12, 8)
# AVL's chordwise limit per surface (KCMAX, amake.f:55): above it AVL prints "MAKESURF: Array overflow"
# and returns zero without an error.
AVL_MAX_CHORD_VORTICES = 50
# AVL's fixed arrays (AVL.INC:22-24): strips including the mirror images (NSMAX), vortices (NVMAX) and
# surfaces including the mirror images (NFMAX). Above them AVL stops with a message and no result, or
# worse, goes on with a corrupted lattice, so the adapter counts before it writes.
AVL_MAX_STRIPS = 500
AVL_MAX_VORTICES = 6000
AVL_MAX_SURFACES = 100
# The check run uses this factor on both counts. 40/96 overflows AVL's vortex array on BRYAN.
REFINE_FACTOR = 2
# Every airfoil is repanelled to this many points per side (cosine spaced), whatever it had: AVL stops
# at 399 contour points in total (its IBX limit; AeroSandbox's NACA 4-digit contour has 399 and a
# fine inline contour more), and a repanelling done only when a contour is too large would be an
# undeclared conditional substitution (ADR 0020). 80 per side give 159 points; BRYAN's own contours
# have 162. The same contour gives the thickness for CLAF.
AIRFOIL_POINTS_PER_SIDE = 80
# AVL's CLAF rule (avl_doc.txt): the lift-curve-slope factor 1 + 0.77 t/c.
CLAF_PER_THICKNESS = 0.77
# The longest one AVL run may take. The measured refined 20/48 run of BRYAN and JAGUAR takes 15 s and
# the 20/96 run 45 s; AVL can also spin forever on a geometry it cannot solve (a chain it reads tip
# first), so a run is never waited for longer than this. Expiry is a `timeout` error and the process
# group is killed (run_process).
AVL_MAX_RUN_S = 120.0
# AVL 3.40 prints the first on an overflow of its vortex arrays; on a mesh so fine that the influence
# matrix no longer fits LAPACK's integers it exits 0 with the second (BRYAN at 20/96).
# the log line of a run whose output was not understood
_FAILED_RUN_LOG = "%s; stdout tail: %s"
# What AVL prints when the Newton iteration of a run case does not converge (aoper.f, EXEC).
_TRIM_FAILED = "Trim convergence failed"
_OVERFLOW = (
    "Vortex array overflow",
    "Strip array overflow",
    "Surface array overflow",
    "DGETRF parameter number",
)


class AvlNeutralPoint(BaseModel):
    """The neutral point AVL found, and the caveats of the run.

    Attributes:
        x_np: x of the neutral point in m, in the geometry frame (aft positive).
        warnings: Tool validity warnings (mesh convergence), without origin.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    x_np: float
    warnings: tuple[KernelWarning, ...] = ()


class AvlRoll(BaseModel):
    """The steady roll AVL found, and the caveats of the run.

    Attributes:
        p_hat: ``p'b/2V`` in stability axes, positive for a roll to the right.
        warnings: Tool validity warnings (range, mesh convergence), without origin.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    p_hat: float
    warnings: tuple[KernelWarning, ...] = ()


class AvlLoads(BaseModel):
    """The spanwise loads of the right half of the main wing at one lift coefficient, per ``q``.

    Normalised by the dynamic pressure so the caller scales them to its operating point.

    Attributes:
        y_strip: The strip positions in m from the centreline, root to tip.
        c_cl: ``c * c_cl`` per strip in m (normal force per unit span divided by ``q``).
        y_station: ``Y`` in m of the shear and bending rows: the root, every strip, the tip.
        shear: ``Vz / q`` in m^2 per row.
        moment: ``Mx / q`` in m^3 per row; the first row is about the surface root, not the centreline.
        warnings: Tool validity warnings, without origin.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    y_strip: tuple[float, ...]
    c_cl: tuple[float, ...]
    y_station: tuple[float, ...]
    shear: tuple[float, ...]
    moment: tuple[float, ...]
    warnings: tuple[KernelWarning, ...] = ()


class AvlLateral(BaseModel):
    """The lateral-directional stability-axis derivatives AVL found, and the caveats of the run.

    The sideslip derivatives are per radian, the rate derivatives per ``p'b/2V`` and ``r'b/2V``;
    the moment reference is the point the run was given.

    Attributes:
        c_l_beta: ``C_l,beta``.
        c_n_beta: ``C_n,beta``.
        c_l_p: ``C_l,p``.
        c_n_p: ``C_n,p``.
        c_l_r: ``C_l,r``.
        c_n_r: ``C_n,r``.
        warnings: The caveats of the run (the bodies' substitution), without origin.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    c_l_beta: float
    c_n_beta: float
    c_l_p: float
    c_n_p: float
    c_l_r: float
    c_n_r: float
    warnings: tuple[KernelWarning, ...] = ()


class AvlHinge(BaseModel):
    """The hinge moments AVL found for one role, and the caveats of the run.

    Attributes:
        moments: The hinge moment in N*m per surface key ``<wing>.<device>[_left|_right]``, positive
            in the sense of a positive deflection of that surface.
        warnings: The regime warnings of the run (Reynolds and Mach), without origin.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    moments: dict[str, float]
    warnings: tuple[KernelWarning, ...] = ()


class AvlTrim(BaseModel):
    """The trimmed pitch control AVL found, the state it started from, and the caveats of the run.

    The derivatives are those of the state with the pitch control at rest at the same lift
    coefficient, in AVL's stability axes about the moment reference of the run: per radian of
    angle of attack, per degree of the pitch control.

    Attributes:
        delta_deg: The deflection of the pitch control at ``C_m = 0`` in degrees, trailing edge
            down positive on both halves (a nose-up trim is negative).
        alpha_deg: The angle of attack of the trimmed state in degrees.
        cm_rest: ``C_m`` with the pitch control at rest.
        cl_alpha: ``C_L,alpha``.
        cm_alpha: ``C_m,alpha``.
        cl_delta: ``C_L,delta``.
        cm_delta: ``C_m,delta``.
        warnings: The caveats of the run (flaps, omitted strips), without origin.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    delta_deg: float
    alpha_deg: float
    cm_rest: float
    cl_alpha: float
    cm_alpha: float
    cl_delta: float
    cm_delta: float
    warnings: tuple[KernelWarning, ...] = ()


class Contour(BaseModel):
    """An airfoil as AVL needs it.

    Attributes:
        coordinates: Selig order, chord 1, x in [0, 1].
        claf: ``CLAF = 1 + 0.77 t/c`` with the thickness from AeroSandbox.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    coordinates: tuple[tuple[float, float], ...]
    claf: float


def contour_worker(airfoils: tuple[Airfoil, ...]) -> WorkerOutcome[tuple[Contour, ...]]:
    """Resolve airfoils to unit-chord contours and their ``CLAF`` in a pool worker.

    Args:
        airfoils: Designations or inline coordinates.

    Returns:
        One :class:`Contour` per airfoil, in order.
    """
    started = time.perf_counter()
    import numpy as np

    asb = load_aerosandbox()  # heavy import, kept off the loop (ch. 8.10)

    contours: list[Contour] = []
    for airfoil in airfoils:
        if isinstance(airfoil, InlineAirfoil):
            raw = np.array(airfoil.coordinates, dtype=float)
        else:
            raw = np.asarray(asb.Airfoil(name=airfoil).coordinates, dtype=float)
        unit = np.array(repanel([(float(x), float(y)) for x, y in raw], AIRFOIL_POINTS_PER_SIDE))
        thickness = float(asb.Airfoil(name="contour", coordinates=unit).max_thickness())
        contours.append(
            Contour(
                coordinates=tuple((float(x), float(y)) for x, y in unit),
                claf=1.0 + CLAF_PER_THICKNESS * thickness,
            )
        )
    diagnostics = WorkerDiagnostics(duration_s=time.perf_counter() - started)
    return WorkerOutcome(value=tuple(contours), diagnostics=diagnostics)


_ORIGIN = (0.0, 0.0, 0.0)


def _unchecked_warning(what: str, n_chord: int, n_span: int, reason: str) -> KernelWarning:
    """The refinement could not be run: the solver refused or did not solve the refined mesh.

    Args:
        what: The checked quantity, for the message.
        n_chord: Chordwise count of the refined mesh.
        n_span: Spanwise count of the refined mesh.
        reason: The error code of the refined run: ``avl_array_limit`` (beyond the solver's fixed
            arrays) or ``avl_roll_branch_inconsistent`` (the lattice left the linear branch).
    """
    cause = (
        "is beyond the solver's array limit"
        if reason == "avl_array_limit"
        else "gave no consistent solution"
    )
    return KernelWarning.of(
        "avl_refinement_unchecked",
        f"The refined mesh {cause}, so the convergence of the {what} could not be checked.",
        detail={"n_chord": n_chord, "n_span": n_span, "reason": reason},
    )


def _joint_warnings(joints: tuple[MeshJoint, ...], join_tolerance_m: float) -> list[KernelWarning]:
    """The declarations of the joints of a run (ADR 0020, gh-1637).

    A joint across a gap is declared with the gap (``avl_joint_gap_bridged``): the two surfaces
    share one component although the document leaves a gap between them; the geometry is written as
    stored. A meeting between two stations of the surface met, and a crossing away from the ends
    of both surfaces, is declared too (``avl_joint_off_station``), and so is a joint that is not
    made because it would put the main wing and a horizontal tail into one component
    (``avl_joint_kept_apart``): the two keep their own components and AVL's finite core damps
    their interaction. Every declaration says where the joint is and between which stations of
    the surface met.
    """
    warnings: list[KernelWarning] = []
    for j in joints:
        if j.joined and max(j.gap_m, j.offset_m) <= join_tolerance_m:
            continue
        detail: dict[str, JsonValue] = {
            "first": j.first,
            "second": j.second,
            "gap_m": j.gap_m,
            "tolerance_m": j.tolerance_m,
            "offset_m": j.offset_m,
            "axis": "y" if j.axis == 1 else "z",
            "at_m": j.at_m,
            "station_below_m": j.station_below_m,
            "station_above_m": j.station_above_m,
            "crossing": j.crossing,
        }
        where = f"at {detail['axis']} = {j.at_m:.4g} m of {j.second!r}"
        if j.joined:
            warnings.append(
                KernelWarning.of(
                    "avl_joint_gap_bridged",
                    f"the surface {j.first!r} ends {j.gap_m:.4g} m from the surface {j.second!r} "
                    f"({where}) and {j.offset_m:.4g} m beside the nearest station; the gap is "
                    "smaller than the vortex core AVL puts between two components there "
                    f"({j.tolerance_m:.4g} m) and the offset no more than {JOINT_OFFSET_STEPS:g} of "
                    "a strip, so the two are computed as one component, without that core. The "
                    "geometry is unchanged: gap and offset are in the lattice",
                    detail=detail,
                )
            )
        elif j.on_station:
            warnings.append(
                KernelWarning.of(
                    "avl_joint_kept_apart",
                    f"the surface {j.first!r} meets the surface {j.second!r} ({where}), but "
                    "joining them would put the main wing and a horizontal tail into one "
                    "component, so the two are computed as separate components: AVL's finite "
                    "vortex core then damps their influence on each other",
                    detail=detail,
                )
            )
        else:
            how = "crosses" if j.crossing else "meets"
            between = (
                f"between its stations at {j.station_below_m:.4g} m and {j.station_above_m:.4g} m"
                if j.station_below_m is not None and j.station_above_m is not None
                else "beside its stations"
            )
            warnings.append(
                KernelWarning.of(
                    "avl_joint_off_station",
                    f"the surface {j.first!r} {how} the surface {j.second!r} {where}, {between}, "
                    "so the two are computed as separate components: AVL's finite vortex core "
                    "then damps their influence on each other",
                    detail=detail,
                )
            )
    return warnings


def _body_warnings(bodies: tuple[MeshBody, ...]) -> list[KernelWarning]:
    """The declaration of the fuselages as round bodies on a straight axis (ADR 0020, a ``notice``)."""
    if not bodies:
        return []
    return [
        KernelWarning.of(
            "avl_body_equivalent_round",
            "AVL's body is round and axisymmetric on a straight axis, so each fuselage is replaced "
            "by the round body of the same cross-section area at every section, on the axis through "
            "the area-weighted centre of its sections; AVL's slender-body model of a fuselage has "
            "'relatively limited' experience behind it (avl_doc.txt:99-119).",
            detail={
                "bodies": [
                    {
                        "fuselage": b.name,
                        "axis_offset_m": b.axis_offset,
                        "sections": len(b.stations),
                    }
                    for b in bodies
                ]
            },
        )
    ]


def _omission_warnings(omitted: tuple[HingeOmission, ...]) -> list[KernelWarning]:
    """One notice per strip of the fixed surface ahead of a hinge at 0 that is left out (ADR 0020)."""
    return [
        KernelWarning.of(
            "hinge_front_strip_omitted",
            f"on the wing {o.wing!r}"
            + ("" if o.side is None else f" ({o.side} half)")
            + f" the fixed surface ahead of the hinge between {o.axis} = {o.start:.4g} m and "
            f"{o.axis} = {o.end:.4g} m is left out of the lattice: the hinge line reaches the "
            f"leading edge there and a front strip with no chord at one end is not meshed",
            detail={
                "wing": o.wing,
                "side": o.side,
                "axis": o.axis,
                "start_m": o.start,
                "end_m": o.end,
                "omitted_area_m2": o.area_m2,
            },
        )
        for o in omitted
    ]


def _axis_warnings(devices: tuple[AxisAtLeadingEdge, ...]) -> list[KernelWarning]:
    """One notice per device whose axis is taken at a leading edge (hinge at exactly 0, ADR 0020)."""
    return [
        KernelWarning.of(
            "hinge_axis_at_leading_edge_assumed",
            f"the device {d.device!r} of the wing {d.wing!r} has its hinge at the leading edge of a "
            "section: the hinge moment is taken about that leading edge, and it is an underestimate "
            "if the real axis lies ahead of it (a document of geometry format version 6 states such "
            "an axis by a negative rel_chord_root / rel_chord_tip; an older one cannot)",
            detail={"wing": d.wing, "device": d.device},
        )
        for d in devices
    ]


def _transferred(
    mesh: HingeMesh, chinge: Mapping[str, float], strips: str, reference: MainWingProperties
) -> dict[str, float]:
    """``Chinge`` per control, moved to the real axis where it lies ahead of a leading edge.

    The transfer of :func:`aero_kernel.solvers.avl_hinge.axis_transfer` per ``q``, divided by
    ``S_ref c_ref`` as ``Chinge`` is (``aero.f:417``).

    Raises:
        RuntimeError: If the strip-force file is missing, incomplete or does not match the mesh
            (a defect of ours).
    """
    if not mesh.transfers:
        return dict(chinge)
    forces = parse_strip_normal_forces(strips)
    if forces is None or len(forces) != len(mesh.surfaces):
        msg = (
            "the vortex lattice run did not complete (the strip-force file is missing or cut short)"
        )
        raise RuntimeError(msg)
    moved = dict(chinge)
    for transfer in mesh.transfers:
        title, normal = forces[transfer.surface]
        if title != mesh.surfaces[transfer.surface].name or len(normal) != len(transfer.arms_m):
            msg = f"the strip forces of the surface {title!r} do not match the mesh"
            raise RuntimeError(msg)
        moved[transfer.control] += axis_transfer(transfer.arms_m, normal) / (
            reference.s_ref * reference.c_mac
        )
    return moved


def _common_flap_deflection(flaps: list[FlapSegment]) -> float:
    """The one deflection of the configuration's flaps (0 without a deflected flap).

    AVL holds the flaps as one control variable, so every deflected flap has the same angle: the
    configuration sets them all to the one deflection (canon ``airplane-configuration``).

    Raises:
        FormulaError: ``unsupported_configuration`` (``flap_deflections_differ``) if two deflected
            flaps have different angles.
    """
    angles = {flap.deflection_deg for flap in flaps}
    ordered: list[JsonValue] = [*sorted(angles)]
    if len(angles) > 1:
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "flap_deflections_differ",
            f"the flaps are at different deflections ({ordered}); AVL holds them as one control",
            "set every flap of the configuration to the same deflection",
            detail={"deflections_deg": ordered},
            parameter="airplane",
        )
    return next(iter(angles), 0.0)


def _flap_warnings(flaps: list[FlapSegment]) -> list[KernelWarning]:
    """The declared caveat of a deflected flap in AVL: linear in the deflection, no separation."""
    if not flaps:
        return []
    return [
        KernelWarning.of(
            "avl_flap_linearised",
            "AVL turns a deflected flap into a rotation of the panel normals, linear in the "
            "deflection (amake.f:1184-1187), with no flow separation and no change of the "
            "section's maximum lift; the value is the linear flap model's.",
            detail={
                "flaps": [
                    {"wing": f.wing, "device": f.device, "deflection_deg": f.deflection_deg}
                    for f in flaps
                ]
            },
        )
    ]


def _trim_not_converged(message: str, detail: dict[str, JsonValue]) -> FormulaError:
    """The error of a trim run without a trimmed state."""
    return FormulaError(
        ErrorCategory.NOT_CONVERGED,
        "avl_trim_not_converged",
        message,
        "the pitch control cannot balance the pitching moment at this lift coefficient and "
        "centre of gravity in the linear vortex lattice",
        detail=detail,
    )


class AvlAdapter(SolverAdapter):
    """AVL as a subprocess in the runtime.

    Attributes:
        tool: ``AVL``.
        requirements: The AVL binary and AeroSandbox (the thickness of the sections).
    """

    tool: ClassVar[str] = "AVL"
    requirements: ClassVar[Mapping[str, str]] = {
        "avl-binary": "avl_binary",
        "aerosandbox": "aerosandbox",
    }

    def __init__(self, runtime: SolverRuntime, rules: Rules | None = None) -> None:
        """Create the adapter.

        Args:
            runtime: The runtime of the owning ``compute()`` call.
            rules: The rule parameters of the call (the canon's, with the caller's overrides). If
                omitted, those of the shipped canon without overrides.
        """
        super().__init__(runtime)
        if rules is None:
            from aero_kernel.build import (
                shipped_build,  # build imports this module
            )

            rules = Rules(shipped_build().model)
        self.rules = rules

    def roll_rate_limit(self) -> float:
        """The largest ``|p b / 2V|`` for which AVL is used: the canon rule ``avl-roll-rate-validity``."""
        return self.rules.value("avl-roll-rate-validity", "max_roll_rate_coefficient")

    def join_tolerance_m(self) -> float:
        """The distance in m under which two hinge-line ends are one: the canon rule ``hinge-line-continuity``."""
        return self.rules.value("hinge-line-continuity", "join_tolerance")

    def joint_gap_per_chord(self) -> float:
        """The largest gap between two surfaces that is still a joint, per metre of chord.

        The canon rule ``avl-surface-joint`` (in core radii) times AVL's core ratio: the finite
        core AVL puts between two components is the core ratio times the chord (``aic.f:96-99``).
        """
        return self.rules.value("avl-surface-joint", "gap_core_radii") * CORE_RATIO

    def axis_tolerance(self) -> float:
        """How far a hinge point may lie off a straight axis ahead of a leading edge, in chords.

        The canon rule ``hinge-moment-axis-straight``; read by the hinge-moment run only.
        """
        return self.rules.value("hinge-moment-axis-straight", "axis_tolerance")

    def settings(self) -> dict[str, JsonValue]:
        """Every constant that shapes an AVL result or decides value versus error: mesh, core, checks.

        Not listed: the AVL compile limits (``AVL_MAX_*``). They only gate a refusal before the run.
        The tolerances of the self-checks are the kernel configuration (``config.yaml``); the roll-rate
        limit and the join tolerance are rule parameters of the canon, with the caller's overrides.
        """
        cfg = config()
        return {
            "avl_nchord": N_CHORD,
            "avl_nspan": N_SPAN,
            "avl_airfoil_points_per_side": AIRFOIL_POINTS_PER_SIDE,
            "avl_core_ratio": CORE_RATIO,
            "avl_refine_factor": REFINE_FACTOR,
            "avl_refinement_tolerance_mac": cfg.avl_refinement_tolerance_mac.value,
            "avl_roll_refinement_tolerance": cfg.avl_roll_refinement_tolerance.value,
            "avl_roll_nchord_front": SPLIT_N_CHORD[0],
            "avl_roll_nchord_aft": SPLIT_N_CHORD[1],
            "avl_roll_branch_tolerance": cfg.avl_roll_branch_tolerance.value,
            "avl_roll_reference_deflection_deg": cfg.avl_roll_reference_deflection.value,
            "avl_chord_spacing": CHORD_SPACING,
            "avl_body_nodes": BODY_NODES,
            "avl_body_spacing": BODY_SPACING,
            "avl_sliver_steps": SLIVER_STEPS,
            "avl_joint_offset_steps": JOINT_OFFSET_STEPS,
            "avl_min_rest_strips": MIN_REST_STRIPS,
            "avl_claf_per_thickness": CLAF_PER_THICKNESS,
            "avl_roll_rate_limit": self.roll_rate_limit(),
            "avl_roll_print_floor": cfg.avl_roll_print_floor.value,
            "avl_roll_moment_tolerance": cfg.avl_roll_moment_tolerance.value,
            "avl_control_echo_tolerance": cfg.avl_control_echo_tolerance.value,
            "avl_cl_tolerance": cfg.avl_cl_tolerance.value,
            "avl_trim_moment_tolerance": cfg.avl_trim_moment_tolerance.value,
            "avl_trim_branch_tolerance": cfg.avl_trim_branch_tolerance.value,
            "avl_contour_margin": cfg.avl_contour_margin.value,
            "opt_body_merge_z_cells": cfg.opt_body_merge_z_cells.value,
            "opt_body_merge_area_tolerance": cfg.opt_body_merge_area_tolerance.value,
            "opt_body_merge_exponent_min": cfg.opt_body_merge_exponent_min.value,
            "opt_body_merge_exponent_max": cfg.opt_body_merge_exponent_max.value,
            "avl_max_run_s": AVL_MAX_RUN_S,
            "avl_mesh_decimals": MESH_DECIMALS,
            "avl_join_tolerance_m": self.join_tolerance_m(),
            "avl_joint_gap_core_radii": self.rules.value("avl-surface-joint", "gap_core_radii"),
        }

    async def _contours(self, airfoils: tuple[Airfoil, ...]) -> tuple[Contour, ...]:
        """The contours and ``CLAF`` of the airfoils, computed in a pool worker."""
        return await self.runtime.run_cpu(contour_worker, airfoils)

    async def _execute(
        self,
        surfaces: tuple[MeshSurface, ...],
        contours: tuple[Contour, ...],
        mesh: tuple[int, int],
        commands: str,
        reference: MainWingProperties,
        xyz_ref: tuple[float, float, float],
        bodies: tuple[MeshBody, ...] = (),
    ) -> str:
        """One AVL run on one mesh; returns the output text.

        Raises:
            FormulaError: As :meth:`_execute_collecting`.
            RuntimeError: As :meth:`_execute_collecting`.
        """
        stdout, _ = await self._execute_collecting(
            surfaces, contours, mesh, commands, reference, (), xyz_ref, bodies
        )
        return stdout

    async def _execute_collecting(
        self,
        surfaces: tuple[MeshSurface, ...],
        contours: tuple[Contour, ...],
        mesh: tuple[int, int],
        commands: str,
        reference: MainWingProperties,
        collect: tuple[str, ...],
        xyz_ref: tuple[float, float, float] = _ORIGIN,
        bodies: tuple[MeshBody, ...] = (),
    ) -> tuple[str, dict[str, str]]:
        """One AVL run on one mesh; returns the output text and the named output files.

        Raises:
            FormulaError: ``tool_unavailable``; ``unsupported_configuration`` (``avl_array_limit``)
                if the mesh overflows AVL's vortex array.
            RuntimeError: If AVL exits with an error (a defect of ours).
        """
        from avl_binary import avl_path  # the wheel is a declared requirement

        n_chord, n_span = mesh
        widest = max(surface.n_chord or n_chord for surface in surfaces)
        if widest > AVL_MAX_CHORD_VORTICES:
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "avl_array_limit",
                f"{widest} chordwise vortices on one surface are beyond the solver's limit of "
                f"{AVL_MAX_CHORD_VORTICES}",
                "the chordwise resolution of the vortex lattice is limited by the solver",
                detail={"n_chord": widest, "n_span": n_span},
            )
        strips = sum((len(s.sections) - 1) * (2 if s.symmetric else 1) for s in surfaces)
        vortices = sum(
            (len(s.sections) - 1) * (2 if s.symmetric else 1) * (s.n_chord or n_chord)
            for s in surfaces
        )
        surface_count = sum(2 if s.symmetric else 1 for s in surfaces)
        if (
            strips > AVL_MAX_STRIPS
            or vortices > AVL_MAX_VORTICES
            or surface_count > AVL_MAX_SURFACES
        ):
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "avl_array_limit",
                f"the vortex lattice has {strips} strips, {vortices} vortices and "
                f"{surface_count} surfaces, beyond the solver's limits of {AVL_MAX_STRIPS}, "
                f"{AVL_MAX_VORTICES} and {AVL_MAX_SURFACES}",
                "the airplane has too many surfaces or sections for the vortex lattice solver",
                detail={
                    "n_chord": n_chord,
                    "n_span": n_span,
                    "strips": strips,
                    "vortices": vortices,
                },
            )
        files: dict[str, str | bytes] = {
            GEOMETRY_FILE: avl_geometry(
                surfaces,
                [c.claf for c in contours],
                n_chord=n_chord,
                s_ref=reference.s_ref,
                c_ref=reference.c_mac,
                b_ref=reference.b_ref,
                xyz_ref=xyz_ref,
                bodies=bodies,
            ),
        }
        for index, contour in enumerate(contours):
            files[airfoil_file_name(index)] = airfoil_file(f"airfoil {index}", contour.coordinates)
        for index, body in enumerate(bodies):
            files[body_file_name(index)] = body_file_text(body)
        try:
            async with asyncio.timeout(AVL_MAX_RUN_S):
                run = await self.runtime.run_process(
                    files,
                    commands,
                    executable=avl_path(),
                    args=(GEOMETRY_FILE,),
                    collect=collect,
                )
        except TimeoutError as error:
            raise ToolRunTimeoutError("the vortex lattice run", AVL_MAX_RUN_S) from error
        if any(marker in run.stdout for marker in _OVERFLOW):
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "avl_array_limit",
                "the vortex lattice is too fine for the solver's array limit",
                "the airplane has too many surfaces or sections for the neutral point by AVL",
                detail={"n_chord": n_chord, "n_span": n_span},
            )
        if run.returncode != 0:
            msg = f"the vortex lattice run did not complete (exit {run.returncode})"
            logger.error(_FAILED_RUN_LOG, msg, run.stdout[-500:])
            raise RuntimeError(msg)
        return run.stdout, {
            name: text.decode("utf-8", "replace") for name, text in run.files.items()
        }

    async def _run(
        self,
        surfaces: tuple[MeshSurface, ...],
        contours: tuple[Contour, ...],
        n_chord: int,
        n_span: int,
        cl: float,
        reference: MainWingProperties,
    ) -> AvlOutput:
        """One neutral-point run on one mesh.

        Raises:
            FormulaError: As :meth:`_execute`.
            RuntimeError: If AVL fails or misses the lift coefficient (a defect of ours).
        """
        stdout = await self._execute(
            surfaces,
            contours,
            (n_chord, n_span),
            avl_commands(cl, CORE_RATIO),
            reference,
            _ORIGIN,
        )
        output = parse_avl_output(stdout)
        if output is None:
            msg = "the vortex lattice run did not complete (no neutral point in the output)"
            logger.error(_FAILED_RUN_LOG, msg, stdout[-500:])
            raise RuntimeError(msg)
        if abs(output.cl - cl) > config().avl_cl_tolerance.value:
            msg = f"the vortex lattice trimmed to C_L {output.cl}, not the requested {cl}"
            raise RuntimeError(msg)
        return output

    async def _run_roll(
        self,
        surfaces: tuple[MeshSurface, ...],
        contours: tuple[Contour, ...],
        mesh: tuple[int, int],
        run: tuple[float, float, float],
        reference: MainWingProperties,
        xyz_ref: tuple[float, float, float],
    ) -> RollOutput:
        """One steady-roll run on one mesh, and the checks of the run itself.

        Args:
            surfaces: The mesh with the roll devices driven.
            contours: The airfoil contours.
            mesh: Chordwise and spanwise strip counts.
            run: The lift coefficient, the aileron command and the flap deflection in degrees.
            reference: The kernel's reference values.
            xyz_ref: The airplane's reference point.

        Raises:
            FormulaError: As :meth:`_execute`.
            RuntimeError: If AVL fails, misses the lift coefficient, leaves a rolling moment or
                echoes another control value (a defect of ours, reported as ``internal``).
        """
        cl, delta, flap_deg = run
        order = control_order(surfaces)
        stdout = await self._execute(
            surfaces,
            contours,
            mesh,
            avl_roll_commands(cl, CORE_RATIO, delta, order=order, flap_deg=flap_deg),
            reference,
            xyz_ref,
        )
        output = parse_roll_output(stdout, order.index(ROLL_CONTROL) + 1)
        if output is None:
            msg = "the vortex lattice run did not complete (no steady roll in the output)"
            logger.error(_FAILED_RUN_LOG, msg, stdout[-500:])
            raise RuntimeError(msg)
        if abs(output.cl - cl) > config().avl_cl_tolerance.value:
            msg = f"the vortex lattice trimmed to C_L {output.cl}, not the requested {cl}"
            raise RuntimeError(msg)
        if abs(output.cl_stability) > config().avl_roll_moment_tolerance.value:
            msg = (
                f"the steady roll left a rolling moment of {output.cl_stability} in stability axes"
            )
            raise RuntimeError(msg)
        if abs(output.control - delta) > config().avl_control_echo_tolerance.value:
            msg = f"the vortex lattice echoed the control at {output.control}, not the commanded {delta}"
            raise RuntimeError(msg)
        if flap_deg:
            flap_echo = parse_flap_echo(stdout)
            if (
                flap_echo is None
                or abs(flap_echo - flap_deg) > config().avl_control_echo_tolerance.value
            ):
                msg = f"the vortex lattice echoed the flap at {flap_echo}, not the commanded {flap_deg}"
                raise RuntimeError(msg)
        linear = -output.cl_delta * delta / output.cl_p
        cfg = config()
        if abs(output.p_hat - linear) > (
            cfg.avl_roll_branch_tolerance.value * abs(linear) + cfg.avl_roll_print_floor.value
        ):
            raise FormulaError(
                ErrorCategory.NOT_CONVERGED,
                "avl_roll_branch_inconsistent",
                f"the vortex lattice gave p'b/2V = {output.p_hat:.5f} while its derivatives at the "
                f"state without roll give {linear:.5f}: the solution is not on the branch of the "
                "linear response",
                "the mesh is not usable for this airplane; the result is discarded",
                detail={"p_hat": output.p_hat, "p_hat_linear": linear},
            )
        return output

    async def neutral_point(self, airplane: AirplaneGeometry, cl: float) -> AvlNeutralPoint:
        """Find the neutral point of the airplane at a lift coefficient.

        Runs the declared mesh and the mesh refined by ``REFINE_FACTOR``; the declared mesh's
        value is returned. A disagreement above ``avl_refinement_tolerance_mac`` (``config.yaml``) is a
        ``avl_mesh_not_converged`` warning; a refined mesh that overflows AVL's array is
        ``avl_refinement_unchecked``.

        Args:
            airplane: The validated geometry, devices at rest, with one main wing.
            cl: The lift coefficient of the operating point.

        Returns:
            The neutral point and the adapter's warnings.

        Raises:
            FormulaError: ``tool_unavailable``; ``unsupported_configuration`` if the declared mesh
                overflows AVL's array.
            RuntimeError: If AVL fails (a defect, reported as ``internal``).
        """
        self.require_available()
        refuse_deflected_devices(airplane, "AVL", flaps_supported=False)
        reference = main_wing_properties(airplane)
        numbers: dict[Airfoil, int] = {}

        def number(airfoil: Airfoil) -> int:
            return numbers.setdefault(airfoil, len(numbers))

        join, gap = self.join_tolerance_m(), self.joint_gap_per_chord()

        def mesh(n_span: int) -> tuple[MeshSurface, ...]:
            return mesh_surfaces(
                airplane, n_span, number, join_tolerance_m=join, joint_gap_per_chord=gap
            )

        declared, joints = join_components(airplane, mesh(N_SPAN), join, gap)
        # one model on two meshes: the refined mesh takes the declared mesh's components
        refined = components_like(declared, mesh(N_SPAN * REFINE_FACTOR))
        contours = await self._contours(tuple(numbers))
        first = await self._run(declared, contours, N_CHORD, N_SPAN, cl, reference)
        warnings: list[KernelWarning] = _joint_warnings(joints, join)
        n_chord, n_span = N_CHORD * REFINE_FACTOR, N_SPAN * REFINE_FACTOR
        try:
            second = await self._run(refined, contours, n_chord, n_span, cl, reference)
        except FormulaError as error:
            if error.code != "avl_array_limit":
                raise
            warnings.append(_unchecked_warning("neutral point", n_chord, n_span, error.code))
        else:
            delta = abs(second.x_np - first.x_np) / reference.c_mac
            if delta > config().avl_refinement_tolerance_mac.value:
                warnings.append(
                    KernelWarning.of(
                        "avl_mesh_not_converged",
                        "The neutral point changes by more than the tolerance when the vortex "
                        "lattice is refined; the value is mesh-dependent.",
                        detail={
                            "x_np_declared": first.x_np,
                            "x_np_refined": second.x_np,
                            "delta_mac": delta,
                            "n_chord_declared": N_CHORD,
                            "n_span_declared": N_SPAN,
                            "n_chord_refined": n_chord,
                            "n_span_refined": n_span,
                        },
                    )
                )
        return AvlNeutralPoint(x_np=first.x_np, warnings=tuple(warnings))

    async def spanwise_loads(self, airplane: AirplaneGeometry, cl: float) -> AvlLoads:
        """Find the loads of the main wing's right half at a lift coefficient (canon ``spanwise-loads``).

        One run on the declared mesh with the controls undeflected and the pitch not trimmed: AVL
        solves the angle of attack for the total ``C_L`` of the airplane and writes its strip forces
        (``FS``) and the shear force and bending moment integrated from the tip (``VM``). The main
        wing is the first surface, written root to tip with its left half as ``YDUPLICATE``, which
        is what makes ``VM`` integrate from the tip; only the first surface is read.

        Args:
            airplane: The validated geometry, devices at rest, with one symmetric main wing.
            cl: The lift coefficient of the operating point (negative for a downward load).

        Returns:
            The strip forces and the shear and bending rows per ``q``, and the adapter's warnings.

        Raises:
            FormulaError: ``tool_unavailable``; ``unsupported_configuration`` for a deflected
                geometry state, a main wing that is not mirrored, or a mesh that overflows AVL's
                array.
            RuntimeError: If AVL fails or misses the lift coefficient (a defect, ``internal``).
        """
        self.require_available()
        refuse_deflected_devices(airplane, "AVL", flaps_supported=False)
        reference = main_wing_properties(airplane)
        numbers: dict[Airfoil, int] = {}

        def number(airfoil: Airfoil) -> int:
            return numbers.setdefault(airfoil, len(numbers))

        join, gap = self.join_tolerance_m(), self.joint_gap_per_chord()
        surfaces, joints = join_components(
            airplane,
            mesh_surfaces(airplane, N_SPAN, number, join_tolerance_m=join, joint_gap_per_chord=gap),
            join,
            gap,
        )
        if not surfaces[0].symmetric:
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "unsupported_configuration",
                "the spanwise loads are those of one half of a mirrored main wing, and the main "
                "wing is not mirrored",
                "the load is symmetric because the controls are undeflected; an unmirrored main "
                "wing has two different halves",
            )
        contours = await self._contours(tuple(numbers))
        stdout, files = await self._execute_collecting(
            surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_loads_commands(cl, CORE_RATIO),
            reference,
            LOADS_FILES,
        )
        strips, shear_moment = (files.get(name, "") for name in LOADS_FILES)
        output = parse_loads_output(stdout, strips, shear_moment, reference.b_ref, reference.s_ref)
        if output is None:
            msg = "the vortex lattice run did not complete (the strip-force or shear-moment table is missing or cut short)"
            logger.error(_FAILED_RUN_LOG, msg, stdout[-500:])
            raise RuntimeError(msg)
        loads = self._loads_checked(output, cl)
        return loads.model_copy(update={"warnings": tuple(_joint_warnings(joints, join))})

    @staticmethod
    def _loads_checked(output: LoadsOutput, cl: float) -> AvlLoads:
        """The loads, once the run is known to have trimmed to the requested lift coefficient."""
        if abs(output.cl - cl) > config().avl_cl_tolerance.value:
            msg = f"the vortex lattice trimmed to C_L {output.cl}, not the requested {cl}"
            raise RuntimeError(msg)
        if abs(output.y_station[0]) > 0.0:  # the root of a mirrored wing is printed as 0.0000
            msg = f"the shear and bending table starts at y = {output.y_station[0]} m, not the centreline"
            raise RuntimeError(msg)
        return AvlLoads(
            y_strip=output.y_strip,
            c_cl=output.c_cl,
            y_station=output.y_station,
            shear=output.shear,
            moment=output.moment,
        )

    async def steady_roll(
        self, airplane: AirplaneGeometry, cl: float, delta_a_deg: float
    ) -> AvlRoll:
        """Find the steady roll at an aileron command and a lift coefficient (canon ``roll-rate``).

        AVL's default axes are the stability axes, the rotation is about the airplane's reference
        point. Runs the declared mesh and the mesh refined by ``REFINE_FACTOR`` with the ends of
        the driven devices as stations; the declared mesh's value is returned. The result is
        reported against the primer's range, and a disagreement of the meshes above
        ``avl_roll_refinement_tolerance`` (``config.yaml``) is declared.

        Args:
            airplane: The validated geometry, devices at rest, with one main wing and at least one
                device acting as aileron.
            cl: The lift coefficient of the operating point.
            delta_a_deg: The aileron command in degrees, positive = roll to the right.

        Returns:
            ``p'b/2V`` and the adapter's warnings.

        Raises:
            FormulaError: ``tool_unavailable``; ``invalid_input`` for a non-finite command or a
                device without a hinge; ``unsupported_configuration`` for a deflected geometry
                state, a roll device on an unmirrored wing or off the main wing, a discontinuous
                hinge line, or a declared mesh that overflows AVL's array.
            RuntimeError: If AVL fails or breaks its own checks (a defect, reported as
                ``internal``).
            ValueError: If the airplane has no device acting as aileron (a defect of the caller;
                the canon's ``has_aileron`` condition prevents it).
        """
        self.require_available()
        refuse_deflected_devices(airplane, "AVL", flaps_supported=True)
        flaps = flap_segments(airplane)
        flap_deg = _common_flap_deflection(flaps)
        if not math.isfinite(delta_a_deg):
            raise FormulaError(
                ErrorCategory.INVALID_INPUT,
                "invalid_input",
                f"delta_a = {delta_a_deg} is not admissible",
                "give a finite aileron deflection",
                parameter="delta_a",
            )
        if not roll_segments(airplane):
            msg = "the steady roll needs a device acting as aileron"
            raise ValueError(msg)
        reference = main_wing_properties(airplane)
        numbers: dict[Airfoil, int] = {}

        def number(airfoil: Airfoil) -> int:
            return numbers.setdefault(airfoil, len(numbers))

        join, gap = self.join_tolerance_m(), self.joint_gap_per_chord()
        refined_split = (SPLIT_N_CHORD[0] * REFINE_FACTOR, SPLIT_N_CHORD[1] * REFINE_FACTOR)

        def driven(n_span: int, split: tuple[int, int]) -> tuple[MeshSurface, ...]:
            main, *others = mesh_surfaces(
                airplane,
                n_span,
                number,
                drive_roll=True,
                drive_flaps=bool(flaps),
                join_tolerance_m=join,
                joint_gap_per_chord=gap,
            )
            return (*split_at_hinge(main, split), *others)

        declared, joints = join_components(airplane, driven(N_SPAN, SPLIT_N_CHORD), join, gap)
        # one model on two meshes: the refined mesh takes the declared mesh's components
        refined = components_like(declared, driven(N_SPAN * REFINE_FACTOR, refined_split))
        contours = await self._contours(tuple(numbers))
        xyz_ref = airplane.xyz_ref
        first = await self._run_roll(
            declared, contours, (N_CHORD, N_SPAN), (cl, delta_a_deg, flap_deg), reference, xyz_ref
        )
        warnings: list[KernelWarning] = _flap_warnings(flaps)
        roll_limit = self.roll_rate_limit()
        if abs(first.p_hat) > roll_limit:
            warnings.append(
                KernelWarning.of(
                    "avl_roll_rate_beyond_range",
                    "AVL's primer gives -0.10 < pb/2V < 0.10 as the practical limit for roll "
                    "rates, beyond which results should be interpreted with caution.",
                    detail={"p_hat": first.p_hat, "limit": roll_limit},
                )
            )
        warnings.extend(_joint_warnings(joints, join))
        n_chord, n_span = N_CHORD * REFINE_FACTOR, N_SPAN * REFINE_FACTOR
        try:
            second = await self._run_roll(
                refined,
                contours,
                (n_chord, n_span),
                (cl, delta_a_deg, flap_deg),
                reference,
                xyz_ref,
            )
        except FormulaError as error:
            # the declared run passed every check: a refined run that is beyond the arrays or off the
            # linear branch leaves the value standing and the refinement unchecked, declared
            if error.code not in ("avl_array_limit", "avl_roll_branch_inconsistent"):
                raise
            warnings.append(_unchecked_warning("roll rate", n_chord, n_span, error.code))
        else:
            if abs(second.p_hat - first.p_hat) > (
                config().avl_roll_refinement_tolerance.value * abs(first.p_hat)
            ):
                warnings.append(
                    KernelWarning.of(
                        "avl_mesh_not_converged",
                        "The roll rate changes by more than the tolerance when the vortex "
                        "lattice is refined; the value is mesh-dependent.",
                        detail={
                            "p_hat_declared": first.p_hat,
                            "p_hat_refined": second.p_hat,
                            "n_chord_declared": N_CHORD,
                            "n_span_declared": N_SPAN,
                            "n_chord_refined": n_chord,
                            "n_span_refined": n_span,
                        },
                    )
                )
        return AvlRoll(p_hat=first.p_hat, warnings=tuple(warnings))

    async def lateral_derivatives(
        self, airplane: AirplaneGeometry, cl: float, x_cg: float
    ) -> AvlLateral:
        """Find the lateral-directional stability-axis derivatives at a lift coefficient (canon ``lateral-static-stability-*``).

        One run of AVL on the declared mesh, the flaps of the configuration held at their deflection
        (the symmetric ``flap`` control of the steady roll, linear in the deflection), the fuselages as bodies, the moment and rotation
        reference at ``x_cg`` (y and z are the airplane's own reference point). AVL prints the
        derivatives in its default stability axes. The bodies are round and axisymmetric in AVL, so
        every fuselage is replaced by the round body of the same cross-section area; that is declared.

        Args:
            airplane: The validated geometry with one main wing; flaps as configured, any other
                device at rest.
            cl: The lift coefficient of the operating point.
            x_cg: x of the moment reference in m (geometry frame, aft positive).

        Returns:
            The six derivatives and the adapter's warnings.

        Raises:
            FormulaError: ``tool_unavailable``; ``unsupported_configuration`` for a deflected
                device, a mirrored fuselage or the declared mesh overflowing AVL's array.
            RuntimeError: If AVL fails or misses the lift coefficient (a defect, reported as
                ``internal``).
        """
        self.require_available()
        refuse_deflected_devices(airplane, "AVL", flaps_supported=True)
        flaps = flap_segments(airplane)
        flap_deg = _common_flap_deflection(flaps)
        reference = main_wing_properties(airplane)
        numbers: dict[Airfoil, int] = {}

        def number(airfoil: Airfoil) -> int:
            return numbers.setdefault(airfoil, len(numbers))

        join, gap = self.join_tolerance_m(), self.joint_gap_per_chord()
        surfaces = mesh_surfaces(
            airplane,
            N_SPAN,
            number,
            drive_flaps=bool(flaps),
            join_tolerance_m=join,
            joint_gap_per_chord=gap,
        )
        if flaps:
            # a held flap splits the wing at its hinge, as for the steady roll (Drela's rule 3)
            main, *others = surfaces
            surfaces = (*split_at_hinge(main, SPLIT_N_CHORD), *others)
        surfaces, joints = join_components(airplane, surfaces, join, gap)
        bodies = mesh_bodies(airplane)
        contours = await self._contours(tuple(numbers))
        xyz_ref = (x_cg, airplane.xyz_ref[1], airplane.xyz_ref[2])
        stdout = await self._execute(
            surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_lateral_commands(cl, CORE_RATIO, order=control_order(surfaces), flap_deg=flap_deg),
            reference,
            xyz_ref,
            bodies,
        )
        output = parse_lateral_output(stdout)
        if output is None:
            msg = "the vortex lattice run did not complete (no lateral derivatives in the output)"
            logger.error(_FAILED_RUN_LOG, msg, stdout[-500:])
            raise RuntimeError(msg)
        if abs(output.cl - cl) > config().avl_cl_tolerance.value:
            msg = f"the vortex lattice trimmed to C_L {output.cl}, not the requested {cl}"
            raise RuntimeError(msg)
        if flap_deg:
            flap_echo = parse_flap_echo(stdout)
            if (
                flap_echo is None
                or abs(flap_echo - flap_deg) > config().avl_control_echo_tolerance.value
            ):
                msg = f"the vortex lattice echoed the flap at {flap_echo}, not the commanded {flap_deg}"
                raise RuntimeError(msg)
        return AvlLateral(
            c_l_beta=output.c_l_beta,
            c_n_beta=output.c_n_beta,
            c_l_p=output.c_l_p,
            c_n_p=output.c_n_p,
            c_l_r=output.c_l_r,
            c_n_r=output.c_n_r,
            warnings=(
                *_flap_warnings(flaps),
                *_body_warnings(bodies),
                *_joint_warnings(joints, join),
            ),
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
        """Find the hinge moment of every control surface of a role (canon ``control-surface-hinge-moments``).

        One run on the mesh of :func:`aero_kernel.solvers.avl_hinge.hinge_mesh`: every surface acting
        in the role is its own control at gain 1, driven to ``delta_deg`` in the sign of its side, the
        angle of attack from ``C_L`` alone (the pitching moment is not trimmed). AVL's ``Chinge`` is
        referred to ``S_ref * c_ref``, so the moment is ``q S_ref c_ref Chinge``. Where a section
        turns about an axis ahead of its leading edge (a negative hinge, gh-1544) the moment is
        moved to that axis with the strip forces (:func:`_transferred`). The regime of the
        flow (Reynolds and Mach, ADR 0028) is checked per surface and device.

        Args:
            airplane: The validated geometry, devices at rest, with one main wing.
            cl: The lift coefficient of the operating point.
            role: ``aileron``, ``elevator``, ``rudder`` or ``flap``.
            delta_deg: The deflection of the role in degrees.
            speed_ms: The flight speed in m/s.
            air: The air state.

        Returns:
            The moments in N*m by surface key and the regime warnings.

        Raises:
            FormulaError: ``tool_unavailable``; ``invalid_input`` for a non-finite deflection, a
                device without a hinge or two surfaces with one key; ``unsupported_configuration``
                for a deflected geometry state, a device on an unmirrored surface, a discontinuous
                hinge line, a kinked axis ahead of a leading edge (``hinge_axis_kinked``), no control surface acting in the role (``no_control_in_role``: the
                canon's ``when`` condition looks at every rib, a surface needs a segment) or a
                mesh that overflows AVL's array.
            RuntimeError: If AVL fails or breaks its own checks (a defect, reported as ``internal``).
        """
        self.require_available()
        refuse_deflected_devices(airplane, "AVL", flaps_supported=False)
        if not math.isfinite(delta_deg):
            raise FormulaError(
                ErrorCategory.INVALID_INPUT,
                "invalid_input",
                f"delta = {delta_deg} is not admissible",
                "give a finite deflection",
                parameter="delta",
            )
        reference = main_wing_properties(airplane)
        numbers: dict[Airfoil, int] = {}

        def number(airfoil: Airfoil) -> int:
            return numbers.setdefault(airfoil, len(numbers))

        mesh = hinge_mesh(
            airplane,
            role,
            N_SPAN,
            number,
            join_tolerance_m=self.join_tolerance_m(),
            joint_gap_per_chord=self.joint_gap_per_chord(),
            axis_tolerance=self.axis_tolerance(),
            split_n_chord=SPLIT_N_CHORD,
        )
        if not mesh.controls:
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "no_control_in_role",
                f"no control surface acts as {role}: a device on the last rib of a wing has no "
                "segment to span",
                "a device belongs to the segment that starts at its rib; give it a rib to end on",
                parameter="airplane",
            )
        join = self.join_tolerance_m()
        surfaces, joints = join_components(
            airplane, mesh.surfaces, join, self.joint_gap_per_chord()
        )
        mesh = mesh.model_copy(update={"surfaces": surfaces})
        bodies = mesh_bodies(airplane)  # the fuselages as in the lateral run, one reuse
        contours = await self._contours(tuple(numbers))
        order = control_order(mesh.surfaces)
        values = {c.name: c.sign * delta_deg for c in mesh.controls}
        stdout, files = await self._execute_collecting(
            mesh.surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_hinge_commands(cl, CORE_RATIO, values, order=order),
            reference,
            (HINGE_STRIPS_FILE,),
            airplane.xyz_ref,
            bodies,
        )
        output = parse_hinge_output(stdout, order)
        if output is None:
            msg = "the vortex lattice run did not complete (no hinge moments in the output)"
            logger.error(_FAILED_RUN_LOG, msg, stdout[-500:])
            raise RuntimeError(msg)
        if abs(output.cl - cl) > config().avl_cl_tolerance.value:
            msg = f"the vortex lattice trimmed to C_L {output.cl}, not the requested {cl}"
            raise RuntimeError(msg)
        echo_tolerance = config().avl_control_echo_tolerance.value
        for name, value in values.items():
            if abs(output.controls[name] - value) > echo_tolerance:
                msg = f"the vortex lattice echoed a control at {output.controls[name]}, not the commanded {value}"
                raise RuntimeError(msg)
        chinge = _transferred(mesh, output.moments, files.get(HINGE_STRIPS_FILE, ""), reference)
        scale = 0.5 * air.density * speed_ms**2 * reference.s_ref * reference.c_mac
        sections = await asyncio.to_thread(surface_sections, airplane)
        warnings = regime_by_surface(
            sections,
            speed_ms,
            air.speed_of_sound,
            air.kinematic_viscosity,
            RegimeBands.of(self.rules),
        )
        return AvlHinge(
            moments={c.key: scale * chinge[c.name] for c in mesh.controls},
            warnings=(
                *_body_warnings(bodies),
                *_omission_warnings(mesh.omitted),
                *_joint_warnings(joints, join),
                *_axis_warnings(mesh.axis_at_leading_edge),
                *warnings,
            ),
        )

    async def trim(self, airplane: AirplaneGeometry, cl: float, x_cg: float) -> AvlTrim:
        """Find the pitch-control deflection of level flight without pitching moment (canon ``elevator-trim``).

        One AVL process on the mesh of :func:`aero_kernel.solvers.avl_hinge.trim_mesh`: every
        surface acting as elevator is the one pitch control at gain +1, the flaps of the
        configuration are held at their deflection and the moment reference is ``x_cg`` (y and z
        are the airplane's own reference point). The run has no body, as the neutral-point run:
        the design centre of gravity is placed by a neutral point computed without the fuselage,
        and a trim about it with a body would mix two models (maintainer decision 2026-12-27,
        gh-1619; the formula declares the missing fuselage). The run first holds
        the pitch control at zero and prints the stability derivatives of that state, then
        constrains the control by ``C_m = 0`` (``d<k> pm 0``) beside ``C_L``; the control value AVL
        prints is the result. The trimmed state is checked against the first: by AVL's own
        derivatives the deflection must cancel the moment at rest, ``C_m,rest + (C_m,delta -
        C_m,alpha C_L,delta / C_L,alpha) delta = 0`` (Sadraey Eq. 12.90 at equal lift, the thrust
        moment zero). No refined-mesh run (canon entry).

        Args:
            airplane: The validated geometry with one main wing; flaps as configured, any other
                device at rest.
            cl: The lift coefficient of the operating point.
            x_cg: x of the centre of gravity, the moment reference, in m (geometry frame, aft
                positive).

        Returns:
            The trimmed deflection, the state at rest and the adapter's warnings.

        Raises:
            FormulaError: ``tool_unavailable``; ``unsupported_configuration`` for a deflected
                device that is no flap, no surface acting as elevator (``no_control_in_role``),
                the refusals of the mesh, or a mesh that overflows AVL's array;
                ``not_converged`` if AVL reaches no trimmed state or the pitch control has no
                effect on the balance (``avl_trim_not_converged``), or if the trimmed deflection
                is not the linear solution (``avl_trim_branch_inconsistent``).
            RuntimeError: If AVL fails, or the state at rest misses the lift coefficient or the
                flap deflection (a defect, reported as ``internal``).
        """
        self.require_available()
        refuse_deflected_devices(airplane, "AVL", flaps_supported=True)
        flaps = flap_segments(airplane)
        flap_deg = _common_flap_deflection(flaps)
        reference = main_wing_properties(airplane)
        numbers: dict[Airfoil, int] = {}

        def number(airfoil: Airfoil) -> int:
            return numbers.setdefault(airfoil, len(numbers))

        mesh = trim_mesh(
            airplane,
            N_SPAN,
            number,
            join_tolerance_m=self.join_tolerance_m(),
            joint_gap_per_chord=self.joint_gap_per_chord(),
            axis_tolerance=self.axis_tolerance(),
            split_n_chord=SPLIT_N_CHORD,
        )
        if not mesh.pitch:
            raise FormulaError(
                ErrorCategory.UNSUPPORTED_CONFIGURATION,
                "no_control_in_role",
                "no control surface acts as elevator: a device on the last rib of a wing has no "
                "segment to span",
                "a device belongs to the segment that starts at its rib; give it a rib to end on",
                parameter="airplane",
            )
        join = self.join_tolerance_m()
        surfaces, joints = join_components(
            airplane, mesh.surfaces, join, self.joint_gap_per_chord()
        )
        contours = await self._contours(tuple(numbers))
        order = control_order(surfaces)
        stdout = await self._execute(
            surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_trim_commands(cl, CORE_RATIO, order=order, flap_deg=flap_deg),
            reference,
            (x_cg, airplane.xyz_ref[1], airplane.xyz_ref[2]),
        )
        output = self._trim_checked(stdout, order.index(PITCH_CONTROL) + 1, cl, flap_deg)
        return AvlTrim(
            delta_deg=output.delta,
            alpha_deg=output.alpha,
            cm_rest=output.cm_rest,
            cl_alpha=output.cl_alpha,
            cm_alpha=output.cm_alpha,
            cl_delta=output.cl_delta,
            cm_delta=output.cm_delta,
            warnings=(
                *_flap_warnings(flaps),
                *_omission_warnings(mesh.omitted),
                *_joint_warnings(joints, join),
            ),
        )

    @staticmethod
    def _trim_checked(stdout: str, pitch_index: int, cl: float, flap_deg: float) -> TrimOutput:
        """Read a trim run and apply the checks of the run itself.

        Raises:
            FormulaError: ``not_converged`` as :meth:`trim`.
            RuntimeError: As :meth:`trim`.
        """
        cfg = config()
        output = parse_trim_output(stdout, pitch_index)
        if output is None:
            if _TRIM_FAILED in stdout or "Stability-axis derivatives" in stdout:
                raise _trim_not_converged(
                    "the vortex lattice reached no state without pitching moment", {}
                )
            msg = "the vortex lattice run did not complete (no trimmed state in the output)"
            logger.error(_FAILED_RUN_LOG, msg, stdout[-500:])
            raise RuntimeError(msg)
        if abs(output.cl_rest - cl) > cfg.avl_cl_tolerance.value:
            msg = f"the vortex lattice trimmed to C_L {output.cl_rest}, not the requested {cl}"
            raise RuntimeError(msg)
        if flap_deg:
            flap_echo = parse_flap_echo(stdout)
            if (
                flap_echo is None
                or abs(flap_echo - flap_deg) > cfg.avl_control_echo_tolerance.value
            ):
                msg = f"the vortex lattice echoed the flap at {flap_echo}, not the commanded {flap_deg}"
                raise RuntimeError(msg)
        state: dict[str, JsonValue] = {"cl": output.cl, "cm": output.cm, "delta_deg": output.delta}
        if (
            _TRIM_FAILED in stdout
            or abs(output.cm) > cfg.avl_trim_moment_tolerance.value
            or abs(output.cl - cl) > cfg.avl_cl_tolerance.value
        ):
            raise _trim_not_converged(
                f"the vortex lattice left C_m = {output.cm} at C_L = {output.cl} "
                f"(requested {cl}) with the pitch control at {output.delta} deg",
                state,
            )
        try:
            effect = output.cm_delta - output.cm_alpha * output.cl_delta / output.cl_alpha
            linear = -output.cm_rest / effect
        except ZeroDivisionError as error:
            raise _trim_not_converged(
                "the pitch control has no effect on the balance of lift and pitching moment "
                "(C_m,delta - C_m,alpha C_L,delta / C_L,alpha = 0 by the solver's derivatives)",
                {"cm_delta": output.cm_delta, "cl_delta": output.cl_delta},
            ) from error
        left = output.cm_rest + effect * output.delta
        if abs(left) > (
            cfg.avl_trim_branch_tolerance.value * abs(output.cm_rest)
            + cfg.avl_trim_moment_tolerance.value
        ):
            raise FormulaError(
                ErrorCategory.NOT_CONVERGED,
                "avl_trim_branch_inconsistent",
                f"the vortex lattice trimmed at {output.delta:.5f} deg while its derivatives at the "
                f"state with the control at rest give {linear:.5f} deg: the solution is not on the "
                "branch of the linear response",
                "the mesh is not usable for this airplane; the result is discarded",
                detail={"delta_deg": output.delta, "delta_linear_deg": linear},
            )
        return output

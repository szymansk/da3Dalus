"""The AVL input text and the reading of its output (ARCHITECTURE ch. 8.8).

The one writer of ``.avl`` text in the kernel. A BODY appears only for a run that is given bodies
(:mod:`aero_kernel.solvers.avl_body`): the neutral point and the steady roll model no fuselage. A
CONTROL appears only on the stations of a mesh that drives the roll devices (the clean file has none).
Airfoil contours are separate files named ``af<i>.dat`` that the
caller puts beside the geometry file (nothing here touches the disk).
"""

import re
from collections.abc import Mapping, Sequence

from aero_kernel.config import config
from aero_kernel.solvers.avl_body import MeshBody
from aero_kernel.solvers.avl_hinge import PITCH_CONTROL
from aero_kernel.solvers.avl_mesh import (
    FLAP_CONTROL,
    ROLL_CONTROL,
    ROLL_SGN_DUP,
    MeshSurface,
)
from pydantic import BaseModel, ConfigDict

__all__ = [
    "HINGE_STRIPS_FILE",
    "LOADS_FILES",
    "AvlOutput",
    "HingeOutput",
    "LateralOutput",
    "LoadsOutput",
    "RollOutput",
    "TrimOutput",
    "airfoil_file",
    "airfoil_file_name",
    "avl_commands",
    "avl_geometry",
    "avl_hinge_commands",
    "avl_lateral_commands",
    "avl_loads_commands",
    "avl_roll_commands",
    "avl_trim_commands",
    "body_file_name",
    "control_order",
    "parse_avl_output",
    "parse_flap_echo",
    "parse_hinge_output",
    "parse_lateral_output",
    "parse_loads_output",
    "parse_roll_output",
    "parse_strip_normal_forces",
    "parse_trim_output",
]

# Chordwise vortex spacing: cosine (AVL's default, 1).
CHORD_SPACING = 1
# One strip per neighbouring section pair; the spacing is moot for a single strip.
_STRIP = "1   1"
GEOMETRY_FILE = "airplane.avl"
# The two files the spanwise-loads dialogue writes: strip forces (OPER ``FS``) and strip shear and
# bending moment (OPER ``VM``).
STRIP_FORCES_FILE = "strips.txt"
SHEAR_MOMENT_FILE = "shearmoment.txt"
LOADS_FILES = (STRIP_FORCES_FILE, SHEAR_MOMENT_FILE)
# The strip forces of a hinge-moment run in AVL's full-precision machine-readable format (``MRF``,
# ``aoutmrf.f:238-316``): ``ES23.15`` instead of the four decimals of the plain table.
HINGE_STRIPS_FILE = "hingestrips.txt"
# The surface counts line of an MRF surface block (surface #, chordwise, spanwise, first strip) and
# the columns of a strip row (j and 14 values), ``aoutmrf.f:276-314``.
_SURFACE_COUNTS = 4
_STRIP_COLUMNS = 15
# The shear-moment table of a surface has this many rows more than the surface has strips.
SHEAR_EXTRA_ROWS = 2
# Source and doublet nodes along a body axis, and their spacing: cosine (1.0), as for the strips. The
# primer's own example uses 15 nodes (avl_doc.txt:947-949); a fuselage of 20-60 sections is resolved
# by 20 cosine-spaced nodes, the line being smooth between the sections.
BODY_NODES = 20
BODY_SPACING = 1.0
# The roll control: one name for every device acting as aileron, driven as an AVL control variable.
# SgnDup -1 makes the mirrored half deflect the other way (avl_doc.txt:755-757, an aileron on a
# YDUPLICATE surface); the hinge vector 0 0 0 puts the hinge along the hinge line (avl_doc.txt:737-757).
# The flap control (:data:`FLAP_CONTROL`) is symmetric: SgnDup +1, written after the roll control.
CONTROL_NAME = ROLL_CONTROL
SGN_DUP = ROLL_SGN_DUP

_NUMBER = r"(-?\d+\.\d*(?:[EeDd][-+]?\d+)?)"
# A value of AVL's ``G12.4`` format: with or without a decimal point before the exponent.
_SIGNED = r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[EeDd][-+]?\d+)?)"


class RollOutput(BaseModel):
    """What the kernel reads from a steady-roll AVL run.

    Attributes:
        p_hat: ``p'b/2V``, the roll rate in stability axes (what the constraint ``rm`` holds to
            zero moment), positive to the right.
        cl: The total lift coefficient AVL trimmed to.
        cl_stability: ``Cl'tot``, the rolling moment in stability axes (zero when the run is a
            steady roll).
        control: The control deflection AVL echoes in degrees.
        cl_p: ``Clp``, the stability-axis rolling-moment derivative with respect to ``p'b/2V``, at
            the airplane's state without roll and without deflection and the same ``C_L``.
        cl_delta: ``Cld01``, the rolling-moment derivative with respect to the aileron in
            degrees, at that state.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    p_hat: float
    cl: float
    cl_stability: float
    control: float
    cl_p: float
    cl_delta: float


class LateralOutput(BaseModel):
    """What the kernel reads from an AVL run for the lateral-directional derivatives.

    The six derivatives are AVL's stability-axis values, ``C_l,beta`` and ``C_n,beta`` per radian of
    sideslip, the rate derivatives per ``p'b/2V`` and ``r'b/2V``.

    Attributes:
        cl: The total lift coefficient AVL trimmed to.
        c_l_beta: ``Clb``.
        c_n_beta: ``Cnb``.
        c_l_p: ``Clp``.
        c_n_p: ``Cnp``.
        c_l_r: ``Clr``.
        c_n_r: ``Cnr``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cl: float
    c_l_beta: float
    c_n_beta: float
    c_l_p: float
    c_n_p: float
    c_l_r: float
    c_n_r: float


class HingeOutput(BaseModel):
    """What the kernel reads from a hinge-moment AVL run.

    Attributes:
        cl: The total lift coefficient AVL trimmed to.
        controls: The deflection AVL echoes per control name, in degrees.
        moments: ``Chinge`` per control name: the hinge moment referred to ``S_ref * c_ref``, positive
            in the sense of a positive deflection (``avl_doc.txt:752-753``).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cl: float
    controls: dict[str, float]
    moments: dict[str, float]


class TrimOutput(BaseModel):
    """What the kernel reads from a trim run: the state at rest, its derivatives, the trimmed state.

    The state at rest has the pitch control at zero and the same lift coefficient; its
    derivatives are AVL's stability-axis values, per radian of angle of attack and per degree of
    the pitch control, about the moment reference of the run.

    Attributes:
        delta: The pitch control AVL echoes for the trimmed state, in degrees.
        alpha: The angle of attack of the trimmed state in degrees.
        cl: ``CLtot`` of the trimmed state.
        cm: ``Cmtot`` of the trimmed state (zero when the run is trimmed).
        cl_rest: ``CLtot`` of the state at rest.
        cm_rest: ``Cmtot`` of the state at rest.
        cl_alpha: ``CLa``.
        cm_alpha: ``Cma``.
        cl_delta: ``CLd0<k>`` of the pitch control.
        cm_delta: ``Cmd0<k>`` of the pitch control.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    delta: float
    alpha: float
    cl: float
    cm: float
    cl_rest: float
    cm_rest: float
    cl_alpha: float
    cm_alpha: float
    cl_delta: float
    cm_delta: float


class AvlOutput(BaseModel):
    """What the kernel reads from an AVL run.

    Attributes:
        x_np: x of the neutral point in m.
        cl: The total lift coefficient AVL trimmed to.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    x_np: float
    cl: float


class LoadsOutput(BaseModel):
    """The spanwise loads of the first surface of a run, normalised by AVL (per ``q``).

    The first surface is the right half of the main wing as the mesh writes it (root to tip); the
    mirrored half is a separate surface that is not read.

    Attributes:
        cl: The total lift coefficient AVL trimmed to.
        y_strip: The strip positions ``Y`` in m (leading edge of the strip, root to tip).
        c_cl: ``c * c_cl`` per strip in m: the normal force per unit span divided by ``q``.
        y_station: ``Y`` in m of the rows of the shear and bending table: the root, every strip,
            the tip.
        shear: ``Vz / q`` in m^2 per row (``Vz / (q Sref)`` times ``Sref``).
        moment: ``Mx / q`` in m^3 per row, about the surface root for the first row.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    cl: float
    y_strip: tuple[float, ...]
    c_cl: tuple[float, ...]
    y_station: tuple[float, ...]
    shear: tuple[float, ...]
    moment: tuple[float, ...]


def airfoil_file_name(index: int) -> str:
    """The file name of the contour of airfoil ``index``."""
    return f"af{index}.dat"


def body_file_name(index: int) -> str:
    """The file name of the outline of body ``index``."""
    return f"body{index}.dat"


def airfoil_file(name: str, coordinates: Sequence[tuple[float, float]]) -> str:
    """The contour file text: Selig order, chord 1.

    Args:
        name: Label on the first line.
        coordinates: Points (x, y) with x in [0, 1].

    Returns:
        The file text.

    Raises:
        ValueError: If a point lies outside the unit chord (AVL then returns nonsense).
    """
    margin = config().avl_contour_margin.value
    for x, _ in coordinates:
        if not -margin <= x <= 1.0 + margin:
            msg = f"airfoil point x = {x} lies outside the unit chord"
            raise ValueError(msg)
    body = "\n".join(f"{x:.8f} {y:.8f}" for x, y in coordinates)
    return f"{name}\n{body}\n"


def avl_geometry(
    surfaces: Sequence[MeshSurface],
    claf: Sequence[float],
    *,
    n_chord: int,
    s_ref: float,
    c_ref: float,
    b_ref: float,
    xyz_ref: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bodies: Sequence[MeshBody] = (),
) -> str:
    """The ``.avl`` text of an airplane at Mach 0.

    Args:
        surfaces: The aligned mesh.
        claf: ``CLAF`` per airfoil index.
        n_chord: Chordwise vortices.
        s_ref: Reference area in m^2.
        c_ref: Reference chord in m.
        b_ref: Reference span in m.
        xyz_ref: The moment and rotation reference point in m (the origin for the neutral point,
            which does not depend on it; the airplane's own for a roll, which does).
        bodies: The fuselages as round bodies, each read from its own file
            (:func:`body_file_name`, :func:`aero_kernel.solvers.avl_body.body_file_text`).

    Returns:
        The file text.
    """
    lines = [
        "airplane",
        "#Mach",
        "0.0",
        "#IYsym   IZsym   Zsym",
        "0   0   0.0",
        "#Sref    Cref    Bref",
        f"{s_ref!r} {c_ref!r} {b_ref!r}",
        "#Xref    Yref    Zref",
        f"{xyz_ref[0]!r} {xyz_ref[1]!r} {xyz_ref[2]!r}",
        "# CDp",
        "0.0",
    ]
    for surface in surfaces:
        lines += [
            "#" + "=" * 60,
            "SURFACE",
            surface.name,
            "#Nchordwise  Cspace",
            f"{surface.n_chord or n_chord}   {CHORD_SPACING}",
        ]
        if surface.component is not None:
            lines += ["COMPONENT", f"{surface.component}"]
        if surface.symmetric:
            lines += ["YDUPLICATE", "0.0"]
        for section in surface.sections:
            lines += [
                "SECTION",
                "#Xle    Yle    Zle     Chord   Ainc  Nspanwise  Sspace",
                f"{section.x!r} {section.y!r} {section.z!r} {section.chord!r} {section.twist!r}   {_STRIP}",
                "AFIL"
                if section.chord_range is None
                else "AFIL {} {}".format(*section.chord_range),
                airfoil_file_name(section.airfoil),
                "CLAF",
                f"{claf[section.airfoil]!r}",
            ]
            for control in section.controls():
                lines += [
                    "CONTROL",
                    f"{control.name} {control.gain!r} {control.x_hinge!r} "
                    f"{control.hinge_vector[0]!r} {control.hinge_vector[1]!r} "
                    f"{control.hinge_vector[2]!r} {control.sgn_dup}",
                ]
    for index, body in enumerate(bodies):
        lines += [
            "#" + "=" * 60,
            "BODY",
            body.name,
            "#Nbody  Bspace",
            f"{BODY_NODES}   {BODY_SPACING}",
            "TRANSLATE",
            f"{body.origin[0]!r} {body.origin[1]!r} {body.origin[2]!r}",
            "BFIL",
            body_file_name(index),
        ]
    return "\n".join(lines) + "\n"


def avl_commands(cl: float, core_ratio: float) -> str:
    """The OPER dialogue: vortex core ratio, ``C_L`` constraint, run, stability derivatives."""
    return f"oper\no\nc\n{core_ratio}\n\na c {cl!r}\nx\nst\n\n\nquit\n"


def avl_lateral_commands(
    cl: float, core_ratio: float, *, order: Sequence[str] = (), flap_deg: float = 0.0
) -> str:
    """The OPER dialogue of the lateral derivatives: ``C_L`` constraint, held flap, run, derivatives.

    The only control a lateral run holds is the symmetric flap of the configuration, at its
    deflection; a file without controls gives the plain dialogue of :func:`avl_commands`.

    Args:
        cl: The lift coefficient.
        core_ratio: The vortex core ratio.
        order: The control names in AVL's numbering (:func:`control_order`), flap only.
        flap_deg: The flap deflection in degrees.

    Returns:
        The command text.
    """
    held = "".join(f"d{index} d{index} {flap_deg!r}\n" for index, _ in enumerate(order, start=1))
    return f"oper\no\nc\n{core_ratio}\n\na c {cl!r}\n{held}x\nst\n\n\nquit\n"


def avl_loads_commands(cl: float, core_ratio: float) -> str:
    """The OPER dialogue of the spanwise loads: vortex core ratio, ``C_L`` constraint, run, ``FS``, ``VM``."""
    return (
        f"oper\no\nc\n{core_ratio}\n\na c {cl!r}\nx\n"
        f"fs {STRIP_FORCES_FILE}\nvm {SHEAR_MOMENT_FILE}\n\nquit\n"
    )


def control_order(surfaces: Sequence[MeshSurface]) -> tuple[str, ...]:
    """The control variables of the file in AVL's numbering: the order of first appearance.

    AVL numbers its controls ``d1``, ``d2``, ... by the first CONTROL line that names them, scanning
    the surfaces and sections in file order, so the commands are built from the same scan that
    :func:`avl_geometry` writes.

    Args:
        surfaces: The mesh as written.

    Returns:
        The distinct control names, ``d1`` first.
    """
    names: list[str] = []
    for surface in surfaces:
        for section in surface.sections:
            for control in section.controls():
                if control.name not in names:
                    names.append(control.name)
    return tuple(names)


def avl_roll_commands(
    cl: float,
    core_ratio: float,
    delta_deg: float,
    *,
    order: Sequence[str] = (ROLL_CONTROL,),
    flap_deg: float = 0.0,
) -> str:
    """The OPER dialogue of a steady roll.

    Constrains ``C_L``, the stability-axis rolling moment to zero (``r rm 0``), the roll control to
    the command and a flap control to the flap deflection of the configuration, and runs: the roll
    rate is the result, in AVL's default stability axes (``avl.f:652``). Then it holds the roll rate
    (``r r 0``) and the roll control at zero with the flap unchanged, runs again and prints the
    stability derivatives of that state, from which the adapter forms the linearised roll rate
    ``-Cld0k * delta / Clp`` as a consistency check of the first result.

    Args:
        cl: The lift coefficient.
        core_ratio: The vortex core ratio.
        delta_deg: The roll command in degrees.
        order: The control names in AVL's numbering (:func:`control_order`).
        flap_deg: The flap deflection in degrees, for the flap control if the file has one.
    """

    def constraints(roll: str) -> str:
        values = {ROLL_CONTROL: roll, FLAP_CONTROL: f"{flap_deg!r}"}
        return "".join(
            f"d{index} d{index} {values[name]}\n" for index, name in enumerate(order, start=1)
        )

    return (
        f"oper\no\nc\n{core_ratio}\n\na c {cl!r}\nr rm 0\n{constraints(f'{delta_deg!r}')}x\n"
        f"r r 0\n{constraints('0')}x\nst\n\n\nquit\n"
    )


def avl_hinge_commands(
    cl: float, core_ratio: float, values: Mapping[str, float], *, order: Sequence[str]
) -> str:
    """The OPER dialogue of a hinge-moment run: ``C_L`` constraint, every control driven, run, ``HM``.

    The pitching moment is not constrained: the angle of attack comes from the lift alone, and only
    the controls of the role are deflected (canon ``control-surface-hinge-moments``). After ``HM``
    the strip forces are written to :data:`HINGE_STRIPS_FILE` in full precision (``MRF``, ``FS``),
    for the transfer of a moment to an axis ahead of the leading edge. The forces on the trailing
    legs are switched off (OPER option ``T``, ``aoper.f:1421-1428``): ``Chinge`` sums the bound
    vortices only (``aero.f:411-420``, the trailing legs at ``aero.f:439-610`` add to the strip
    forces but not to it), so the strip forces must too. At zero sideslip and rotation the legs
    carry no lift (their force is ``2 Gamma V x l`` with ``l`` along x, so it has no x or z part
    and moves neither ``CLtot`` nor ``Chinge``).

    Args:
        cl: The lift coefficient.
        core_ratio: The vortex core ratio.
        values: The deflection of each control in degrees, by control name.
        order: The control names in AVL's numbering (:func:`control_order`).

    Returns:
        The command text.

    Raises:
        KeyError: If a control of ``order`` has no value (a defect of the caller).
    """
    driven = "".join(f"d{index} d{index} {values[name]!r}\n" for index, name in enumerate(order, 1))
    return (
        f"oper\no\nc\n{core_ratio}\nt\n\na c {cl!r}\n{driven}x\nhm\n\n"
        f"mrf\nfs {HINGE_STRIPS_FILE}\n\nquit\n"
    )


def avl_trim_commands(
    cl: float, core_ratio: float, *, order: Sequence[str], flap_deg: float = 0.0
) -> str:
    """The OPER dialogue of a trim run (canon ``elevator-trim``).

    Constrains ``C_L`` and holds a flap control at the flap deflection of the configuration. First
    the pitch control is held at zero, the case is run and the stability derivatives of that state
    are printed (``st``); then the pitch control is constrained indirectly to zero pitching moment
    (``d<k> pm 0``, ``avl_doc.txt:1460-1555``) and the case is run again: the control value AVL
    prints is the trimmed deflection. The state at rest gives the adapter the linear solution the
    trimmed one is checked against.

    Args:
        cl: The lift coefficient.
        core_ratio: The vortex core ratio.
        order: The control names in AVL's numbering (:func:`control_order`); it holds
            :data:`aero_kernel.solvers.avl_hinge.PITCH_CONTROL`.
        flap_deg: The flap deflection in degrees, for the flap control if the file has one.

    Returns:
        The command text.

    Raises:
        ValueError: If ``order`` has no pitch control (a defect of the caller).
    """
    pitch = order.index(PITCH_CONTROL) + 1
    values = {PITCH_CONTROL: "0", FLAP_CONTROL: f"{flap_deg!r}"}
    held = "".join(
        f"d{index} d{index} {values[name]}\n" for index, name in enumerate(order, start=1)
    )
    return f"oper\no\nc\n{core_ratio}\n\na c {cl!r}\n{held}x\nst\n\nd{pitch} pm 0\nx\n\nquit\n"


def _first(text: str, key: str) -> float | None:
    """The first ``key = number`` in the output (AVL also prints derived ratios later)."""
    found = re.search(rf"\b{re.escape(key)}\s*=\s*{_NUMBER}", text)
    return float(found.group(1).replace("D", "E").replace("d", "e")) if found else None


def _last(text: str, key: str) -> float | None:
    """The last ``key = number`` in the output (the state of the last run of a dialogue)."""
    found = re.findall(rf"\b{re.escape(key)}\s*=\s*{_NUMBER}", text)
    return float(found[-1].replace("D", "E").replace("d", "e")) if found else None


def parse_trim_output(text: str, pitch_index: int) -> TrimOutput | None:
    """Read the state at rest, its derivatives and the trimmed state from a trim run.

    The dialogue of :func:`avl_trim_commands` prints the total forces of the state at rest (and
    again with its derivatives), then those of the trimmed state: the first hit of a key is the
    state at rest, the last one after the derivatives the trimmed state.

    Args:
        text: The output.
        pitch_index: The pitch control's number in AVL's numbering, which names its derivatives
            ``CLd0<k>`` and ``Cmd0<k>``.

    Returns:
        The values, or ``None`` if one is missing (a run did not complete).
    """
    _, marker, trimmed = text.partition("Neutral point")
    echo = re.findall(rf"^\s*{re.escape(PITCH_CONTROL)}\s*=\s*{_NUMBER}", trimmed, re.MULTILINE)
    values = {
        "delta": float(echo[-1]) if echo else None,
        "alpha": _last(trimmed, "Alpha"),
        "cl": _last(trimmed, "CLtot"),
        "cm": _last(trimmed, "Cmtot"),
        "cl_rest": _first(text, "CLtot"),
        "cm_rest": _first(text, "Cmtot"),
        "cl_alpha": _first(text, "CLa"),
        "cm_alpha": _first(text, "Cma"),
        "cl_delta": _first(text, f"CLd{pitch_index:02d}"),
        "cm_delta": _first(text, f"Cmd{pitch_index:02d}"),
    }
    if not marker or any(value is None for value in values.values()):
        return None
    return TrimOutput.model_validate(values)


def parse_avl_output(text: str) -> AvlOutput | None:
    """Read ``Xnp`` and ``CLtot`` from the output.

    Returns:
        The values, or ``None`` if one is missing (the run did not complete).
    """
    x_np, cl = _first(text, "Xnp"), _first(text, "CLtot")
    if x_np is None or cl is None:
        return None
    return AvlOutput(x_np=x_np, cl=cl)


def parse_lateral_output(text: str) -> LateralOutput | None:
    """Read ``CLtot`` and the six lateral stability-axis derivatives from the output.

    Returns:
        The values, or ``None`` if one is missing (the run did not complete).
    """
    values = {key: _first(text, key) for key in ("CLtot", "Clb", "Cnb", "Clp", "Cnp", "Clr", "Cnr")}
    if any(value is None for value in values.values()):
        return None
    return LateralOutput.model_validate(
        {
            "cl": values["CLtot"],
            "c_l_beta": values["Clb"],
            "c_n_beta": values["Cnb"],
            "c_l_p": values["Clp"],
            "c_n_p": values["Cnp"],
            "c_l_r": values["Clr"],
            "c_n_r": values["Cnr"],
        }
    )


def parse_flap_echo(text: str) -> float | None:
    """The flap control deflection AVL echoes in degrees, or ``None`` if the output has none."""
    echo = re.search(rf"^\s*{re.escape(FLAP_CONTROL)}\s*=\s*{_NUMBER}", text, re.MULTILINE)
    return None if echo is None else float(echo.group(1))


def parse_hinge_output(text: str, names: Sequence[str]) -> HingeOutput | None:
    """Read ``CLtot``, the echoed controls and the ``Chinge`` table from a hinge-moment run.

    Args:
        text: The output.
        names: The control names the run declared.

    Returns:
        The values, or ``None`` if the lift coefficient, the hinge table or a control is missing
        (the run did not complete).
    """
    cl = _first(text, "CLtot")
    table = text.partition("Control Hinge Moments")[2]
    if cl is None or not table:
        return None
    controls: dict[str, float] = {}
    moments: dict[str, float] = {}
    for name in names:
        echo = re.search(rf"^\s*{re.escape(name)}\s*=\s*{_NUMBER}", text, re.MULTILINE)
        row = re.search(rf"^\s*{re.escape(name)}\s+{_SIGNED}\s*$", table, re.MULTILINE)
        if echo is None or row is None:
            return None
        controls[name] = float(echo.group(1))
        moments[name] = float(row.group(1).replace("D", "E").replace("d", "e"))
    return HingeOutput(cl=cl, controls=controls, moments=moments)


def parse_roll_output(text: str, roll_index: int = 1) -> RollOutput | None:
    """Read ``p'b/2V``, ``CLtot``, ``Cl'tot`` and the control echo from a steady-roll run.

    The first hit of each key is taken: AVL also prints ``pb/2V`` (body axes) before ``p'b/2V``.

    Args:
        text: The output.
        roll_index: The roll control's number in AVL's numbering, which names its derivative
            ``Cld0<k>``.

    Returns:
        The values, or ``None`` if one is missing (the run did not complete).
    """
    p_hat, cl = _first(text, "p'b/2V"), _first(text, "CLtot")
    cl_stability = _first(text, "Cl'tot")
    echo = re.search(rf"^\s*{re.escape(CONTROL_NAME)}\s*=\s*{_NUMBER}", text, re.MULTILINE)
    cl_p, cl_delta = _first(text, "Clp"), _first(text, f"Cld{roll_index:02d}")
    if (
        p_hat is None
        or cl is None
        or cl_stability is None
        or echo is None
        or cl_p is None
        or cl_delta is None
    ):
        return None
    return RollOutput(
        p_hat=p_hat,
        cl=cl,
        cl_stability=cl_stability,
        control=float(echo.group(1)),
        cl_p=cl_p,
        cl_delta=cl_delta,
    )


def _numbers(line: str) -> list[float] | None:
    """The numbers of a table row, or ``None`` if the line holds anything else."""
    cells = line.split()
    try:
        return [float(cell.replace("D", "E").replace("d", "e")) for cell in cells]
    except ValueError:
        return None


def _first_strip_table(text: str) -> tuple[list[float], list[float]] | None:
    """``Yle`` and ``c_cl`` of the strips of the first surface of an AVL strip-force file.

    The table is complete only if it has one row per strip, as the surface header of the same file
    declares (``# Spanwise = N``): a row the reader cannot parse ends the table early, and the
    shorter table is then no result (gh-1444).
    """
    start = text.find("Strip Forces referred to Strip Area, Chord")
    if start < 0:
        return None
    declared = _declared_strips(text[:start])
    if declared is None:
        return None
    y: list[float] = []
    c_cl: list[float] = []
    lines = text[start:].splitlines()[2:]  # the title and the column header
    for line in lines:
        row = _numbers(line)
        if row is None or len(row) < 7:
            break
        y.append(row[2])
        c_cl.append(row[6])
    return (y, c_cl) if len(y) == declared else None


def _declared_strips(header: str) -> int | None:
    """The ``# Spanwise = N`` of the surface header last printed in ``header``, or ``None``."""
    found = re.findall(r"# Spanwise\s*=\s*(\d+)", header)
    return int(found[-1]) if found else None


def _first_shear_table(
    text: str, b_ref: float, s_ref: float, rows: int
) -> tuple[list[float], ...] | None:
    """The ``Y``, ``Vz / q`` and ``Mx / q`` rows of the first surface of an AVL shear-moment file.

    The table is complete only with ``rows`` rows (a row the reader cannot parse ends it early;
    gh-1444). The file normalises ``Y`` by ``B_ref / 2``, the shear by ``q S_ref`` and the moment by
    ``q B_ref S_ref`` (``getvm.f``).
    """
    start = text.find("Mx/(q*Bref*Sref)")
    if start < 0:
        return None
    y: list[float] = []
    shear: list[float] = []
    moment: list[float] = []
    for line in text[start:].splitlines()[1:]:
        row = _numbers(line)
        if row is None or len(row) != 3:
            break
        y.append(row[0] * b_ref / 2.0)
        shear.append(row[1] * s_ref)
        moment.append(row[2] * s_ref * b_ref)
    return (y, shear, moment) if len(y) == rows else None


def parse_loads_output(
    stdout: str, strips: str, shear_moment: str, b_ref: float, s_ref: float
) -> LoadsOutput | None:
    """Read ``CLtot`` of the run and the first surface of the strip-force and shear-moment files.

    ``CLtot`` comes from the run's own output (five decimals); the shear-moment file prints it with
    three.

    Args:
        stdout: The text AVL printed for the run.
        strips: The text of the ``FS`` file.
        shear_moment: The text of the ``VM`` file.
        b_ref: The reference span ``B_ref`` of the run in m.
        s_ref: The reference area ``S_ref`` of the run in m^2.

    Returns:
        The values, or ``None`` if a file is missing a table, a table is cut short (fewer rows than
        the header of the same output declares, gh-1444) or the output has no ``CLtot`` (the run did
        not complete).
    """
    cl = _first(stdout, "CLtot")
    forces = _first_strip_table(strips)
    if cl is None or forces is None:
        return None
    # one row per strip end and the root: the strips plus two, as AVL 3.40 writes it
    table = _first_shear_table(shear_moment, b_ref, s_ref, len(forces[0]) + SHEAR_EXTRA_ROWS)
    if table is None:
        return None
    return LoadsOutput(
        cl=cl,
        y_strip=tuple(forces[0]),
        c_cl=tuple(forces[1]),
        y_station=tuple(table[0]),
        shear=tuple(table[1]),
        moment=tuple(table[2]),
    )


def parse_strip_normal_forces(text: str) -> tuple[tuple[str, tuple[float, ...]], ...] | None:
    """The normal force per dynamic pressure of every strip of every surface, from an ``MRF`` file.

    The ``STRP`` file (``aoutmrf.f:238-316``) lists per surface its title and one row per strip,
    ``j, Xle, Yle, Zle, Chord, Area, c_cl, ...``. ``c_cl`` is ``CNC = c * c_n`` (``aero.f:358``),
    the normal force along the strip normal per unit span over ``q``; times the strip width
    ``Area / Chord`` it is the strip's normal force over ``q`` in m^2.

    Args:
        text: The file text.

    Returns:
        Per surface in file order its title and the strips' normal forces in m^2, or ``None`` if
        the file is not a complete ``STRP`` file (a surface with fewer rows than it declares).
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "STRP":
        return None
    blocks: list[list[str]] = []
    for line in lines[1:]:
        if line.strip() == "SURFACE":
            blocks.append([])
        elif blocks:
            blocks[-1].append(line)
    surfaces = [_surface_normal_forces(block) for block in blocks]
    if any(surface is None for surface in surfaces):
        return None
    return tuple(surface for surface in surfaces if surface is not None)


def _surface_normal_forces(block: Sequence[str]) -> tuple[str, tuple[float, ...]] | None:
    """The title and the strips' normal forces of one ``SURFACE`` block of an ``MRF`` strip file.

    ``None`` if the block has no counts line or fewer strip rows than it declares, or a strip of no
    chord.
    """
    counts = _numbers(block[1].partition("|")[0]) if len(block) > 1 else None
    if counts is None or len(counts) < _SURFACE_COUNTS:
        return None
    strips = [
        row
        for line in block[2:]
        if (row := _numbers(line)) is not None and len(row) == _STRIP_COLUMNS
    ]
    if len(strips) != round(counts[2]) or any(row[4] <= 0.0 for row in strips):
        return None
    return block[0].strip(), tuple(row[6] * row[5] / row[4] for row in strips)

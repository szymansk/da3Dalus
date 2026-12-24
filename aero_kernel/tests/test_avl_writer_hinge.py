"""The OPER dialogue of a hinge-moment run and the reading of its output (ch. 8.8)."""

import math

import pytest
from aero_kernel.solvers.avl_mesh import MeshControl, MeshSection, MeshSurface
from aero_kernel.solvers.avl_writer import (
    HINGE_STRIPS_FILE,
    HingeOutput,
    avl_geometry,
    avl_hinge_commands,
    parse_hinge_output,
    parse_strip_normal_forces,
)

OUTPUT = """
 Operating case:
  CLtot =   0.60000
  c01             =  -5.00000
  c02             =   5.00000
 ---------------------------------------------------------------
 Control Hinge Moments
 (referred to    Sref =  0.1600     Cref =    0.2000)

 Control          Chinge
 ---------------- -----------
 c01                -0.2345E-02
 c02                 0.1234E-01
 ---------------------------------------------------------------
"""


def test_the_commands_constrain_cl_set_every_control_run_and_print_the_hinge_moments() -> None:
    commands = avl_hinge_commands(0.6, 0.25, {"c02": 5.0, "c01": -5.0}, order=("c01", "c02"))
    # gh-1544: the trailing-leg forces are switched off (OPER option t) and the strip forces are
    # written in full precision after the hinge moments (mrf, fs)
    assert commands == (
        "oper\no\nc\n0.25\nt\n\na c 0.6\nd1 d1 -5.0\nd2 d2 5.0\nx\nhm\n\n"
        f"mrf\nfs {HINGE_STRIPS_FILE}\n\nquit\n"
    )


def test_a_control_without_a_value_is_a_defect() -> None:
    with pytest.raises(KeyError):
        avl_hinge_commands(0.6, 0.25, {"c01": 1.0}, order=("c01", "c02"))


def test_the_output_gives_cl_the_echoed_controls_and_the_hinge_moments() -> None:
    output = parse_hinge_output(OUTPUT, ("c01", "c02"))
    assert output == HingeOutput(
        cl=0.6,
        controls={"c01": -5.0, "c02": 5.0},
        moments={"c01": -0.002345, "c02": 0.01234},
    )


def test_an_output_without_the_table_is_not_understood() -> None:
    assert parse_hinge_output(OUTPUT.split("Control Hinge")[0], ("c01", "c02")) is None


def test_an_output_missing_one_control_is_not_understood() -> None:
    assert parse_hinge_output(OUTPUT, ("c01", "c02", "c03")) is None


def test_a_control_hinge_vector_is_written_into_the_control_line() -> None:
    control = MeshControl(
        gain=1.0, x_hinge=0.0, name="c01", sgn_dup=1, hinge_vector=(0.0, 0.0, -1.0)
    )
    section = MeshSection(x=0.0, y=0.0, z=0.0, chord=0.1, twist=0.0, airfoil=0, others=(control,))
    surface = MeshSurface(name="s", symmetric=False, sections=(section, section), component=2)
    text = avl_geometry((surface,), [1.0], n_chord=4, s_ref=1.0, c_ref=1.0, b_ref=1.0)
    assert "CONTROL\nc01 1.0 0.0 0.0 0.0 -1.0 1\n" in text
    assert "COMPONENT\n2\n" in text
    assert "YDUPLICATE" not in text


def strip_row(j: int, chord: float, area: float, c_cl: float) -> str:
    """One strip row of AVL's MRF strip file: j and 14 values in ES23.15."""
    values = [0.1, 0.2, 0.0, chord, area, c_cl, 0.0, 0.5, 0.5, 0.01, 0.0, -0.1, -0.2, 0.3]
    return f"{j:4d}" + "".join(f"{v:23.15E}" for v in values)


def mrf_strips(surfaces: list[tuple[str, list[tuple[float, float, float]]]]) -> str:
    """An MRF strip file (aoutmrf.f:238-316) with the given surfaces and their strips."""
    lines = [
        "STRP",
        "VERSION 1.0",
        "Standard axis orientation,  X fwd, Z down",
        f"{0.16:23.15E}{0.2:23.15E}{0.8:23.15E}      | Sref, Cref, Bref",
        f"{0.0:23.15E}{0.0:23.15E}{0.0:23.15E}      | Xref, Yref, Zref",
        "Surface and Strip Forces by surface (referred to Sref,Cref,Bref about Xref,Yref,Zref)",
        f"{len(surfaces):6d}      | surfaces",
    ]
    first = 1
    for number, (title, strips) in enumerate(surfaces, start=1):
        lines += [
            "SURFACE",
            title,
            f"{number:4d} {8:4d} {len(strips):4d} {first:4d}    | Surface #, # Chordwise, # Spanwise, First strip",
            f"{0.01:23.15E}{0.1:23.15E}   | Surface area Ssurf, Ave. chord Cave",
            "".join(f"{0.1:23.15E}" for _ in range(8)) + "   | CLsurf, Clsurf, ...",
            f"{0.5:23.15E}{0.01:23.15E}   | CL_srf CD_srf; Forces referred to Ssurf, Cave",
            "Strip Forces referred to Strip Area, Chord",
            "j, Xle, Yle, Zle, Chord, Area, c_cl, ai, cl_norm, cl, cd, cdv, cm_c/4, cm_LE, C.P.x/c",
        ]
        lines += [strip_row(first + k, *strip) for k, strip in enumerate(strips)]
        first += len(strips)
    return "\n".join(lines) + "\n"


def test_the_strip_normal_force_is_c_cl_times_the_strip_width() -> None:
    """``c_cl`` is ``c * c_n`` per unit span over q; times the width ``Area / Chord`` it is the
    normal force over q: 0.05 * 0.002 / 0.1 = 0.001 m^2."""
    text = mrf_strips([("Fin aft", [(0.1, 0.002, 0.05), (0.08, 0.0016, -0.02)]), ("Tail", [])])
    found = parse_strip_normal_forces(text)
    assert found is not None
    (title, forces), (empty_title, empty) = found
    assert title == "Fin aft"
    expected = (0.05 * 0.002 / 0.1, -0.02 * 0.0016 / 0.08)
    assert len(forces) == len(expected)
    assert all(math.isclose(f, e, rel_tol=1e-14) for f, e in zip(forces, expected, strict=True))
    assert (empty_title, empty) == ("Tail", ())


def test_a_strip_file_cut_short_is_not_understood() -> None:
    text = mrf_strips([("Fin aft", [(0.1, 0.002, 0.05), (0.08, 0.0016, -0.02)])])
    assert parse_strip_normal_forces("\n".join(text.splitlines()[:-1])) is None


def test_a_file_that_is_not_an_mrf_strip_file_is_not_understood() -> None:
    assert parse_strip_normal_forces("") is None
    assert parse_strip_normal_forces(" Surface and Strip Forces by surface\n") is None


def test_a_surface_block_without_its_counts_is_not_understood() -> None:
    assert parse_strip_normal_forces("STRP\nVERSION 1.0\nSURFACE\nFin aft\n") is None

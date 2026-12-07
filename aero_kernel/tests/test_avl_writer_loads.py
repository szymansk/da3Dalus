"""The OPER dialogue of the spanwise loads and the reading of AVL's FS and VM files (fast tier)."""

import math

import pytest
from aero_kernel.solvers.avl_writer import avl_loads_commands, parse_loads_output

# The files AVL 3.40 wrote for the 0.28 m^2, 1.4 m rectangular test wing at C_L 0.6 (aileron_trainer,
# 24 spanwise strips; the surface "Main (YDUP)" follows in the real files). The first rows are the
# real ones; the rest of each table is generated, so the tables are as long as the header says: the
# strip table has one row per strip, the shear table one more per strip end and the root (gh-1444).
STDOUT = "  Alpha =   4.80337   CLtot =   0.59564\n"
STRIP_COUNT = 24
SHEAR_ROWS = STRIP_COUNT + 2

REAL_STRIP_ROWS = (
    "     1   0.0000   0.0146   0.0000   0.2000   0.0058   0.1392   0.0418   0.6971   0.6971   0.0146   0.0000  -0.0379  -0.2119    0.304",
    "     2   0.0000   0.0437   0.0000   0.2000   0.0058   0.1391   0.0419   0.6966   0.6966   0.0147   0.0000  -0.0379  -0.2117    0.304",
    "     3   0.0000   0.0729   0.0000   0.2000   0.0058   0.1389   0.0422   0.6955   0.6955   0.0147   0.0000  -0.0379  -0.2114    0.304",
)
REAL_SHEAR_ROWS = (
    "    0.0000  0.298353         0.669065E-01",
    "    0.0208  0.291104         0.638364E-01",
)


def strip_row(j: int) -> str:
    """Row ``j`` (1-based) of the strip table: the real rows first, then evenly spaced strips."""
    if j <= len(REAL_STRIP_ROWS):
        return REAL_STRIP_ROWS[j - 1]
    return f"{j:6d}   0.0000{0.0146 + 0.0291 * (j - 1):9.4f}   0.0000   0.2000   0.0058   0.1380   0.0422   0.6900   0.6900   0.0147   0.0000  -0.0379  -0.2110    0.304"


def strip_table(rows: int, declared: int = STRIP_COUNT) -> str:
    """The strip-force file of a mirrored main wing: ``rows`` rows under ``# Spanwise = declared``."""
    body = "\n".join(strip_row(j) for j in range(1, rows + 1))
    return f""" ---------------------------------------------------------------
 Surface and Strip Forces by surface

  Sref = 0.28000       Cref = 0.20000       Bref =  1.4000
  Xref =  0.0000       Yref =  0.0000       Zref =  0.0000

  Surface # 1     Main
     # Chordwise = 10   # Spanwise = {declared}     First strip =  1
     Surface area Ssurf =    0.140000     Ave. chord Cave =    0.200000

 Strip Forces referred to Strip Area, Chord
    j     Xle      Yle      Zle      Chord    Area     c_cl     ai     cl_norm    cl       cd       cdv    cm_c/4     cm_LE   C.P.x/c
{body}

  Surface # 2     Main (YDUP)
     # Chordwise = 10   # Spanwise = {declared}     First strip = {declared + 1}
 Strip Forces referred to Strip Area, Chord
    j     Xle      Yle      Zle      Chord    Area     c_cl     ai     cl_norm    cl       cd       cdv    cm_c/4     cm_LE   C.P.x/c
    {declared + 1}   0.0000  -0.0146   0.0000   0.2000   0.0058   0.9999   0.0418   0.6971   0.6971   0.0146   0.0000  -0.0379   0.2119    0.304
"""


def shear_table(rows: int) -> str:
    """The shear-moment file of a mirrored main wing: ``rows`` rows from the root to the tip."""
    middle = [
        f"    {(k - 1) / (SHEAR_ROWS - 1):6.4f}  {0.29 * (1.0 - k / SHEAR_ROWS):.6f}         0.0{k}E-01"
        for k in range(len(REAL_SHEAR_ROWS), rows - 1)
    ]
    body = "\n".join([*REAL_SHEAR_ROWS, *middle, "    1.0000   0.00000          0.00000"][:rows])
    return f"""
 Shear/q and Bending Moment/q vs Y
  Mach  =    0.000
  alpha =    4.803    CLtot =    0.600
  beta  =    0.000

  Sref  =     0.28000
  Bref  =     1.40000

 Surface:   1
Main
     2Ymin/Bref =    0.0000000000000000
     2Ymax/Bref =    1.0000000000000000
   2Y/Bref      Vz/(q*Sref)      Mx/(q*Bref*Sref)
{body}

 Surface:   2
Main (YDUP)
   2Y/Bref      Vz/(q*Sref)      Mx/(q*Bref*Sref)
    0.0000  0.298353        -0.669065E-01
"""


STRIPS = strip_table(STRIP_COUNT)
SHEAR_MOMENT = shear_table(SHEAR_ROWS)


def test_the_dialogue_solves_for_the_lift_coefficient_and_writes_both_files() -> None:
    assert avl_loads_commands(0.6, 0.25) == (
        "oper\no\nc\n0.25\n\na c 0.6\nx\nfs strips.txt\nvm shearmoment.txt\n\nquit\n"
    )


def test_the_first_surface_is_read_and_the_normalisations_are_undone() -> None:
    """Hand values: y = (2Y/Bref) Bref/2, V/q = Vz/(q Sref) Sref, M/q = Mx/(q Bref Sref) Bref Sref."""
    output = parse_loads_output(STDOUT, STRIPS, SHEAR_MOMENT, b_ref=1.4, s_ref=0.28)
    assert output is not None
    assert output.cl == 0.59564
    assert len(output.y_strip) == STRIP_COUNT
    assert len(output.y_station) == SHEAR_ROWS
    assert output.y_strip[:3] == (0.0146, 0.0437, 0.0729)
    assert output.c_cl[:3] == (0.1392, 0.1391, 0.1389)
    assert output.y_station[:2] == (0.0, 0.0208 * 0.7)
    assert output.y_station[-1] == 0.7
    assert math.isclose(output.shear[0], 0.298353 * 0.28, rel_tol=1e-12)
    assert math.isclose(output.moment[0], 0.0669065 * 0.28 * 1.4, rel_tol=1e-12)
    assert output.shear[-1] == output.moment[-1] == 0.0


def test_a_file_without_its_table_is_not_a_finished_run() -> None:
    assert parse_loads_output(STDOUT, "", SHEAR_MOMENT, b_ref=1.4, s_ref=0.28) is None
    assert parse_loads_output(STDOUT, STRIPS, "", b_ref=1.4, s_ref=0.28) is None
    assert parse_loads_output("", STRIPS, SHEAR_MOMENT, b_ref=1.4, s_ref=0.28) is None


def test_a_strip_table_cut_short_is_not_a_finished_run() -> None:
    """gh-1444: 10 rows under ``# Spanwise = 24`` is a truncated table, not a shorter curve."""
    cut = strip_table(10)
    assert parse_loads_output(STDOUT, cut, SHEAR_MOMENT, b_ref=1.4, s_ref=0.28) is None


def test_a_strip_row_that_cannot_be_read_does_not_shorten_the_curve() -> None:
    """gh-1444: a Fortran overflow in row 10 stops the reader there; the count then disagrees."""
    broken = STRIPS.replace(strip_row(10), strip_row(10).replace("0.1380", "******"))
    assert broken != STRIPS
    assert parse_loads_output(STDOUT, broken, SHEAR_MOMENT, b_ref=1.4, s_ref=0.28) is None


@pytest.mark.parametrize("rows", [3, SHEAR_ROWS - 1, SHEAR_ROWS + 1])
def test_a_shear_table_with_the_wrong_row_count_is_not_a_finished_run(rows: int) -> None:
    table = shear_table(rows)
    assert parse_loads_output(STDOUT, STRIPS, table, b_ref=1.4, s_ref=0.28) is None


def test_the_row_count_follows_the_header_of_the_same_output() -> None:
    """The strip table is checked against its own ``# Spanwise``, not against a mesh the caller wrote."""
    ten = strip_table(10, declared=10)
    found = parse_loads_output(STDOUT, ten, shear_table(12), b_ref=1.4, s_ref=0.28)
    assert found is not None
    assert len(found.y_strip) == 10
    assert len(found.y_station) == 12

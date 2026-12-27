"""The OPER dialogue of a trim run and the reading of its output (ch. 8.8, gh-1619)."""

from aero_kernel.solvers.avl_writer import TrimOutput, avl_trim_commands, parse_trim_output

# What AVL 3.40 prints for the dialogue, shortened to the lines the kernel reads: the state with the
# pitch control at rest and its stability derivatives, then the trimmed state.
REST = """
 Vortex Lattice Output -- Total Forces
  Alpha =   6.92330     pb/2V =  -0.00000     p'b/2V =  -0.00000
  CYtot =   0.00000     Cmtot =  -0.08828
  CLtot =   0.50000
   pitch           =   0.00000
   flap            =  30.00000
 Stability-axis derivatives...
 z' force CL |    CLa =   4.078287    CLb =   0.000000
 y  mom.  Cm |    Cma =  -0.716325    Cmb =  -0.000000
                  pitch        d01     flap         d02
 z' force CL |   CLd01 =   0.009209   CLd02 =   0.020000
 y  mom.  Cm |   Cmd01 =  -0.026116   Cmd02 =  -0.004000
 Neutral point  Xnp =   0.085129
"""
TRIMMED = """
 Vortex Lattice Output -- Total Forces
  Alpha =   7.39142     pb/2V =  -0.00000     p'b/2V =  -0.00000
  CYtot =   0.00000     Cmtot =  -0.00001
  CLtot =   0.50001
   pitch           =  -3.61141
   flap            =  30.00000
"""


def test_the_dialogue_reads_the_derivatives_at_rest_then_trims_the_pitching_moment() -> None:
    commands = avl_trim_commands(0.5, 0.25, order=("pitch",))
    assert commands == "oper\no\nc\n0.25\n\na c 0.5\nd1 d1 0\nx\nst\n\nd1 pm 0\nx\n\nquit\n"


def test_a_held_flap_keeps_its_deflection_in_both_runs_and_the_pitch_control_its_number() -> None:
    commands = avl_trim_commands(0.5, 0.25, order=("flap", "pitch"), flap_deg=30.0)
    assert commands == (
        "oper\no\nc\n0.25\n\na c 0.5\nd1 d1 30.0\nd2 d2 0\nx\nst\n\nd2 pm 0\nx\n\nquit\n"
    )


def test_the_output_gives_the_state_at_rest_the_derivatives_and_the_trimmed_state() -> None:
    assert parse_trim_output(REST + TRIMMED, 1) == TrimOutput(
        delta=-3.61141,
        alpha=7.39142,
        cl=0.50001,
        cm=-0.00001,
        cl_rest=0.5,
        cm_rest=-0.08828,
        cl_alpha=4.078287,
        cm_alpha=-0.716325,
        cl_delta=0.009209,
        cm_delta=-0.026116,
    )


def test_the_derivatives_are_those_of_the_pitch_controls_number() -> None:
    swapped = REST.replace("pitch        d01     flap         d02", "flap d01 pitch d02")
    output = parse_trim_output(swapped + TRIMMED, 2)
    assert output is not None
    assert output.cl_delta == 0.02
    assert output.cm_delta == -0.004


def test_an_output_without_the_trimmed_run_is_not_understood() -> None:
    assert parse_trim_output(REST, 1) is None


def test_an_output_without_the_derivatives_is_not_understood() -> None:
    assert parse_trim_output(REST.split("Stability-axis")[0] + TRIMMED, 1) is None

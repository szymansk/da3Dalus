"""The elevator deflection that trims level flight, and the reserve it leaves of a given deflection."""

from _svg import Svg

CAPTION = (
    "Level flight is trimmed when the lift carries the weight and the pitching moment about the "
    "centre of gravity is zero; the elevator deflection that does it is delta_e,trim (trailing "
    "edge down positive, so a nose-up trim is negative). The reserve is the share of a given "
    "nose-up deflection that the trim leaves, r = 1 - delta_e,trim / delta_e,up. Hand example."
)

# The example aircraft: a rectangular wing (span 0.8 m, chord 0.2 m, leading edge at x = 0) with a
# rectangular tail (span 0.3 m, chord 0.1 m, leading edge at x = 0.6 m) and a fin, NACA 0012, the
# elevator hinged at 60 % of the tail chord. The state: C_L = 0.5 about x_cg = 0.05 m.
CL = 0.5
X_CG = 0.05
# What AVL 3.40 prints for that state with the elevator at rest (the aero tier measures them again,
# aero_kernel/tests/test_elevator_trim_aero.py): the pitching moment and the stability derivatives,
# per radian of angle of attack and per degree of elevator.
CM_REST = -0.08828
CL_ALPHA = 4.078287
CM_ALPHA = -0.716325
CL_DELTA = 0.009209
CM_DELTA = -0.026116
# The nose-up deflection the designer gives (a design input, never read from a stop).
DELTA_UP = -20.0


def control_effect() -> float:
    """Pitching moment per degree of elevator at constant lift: C_m,delta - C_m,alpha C_L,delta / C_L,alpha."""
    return CM_DELTA - CM_ALPHA * CL_DELTA / CL_ALPHA


def delta_trim() -> float:
    """The deflection in degrees that cancels the moment at rest at the same lift (Sadraey Eq. 12.90, T z_T = 0)."""
    return -CM_REST / control_effect()


def reserve() -> float:
    """The share of the given nose-up deflection the trim leaves."""
    return 1.0 - delta_trim() / DELTA_UP


def build() -> str:
    """The figure as SVG text."""
    svg = Svg(900, 430, "Elevator trim and elevator reserve", CAPTION)
    trim, share = delta_trim(), delta_trim() / DELTA_UP
    # side view, nose to the left
    axis_y, nose, tail_end = 170.0, 70.0, 520.0
    svg.line(nose, axis_y, tail_end, axis_y, "fg-thin fg-dash")
    wing_x, wing_c = 130.0, 110.0
    svg.rect(wing_x, axis_y - 9, wing_c, 18, "fg-wing", 9)
    svg.text(wing_x + wing_c / 2, axis_y + 32, "wing", "fg-m", "middle")
    tail_x, tail_c, hinge = 420.0, 60.0, 0.6
    hinge_x = tail_x + hinge * tail_c
    svg.rect(tail_x, axis_y - 5, hinge * tail_c, 10, "fg-wing", 5)
    # the elevator, trailing edge up (drawn steeper than the angle, for legibility)
    tip = (tail_x + tail_c + 8, axis_y - 22)
    svg.poly([(hinge_x, axis_y - 5), tip, (hinge_x, axis_y + 5)], "fg-accf")
    svg.line(hinge_x, axis_y, tail_x + tail_c + 14, axis_y, "fg-thin fg-dash")
    svg.text(
        tail_x + tail_c / 2, axis_y - 52, f"delta_e,trim = {trim:.2f} deg", "fg-acct", "middle"
    )
    svg.text(tail_x + tail_c / 2, axis_y - 36, "(trailing edge up: negative)", "fg-m", "middle")
    svg.text(tail_x + tail_c / 2, axis_y + 32, "tail with elevator", "fg-m", "middle")
    # forces
    lift_x = wing_x + 0.25 * wing_c
    svg.arrow(lift_x, axis_y - 12, lift_x, axis_y - 92, "fg-good", "fg-goodf")
    svg.text(lift_x + 8, axis_y - 84, "lift, C_L = m g / (q S_ref)", "fg-t")
    cg_x = wing_x + X_CG / 0.2 * wing_c
    svg.circle(cg_x, axis_y, 5, "fg-badf")
    svg.arrow(cg_x, axis_y + 6, cg_x, axis_y + 76, "fg-bad", "fg-badf")
    svg.text(cg_x + 8, axis_y + 72, "m g at x_cg (the moment reference)", "fg-badt")
    tail_force_x = tail_x + 0.5 * tail_c
    svg.arrow(tail_force_x, axis_y + 8, tail_force_x, axis_y + 58, "fg-acc", "fg-accf")
    svg.text(tail_force_x + 8, axis_y + 58, "tail load", "fg-acct")
    svg.text(nose, 44, "Trim: two balances, two unknowns (alpha, delta_e)", "fg-h")
    svg.text(
        nose,
        64,
        "C_L(alpha, delta_e) = m g / (q S_ref)   and   C_m(alpha, delta_e; x_cg) = 0",
        "fg-t",
    )
    # the numbers
    left = 560.0
    svg.text(left, 44, "Hand example (AVL's derivatives at rest)", "fg-h")
    rows = [
        f"C_L = {CL:g},  x_cg = {X_CG:g} m",
        f"C_m at delta_e = 0:  {CM_REST:.5f}",
        f"C_L,alpha = {CL_ALPHA:.3f} /rad,  C_m,alpha = {CM_ALPHA:.3f} /rad",
        f"C_L,delta = {CL_DELTA:.6f} /deg,  C_m,delta = {CM_DELTA:.6f} /deg",
        "delta_e,trim = -C_m,rest /",
        "    (C_m,delta - C_m,alpha C_L,delta / C_L,alpha)",
        f"    = {trim:.2f} deg",
    ]
    for index, row in enumerate(rows):
        svg.text(left, 66 + 18 * index, row, "fg-t" if index < 4 else "fg-acct")
    svg.text(
        left,
        66 + 18 * len(rows) + 4,
        "(Sadraey Eq. 12.90 at equal lift, thrust moment zero)",
        "fg-m",
    )
    # the reserve bar
    bar_y, bar_left, bar_right = 330.0, 110.0, 610.0
    used = bar_left + share * (bar_right - bar_left)
    svg.text(
        nose,
        bar_y - 34,
        "Reserve: the share of the given nose-up deflection left by the trim",
        "fg-h",
    )
    svg.rect(bar_left, bar_y - 10, bar_right - bar_left, 20, "fg-box")
    svg.rect(bar_left, bar_y - 10, used - bar_left, 20, "fg-accf")
    svg.text(bar_left, bar_y + 28, "0 deg", "fg-m", "middle")
    svg.text(bar_right, bar_y + 28, f"delta_e,up = {DELTA_UP:g} deg (given)", "fg-m", "middle")
    svg.text(used, bar_y - 16, f"delta_e,trim = {trim:.2f} deg", "fg-acct", "middle")
    svg.dim(
        used,
        bar_y + 48,
        bar_right,
        bar_y + 48,
        f"r = 1 - ({trim:.2f}) / ({DELTA_UP:g}) = {reserve():.2f}",
        "fg-good",
        "fg-goodf",
        "fg-t",
        16,
    )
    svg.text(
        nose,
        418,
        "r = 1: nothing used.  r = 0: all of it.  r < 0: the trim needs more than was given.  "
        "r > 1: the trim is nose-down.  Thrust is not in the balance.",
        "fg-m",
    )
    return svg.render()

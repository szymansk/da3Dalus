"""The postconditions of stall-speed, on hand-made polars (canon K32, Q25)."""

import math
from collections.abc import Mapping
from itertools import pairwise

import pytest
from aero_kernel.formulas.stall_speed import (
    alpha_range_past_inverted_stall,
    cl_max_at_stall_reynolds_number,
    optimum_at_main_cl_peak,
    optimum_at_main_cl_trough,
    sweep_grid,
)
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.schema import Polar

RHO, MASS, GRAVITY = 1.225, 1.5, 9.81
STEP = 0.25


def plane() -> AirplaneGeometry:
    """Reference area 2 * 0.7 m * 0.2 m = 0.28 m^2 (projected, mirrored)."""
    sections = [
        {"xyz_le": [0.0, y, 0.0], "chord": 0.2, "twist": 0.0, "airfoil": "naca2412"}
        for y in (0.0, 0.7)
    ]
    wing = {"name": "Main", "surface_type": "main_wing", "x_secs": sections}
    return AirplaneGeometry.model_validate({"name": "t", "wings": {"Main": wing}})


def upright_polar(peak_at: float = 15.75, peak: float = 1.19) -> Polar:
    """A lift curve that rises to ``peak`` at ``peak_at`` deg, falls to a plateau and rises again."""
    alphas = [a * STEP for a in range(-20, 101)]  # -5 .. 25 deg

    def cl(alpha: float) -> float:
        if alpha <= peak_at:
            return peak - 0.1 * (peak_at - alpha) * 0.4
        return max(peak - 0.2 * (alpha - peak_at), 0.8) + (
            0.02 * (alpha - 22.0) if alpha > 22.0 else 0.0
        )

    return Polar(
        alpha_deg=tuple(alphas),
        cl=tuple(cl(a) for a in alphas),
        cd=(0.05,) * len(alphas),
    )


def x_of(n: float = 1.0) -> Mapping[str, object]:
    return {"airplane": plane(), "m": MASS, "g": GRAVITY, "n_load": n, "rho": RHO}


def y_of(polar: Polar, alpha_s: float, n: float = 1.0) -> dict[str, object]:
    cl = polar.cl[polar.alpha_deg.index(alpha_s)]
    v_s = math.sqrt(2.0 * abs(n) * MASS * GRAVITY / (RHO * 0.28 * abs(cl)))
    return {"v_s": v_s, "cl_max": cl, "alpha_s": alpha_s, "polar": polar}


def test_the_probe_holds_when_the_lift_balance_closes_at_the_polar_sample() -> None:
    polar = upright_polar()
    assert cl_max_at_stall_reynolds_number(x_of(), y_of(polar, 15.75)).state == "held"


def test_the_probe_is_violated_when_v_s_does_not_close_the_lift_balance() -> None:
    polar = upright_polar()
    y = y_of(polar, 15.75)
    y["v_s"] = float(y["v_s"]) * 1.01  # type: ignore[arg-type]  # the value is a float
    result = cl_max_at_stall_reynolds_number(x_of(), y)
    assert result.state == "violated"
    assert "V_S" in result.message


def test_the_probe_is_violated_when_cl_max_is_not_the_polar_value_at_alpha_s() -> None:
    polar = upright_polar()
    y = y_of(polar, 15.75)
    y["cl_max"] = float(y["cl_max"]) + 0.01  # type: ignore[arg-type]
    assert cl_max_at_stall_reynolds_number(x_of(), y).state == "violated"


def test_the_probe_is_violated_when_alpha_s_is_not_a_sample_of_the_polar() -> None:
    polar = upright_polar()
    y = y_of(polar, 15.75)
    y["alpha_s"] = 15.8
    assert cl_max_at_stall_reynolds_number(x_of(), y).state == "violated"


def test_the_probe_of_inverted_flight_uses_the_magnitudes() -> None:
    alphas = [a * STEP for a in range(-60, 21)]  # -15 .. 5 deg
    cl = [-0.7 + 0.03 * (a + 10.0) ** 2 / 10.0 * (1 if a > -10 else 0.3) for a in alphas]
    polar = Polar(alpha_deg=tuple(alphas), cl=tuple(cl), cd=(0.05,) * len(cl))
    y = y_of(polar, -10.0, n=-1.0)
    assert cl_max_at_stall_reynolds_number(x_of(-1.0), y).state == "held"


def test_the_main_peak_check_holds_when_alpha_s_is_at_the_only_sampled_peak() -> None:
    polar = upright_polar()
    assert optimum_at_main_cl_peak(x_of(), y_of(polar, 15.75)).state == "held"


def test_the_main_peak_check_is_violated_on_the_later_lower_branch() -> None:
    """The BRYAN failure: IPOPT found the second maximum (23 deg) instead of the first (12 deg)."""
    polar = upright_polar()
    result = optimum_at_main_cl_peak(x_of(), y_of(polar, 23.0))
    assert result.state == "violated"


def test_the_main_peak_check_is_violated_when_the_curve_never_turns() -> None:
    alphas = tuple(a * STEP for a in range(0, 41))
    polar = Polar(
        alpha_deg=alphas,
        cl=tuple(0.1 * i * STEP for i in range(41)),
        cd=(0.05,) * 41,
    )
    assert optimum_at_main_cl_peak(x_of(), y_of(polar, 5.0)).state == "violated"


def inverted_polar(trough_at: float = -10.0) -> Polar:
    alphas = [a * STEP for a in range(-60, 21)]  # -15 .. 5 deg
    cl = [-0.7 + 0.02 * abs(a - trough_at) for a in alphas]
    return Polar(alpha_deg=tuple(alphas), cl=tuple(cl), cd=(0.05,) * 81)


def test_the_main_trough_check_holds_at_the_only_sampled_trough() -> None:
    polar = inverted_polar()
    assert optimum_at_main_cl_trough(x_of(-1.0), y_of(polar, -10.0, n=-1.0)).state == "held"


def test_the_main_trough_check_is_violated_away_from_the_trough() -> None:
    polar = inverted_polar()
    assert optimum_at_main_cl_trough(x_of(-1.0), y_of(polar, -5.0, n=-1.0)).state == "violated"


def test_the_inverted_range_check_holds_when_the_trough_is_inside_the_sweep() -> None:
    assert (
        alpha_range_past_inverted_stall(x_of(-1.0), y_of(inverted_polar(), -10.0, -1.0)).state
        == "held"
    )


def test_the_inverted_range_check_is_violated_when_the_trough_is_on_the_boundary() -> None:
    """A boundary sample is never passed off as C_L,min (ADR 0020)."""
    polar = inverted_polar(trough_at=-15.0)  # the curve still falls at the first sample
    result = alpha_range_past_inverted_stall(x_of(-1.0), y_of(polar, -15.0, n=-1.0))
    assert result.state == "violated"


@pytest.mark.parametrize("check", [optimum_at_main_cl_peak, optimum_at_main_cl_trough])
def test_the_extremum_checks_are_unchecked_without_a_polar(check: object) -> None:
    y: dict[str, object] = {"v_s": 8.0, "cl_max": 1.2, "alpha_s": 15.0, "polar": None}
    assert check(x_of(), y).state == "unchecked"  # type: ignore[operator]


def peak_y(alpha_s: float, cl_max: float) -> dict[str, object]:
    """A result whose polar peaks at 15.75 deg (C_L 1.19), with a chosen optimum."""
    polar = upright_polar()
    return {"v_s": 8.0, "cl_max": cl_max, "alpha_s": alpha_s, "polar": polar}


def trough_y(alpha_s: float, cl_max: float) -> dict[str, object]:
    return {"v_s": 8.0, "cl_max": cl_max, "alpha_s": alpha_s, "polar": inverted_polar()}


def test_the_peak_check_is_violated_when_cl_max_falls_short_of_the_sampled_peak() -> None:
    sampled = upright_polar()
    peak = sampled.cl[sampled.alpha_deg.index(15.75)]
    result = optimum_at_main_cl_peak(x_of(), peak_y(15.75, peak - 1e-3))
    assert result.state == "violated"
    assert "short of the main sampled peak" in result.message


def test_the_peak_check_tolerates_numerical_noise_below_the_sampled_peak() -> None:
    sampled = upright_polar()
    peak = sampled.cl[sampled.alpha_deg.index(15.75)]
    assert optimum_at_main_cl_peak(x_of(), peak_y(15.75, peak - 1e-7)).state == "held"
    assert optimum_at_main_cl_peak(x_of(), peak_y(15.75, peak + 1e-3)).state == "held"


def test_the_trough_check_is_violated_when_cl_max_lies_above_the_sampled_trough() -> None:
    sampled = inverted_polar()
    trough = sampled.cl[sampled.alpha_deg.index(-10.0)]
    result = optimum_at_main_cl_trough(x_of(-1.0), trough_y(-10.0, trough + 1e-3))
    assert result.state == "violated"
    assert "short of the main sampled trough" in result.message


def test_the_trough_check_tolerates_numerical_noise_above_the_sampled_trough() -> None:
    sampled = inverted_polar()
    trough = sampled.cl[sampled.alpha_deg.index(-10.0)]
    assert optimum_at_main_cl_trough(x_of(-1.0), trough_y(-10.0, trough + 1e-7)).state == "held"
    assert optimum_at_main_cl_trough(x_of(-1.0), trough_y(-10.0, trough - 1e-3)).state == "held"


def test_the_peak_window_is_one_sweep_step() -> None:
    """alpha_S 0.25 deg from the sampled peak is held, 0.5 deg is another branch."""
    sampled = upright_polar()
    peak = sampled.cl[sampled.alpha_deg.index(15.75)]
    assert optimum_at_main_cl_peak(x_of(), peak_y(16.0, peak)).state == "held"
    assert optimum_at_main_cl_peak(x_of(), peak_y(15.5, peak)).state == "held"
    assert optimum_at_main_cl_peak(x_of(), peak_y(16.25, peak)).state == "violated"
    assert optimum_at_main_cl_peak(x_of(), peak_y(15.25, peak)).state == "violated"


def test_the_trough_window_is_one_sweep_step() -> None:
    sampled = inverted_polar()
    trough = sampled.cl[sampled.alpha_deg.index(-10.0)]
    assert optimum_at_main_cl_trough(x_of(-1.0), trough_y(-9.75, trough)).state == "held"
    assert optimum_at_main_cl_trough(x_of(-1.0), trough_y(-10.25, trough)).state == "held"
    assert optimum_at_main_cl_trough(x_of(-1.0), trough_y(-9.5, trough)).state == "violated"
    assert optimum_at_main_cl_trough(x_of(-1.0), trough_y(-10.5, trough)).state == "violated"


# --- the main maximum, not the first local one (maintainer 2026-11-27, gh-1423) -------------------


def shoulder_polar(
    shoulder: float = 1.21, main: float = 1.34, plateau: float = 1.07, end: float = 1.0
) -> Polar:
    """The Avistar shape on -5..25 deg: a shoulder at 8 deg, the main maximum at 16.5 deg, a
    post-stall maximum at 23 deg and the value ``end`` at 25 deg. Piecewise linear between the knots
    (alpha, C_L): (-5, -0.2), (8, shoulder), (8.5, shoulder - 0.01), (16.5, main), (20, 0.9),
    (23, plateau), (24.75, 0.95), (25, end)."""
    knots = [
        (-5.0, -0.2),
        (8.0, shoulder),
        (8.5, shoulder - 0.01),
        (16.5, main),
        (20.0, 0.9),
        (23.0, plateau),
        (24.75, 0.95),
        (25.0, end),
    ]
    alphas = [a * STEP for a in range(-20, 101)]

    def cl(alpha: float) -> float:
        for (a0, c0), (a1, c1) in pairwise(knots):
            if alpha <= a1:
                return c0 + (c1 - c0) * (alpha - a0) / (a1 - a0)
        return knots[-1][1]

    return Polar(alpha_deg=tuple(alphas), cl=tuple(cl(a) for a in alphas), cd=(0.05,) * len(alphas))


def test_the_peak_check_holds_at_the_main_maximum_behind_a_shoulder() -> None:
    """The first local maximum (1.21 at 8 deg) is a shoulder; the stall is at 1.34 at 16.5 deg."""
    polar = shoulder_polar()
    result = optimum_at_main_cl_peak(x_of(), y_of(polar, 16.5))
    assert result.state == "held"
    assert result.message == "the optimum is the main C_L peak"


def test_the_peak_check_is_violated_on_a_shoulder_below_the_main_maximum() -> None:
    """An optimum on the shoulder is a local maximum, but not the one that matches the stall template:
    the curve falls 0.01 behind it and climbs on, against 0.44 behind 1.34 at 16.5 deg."""
    result = optimum_at_main_cl_peak(x_of(), y_of(shoulder_polar(), 8.0))
    assert result.state == "violated"
    assert "is not the main sampled peak 1.34" in result.message


def test_the_peak_check_is_violated_on_the_post_stall_maximum_below_the_main_one() -> None:
    result = optimum_at_main_cl_peak(x_of(), y_of(shoulder_polar(), 23.0))
    assert result.state == "violated"
    assert "is not the main sampled peak 1.34" in result.message


def test_the_peak_check_holds_on_either_of_two_maxima_of_equal_height() -> None:
    """Two maxima within the peak tolerance (1e-6) of each other are one lift value: the sweep that
    bracketed the stall and the sweep at V_S may each call the other one the main maximum."""
    polar = shoulder_polar(shoulder=1.34 - 5e-7)
    assert optimum_at_main_cl_peak(x_of(), y_of(polar, 8.0)).state == "held"
    assert optimum_at_main_cl_peak(x_of(), y_of(polar, 16.5)).state == "held"


def test_the_peak_check_is_violated_between_two_maxima_where_the_curve_has_none() -> None:
    """A lift value as high as the main maximum, claimed at an angle that is no maximum of the sweep."""
    polar = shoulder_polar()
    y: dict[str, object] = {"v_s": 8.0, "cl_max": 1.34, "alpha_s": 12.0, "polar": polar}
    result = optimum_at_main_cl_peak(x_of(), y)
    assert result.state == "violated"
    assert "is not at a C_L peak of the sweep" in result.message


def test_the_end_of_the_sweep_is_no_maximum_even_above_every_interior_one() -> None:
    """The curve ends at 1.5, above the main maximum 1.34: the end is no maximum, 16.5 deg still counts."""
    polar = shoulder_polar(end=1.5)
    assert optimum_at_main_cl_peak(x_of(), y_of(polar, 16.5)).state == "held"
    assert optimum_at_main_cl_peak(x_of(), y_of(polar, 25.0)).state == "violated"


def inverted_shoulder_polar() -> Polar:
    """Mirror: a shoulder trough -0.5 at -6 deg, the main trough -0.7 at -11 deg, -15..5 deg."""
    knots = [(-15.0, -0.4), (-11.0, -0.7), (-6.5, -0.49), (-6.0, -0.5), (5.0, 0.5)]
    alphas = [a * STEP for a in range(-60, 21)]

    def cl(alpha: float) -> float:
        for (a0, c0), (a1, c1) in pairwise(knots):
            if alpha <= a1:
                return c0 + (c1 - c0) * (alpha - a0) / (a1 - a0)
        return knots[-1][1]

    return Polar(alpha_deg=tuple(alphas), cl=tuple(cl(a) for a in alphas), cd=(0.05,) * len(alphas))


def test_the_trough_check_holds_at_the_main_trough_and_is_violated_on_the_shoulder() -> None:
    polar = inverted_shoulder_polar()
    assert optimum_at_main_cl_trough(x_of(-1.0), y_of(polar, -11.0, n=-1.0)).state == "held"
    result = optimum_at_main_cl_trough(x_of(-1.0), y_of(polar, -6.0, n=-1.0))
    assert result.state == "violated"
    assert "is not the main sampled trough -0.7" in result.message


def plateau_polar() -> Polar:
    """The WINDFREAK shape on -5..25 deg: the stall at 9.5 deg (C_L 0.860, falling to 0.744 at 13 deg)
    and a higher flat plateau behind it (0.885 at 22 deg, 0.874 at 25 deg)."""
    knots = [(-5.0, -0.3), (9.5, 0.860), (13.0, 0.744), (22.0, 0.885), (25.0, 0.874)]
    alphas = [a * STEP for a in range(-20, 101)]

    def cl(alpha: float) -> float:
        for (a0, c0), (a1, c1) in pairwise(knots):
            if alpha <= a1:
                return c0 + (c1 - c0) * (alpha - a0) / (a1 - a0)
        return knots[-1][1]

    return Polar(alpha_deg=tuple(alphas), cl=tuple(cl(a) for a in alphas), cd=(0.05,) * len(alphas))


def test_the_peak_check_holds_at_the_stall_below_a_higher_plateau() -> None:
    """The main peak is the maximum the curve really falls behind (0.116 against 0.011), not the
    highest one: C_L,max 0.860 is held although the plateau reaches 0.885."""
    assert optimum_at_main_cl_peak(x_of(), y_of(plateau_polar(), 9.5)).state == "held"


def test_the_peak_check_is_violated_on_the_higher_plateau_behind_the_stall() -> None:
    result = optimum_at_main_cl_peak(x_of(), y_of(plateau_polar(), 22.0))
    assert result.state == "violated"
    assert "is not the main sampled peak" in result.message
    assert "at 9.5 deg: the optimum is on another peak" in result.message


def hump_polar() -> Polar:
    """The SNOOPY shape on -5..25 deg: a front hump 1.447 at 7.25 deg falling 0.12 to 1.327 at 10 deg,
    then the maximum 1.420 at 13 deg, behind which the curve falls 0.42 to 1.0 at 25 deg."""
    knots = [(-5.0, -0.3), (7.25, 1.447), (10.0, 1.327), (13.0, 1.420), (25.0, 1.0)]
    alphas = [a * STEP for a in range(-20, 101)]

    def cl(alpha: float) -> float:
        for (a0, c0), (a1, c1) in pairwise(knots):
            if alpha <= a1:
                return c0 + (c1 - c0) * (alpha - a0) / (a1 - a0)
        return knots[-1][1]

    return Polar(alpha_deg=tuple(alphas), cl=tuple(cl(a) for a in alphas), cd=(0.05,) * len(alphas))


def test_the_peak_check_holds_at_the_maximum_before_the_crash_behind_a_higher_hump() -> None:
    """Maintainer 2026-12-07: the curve climbs back (1.420 - 1.327) / (1.447 - 1.327) = 78 % of the
    dip to the maximum before the crash, which is the stall (under the record condition of 2026-12-02
    the hump at 7.25 deg was). C_L,max 1.420 is held although the hump reaches 1.447."""
    assert optimum_at_main_cl_peak(x_of(), y_of(hump_polar(), 13.0)).state == "held"


def test_the_peak_check_is_violated_on_the_higher_hump_before_the_crash() -> None:
    result = optimum_at_main_cl_peak(x_of(), y_of(hump_polar(), 7.25))
    assert result.state == "violated"
    assert "at 13.0 deg: the optimum is on another peak" in result.message


def with_sample(polar: Polar, alpha: float, cl: float) -> Polar:
    """The polar with one more sample, as the solver publishes it with ``alpha_S`` added."""
    at = next(k for k, a in enumerate(polar.alpha_deg) if a > alpha)
    return Polar(
        alpha_deg=(*polar.alpha_deg[:at], alpha, *polar.alpha_deg[at:]),
        cl=(*polar.cl[:at], cl, *polar.cl[at:]),
        cd=(0.05,) * (len(polar.cl) + 1),
    )


def test_the_check_reads_the_sweep_grid_without_the_sample_added_at_alpha_s() -> None:
    """The published polar is the 0.25 deg grid plus alpha_S. The stall template counts grid
    samples, so the added sample (13.1 deg, between 13.0 and 13.25) is left out before the main
    peak is picked; a sample on the grid is kept."""
    grid = hump_polar()
    published = with_sample(grid, 13.1, 1.4201)
    assert sweep_grid(published, 13.1) == (list(grid.alpha_deg), list(grid.cl))
    assert sweep_grid(grid, 13.0) == (list(grid.alpha_deg), list(grid.cl))
    assert sweep_grid(grid, 13.1) == (list(grid.alpha_deg), list(grid.cl))


def test_the_peak_check_holds_with_alpha_s_between_two_grid_samples() -> None:
    """alpha_S = 13.1 deg lies within one sweep step of the main sampled peak at 13.0 deg and is not
    short of it; on the higher hump before it (7.3 deg, added the same way) the check is violated
    (2026-12-07; under the record condition of 2026-12-02 the two were the other way round)."""
    published = with_sample(hump_polar(), 13.1, 1.4201)
    y = {"v_s": 8.0, "cl_max": 1.4201, "alpha_s": 13.1, "polar": published}
    assert optimum_at_main_cl_peak(x_of(), y).state == "held"
    before = with_sample(hump_polar(), 7.3, 1.4471)
    y = {"v_s": 8.0, "cl_max": 1.4471, "alpha_s": 7.3, "polar": before}
    assert optimum_at_main_cl_peak(x_of(), y).state == "violated"

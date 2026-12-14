"""Polar, air state and the main-extremum search of the stall problem (ch. 8.12, canon K32)."""

import math
from collections.abc import Sequence
from itertools import pairwise

import pytest
from aero_kernel.schema import Polar
from aero_kernel.solvers.air import AirState, FixedAtmosphere
from aero_kernel.solvers.stall_math import (
    StallTemplate,
    dip_before,
    dip_before_from_zero,
    main_extremum,
    main_extremum_from_zero,
    template_score,
)
from pydantic import ValidationError

ALPHAS = (-2.0, 0.0, 2.0, 4.0, 6.0)


def polar(**change: object) -> Polar:
    fields: dict[str, object] = {
        "alpha_deg": ALPHAS,
        "cl": (-0.1, 0.1, 0.3, 0.5, 0.7),
        "cd": (0.02, 0.01, 0.01, 0.02, 0.03),
    }
    return Polar.model_validate({**fields, **change})


def test_a_polar_holds_equally_long_finite_series_over_rising_alpha() -> None:
    assert polar().alpha_deg == ALPHAS


@pytest.mark.parametrize(
    "change",
    [
        {"cl": (0.0, 0.1)},
        {"alpha_deg": (0.0, 0.0, 1.0, 2.0, 3.0)},
        {"alpha_deg": (2.0, 1.0, 0.0, -1.0, -2.0)},
        {"cd": (0.0, 0.0, 0.0, 0.0, math.nan)},
        {"cl": (0.0, 0.0, 0.0, 0.0, math.inf)},
    ],
)
def test_a_polar_rejects_unequal_series_a_non_rising_alpha_and_non_finite_values(
    change: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        polar(**change)


def test_a_polar_needs_two_samples() -> None:
    with pytest.raises(ValidationError):
        Polar(alpha_deg=(0.0,), cl=(0.0,), cd=(0.0,))


def test_an_air_state_has_a_kinematic_viscosity() -> None:
    air = AirState(density=1.2, dynamic_viscosity=1.8e-5, speed_of_sound=340.0)
    assert math.isclose(air.kinematic_viscosity, 1.5e-5, rel_tol=1e-12)


@pytest.mark.parametrize("field", ["density", "dynamic_viscosity", "speed_of_sound"])
@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_an_air_state_must_be_positive_and_finite(field: str, bad: float) -> None:
    fields = {"density": 1.2, "dynamic_viscosity": 1.8e-5, "speed_of_sound": 340.0, field: bad}
    with pytest.raises(ValidationError):
        AirState(**fields)


# A small template for hand values: one sample of rise weighted 0.5, two samples of fall. Raw values
# over the offsets -1, 0, 1, 2: -0.5, 0, -0.5, -1; mean -0.5 removed: 0, 0.5, 0, -0.5; norm
# sqrt(0.5): 0, 1/sqrt(2), 0, -1/sqrt(2). The score of a maximum with its full window is therefore
# (C_L at the maximum - C_L two samples behind it) / sqrt(2). A lower later maximum is a candidate
# if it climbs back 20 % of the dip before it, the kernel's value.
T = StallTemplate(rise=1, fall=2, rise_weight=0.5, recovery=0.2)
S = 1.0 / math.sqrt(2.0)
# A template that weighs the rise as much as the fall: raw -1, -0.5, 0, -0.5, -1 over -2..2, mean
# -0.6 removed: -0.4, 0.1, 0.6, 0.1, -0.4, norm sqrt(0.7).
SYMMETRIC = StallTemplate(rise=2, fall=2, rise_weight=1.0, recovery=0.2)


def close_to(found: Sequence[float], expected: Sequence[float]) -> bool:
    return len(found) == len(expected) and all(
        math.isclose(f, e, abs_tol=1e-15) for f, e in zip(found, expected, strict=True)
    )


def test_the_template_is_a_rise_and_a_fall_with_the_mean_removed_and_unit_norm() -> None:
    assert close_to(T.weights(), (0.0, S, 0.0, -S))
    n = math.sqrt(0.7)
    assert close_to(SYMMETRIC.weights(), (-0.4 / n, 0.1 / n, 0.6 / n, 0.1 / n, -0.4 / n))
    kernel = StallTemplate(rise=8, fall=24, rise_weight=0.3, recovery=0.2).weights()
    assert len(kernel) == 33
    assert math.isclose(sum(kernel), 0.0, abs_tol=1e-15)
    assert math.isclose(sum(w * w for w in kernel), 1.0, rel_tol=1e-12)


def test_a_template_on_a_grid_counts_its_samples_from_the_angles() -> None:
    """2 deg and 6 deg on the 0.25 deg sweep are 8 and 24 samples; the recovery is a fraction."""
    assert StallTemplate.on_grid(
        0.25, rise_deg=2.0, fall_deg=6.0, rise_weight=0.3, recovery=0.2
    ) == (StallTemplate(rise=8, fall=24, rise_weight=0.3, recovery=0.2))


def test_the_score_is_the_projection_of_the_window_on_the_template() -> None:
    """Window 0.2, 1.0, 0.7, 0.4 around index 1: (1.0 - 0.4) / sqrt(2) = 0.42426."""
    assert math.isclose(template_score([0.2, 1.0, 0.7, 0.4], 1, T), 0.6 * S, rel_tol=1e-12)


def test_the_score_grows_with_the_amplitude_not_only_with_the_shape() -> None:
    """The same shape ten times as high scores ten times as much (a projection, not a correlation:
    a correlation would give both the value 1)."""
    small = [0.0, 0.01, 0.0, -0.01]
    large = [0.0, 0.1, 0.0, -0.1]
    assert math.isclose(template_score(small, 1, T), 0.02 * S, rel_tol=1e-12)
    assert math.isclose(template_score(large, 1, T), 0.2 * S, rel_tol=1e-12)


def test_a_window_cut_off_by_the_end_of_the_series_is_scored_on_what_is_there() -> None:
    """The maximum at index 2 has one sample behind it instead of two: the window is 0.9, 1.0, 0.8
    (mean 0.9 removed: 0, 0.1, -0.1) and the template is cut to 0, 1/sqrt(2), 0: 0.1 / sqrt(2). The
    fall the series does not show is not credited."""
    assert math.isclose(template_score([0.0, 0.9, 1.0, 0.8], 2, T), 0.1 * S, rel_tol=1e-12)


def test_a_window_cut_off_by_the_start_of_the_series_is_scored_on_what_is_there() -> None:
    """Index 1 of 0.0, 1.0, 0.5, 0.2 with two samples of rise asked for and one there: the window
    is the whole series (mean 0.425 removed), the template -0.4, 0.1, 0.6, 0.1, -0.4 over sqrt(0.7)
    cut to its last four values: (0.1 * -0.425 + 0.6 * 0.575 + 0.1 * 0.075 - 0.4 * -0.225) / sqrt(0.7)
    = 0.4 / sqrt(0.7)."""
    found = template_score([0.0, 1.0, 0.5, 0.2], 1, SYMMETRIC)
    assert math.isclose(found, 0.4 / math.sqrt(0.7), rel_tol=1e-12)


def test_the_main_peak_is_the_maximum_that_matches_the_template_best() -> None:
    """A shoulder (0.9 at index 2, the curve two samples on is at 1.0: score -0.1 / sqrt(2)) precedes
    the real maximum (1.2 at index 5, 0.9 two samples on: 0.3 / sqrt(2)), gh-1423."""
    cl = [0.0, 0.5, 0.9, 0.88, 1.0, 1.2, 1.0, 0.9]
    assert main_extremum(cl, maximum=True, template=T) == 5


def test_the_main_peak_stays_the_first_one_when_a_lower_maximum_follows() -> None:
    """The BRYAN shape: 1.2 at index 4 scores (1.2 - 0.9) / sqrt(2); the post-stall maximum 1.0 at
    index 7 has one sample behind it and scores 0.1 / sqrt(2) on its cut window."""
    cl = [0.0, 0.4, 0.8, 1.1, 1.2, 1.0, 0.9, 1.0, 0.8]
    assert main_extremum(cl, maximum=True, template=T) == 4


def test_a_slightly_higher_plateau_behind_the_stall_is_not_the_main_peak() -> None:
    """The WINDFREAK shape: 0.860 at index 2 scores (0.860 - 0.80) / sqrt(2); the plateau maximum
    0.885 at index 5 is higher but scores (0.885 - 0.88) / sqrt(2). The shape decides, not the height."""
    cl = [0.0, 0.5, 0.860, 0.744, 0.80, 0.885, 0.874, 0.88]
    assert main_extremum(cl, maximum=True, template=T) == 2


def test_a_small_bump_of_perfect_shape_loses_against_a_large_stall() -> None:
    """Index 1..4 is the template itself times 0.01 (correlation 1, score 0.01); the stall at index 7
    is ragged (it climbs back before it falls on) but large: (1.0 - 0.6) / sqrt(2)."""
    bump = [0.5 + 0.01 * w for w in T.weights()]
    cl = [0.4, *bump, 0.7, 0.9, 1.0, 0.95, 0.6, 0.5]
    assert math.isclose(template_score(cl, 2, T), 0.01, rel_tol=1e-9)
    assert main_extremum(cl, maximum=True, template=T) == 7


def test_of_two_maxima_with_the_same_fall_the_one_with_the_rise_before_it_wins() -> None:
    """Both maxima fall 0.4 over two samples; the first is reached by a rise of 0.4, the second
    from a level stretch. With the rise weighed, on the windows with their means (0.76, 0.91)
    removed: (-0.4 * -0.16 + 0.1 * 0.04 + 0.6 * 0.24 + 0.1 * 0.04 - 0.4 * -0.16) / sqrt(0.7)
    = 0.28 / sqrt(0.7) against (-0.4 * 0.09 + 0.1 * 0.09 + 0.6 * 0.14 + 0.1 * -0.06 - 0.4 * -0.26)
    / sqrt(0.7) = 0.155 / sqrt(0.7)."""
    cl = [0.6, 0.8, 1.0, 0.8, 0.6, 1.0, 1.0, 1.05, 0.85, 0.65]
    assert math.isclose(template_score(cl, 2, SYMMETRIC), 0.28 / math.sqrt(0.7), rel_tol=1e-9)
    assert math.isclose(template_score(cl, 7, SYMMETRIC), 0.155 / math.sqrt(0.7), rel_tol=1e-9)
    assert main_extremum(cl, maximum=True, template=SYMMETRIC) == 2


def test_a_series_still_rising_at_its_end_keeps_its_interior_maximum() -> None:
    """The end of the sweep is no maximum: 1.5 at the last sample does not replace 1.1 at index 2
    ((1.1 - 0.95) / sqrt(2)); 0.95 at index 4 scores (0.95 - 1.3) / sqrt(2)."""
    cl = [0.0, 0.6, 1.1, 0.9, 0.95, 0.93, 1.3, 1.5]
    assert main_extremum(cl, maximum=True, template=T) == 2


def test_of_two_maxima_with_the_same_score_the_first_in_scan_order_is_taken() -> None:
    """Windows 0, 1, 0.5, 0.5 and 0.5, 1.5, 1, 1: both score 0.5 / sqrt(2), bit for bit."""
    cl = [0.0, 1.0, 0.5, 0.5, 1.5, 1.0, 1.0]
    assert template_score(cl, 1, T) == template_score(cl, 4, T)
    assert main_extremum(cl, maximum=True, template=T) == 1


def test_a_plateau_peak_is_the_last_sample_of_the_plateau() -> None:
    assert main_extremum([0.0, 0.5, 1.0, 1.0, 0.9], maximum=True, template=T) == 3


def test_the_main_trough_is_the_mirror() -> None:
    """The series is scored with its sign turned. -0.8 (index 2) is followed two samples on by
    -0.6: (0.8 - 0.6) / sqrt(2). -0.95 (index 5) is lower but has one sample behind it: its cut
    window 0.6, 0.95, 0.9 (mean 0.8167 removed) scores 0.1333 / sqrt(2)."""
    cl = [0.0, -0.4, -0.8, -0.5, -0.6, -0.95, -0.9]
    assert math.isclose(template_score([-v for v in cl], 2, T), (0.8 - 0.6) * S, rel_tol=1e-12)
    assert main_extremum(cl, maximum=False, template=T) == 2
    assert main_extremum([-v for v in cl], maximum=True, template=T) == 2


def test_only_the_extrema_from_the_start_count_but_the_window_reads_before_it() -> None:
    """Scanning from index 3 the maximum at index 1 is not seen; the maximum at index 4 reads the
    sample before the start in its window (two samples of rise)."""
    cl = [0.0, 2.0, 0.0, 0.2, 1.0, 0.5, 0.2]
    assert main_extremum(cl, maximum=True, template=SYMMETRIC) == 1
    assert main_extremum(cl, maximum=True, template=SYMMETRIC, start=3) == 4
    window = [0.0, 0.2, 1.0, 0.5, 0.2]
    mean = sum(window) / 5
    by_hand = sum(w * (v - mean) for w, v in zip(SYMMETRIC.weights(), window, strict=True))
    assert math.isclose(template_score(cl, 4, SYMMETRIC), by_hand, rel_tol=1e-12)


def test_a_lower_maximum_that_climbs_back_far_enough_is_a_candidate() -> None:
    """Maintainer 2026-12-07, replacing the record condition of 2026-12-02: 0.95 at index 3 is lower
    than 1.0 at index 1 but climbs back (0.95 - 0.9) / (1.0 - 0.9) = 50 % of the dip, so it is a
    candidate, and its fall ((0.95 - 0.3) / sqrt(2)) beats that of 1.0 ((1.0 - 0.95) / sqrt(2)).
    Under the record condition the stall was index 1."""
    cl = [0.0, 1.0, 0.9, 0.95, 0.5, 0.3]
    assert template_score(cl, 3, T) > template_score(cl, 1, T)
    assert main_extremum(cl, maximum=True, template=T) == 3


def test_a_lower_maximum_that_climbs_back_too_little_is_no_candidate() -> None:
    """A bump inside the descent: 0.55 at index 3 climbs back (0.55 - 0.5) / (1.0 - 0.5) = 10 % of
    the dip behind 1.0. The template alone would take it ((0.55 - 0.0) / sqrt(2) against
    (1.0 - 0.55) / sqrt(2)); it is no candidate, and the stall is 1.0."""
    cl = [0.0, 1.0, 0.5, 0.55, 0.2, 0.0]
    assert template_score(cl, 3, T) > template_score(cl, 1, T)
    assert main_extremum(cl, maximum=True, template=T) == 1


def test_a_maximum_that_climbs_back_exactly_the_recovery_fraction_is_a_candidate() -> None:
    """The boundary belongs to the candidates: with 25 %, 0.625 climbs back 0.125 of the dip of 0.5
    behind 1.0 (exact in binary), 0.62 does not."""
    quarter = StallTemplate(rise=1, fall=2, rise_weight=0.5, recovery=0.25)
    assert main_extremum([0.0, 1.0, 0.5, 0.625, 0.0, -0.2], maximum=True, template=quarter) == 3
    assert main_extremum([0.0, 1.0, 0.5, 0.62, 0.0, -0.2], maximum=True, template=quarter) == 1


def test_a_later_maximum_of_the_same_height_is_a_candidate() -> None:
    """It climbs back the whole dip (100 %), so the template decides: the second falls further
    behind it (maintainer 2026-12-07; under the record condition the first was the stall)."""
    cl = [0.0, 1.0, 0.9, 1.0, 0.5, 0.3]
    assert main_extremum(cl, maximum=True, template=T) == 3


def test_the_dip_is_measured_from_the_highest_maximum_before() -> None:
    """Three maxima 0.8, 0.9 and 1.2, then 1.1 at index 7: it climbs back (1.1 - 1.0) / (1.2 - 1.0)
    = 50 % of the dip behind 1.2 and is a candidate. Scores: (0.8 - 0.85), (0.9 - 1.2),
    (1.2 - 1.1) and (1.1 - 0.5) over sqrt(2): the stall is 1.1 at index 7. Under the record
    condition (2026-12-02) it was 1.2 at index 5."""
    cl = [0.0, 0.8, 0.7, 0.9, 0.85, 1.2, 1.0, 1.1, 0.8, 0.5]
    assert main_extremum(cl, maximum=True, template=T) == 7


def test_the_recovery_condition_of_the_trough_is_the_mirror() -> None:
    """-0.95 at index 3 comes back 50 % of the rise behind -1.0 and is a candidate with the steep
    rise behind it; -0.55 behind -1.0 and -0.5 comes back only 10 % and is none."""
    assert main_extremum([0.0, -1.0, -0.9, -0.95, -0.5, -0.3], maximum=False, template=T) == 3
    assert main_extremum([0.0, -1.0, -0.5, -0.55, -0.2, 0.0], maximum=False, template=T) == 1


def test_the_dip_before_a_maximum_is_the_lowest_sample_behind_a_higher_one() -> None:
    """The solver's window starts there (gh-1423, 2026-12-07): 0.9 at index 2 lies between 1.0 and
    the lower 0.95. A maximum with nothing higher before it has no dip; neither has one whose
    earlier maxima lie before the start of the scan."""
    cl = [0.0, 1.0, 0.9, 0.95, 0.5, 0.3]
    assert dip_before(cl, 3, maximum=True) == 2
    assert dip_before(cl, 1, maximum=True) is None
    assert dip_before([0.0, 0.9, 0.8, 1.0, 0.5], 3, maximum=True) is None
    assert dip_before(cl, 3, maximum=True, start=2) is None
    assert dip_before([-v for v in cl], 3, maximum=False) == 2


def test_the_dip_before_a_main_extremum_from_zero_is_mirrored_for_the_trough() -> None:
    """Upright: the dip between the hump at 2 deg and the peak at 4 deg is at 3 deg. Inverted, read
    downwards from 0: the trough at -2 deg, the higher (shallower) trough at -4 deg, the dip
    between them at -3 deg."""
    alphas = (-5.0, -4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0)
    cl = (0.0, -0.95, -0.9, -1.0, -0.5, 0.0, 0.5, 1.0, 0.9, 0.95, 0.3)
    assert dip_before_from_zero(alphas, cl, 9, upright=True) == 8
    assert dip_before_from_zero(alphas, cl, 7, upright=True) is None
    assert dip_before_from_zero(alphas, cl, 1, upright=False) == 2
    assert dip_before_from_zero(alphas, cl, 3, upright=False) is None


def test_only_the_maxima_from_the_start_of_the_scan_set_the_record() -> None:
    """A maximum before the start of the scan is not seen and sets no record: scanning from index
    3, 1.0 at index 4 is a candidate although index 1 holds 2.0."""
    assert (
        main_extremum([0.0, 2.0, 0.0, 0.2, 1.0, 0.5, 0.2], maximum=True, template=T, start=3) == 4
    )


def test_a_series_that_never_turns_has_no_extremum() -> None:
    assert main_extremum([0.0, 0.5, 1.0, 1.5], maximum=True, template=T) is None
    assert main_extremum([0.0, 0.5], maximum=True, template=T) is None
    assert main_extremum([], maximum=True, template=T) is None


def test_a_fixed_atmosphere_answers_from_its_state_with_ideal_gas_temperature_and_pressure() -> (
    None
):
    air = AirState(density=1.225, dynamic_viscosity=1.7894e-5, speed_of_sound=340.294)
    atmosphere = FixedAtmosphere(air)
    assert (atmosphere.density(), atmosphere.dynamic_viscosity()) == (1.225, 1.7894e-5)
    assert atmosphere.speed_of_sound() == 340.294
    assert atmosphere.ratio_of_specific_heats() == 1.4
    assert math.isclose(atmosphere.temperature(), 340.294**2 / (1.4 * 287.0500676), rel_tol=1e-12)
    assert math.isclose(
        atmosphere.pressure(), 1.225 * 287.0500676 * atmosphere.temperature(), rel_tol=1e-12
    )


def test_a_boundary_sample_is_never_an_extremum() -> None:
    """A falling series has its maximum at the first sample, a rising one at the last: neither
    is a turning point (ADR 0020), and a wrapped index must not make it one."""
    assert main_extremum([3.0, 2.0, 1.0], maximum=True, template=T) is None
    assert main_extremum([1.0, 2.0, 3.0], maximum=False, template=T) is None
    assert main_extremum([1.0, 2.0, 3.0], maximum=True, template=T) is None
    assert main_extremum([3.0, 2.0, 1.0], maximum=False, template=T) is None


# --- main_extremum_from_zero (canon K32: the scan starts at alpha = 0, P2-F02) -----------------


def test_an_upright_scan_ignores_a_local_maximum_below_alpha_zero() -> None:
    """The lift recovers past the negative stall: the maximum at -3 deg is not C_L,max.

    Hand reading of the series (alpha: C_L): -4: -0.4, -3: -0.3, -2: -0.5, -1: -0.2, 0: 0.0,
    1: 0.3, 2: 0.6, 3: 0.5, 4: 0.4. A scan from the first sample stops at -3 deg (index 1,
    -0.3 >= -0.4 and -0.3 > -0.5); the scan from alpha = 0 rises through 0.3 to 0.6 and stops
    at +2 deg (index 6, 0.6 > 0.5).
    """
    alphas = (-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0)
    cl = (-0.4, -0.3, -0.5, -0.2, 0.0, 0.3, 0.6, 0.5, 0.4)
    assert main_extremum_from_zero(alphas, cl, upright=True, template=T) == 6


def test_an_inverted_scan_takes_the_trough_below_zero_not_the_one_above() -> None:
    """Scanning down from alpha = 0 the series reads 0.0, -0.3, -0.6, -0.5, -0.4: trough at -2 deg.

    The trough at +2 deg (-0.9, index 6) lies on the other side of zero and must not be taken.
    """
    alphas = (-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0)
    cl = (-0.4, -0.5, -0.6, -0.3, 0.0, -0.2, -0.9, -0.1, 0.2)
    assert main_extremum_from_zero(alphas, cl, upright=False, template=T) == 2


def test_a_grid_without_alpha_zero_starts_at_the_nearest_sample() -> None:
    """Nearest sample to 0 is +0.5 deg (index 2); from there C_L reads 0.4, 0.6, 0.9, 0.7.

    The peak at 3.5 deg (index 4) is the answer; a scan from the first sample would stop at the
    -1.5 deg bump (index 1, 0.5).
    """
    alphas = (-3.0, -1.5, 0.5, 2.0, 3.5, 5.0)
    cl = (0.1, 0.5, 0.4, 0.6, 0.9, 0.7)
    assert main_extremum_from_zero(alphas, cl, upright=True, template=T) == 4


def test_an_empty_series_and_a_series_that_does_not_turn_have_no_extremum() -> None:
    assert main_extremum_from_zero((), (), upright=True, template=T) is None
    assert (
        main_extremum_from_zero((0.0, 1.0, 2.0), (0.0, 0.5, 1.0), upright=True, template=T) is None
    )
    assert (
        main_extremum_from_zero((-2.0, -1.0, 0.0), (0.0, -0.5, -1.0), upright=False, template=T)
        is None
    )


def test_an_upright_scan_takes_the_main_maximum_above_alpha_zero_past_a_shoulder() -> None:
    """The Avistar shape (gh-1423): a shoulder at 2 deg (0.6, then 0.59) and the maximum 0.9 at 5 deg.

    The maximum below zero (-0.3 at -3 deg) lies on the other side and is never taken.
    """
    alphas = (-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    cl = (-0.4, -0.3, -0.5, -0.2, 0.0, 0.3, 0.6, 0.59, 0.8, 0.9, 0.7)
    assert main_extremum_from_zero(alphas, cl, upright=True, template=T) == 9


def test_an_inverted_scan_takes_the_main_minimum_below_alpha_zero() -> None:
    """Scanning down from 0: -0.3, -0.6 (trough, rises 0.05), -0.55, -0.8 (trough, rises 0.1), -0.7:
    the one at -4 deg has the larger rise behind it."""
    alphas = (-5.0, -4.0, -3.0, -2.0, -1.0, 0.0, 1.0)
    cl = (-0.7, -0.8, -0.55, -0.6, -0.3, 0.0, 0.3)
    assert main_extremum_from_zero(alphas, cl, upright=False, template=T) == 1


# --- the kernel's template on the 0.25 deg sweep: shapes of the reference fleet (gh-1423) ----------

KERNEL = StallTemplate.on_grid(0.25, rise_deg=2.0, fall_deg=6.0, rise_weight=0.3, recovery=0.2)
SWEEP = tuple(-15.0 + 0.25 * k for k in range(161))
Knots = Sequence[tuple[float, float]]


def sampled(knots: Knots) -> tuple[float, ...]:
    """The piecewise-linear lift curve through ``knots`` on the sweep -15..25 deg."""

    def cl(alpha: float) -> float:
        for (a0, c0), (a1, c1) in pairwise(knots):
            if alpha <= a1:
                return c0 + (c1 - c0) * (alpha - a0) / (a1 - a0)
        return knots[-1][1]

    return tuple(cl(a) for a in SWEEP)


def stall_angle(knots: Knots, *, upright: bool = True) -> float | None:
    found = main_extremum_from_zero(SWEEP, sampled(knots), upright=upright, template=KERNEL)
    return None if found is None else SWEEP[found]


def test_on_a_flat_top_with_two_maxima_the_one_before_the_fall_is_the_stall() -> None:
    """The P39 shape: maxima at 14 and 17 deg on a flat top, 0.007 apart, a dip between them and the
    fall behind 17 deg. Either way both are candidates (the lower rear one climbs back
    (1.300 - 1.290) / (1.307 - 1.290) = 59 % of the dip) and the template takes the one the curve
    falls behind over the whole 6 deg (maintainer 2026-12-07; under the record condition of
    2026-12-02 the higher front one was the stall)."""
    rear_higher = (
        (-15.0, -0.6),
        (14.0, 1.300),
        (15.5, 1.290),
        (17.0, 1.307),
        (21.0, 0.9),
        (25.0, 0.85),
    )
    front_higher = (
        (-15.0, -0.6),
        (14.0, 1.307),
        (15.5, 1.290),
        (17.0, 1.300),
        (21.0, 0.9),
        (25.0, 0.85),
    )
    assert stall_angle(rear_higher) == 17.0
    assert stall_angle(front_higher) == 17.0


def test_a_higher_hump_before_the_crash_is_not_the_stall_when_the_curve_climbs_back() -> None:
    """The SNOOPY shape above about 1.5 times its mass: 1.447 at 7.25 deg, a dip to 1.327 at
    10 deg, 1.420 at 13 deg, then the crash to 1.0 at 17 deg. The maximum before the crash climbs
    back (1.420 - 1.327) / (1.447 - 1.327) = 78 % of the dip, is a candidate, and the template takes
    it (maintainer 2026-12-07: "Bei dem Bild 3, wuerde ich den Stall auf das zweite Maximum legen";
    under the record condition of 2026-12-02 the hump was the stall)."""
    knots = ((-15.0, -0.6), (7.25, 1.447), (10.0, 1.327), (13.0, 1.420), (17.0, 1.0), (25.0, 0.95))
    cl = sampled(knots)
    assert template_score(cl, SWEEP.index(13.0), KERNEL) > template_score(
        cl, SWEEP.index(7.25), KERNEL
    )
    assert stall_angle(knots) == 13.0


def test_a_hump_that_grows_until_the_curve_climbs_back_too_little_is_the_stall() -> None:
    """The same shape with the hump at 1.90: 1.420 climbs back (1.420 - 1.327) / (1.90 - 1.327)
    = 16 % of the dip, less than 20 %, and is no candidate; the hump is the stall."""
    knots = ((-15.0, -0.6), (7.25, 1.90), (10.0, 1.327), (13.0, 1.420), (17.0, 1.0), (25.0, 0.95))
    assert stall_angle(knots) == 7.25


def test_a_hump_lower_than_the_maximum_before_the_crash_is_a_shoulder() -> None:
    """The same curve with the hump at 1.40, below the 1.420 at 13 deg (SNOOPY at fleet mass):
    both are candidates and the template takes the maximum before the crash."""
    knots = ((-15.0, -0.6), (7.25, 1.40), (10.0, 1.327), (13.0, 1.420), (17.0, 1.0), (25.0, 0.95))
    assert stall_angle(knots) == 13.0


def test_a_bump_inside_the_descent_behind_the_maximum_is_not_the_stall() -> None:
    """The SPIRIT_100 shape with 30 deg landing flap (its sweep at 4.9 m/s): the maximum 1.487 at
    6.75 deg, down 0.15 to 9.5 deg, a bump that climbs back 0.02 to 1.356 at 10.75 deg, then on down
    to 1.03. The template alone scores the bump higher (the curve falls behind it without a pause);
    the bump climbs back (1.356 - 1.336) / (1.487 - 1.336) = 13 % of the dip, less than 20 %, and is
    no candidate."""
    knots = (
        (-15.0, -0.5),
        (4.0, 1.346),
        (6.75, 1.487),
        (9.5, 1.336),
        (10.75, 1.356),
        (12.5, 1.277),
        (14.0, 1.108),
        (25.0, 1.03),
    )
    cl = sampled(knots)
    assert template_score(cl, SWEEP.index(10.75), KERNEL) > template_score(
        cl, SWEEP.index(6.75), KERNEL
    )
    assert stall_angle(knots) == 6.75


def test_a_ledge_inside_the_descent_is_not_the_stall() -> None:
    """The EXTRA_300_EP shape (its sweep at fleet mass, 7.43 m/s): 1.130 at 13 deg, down to 1.085 at
    13.75 deg, a ledge that climbs back 0.002 by 14.5 deg, then the cliff from 15.25 deg (1.066) to
    0.818 at 16.5 deg and a slow climb behind it. The stall is the maximum the descent starts at."""
    knots = (
        (-15.0, -0.7),
        (13.0, 1.130),
        (13.75, 1.085),
        (14.5, 1.087),
        (15.25, 1.066),
        (16.5, 0.818),
        (25.0, 1.048),
    )
    assert stall_angle(knots) == 13.0


def test_a_ledge_followed_by_a_long_even_descent_is_not_the_stall_either() -> None:
    """If the curve falls on evenly for 4.5 deg behind the ledge (to 0.851 at 19 deg), the ledge at
    14.5 deg has the longer fall inside its window and the higher template score; it is lower than
    the maximum at 13 deg, climbs back 4 % of the dip and is no candidate."""
    knots = ((-15.0, -0.7), (13.0, 1.130), (14.0, 1.085), (14.5, 1.087), (19.0, 0.851), (25.0, 0.8))
    cl = sampled(knots)
    assert template_score(cl, SWEEP.index(14.5), KERNEL) > template_score(
        cl, SWEEP.index(13.0), KERNEL
    )
    assert stall_angle(knots) == 13.0


def test_a_stall_near_the_end_of_the_sweep_wins_on_its_cut_window_against_a_shoulder() -> None:
    """A shoulder at 8 deg (0.03 deep, full window) and the stall at 23 deg with only 2 deg of the
    sweep behind it, over which C_L falls 0.3: the cut window shows enough of the fall."""
    knots = ((-15.0, -0.6), (8.0, 0.90), (9.0, 0.87), (23.0, 1.40), (25.0, 1.10))
    assert stall_angle(knots) == 23.0


def test_a_maximum_at_the_end_of_the_sweep_is_credited_only_with_the_fall_the_sweep_shows() -> None:
    """The same curve, but the sweep shows only 0.25 deg behind the late maximum (C_L down 0.04):
    the earlier maximum, which falls 0.2 inside its full window, is the stall. What lies beyond the
    sweep is not assumed."""
    knots = ((-15.0, -0.6), (8.0, 0.90), (12.0, 0.70), (24.75, 1.40), (25.0, 1.36))
    assert stall_angle(knots) == 8.0


def test_the_main_trough_on_the_sweep_is_the_mirror_and_reads_a_cut_window_at_minus_15_deg() -> (
    None
):
    """Inverted: a shoulder trough -0.5 at -6 deg (the curve goes on down behind it) and the main
    trough -0.7 at -11 deg, 4 deg before the end of the sweep, behind which C_L climbs to -0.4."""
    knots = ((-15.0, -0.4), (-11.0, -0.7), (-6.5, -0.49), (-6.0, -0.5), (25.0, 1.5))
    assert stall_angle(knots, upright=False) == -11.0
    mirrored = tuple((-a, -c) for a, c in reversed(knots))
    full = ((-25.0, -1.5), *mirrored[1:-1], (15.0, 0.4), (25.0, 0.4))
    assert main_extremum(sampled(full), maximum=True, template=KERNEL, start=100) == 104

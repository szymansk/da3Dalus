"""The fleet comparison of the dynamic figures (gh-1597): normalisation and statistics by hand.

The arithmetic tests inject a tiny synthetic reference; only the last ones read the committed file.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.schemas.agent_evaluation import DynamicConditions, DynamicFigure
from app.services import dynamic_fleet_comparison as fleet

G = 9.80665
REPO = Path(__file__).resolve().parents[2]


def model(name, *, span=1.0, mac=0.2, area=0.2, speed=10.0, mission=None, figures=None, **extra):
    return {
        "name": name,
        "mass_kg": 1.0,
        "span_m": span,
        "mean_chord_m": mac,
        "wing_area_m2": area,
        "speed_m_s": speed,
        "document_sha256": "0" * 64,
        "estimated_inputs": extra.get("estimated_inputs", ["inertia"]),
        "mission_class": mission,
        "figures": figures or {},
    }


def reference(*models):
    return {
        "generated_by": "test",
        "source": {"repository": "r/x", "commit": "c" * 40, "core_version": "v1"},
        "models": list(models),
    }


def entry(value, confidence="ok", speed=10.0):
    return {"value": value, "confidence": confidence, "speed_m_s": speed}


def design_figure(name, value, *, speed=12.0, mass=1.2, confidence="ok", unit="s"):
    return DynamicFigure(
        name=name,
        value=value,
        unit=unit,
        scenario="linear",
        conditions=DynamicConditions(speed_m_s=speed, mass_kg=mass, cg_x_m=0.28),
        method="linear",
        estimated_inputs=[],
        confidence=confidence,
        core_version="v1",
    )


DESIGN = fleet.DesignGeometry(span_m=0.547, mac_m=0.2, area_m2=0.2, reasons={})


# --- normalisation, by hand ----------------------------------------------------------------------


def test_dutch_roll_period_over_sqrt_b_over_g():
    (rule,) = fleet.rules_of("dutch_roll_period")
    assert rule.shown_as == "T / sqrt(b/g)"
    assert rule.apply(0.5837, None, 0.547, None) == pytest.approx(0.5837 / math.sqrt(0.547 / G))
    assert rule.apply(0.5837, None, 0.547, None) == pytest.approx(2.4715, abs=1e-3)


def test_phugoid_period_over_v_over_g():
    (rule,) = fleet.rules_of("phugoid_period")
    assert rule.apply(8.289, 10.94, None, None) == pytest.approx(8.289 / (10.94 / G))


def test_roll_time_constant_over_v_over_g():
    (rule,) = fleet.rules_of("roll_time_constant")
    assert rule.apply(0.2, 12.0, None, None) == pytest.approx(0.2 * G / 12.0)


def test_short_period_frequency_times_sqrt_mac_over_g():
    (rule,) = fleet.rules_of("short_period_frequency")
    assert rule.apply(10.0, None, None, 0.2) == pytest.approx(10.0 * math.sqrt(0.2 / G))


def test_dive_recovery_height_loss_over_v2_over_g():
    (rule,) = fleet.rules_of("dive_recovery_height_loss")
    assert rule.apply(3.0, 12.0, None, None) == pytest.approx(3.0 * G / 144.0)


@pytest.mark.parametrize(
    "name",
    [
        "phugoid_damping_ratio",
        "short_period_damping_ratio",
        "dutch_roll_damping_ratio",
        "flare_elevator_reserve",
        "trim_elevator_share",
        "time_to_60_deg_bank",
        "gust_yaw_rate_scatter",
    ],
)
def test_as_supplied_and_raw_figures_are_unchanged(name):
    (rule,) = fleet.rules_of(name)
    assert rule.apply(0.37, None, None, None) == 0.37


def test_steady_roll_rate_gives_raw_and_pb_over_2v():
    raw, pb = fleet.rules_of("steady_roll_rate")
    assert raw.apply(90.0, 12.0, 1.0, None) == 90.0
    assert pb.shown_as == "p*b/(2V)"
    assert pb.apply(90.0, 12.0, 1.0, None) == pytest.approx(math.radians(90.0) * 1.0 / 24.0)


def test_a_figure_outside_the_table_has_no_rule():
    assert fleet.rules_of("spiral_time_to_double") == ()
    assert fleet.rules_of("load_factor_per_degree") == ()
    assert fleet.rules_of("static_load_factor_per_alpha") == ()  # gh-1613: no fleet rule yet


def test_a_rule_missing_an_input_gives_none():
    (rule,) = fleet.rules_of("dutch_roll_period")
    assert rule.apply(0.5, 10.0, None, 0.2) is None
    assert rule.missing(None, None, None) == ["wing-span"]


def test_lift_coefficient_of_a_figure():
    assert fleet.lift_coefficient(1.0, 0.2, 10.0) == pytest.approx(2 * G / (1.225 * 0.2 * 100))


# --- statistics ----------------------------------------------------------------------------------


def synthetic():
    return reference(
        model("A", span=1.0, mission="trainer", figures={"dutch_roll_period": entry(1.0)}),
        model("B", span=1.0, mission=None, figures={"dutch_roll_period": entry(2.0)}),
        model("C", span=1.0, figures={"dutch_roll_period": entry(3.0)}),
        model("D", span=1.0, figures={"dutch_roll_period": entry(4.0)}),
        model(
            "E", span=1.0, figures={"dutch_roll_period": entry(100.0, confidence="not_confirmed")}
        ),
    )


def test_fleet_statistics_leave_out_not_confirmed_models():
    ((comparison,), reason) = fleet.compare(
        synthetic(), design_figure("dutch_roll_period", 2.5), DESIGN
    )
    unit = math.sqrt(1.0 / G)
    assert reason is None
    assert comparison.count == 4
    assert comparison.minimum == pytest.approx(1.0 / unit)
    assert comparison.maximum == pytest.approx(4.0 / unit)
    assert comparison.median == pytest.approx(2.5 / unit)
    assert comparison.shown_as == "T / sqrt(b/g)"
    assert comparison.value == pytest.approx(2.5 / math.sqrt(0.547 / G))


def test_the_three_nearest_by_absolute_difference_with_mission_class():
    ((comparison,), _) = fleet.compare(synthetic(), design_figure("dutch_roll_period", 1.2), DESIGN)
    # fleet normalised values are v/sqrt(1/G); the design's is 1.2/sqrt(0.547/G)
    names = [n.name for n in comparison.nearest]
    # by hand: fleet 3.13 / 6.26 / 9.40 / 12.53, design 1.2 / sqrt(0.547/g) = 5.08
    assert names == ["B", "A", "C"]
    assert comparison.nearest[1].mission_class == "trainer"
    assert comparison.nearest[0].mission_class is None


def test_models_without_speed_leave_out_figures_that_need_it():
    ref = reference(
        model("A", figures={"phugoid_period": entry(8.0, speed=10.0)}),
        model("B", figures={"phugoid_period": entry(9.0, speed=None)}),
    )
    ((comparison,), _) = fleet.compare(ref, design_figure("phugoid_period", 8.0), DESIGN)
    assert comparison.count == 1
    assert [n.name for n in comparison.nearest] == ["A"]


def test_a_not_confirmed_design_figure_gets_a_reason_and_no_comparison():
    got, reason = fleet.compare(
        synthetic(), design_figure("dutch_roll_period", 2.0, confidence="not_confirmed"), DESIGN
    )
    assert got == []
    assert reason == "no fleet comparison: the figure is not confirmed"


def test_a_figure_outside_the_table_has_no_comparison_and_no_reason():
    assert fleet.compare(synthetic(), design_figure("spiral_time_to_double", 9.0), DESIGN) == (
        [],
        None,
    )


def test_a_missing_kernel_quantity_gives_the_reason_never_a_substitute():
    design = fleet.DesignGeometry(
        span_m=None, mac_m=0.2, area_m2=0.2, reasons={"wing-span": "wing-span: error (no wing)"}
    )
    got, reason = fleet.compare(synthetic(), design_figure("dutch_roll_period", 2.0), design)
    assert got == []
    assert reason == "no fleet comparison: wing-span: error (no wing)"


def test_a_missing_speed_gives_a_reason():
    got, reason = fleet.compare(
        synthetic(), design_figure("phugoid_period", 8.0, speed=None), DESIGN
    )
    assert got == []
    assert reason == "no fleet comparison: the figure has no speed (conditions.speed_m_s)"


def test_a_wrong_unit_gives_a_reason():
    got, reason = fleet.compare(
        synthetic(), design_figure("dutch_roll_period", 2.0, unit="ms"), DESIGN
    )
    assert got == []
    assert reason == "no fleet comparison: unit `ms` instead of `s`"


def test_no_confirmed_fleet_value_gives_a_reason():
    ref = reference(model("A", figures={"dutch_roll_period": entry(1.0, "not_confirmed")}))
    got, reason = fleet.compare(ref, design_figure("dutch_roll_period", 2.0), DESIGN)
    assert got == []
    assert reason == "no fleet comparison: no fleet record of this figure is confirmed"


# --- the C_L note --------------------------------------------------------------------------------


def test_a_lift_coefficient_off_by_more_than_5_percent_gets_a_note():
    # m=1.2, S=0.2, V=12 -> C_L = 2*1.2*G/(1.225*0.2*144) = 0.667
    ((comparison,), _) = fleet.compare(synthetic(), design_figure("dutch_roll_period", 2.0), DESIGN)
    assert comparison.notes == ["not directly comparable: C_L 0.67 instead of 0.49"]


def test_a_lift_coefficient_within_5_percent_gets_no_note():
    # V chosen so C_L = 0.49: V = sqrt(2 m g / (rho S 0.49))
    speed = math.sqrt(2 * 1.2 * G / (1.225 * 0.2 * 0.49))
    ((comparison,), _) = fleet.compare(
        synthetic(), design_figure("dutch_roll_period", 2.0, speed=speed), DESIGN
    )
    assert comparison.notes == []


def test_without_a_reference_area_the_note_says_the_lift_coefficient_was_not_checked():
    design = fleet.DesignGeometry(
        span_m=0.547, mac_m=0.2, area_m2=None, reasons={"wing-reference-area": "x: error"}
    )
    ((comparison,), _) = fleet.compare(synthetic(), design_figure("dutch_roll_period", 2.0), design)
    assert comparison.notes == ["C_L not checked: x: error"]


def test_the_flare_reserve_is_compared_as_supplied_with_its_note():
    ref = reference(model("A", figures={"flare_elevator_reserve": entry(0.4)}))
    ((comparison,), _) = fleet.compare(
        ref, design_figure("flare_elevator_reserve", 0.5, unit="1"), DESIGN
    )
    assert comparison.shown_as == "as supplied"
    assert comparison.notes == [
        "computed by the simulation at 1.1 V_S, not at C_L 0.49; compared as supplied"
    ]


def test_steady_roll_rate_gives_two_comparisons():
    ref = reference(
        model("A", span=1.0, figures={"steady_roll_rate": entry(120.0)}),
        model("B", span=2.0, figures={"steady_roll_rate": entry(60.0)}),
    )
    got, reason = fleet.compare(ref, design_figure("steady_roll_rate", 90.0, unit="deg/s"), DESIGN)
    assert reason is None
    assert [c.shown_as for c in got] == ["raw", "p*b/(2V)"]
    assert got[0].median == 90.0 and got[0].count == 2
    assert got[1].minimum == pytest.approx(math.radians(60.0) * 2.0 / 20.0)


# --- source and the committed file ---------------------------------------------------------------


def test_the_source_counts_inertia_estimates_from_the_data():
    ref = reference(model("A"), model("B", estimated_inputs=[]), model("C"))
    source = fleet.source_of(ref)
    assert (source.model_count, source.repository, source.core_version) == (3, "r/x", "v1")
    assert "2 of 3 inertias" in source.inertia_caveat
    assert "empirically" in source.normalisation_caveat
    assert "C_L,max = 1.1" in source.speed_rule


def test_the_committed_file_names_its_source_and_counts_its_own_models():
    data = fleet.reference()
    models = data["models"]
    assert len(models) >= 30
    assert re.fullmatch(r"[0-9a-f]{40}", data["source"]["commit"])
    estimated = sum("inertia" in m["estimated_inputs"] for m in models)
    source = fleet.source_of(data)
    assert source.model_count == len(models)
    assert source.inertia_caveat.startswith(f"{estimated} of {len(models)} inertias")


def test_the_build_script_check_passes():
    done = subprocess.run(
        [sys.executable, "scripts/build_dynamic_fleet_reference.py", "--check"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr


# --- unconfirmed against unconfirmed (gh-1599) ---------------------------------------------------

UNCONFIRMED = (
    "unconfirmed against unconfirmed, same method: shows a tendency within the fleet, "
    "not an absolute value"
)


def unconfirmed(name, values, **kwargs):
    return reference(
        *(
            model(f"M{i}", figures={name: entry(v, "not_confirmed")}, **kwargs)
            for i, v in enumerate(values)
        )
    )


def test_dutch_roll_damping_is_compared_unconfirmed_without_nearest_models():
    ref = unconfirmed("dutch_roll_damping_ratio", [0.10, 0.20, 0.30])
    figure = design_figure("dutch_roll_damping_ratio", 0.27, confidence="not_confirmed", unit="1")
    (got,), reason = fleet.compare(ref, figure, DESIGN)
    assert reason is None
    assert (got.minimum, got.median, got.maximum, got.count) == (0.10, 0.20, 0.30, 3)
    assert got.nearest == []
    assert UNCONFIRMED in got.notes


def test_gust_yaw_rate_scatter_is_compared_unconfirmed_without_nearest_models():
    ref = unconfirmed("gust_yaw_rate_scatter", [6.0, 12.0])
    figure = design_figure("gust_yaw_rate_scatter", 9.0, confidence="not_confirmed", unit="deg/s")
    (got,), _ = fleet.compare(ref, figure, DESIGN)
    assert got.nearest == [] and UNCONFIRMED in got.notes


def test_roll_figures_name_nearest_models_only_within_a_factor_of_v_times_mac():
    # design: V 12 m/s, MAC 0.2 m -> V * MAC = 2.4; the factor 1.5 admits 1.6 to 3.6
    ref = reference(
        model("NEAR", mac=0.2, figures={"time_to_60_deg_bank": entry(0.50, "not_confirmed", 10.0)}),
        model(
            "EDGE", mac=0.29, figures={"time_to_60_deg_bank": entry(0.31, "not_confirmed", 12.0)}
        ),
        model("BIG", mac=0.4, figures={"time_to_60_deg_bank": entry(0.30, "not_confirmed", 20.0)}),
        model("TINY", mac=0.1, figures={"time_to_60_deg_bank": entry(0.29, "not_confirmed", 5.0)}),
    )
    figure = design_figure("time_to_60_deg_bank", 0.30, confidence="not_confirmed")
    (got,), reason = fleet.compare(ref, figure, DESIGN)
    assert reason is None
    assert got.count == 4
    assert [n.name for n in got.nearest] == ["EDGE", "NEAR"]
    assert UNCONFIRMED in got.notes
    assert any("Reynolds number" in note and "1.5" in note for note in got.notes)


def test_roll_figures_without_the_chord_name_no_nearest_model_and_say_why():
    ref = unconfirmed("time_to_60_deg_bank", [0.3, 0.5])
    design = fleet.DesignGeometry(0.547, None, 0.2, {fleet.MAC: "mean-aerodynamic-chord: error"})
    figure = design_figure("time_to_60_deg_bank", 0.30, confidence="not_confirmed")
    (got,), _ = fleet.compare(ref, figure, design)
    assert got.nearest == []
    assert any(note.startswith("no nearest models:") for note in got.notes)


def test_a_differing_core_version_is_named():
    ref = unconfirmed("gust_yaw_rate_scatter", [6.0, 12.0])
    figure = design_figure(
        "gust_yaw_rate_scatter", 9.0, confidence="not_confirmed", unit="deg/s"
    ).model_copy(update={"core_version": "v2"})
    (got,), _ = fleet.compare(ref, figure, DESIGN)
    assert "computed with core version v2, the fleet with v1" in got.notes


def test_a_figure_with_confirmed_fleet_records_keeps_the_confirmed_rule():
    ref = reference(
        model("A", figures={"gust_yaw_rate_scatter": entry(6.0)}),
        model("B", figures={"gust_yaw_rate_scatter": entry(12.0, "not_confirmed")}),
    )
    figure = design_figure("gust_yaw_rate_scatter", 9.0, unit="deg/s")
    (got,), _ = fleet.compare(ref, figure, DESIGN)
    assert got.count == 1 and UNCONFIRMED not in got.notes and len(got.nearest) == 1
    refused = design_figure("gust_yaw_rate_scatter", 9.0, confidence="not_confirmed", unit="deg/s")
    assert fleet.compare(ref, refused, DESIGN) == (
        [],
        "no fleet comparison: the figure is not confirmed",
    )


def test_the_committed_fleet_compares_the_four_lateral_figures_unconfirmed():
    data = fleet.reference()
    for name, unit in (
        ("dutch_roll_damping_ratio", "1"),
        ("gust_yaw_rate_scatter", "deg/s"),
        ("steady_roll_rate", "deg/s"),
        ("time_to_60_deg_bank", "s"),
    ):
        figure = design_figure(name, 0.3, confidence="not_confirmed", unit=unit)
        got, reason = fleet.compare(data, figure, DESIGN)
        assert reason is None and got and all(UNCONFIRMED in c.notes for c in got), name


def test_the_trim_elevator_share_is_compared_as_supplied_with_the_committed_fleet():
    figure = design_figure("trim_elevator_share", 0.30, unit="1")
    (got,), reason = fleet.compare(fleet.reference(), figure, DESIGN)
    assert reason is None and got.shown_as == "as supplied" and got.value == 0.30
    assert got.minimum < 0.0 < got.median < got.maximum  # some models trim nose-down


def test_a_fleet_computed_with_two_core_versions_accepts_either():
    """The records of one commit may carry more than one core version (gh-1597): re-read
    documents get the newer one while the computing code is unchanged."""
    ref = unconfirmed("gust_yaw_rate_scatter", [6.0, 12.0])
    ref["source"]["core_version"] = "v1, v2"
    for version in ("v1", "v2"):
        figure = design_figure(
            "gust_yaw_rate_scatter", 9.0, confidence="not_confirmed", unit="deg/s"
        ).model_copy(update={"core_version": version})
        (got,), _ = fleet.compare(ref, figure, DESIGN)
        assert not any("core version" in note for note in got.notes)
    other = design_figure(
        "gust_yaw_rate_scatter", 9.0, confidence="not_confirmed", unit="deg/s"
    ).model_copy(update={"core_version": "v3"})
    (got,), _ = fleet.compare(ref, other, DESIGN)
    assert "computed with core version v3, the fleet with v1, v2" in got.notes


def test_the_static_n_alpha_figure_compares_to_nothing_and_raises_nothing():
    """gh-1613: a figure with no rule gives no comparison and no reason; it is not an error."""
    figure = design_figure("static_load_factor_per_alpha", 14.0)
    assert fleet.compare(synthetic(), figure, DESIGN) == ([], None)


# --- full-travel pitch acceleration (gh-1597) ----------------------------------------------------

PITCH_FIGURES = ("full_pull_pitch_acceleration", "full_push_pitch_acceleration")
PITCH_UNIT = "rad/s2"


def pitch_figure(name, value, *, deflection=None, confidence="not_confirmed"):
    base = design_figure(name, value, confidence=confidence, unit=PITCH_UNIT)
    conditions = base.conditions.model_copy(update={"elevator_deflection_deg": deflection})
    return base.model_copy(update={"conditions": conditions})


@pytest.mark.parametrize("name", PITCH_FIGURES)
def test_pitch_acceleration_is_raw_and_times_mac_over_g(name):
    raw, dimensionless = fleet.rules_of(name)
    assert raw.shown_as == "raw"
    assert raw.apply(40.0, None, None, None) == pytest.approx(40.0)
    assert dimensionless.shown_as == "a * MAC / g"
    assert dimensionless.apply(40.0, None, None, 0.34) == pytest.approx(40.0 * 0.34 / 9.80665)
    assert dimensionless.missing(None, None, None) == [fleet.MAC]


@pytest.mark.parametrize("name", PITCH_FIGURES)
def test_pitch_acceleration_is_compared_unconfirmed_without_nearest_models(name):
    ref = unconfirmed(name, [10.0, 20.0, 40.0])
    raw, scaled = fleet.compare(ref, pitch_figure(name, 25.0), DESIGN)[0]
    assert (raw.shown_as, raw.median, raw.count) == ("raw", 20.0, 3)
    assert scaled.shown_as == "a * MAC / g"
    assert scaled.value == pytest.approx(25.0 * 0.2 / 9.80665)
    assert scaled.median == pytest.approx(20.0 * 0.2 / 9.80665)
    assert raw.nearest == []
    assert scaled.nearest == []
    assert UNCONFIRMED in raw.notes


def test_pitch_acceleration_notes_name_inertia_travel_and_the_stability_hint():
    ref = unconfirmed(PITCH_FIGURES[0], [10.0, 20.0])
    (raw, _), _ = fleet.compare(ref, pitch_figure(PITCH_FIGURES[0], 25.0), DESIGN)
    assert any("pitch inertia" in n and "elevator_deflection_deg" in n for n in raw.notes)
    assert (
        "a high value together with a small static margin is a hint, not a verdict: "
        "neither number separates alone"
    ) in raw.notes


def test_pitch_acceleration_shows_the_design_deflection_when_given():
    ref = unconfirmed(PITCH_FIGURES[1], [-10.0, -20.0])
    with_it, _ = fleet.compare(ref, pitch_figure(PITCH_FIGURES[1], -25.0, deflection=15.0), DESIGN)
    without, _ = fleet.compare(ref, pitch_figure(PITCH_FIGURES[1], -25.0), DESIGN)
    assert "design elevator deflection 15.0 deg (trailing edge down positive)" in with_it[0].notes
    assert not any("design elevator deflection" in n for n in without[0].notes)


def test_pitch_acceleration_conditions_accept_the_deflection_and_default_to_none():
    assert DynamicConditions().elevator_deflection_deg is None
    assert DynamicConditions(elevator_deflection_deg=-15.0).elevator_deflection_deg == -15.0


def test_pitch_acceleration_without_a_chord_compares_nothing_and_says_why():
    design = fleet.DesignGeometry(0.547, None, 0.2, {fleet.MAC: "mean-aerodynamic-chord: error"})
    ref = unconfirmed(PITCH_FIGURES[0], [10.0, 20.0])
    assert fleet.compare(ref, pitch_figure(PITCH_FIGURES[0], 25.0), design) == (
        [],
        "no fleet comparison: mean-aerodynamic-chord: error",
    )


def test_a_fleet_from_a_simulation_without_the_pitch_figures_breaks_nothing():
    ref = reference(model("A", figures={"dutch_roll_period": entry(1.0)}))
    got, reason = fleet.compare(ref, pitch_figure(PITCH_FIGURES[0], 25.0), DESIGN)
    assert got == []
    assert reason == "no fleet comparison: no fleet record of this figure is confirmed"


def test_the_committed_fleet_carries_both_pitch_figures_for_every_model():
    data = fleet.reference()
    for name in PITCH_FIGURES:
        found = [m for m in data["models"] if name in m["figures"]]
        assert len(found) == len(data["models"])
        assert all(m["figures"][name]["confidence"] == "not_confirmed" for m in found)
        got, reason = fleet.compare(data, pitch_figure(name, 20.0), DESIGN)
        assert reason is None
        assert len(got) == 2

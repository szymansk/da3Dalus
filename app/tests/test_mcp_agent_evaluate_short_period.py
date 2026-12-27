"""``evaluate`` places the short-period frequency against the span-scaled lower bounds (gh-1610).

Foster (2004) shifts the MIL-F-8785C Category B lower bounds of omega^2 / (n/alpha) with the span;
n/alpha is the simulation's static value from the same figure set as the frequency (gh-1613). The
solver boundary is stubbed exactly as in the other evaluate tests: span 1 m (N = 60).
"""

from __future__ import annotations

import pytest

from app.schemas.agent_evaluation import DynamicConditions, DynamicFigure
from app.services import dynamic_damping_sources as sources
from app.services import evaluation_service
from app.services.dynamic_fleet_comparison import DesignGeometry
from app.tests.test_mcp_agent_evaluate import (  # noqa: F401  (fixtures used by name)
    airfoils_dir as airfoils_dir,
    factory as factory,
    kernel as kernel,
    session as session,
)
from app.tests.test_mcp_agent_evaluate_dynamic import figure, plane_and_sha
from app.tests.test_mcp_agent_put_geometry import call

SPF = "short_period_frequency"
NPA = sources.STATIC_N_PER_ALPHA
assert NPA == "static_load_factor_per_alpha"
SPAN, AREA = 1.0, 0.2
SPEED, MASS = 12.0, 1.2
N_PER_ALPHA = 7.2
SCALE = 60.0 / SPAN


def frequency(omega: float, **overrides) -> dict:
    return figure(SPF, **{"value": omega, "unit": "rad/s", **overrides})


def n_alpha(value: float = N_PER_ALPHA, **overrides) -> dict:
    return figure(NPA, **{"value": value, "unit": "g/rad", **overrides})


def placed(session, kernel, mission: str | None, fig: dict, *others: dict | None) -> dict:
    """The labelled frequency figure; the static n/alpha is in the set unless ``others`` is given."""
    extra = [n_alpha()] if not others else [o for o in others if o is not None]
    aircraft_id, sha = plane_and_sha(session)
    args = {
        "aircraft_id": aircraft_id,
        "dynamic_figures": {"geometry_sha256": sha, "figures": [fig, *extra]},
    }
    if mission:
        args["mission"] = mission
    return call("evaluate", args)["dynamic"]["figures"][0]


@pytest.mark.parametrize(
    ("omega", "statement"),
    [
        (8.0, "meets the span-scaled Level 1 minimum (Foster 2004, phase B, N = 60 m / b)"),
        (5.0, "below the span-scaled Level 1 minimum (Foster 2004, phase B, N = 60 m / b)"),
        (3.0, "below the span-scaled Level 2 minimum (Foster 2004, phase B, N = 60 m / b)"),
    ],
)
def test_trainer_is_placed_against_the_scaled_minima(
    airfoils_dir, factory, session, kernel, omega, statement
):
    got = placed(session, kernel, "trainer", frequency(omega))["frequency_position"]
    assert got["statement"] == statement
    assert got["value"] == pytest.approx(omega**2 / N_PER_ALPHA)
    assert got["n_per_alpha_g_per_rad"] == pytest.approx(N_PER_ALPHA)
    assert got["scale_n"] == pytest.approx(SCALE)
    assert got["assumed_category"] == "B"
    assert got["bounds"] == [
        {"level": 1, "unscaled_lower": 0.085, "lower": pytest.approx(0.085 * SCALE)},
        {"level": 2, "unscaled_lower": 0.038, "lower": pytest.approx(0.038 * SCALE)},
    ]
    assert "Foster" in got["source"] and "Figure 2" in got["source"]
    assert "span" in " ".join(got["assumptions"]).lower()
    assert "neither the static margin nor trimmability" in got["caveat"]
    inputs = got["inputs"]
    assert inputs["span_m"] == SPAN
    assert inputs["speed_m_s"] == SPEED and inputs["mass_kg"] == MASS
    assert inputs["n_per_alpha_figure"] == NPA
    assert set(inputs) == {"speed_m_s", "mass_kg", "span_m", "n_per_alpha_figure"}


def test_evaluate_requests_no_lift_curve_slope_from_the_kernel(
    airfoils_dir, factory, session, kernel
):
    placed(session, kernel, "trainer", frequency(8.0))
    asked = {q for request in kernel.requests for q in request.quantities}
    assert "lift-curve-slope-best-glide" not in asked
    assert {"wing-span", "wing-reference-area"} <= asked


@pytest.mark.parametrize("mission", ["aerobatic", None])
def test_no_category_b_no_position_and_no_kernel_request(
    airfoils_dir, factory, session, kernel, mission
):
    got = placed(session, kernel, mission, frequency(8.0))["frequency_position"]
    assert got["statement"].startswith("no position: ")
    assert got["value"] is None and got["bounds"] == []
    if mission:
        assert "Category B only" in got["statement"]
    else:
        assert "no mission" in got["statement"]


@pytest.mark.parametrize("missing", ["speed_m_s", "mass_kg"])
def test_a_figure_without_speed_or_mass_gets_no_position(
    airfoils_dir, factory, session, kernel, missing
):
    conditions = {"speed_m_s": SPEED, "mass_kg": MASS, "cg_x_m": 0.28}
    conditions[missing] = None
    fig = frequency(8.0, conditions=conditions)
    got = placed(session, kernel, "trainer", fig)["frequency_position"]
    assert got["statement"] == f"no position: the figure has no {missing} in its conditions"
    assert got["value"] is None


def test_a_set_without_the_static_n_alpha_gets_no_position(airfoils_dir, factory, session, kernel):
    got = placed(session, kernel, "trainer", frequency(8.0), None)["frequency_position"]
    assert got["statement"] == "no position: the figure set carries no static n/alpha"
    assert got["value"] is None and got["n_per_alpha_g_per_rad"] is None


def test_a_not_confirmed_n_alpha_gets_no_position(airfoils_dir, factory, session, kernel):
    other = n_alpha(confidence="not_confirmed")
    got = placed(session, kernel, "trainer", frequency(8.0), other)["frequency_position"]
    assert got["statement"] == f"no position: `{NPA}` is not confirmed"


def test_an_n_alpha_with_another_unit_gets_no_position(airfoils_dir, factory, session, kernel):
    got = placed(session, kernel, "trainer", frequency(8.0), n_alpha(unit="1/rad"))
    assert got["frequency_position"]["statement"] == (
        f"no position: `{NPA}` has unit `1/rad` instead of `g/rad`"
    )


@pytest.mark.parametrize(
    "conditions",
    [
        {"speed_m_s": SPEED + 1.0, "mass_kg": MASS, "cg_x_m": 0.28},
        {"speed_m_s": SPEED, "mass_kg": MASS * 1.1, "cg_x_m": 0.28},
    ],
)
def test_an_n_alpha_of_another_state_gets_no_position(
    airfoils_dir, factory, session, kernel, conditions
):
    other = n_alpha(conditions=conditions)
    got = placed(session, kernel, "trainer", frequency(8.0), other)["frequency_position"]
    assert got["statement"] == (
        f"no position: `{NPA}` and the frequency belong to different states (speed or mass differ)"
    )


def test_a_negligible_difference_in_conditions_is_the_same_state(
    airfoils_dir, factory, session, kernel
):
    same = {"speed_m_s": SPEED * (1 + 1e-9), "mass_kg": MASS, "cg_x_m": 0.28}
    got = placed(session, kernel, "trainer", frequency(8.0), n_alpha(conditions=same))
    assert got["frequency_position"]["value"] == pytest.approx(64.0 / N_PER_ALPHA)


def test_the_static_n_alpha_figure_is_not_an_error_in_the_fleet_comparison(
    airfoils_dir, factory, session, kernel
):
    aircraft_id, sha = plane_and_sha(session)
    args = {"aircraft_id": aircraft_id, "mission": "trainer"}
    args["dynamic_figures"] = {"geometry_sha256": sha, "figures": [n_alpha()]}
    (out,) = call("evaluate", args)["dynamic"]["figures"]
    assert out["fleet"] == [] and out["frequency_position"] is None


def test_a_not_confirmed_figure_gets_no_position(airfoils_dir, factory, session, kernel):
    got = placed(session, kernel, "trainer", frequency(8.0, confidence="not_confirmed"))
    assert got["frequency_position"]["statement"] == "no position: not confirmed"


def test_other_figures_have_no_frequency_position(airfoils_dir, factory, session, kernel):
    got = placed(session, kernel, "trainer", figure("dutch_roll_period"))
    assert got["frequency_position"] is None


def test_a_wrong_unit_gets_no_position(airfoils_dir, factory, session, kernel):
    got = placed(session, kernel, "trainer", frequency(8.0, unit="Hz"))["frequency_position"]
    assert got["statement"] == "no position: unit `Hz` instead of `rad/s`"


def test_the_constants_carry_their_source():
    assert (sources.LEVEL_1_LOWER, sources.LEVEL_2_LOWER) == (0.085, 0.038)
    assert sources.REFERENCE_SPAN_M == 60.0
    assert "MIL-F-8785C" in sources.FOSTER_SOURCE and "Foster" in sources.FOSTER_SOURCE


def test_missing_span_or_area_gives_the_reason():
    fig = DynamicFigure(
        name=SPF,
        value=8.0,
        unit="rad/s",
        scenario="linear",
        conditions=DynamicConditions(speed_m_s=SPEED, mass_kg=MASS, cg_x_m=0.28),
        method="linear",
        estimated_inputs=[],
        confidence="ok",
        core_version="0.1.0",
    )
    from aero_kernel.reference_fleet import MissionClass

    nfig = fig.model_copy(update={"name": NPA, "value": N_PER_ALPHA, "unit": "g/rad"})

    design = DesignGeometry(None, 0.2, AREA, {"wing-span": "wing-span: error"})
    got = evaluation_service.frequency_position(fig, [fig, nfig], MissionClass.TRAINER, design)
    assert got.statement == "no position: wing-span: error"

"""``evaluate`` places the short-period frequency against the span-scaled lower bounds (gh-1610).

Foster (2004) shifts the MIL-F-8785C Category B lower bounds of omega^2 / (n/alpha) with the span;
n/alpha is computed statically as q * C_L_alpha / (W/S). The solver boundary is stubbed exactly as
in the other evaluate tests: span 1 m (N = 60), area 0.2 m^2, C_L_alpha 4.8 per rad.
"""

from __future__ import annotations

import pytest

from app.schemas.agent_evaluation import DynamicConditions, DynamicFigure
from app.services import dynamic_damping_sources as sources
from app.services import evaluation_service
from app.services.dynamic_fleet_comparison import DesignGeometry, G, RHO
from app.tests.test_mcp_agent_evaluate import (  # noqa: F401  (fixtures used by name)
    CL_ALPHA,
    airfoils_dir as airfoils_dir,
    factory as factory,
    kernel as kernel,
    session as session,
)
from app.tests.test_mcp_agent_evaluate_dynamic import figure, plane_and_sha
from app.tests.test_mcp_agent_put_geometry import call

SPF = "short_period_frequency"
SPAN, AREA = 1.0, 0.2
SPEED, MASS = 12.0, 1.2
N_PER_ALPHA = 0.5 * RHO * SPEED**2 * CL_ALPHA / (MASS * G / AREA)
SCALE = 60.0 / SPAN


def frequency(omega: float, **overrides) -> dict:
    return figure(SPF, **{"value": omega, "unit": "rad/s", **overrides})


def placed(session, kernel, mission: str | None, fig: dict) -> dict:
    aircraft_id, sha = plane_and_sha(session)
    args = {
        "aircraft_id": aircraft_id,
        "dynamic_figures": {"geometry_sha256": sha, "figures": [fig]},
    }
    if mission:
        args["mission"] = mission
    (out,) = call("evaluate", args)["dynamic"]["figures"]
    return out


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
    assert inputs["span_m"] == SPAN and inputs["wing_reference_area_m2"] == AREA
    assert inputs["lift_curve_slope_per_rad"] == CL_ALPHA
    assert inputs["dynamic_pressure_pa"] == pytest.approx(0.5 * RHO * SPEED**2)
    assert inputs["wing_loading_n_m2"] == pytest.approx(MASS * G / AREA)


def test_the_kernel_quantity_is_the_one_asked_for(airfoils_dir, factory, session, kernel):
    placed(session, kernel, "trainer", frequency(8.0))
    asked = {q for request in kernel.requests for q in request.quantities}
    assert "lift-curve-slope-best-glide" in asked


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
    asked = {q for request in kernel.requests for q in request.quantities}
    assert "lift-curve-slope-best-glide" not in asked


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


def test_a_kernel_failure_gives_the_reason_not_a_substitute(airfoils_dir, factory, session, kernel):
    kernel.cl_alpha = None
    got = placed(session, kernel, "trainer", frequency(8.0))["frequency_position"]
    assert got["statement"].startswith("no position: lift-curve-slope-best-glide: ")
    assert got["value"] is None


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

    design = DesignGeometry(
        None, 0.2, AREA, {"wing-span": "wing-span: error"}, cl_alpha_per_rad=CL_ALPHA
    )
    got = evaluation_service.frequency_position(fig, MissionClass.TRAINER, design)
    assert got.statement == "no position: wing-span: error"

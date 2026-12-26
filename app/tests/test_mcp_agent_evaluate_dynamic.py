"""``evaluate`` passes dynamic flight-quality figures through, bound to the geometry state (gh-1589).

The figures come from the caller (the simulation); da3Dalus computes and judges none of them. The
solver boundary is stubbed exactly as in the static evaluate tests.
"""

from __future__ import annotations

import copy

import pytest
from fastmcp.exceptions import ToolError

from app.services import evaluation_service
from app.tests.test_mcp_agent_evaluate import stored
from app.tests.test_mcp_agent_evaluate import (  # noqa: F401  (fixtures used by name)
    airfoils_dir as airfoils_dir,
    factory as factory,
    kernel as kernel,
    session as session,
)
from app.tests.test_mcp_agent_put_geometry import call

CONDITIONS = {"speed_m_s": 12.0, "mass_kg": 1.2, "cg_x_m": 0.28}


def figure(name: str, **overrides) -> dict:
    base = {
        "name": name,
        "value": 0.445,
        "unit": "s",
        "scenario": "linear",
        "conditions": CONDITIONS,
        "method": "linear",
        "estimated_inputs": [],
        "confidence": "ok",
        "core_version": "0.1.0",
    }
    return {**base, **overrides}


def figures_for(sha: str | None) -> dict:
    return {
        "geometry_sha256": sha,
        "aircraft": "BRYAN",
        "figures": [
            figure("dutch_roll_period"),
            figure(
                "dutch_roll_zeta", value=0.28, unit="1", estimated_inputs=["missing_mass", "ixz"]
            ),
            figure("spiral_time_to_double", value=9.0, confidence="not_confirmed"),
            figure(
                "roll_time_constant",
                value=0.2,
                estimated_inputs=["inertia"],
                confidence="not_confirmed",
                sensitivity={"inertia_minus_30_percent": 0.15, "inertia_plus_30_percent": 0.26},
            ),
        ],
    }


def plane_and_sha(session) -> tuple[str, str]:
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    sha = call("get_geometry", {"aircraft_id": plane["id"]})["state"]["geometry_sha256"]
    return plane["id"], sha


@pytest.mark.parametrize("mission", [None, "aerobatic"])
def test_figures_are_passed_through_with_labels(airfoils_dir, factory, session, kernel, mission):
    aircraft_id, sha = plane_and_sha(session)
    args = {"aircraft_id": aircraft_id, "dynamic_figures": figures_for(sha)}
    if mission:
        args["mission"] = mission
    out = call("evaluate", args)
    dynamic = out["dynamic"]
    assert dynamic["source"] == "supplied by the caller; not computed by da3Dalus"
    assert dynamic["geometry_sha256"] == sha
    sent = figures_for(sha)["figures"]
    got = dynamic["figures"]
    assert [f["name"] for f in got] == [f["name"] for f in sent]
    for given, back in zip(sent, got, strict=True):
        assert {k: v for k, v in back.items() if k != "label"}.items() >= {
            k: v for k, v in given.items() if k != "sensitivity"
        }.items()
    assert got[3]["sensitivity"] == sent[3]["sensitivity"]
    assert [f["label"] for f in got] == [
        "value only",
        "based on estimated inputs: missing_mass, ixz",
        "not confirmed",
        "based on estimated inputs: inertia; not confirmed",
    ]
    assert all("classification" not in f for f in got)


def test_a_wrong_hash_is_refused_naming_both(airfoils_dir, factory, session, kernel):
    aircraft_id, sha = plane_and_sha(session)
    wrong = "0" * 64
    with pytest.raises(ToolError) as caught:
        call("evaluate", {"aircraft_id": aircraft_id, "dynamic_figures": figures_for(wrong)})
    message = str(caught.value)
    assert wrong in message and sha in message
    assert "get_geometry" in message


def test_a_null_hash_is_refused(airfoils_dir, factory, session, kernel):
    aircraft_id, sha = plane_and_sha(session)
    with pytest.raises(ToolError) as caught:
        call("evaluate", {"aircraft_id": aircraft_id, "dynamic_figures": figures_for(None)})
    assert sha in str(caught.value)


def test_without_figures_the_answer_has_no_dynamic_block(airfoils_dir, factory, session, kernel):
    aircraft_id, _ = plane_and_sha(session)
    out = call("evaluate", {"aircraft_id": aircraft_id})
    assert out.get("dynamic") is None


def test_an_unknown_field_in_a_figure_is_rejected(airfoils_dir, factory, session, kernel):
    aircraft_id, sha = plane_and_sha(session)
    payload = copy.deepcopy(figures_for(sha))
    payload["figures"][0]["verdict"] = "good"
    with pytest.raises(ToolError):
        call("evaluate", {"aircraft_id": aircraft_id, "dynamic_figures": payload})


# --- gh-1594: the three damping ratios against published bounds, per mission ---------------------

SP, PH, DR = "short_period_damping_ratio", "phugoid_damping_ratio", "dutch_roll_damping_ratio"


def damping_figures(sha: str, short_period: float = 0.941) -> dict:
    return {
        "geometry_sha256": sha,
        "aircraft": "BRYAN",
        "figures": [
            figure(SP, value=short_period, unit="1"),
            figure(PH, value=0.157, unit="1"),
            figure(DR, value=0.275, unit="1", confidence="not_confirmed"),
            figure("dutch_roll_period"),
        ],
    }


def positions(session, mission: str | None, short_period: float = 0.941) -> dict:
    aircraft_id, sha = plane_and_sha(session)
    args = {"aircraft_id": aircraft_id, "dynamic_figures": damping_figures(sha, short_period)}
    if mission:
        args["mission"] = mission
    return {f["name"]: f for f in call("evaluate", args)["dynamic"]["figures"]}


def test_aerobatic_places_the_figures_against_category_a(airfoils_dir, factory, session, kernel):
    got = positions(session, "aerobatic")
    sp = got[SP]["position"]
    assert sp["assumed_category"] == "A"
    assert "assumption of da3Dalus" in sp["category_basis"]
    assert sp["bounds"] == [{"category": "A", "lower": 0.35, "upper": 1.30}]
    assert "Table 12.11" in sp["source"]
    assert sp["statement"] == "within the Level 1 band for manned aircraft (MIL-F-8785C)"
    ph = got[PH]["position"]
    assert ph["bounds"] == [{"category": "A", "lower": 0.04, "upper": None}]
    assert ph["statement"] == "meets the Level 1 minimum for manned aircraft (MIL-F-8785C)"
    dr = got[DR]["position"]
    assert dr["bounds"] == [{"category": "A", "lower": 0.19, "upper": None}]
    assert dr["statement"] == "no position: not confirmed"
    assert got[DR]["label"] == "not confirmed"


def test_trainer_uses_category_b(airfoils_dir, factory, session, kernel):
    got = positions(session, "trainer", short_period=0.32)
    sp = got[SP]["position"]
    assert sp["assumed_category"] == "B"
    assert sp["bounds"] == [{"category": "B", "lower": 0.30, "upper": 2.00}]
    assert sp["statement"] == "within the Level 1 band for manned aircraft (MIL-F-8785C)"
    assert got[DR]["position"]["bounds"] == [{"category": "B", "lower": 0.08, "upper": None}]


def test_a_value_below_the_bound_says_below(airfoils_dir, factory, session, kernel):
    got = positions(session, "aerobatic", short_period=0.32)
    assert (
        got[SP]["position"]["statement"]
        == "below the Level 1 band for manned aircraft (MIL-F-8785C)"
    )


def test_a_mission_without_an_assumed_category_gives_all_bounds(
    airfoils_dir, factory, session, kernel
):
    sp = positions(session, "sport")[SP]["position"]
    assert sp["assumed_category"] is None
    assert [b["category"] for b in sp["bounds"]] == ["A", "B", "C"]
    assert sp["statement"] == (
        "no position: no flight-phase category is assumed for mission `sport`"
    )


def test_without_a_mission_there_is_no_position(airfoils_dir, factory, session, kernel):
    got = positions(session, None)
    for name in (SP, PH, DR):
        position = got[name]["position"]
        assert position["statement"] == "no position: no mission given"
        assert position["assumed_category"] is None
        assert [b["category"] for b in position["bounds"]] == ["A", "B", "C"]


def test_other_figures_have_no_position(airfoils_dir, factory, session, kernel):
    other = positions(session, "aerobatic")["dutch_roll_period"]
    assert other["position"] is None
    assert other["label"] == "value only"


@pytest.mark.parametrize(
    ("value", "limits", "statement"),
    [
        (0.04, (0.04, None), "meets the Level 1 minimum for manned aircraft (MIL-F-8785C)"),
        (0.10, (0.19, None), "below the Level 1 minimum for manned aircraft (MIL-F-8785C)"),
        (1.50, (0.35, 1.30), "above the Level 1 band for manned aircraft (MIL-F-8785C)"),
        (1.30, (0.35, 1.30), "within the Level 1 band for manned aircraft (MIL-F-8785C)"),
    ],
)
def test_a_minimum_is_met_or_not_and_a_band_has_three_sides(value, limits, statement):
    assert evaluation_service._relative(value, limits) == statement

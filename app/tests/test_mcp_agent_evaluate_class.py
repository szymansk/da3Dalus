"""``evaluate`` with a competition class as the mission (gh-1620, step 2, slice 1: F3K).

The solver boundary is stubbed as in the static evaluate tests: the stub's wing span is 1.0 m, so
F3K's span limit (1500 mm) is met; the mass comes from the request, so the mass limit (600 g) is
compared with what the test passes.
"""

from __future__ import annotations

import math

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from app import mcp_agent_server
from app.services import agent_interface_service
from app.tests.test_mcp_agent_evaluate import stored
from app.tests.test_mcp_agent_evaluate import (  # noqa: F401  (fixtures used by name)
    airfoils_dir as airfoils_dir,
    factory as factory,
    kernel as kernel,
    session as session,
)
from app.tests.test_mcp_agent_put_geometry import call, run

NO_JUDGEMENT = "No judgement of the design is made; the limits of a competition class are compared as published."


def evaluate_f3k(session, mission="F3K", mass=0.7, plane=None) -> dict:
    plane = plane or stored(session, complete=False, cg_target=None)
    values = {} if mass is None else {"aircraft-mass": mass}
    return call("evaluate", {"aircraft_id": plane["id"], "mission": mission, "values": values})


def rules_by_id(out: dict) -> dict[str, dict]:
    return {r["rule_id"]: r for r in out["class_rules"]["rules"]}


def test_f3k_compares_span_and_mass_as_published(airfoils_dir, factory, session, kernel):
    out = evaluate_f3k(session)
    rules = rules_by_id(out)
    assert rules["wingspan"]["status"] == "met"
    assert math.isclose(rules["wingspan"]["value"], 1000.0)
    assert rules["wingspan"]["unit"] == "mm"
    assert rules["mass"]["status"] == "not_met"
    assert math.isclose(rules["mass"]["value"], 700.0)
    assert rules["mass"]["limit"] == 600.0


def test_the_block_has_header_source_and_information_entries(
    airfoils_dir, factory, session, kernel
):
    block = evaluate_f3k(session)["class_rules"]
    assert block["class_id"] == "F3K"
    assert block["name"] == "Hand Launch Gliders"
    assert block["status"] == "official"
    assert block["document"]["edition"] == "2025 Edition, Version 2"
    span = rules_by_id({"class_rules": block})["wingspan"]
    assert (span["source"]["paragraph"], span["source"]["page"]) == ("F3K.2.1", "42")
    assert "F3K" in span["text"]
    assert "1500" in span["text"]
    statuses = {r["rule_id"]: r["status"] for r in block["rules"]}
    assert statuses["nose-radius"] == "information"
    assert statuses["surface-area"] == "information"


def test_the_mass_names_where_it_came_from(airfoils_dir, factory, session, kernel):
    block = evaluate_f3k(session)["class_rules"]
    assert "values" in block["value_origin"]["aircraft-mass"]


def test_the_family_behaviour_is_that_of_throw_glider(airfoils_dir, factory, session, kernel):
    out = evaluate_f3k(session)
    assert out["mission"] == "throw_glider"
    assert out["mission_class_id"] == "F3K"
    assert out["mission_position"]["mission"] == "throw_glider"


def test_the_class_id_is_case_insensitive(airfoils_dir, factory, session, kernel):
    out = evaluate_f3k(session, mission="f3k")
    assert out["mission_class_id"] == "F3K"
    assert out["mission"] == "throw_glider"


def test_a_family_alone_has_no_class_block(airfoils_dir, factory, session, kernel):
    out = evaluate_f3k(session, mission="throw_glider")
    assert out["class_rules"] is None
    assert out["mission_class_id"] is None
    assert out["mission"] == "throw_glider"


def test_the_position_statement_makes_no_judgement_of_the_design(
    airfoils_dir, factory, session, kernel
):
    plane = stored(session, complete=False, cg_target=None)
    for mission in ("F3K", "throw_glider"):
        out = evaluate_f3k(session, mission=mission, plane=plane)
        assert NO_JUDGEMENT in out["position_statement"]


def test_only_the_quantities_the_limits_name_are_requested(airfoils_dir, factory, session, kernel):
    evaluate_f3k(session)
    requested = [r.quantities for r in kernel.requests if "wing-span" in r.quantities]
    assert requested == [["wing-span"]]


def test_a_missing_mass_is_not_checkable_with_a_reason(
    airfoils_dir, factory, session, kernel, monkeypatch
):
    monkeypatch.setattr(agent_interface_service, "stored_mass_kg", lambda db, aircraft_id: None)
    rules = rules_by_id(evaluate_f3k(session, mass=None))
    assert rules["mass"]["status"] == "not_checkable"
    assert "aircraft-mass" in rules["mass"]["reason"]
    assert rules["wingspan"]["status"] == "met"


def test_the_stored_mass_is_used_and_named_without_a_request_value(
    airfoils_dir, factory, session, kernel, monkeypatch
):
    monkeypatch.setattr(agent_interface_service, "stored_mass_kg", lambda db, aircraft_id: 0.5)
    block = evaluate_f3k(session, mass=None)["class_rules"]
    assert rules_by_id({"class_rules": block})["mass"]["status"] == "met"
    assert "total_mass_kg" in block["value_origin"]["aircraft-mass"]


def test_an_unknown_mission_lists_both_vocabularies(airfoils_dir, factory, session, kernel):
    with pytest.raises(ToolError) as caught:
        evaluate_f3k(session, mission="F9Z")
    message = str(caught.value)
    assert "F3K" in message
    assert "glider_trainer" in message


def test_the_tool_description_names_the_classes():
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            return await client.list_tools()

    tool = next(t for t in run(go()) if t.name == "evaluate")
    assert "F3K" in tool.description
    assert "class_rules" in tool.description


FAMILY_LESS = ["F3B", "F5B", "F5A", "F5E", "F5F", "F3P"]


@pytest.mark.parametrize("class_id", FAMILY_LESS)
def test_a_class_without_a_family_gets_its_block_and_a_notice(
    class_id, airfoils_dir, factory, session, kernel
):
    out = evaluate_f3k(session, mission=class_id)
    assert out["mission_class_id"] == class_id
    assert out["class_rules"]["class_id"] == class_id
    assert out["class_rules"]["rules"]
    assert out["mission"] is None
    assert out["mission_position"] is None
    notices = {n["code"]: n["message"] for n in out["notices"]}
    expected = (
        f"class {class_id} has no mission family; statistical bands and mission-specific "
        "sources are not applied."
    )
    assert notices["notice:class_without_family"] == expected


@pytest.mark.parametrize("class_id", FAMILY_LESS)
def test_a_class_without_a_family_says_so_in_the_position_statement(
    class_id, airfoils_dir, factory, session, kernel
):
    out = evaluate_f3k(session, mission=class_id)
    assert f"`{class_id}` has no mission family" in out["position_statement"]
    assert NO_JUDGEMENT in out["position_statement"]
    assert "No mission was given" not in out["position_statement"]


def test_a_class_with_a_family_has_no_such_notice(airfoils_dir, factory, session, kernel):
    out = evaluate_f3k(session, mission="F5J")
    assert out["mission"] == "thermal"
    assert "notice:class_without_family" not in {n["code"] for n in out["notices"]}


def test_a_battery_mass_limit_is_compared_in_the_unit_of_the_rule_book(
    airfoils_dir, factory, session, kernel
):
    rules = rules_by_id(evaluate_f3k(session, mission="F5B"))
    assert rules["battery-mass-min"]["status"] == "not_met"
    assert math.isclose(rules["battery-mass-min"]["value"], 300.0)
    assert rules["battery-mass-min"]["unit"] == "g"

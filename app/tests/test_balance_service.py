"""The balance query of the agent MCP (gh-1535, step 3): CG of the placed masses against the target.

Every number is computed by hand from the document below. The reference aircraft, in kg and m:

    motor          0.10 at x 0.00 (z 0.01)    fixed
    battery        0.20 at x 0.20             proposed
    aileron servo  2 x 0.01 at x 0.50         proposed (quantity 2: 0.02 at that position)
    main_wing      0.30 at x 0.30             structure
    horizontal_tail 0.05 at x 1.00            structure
    body           0.33 at x 0.40             structure

    total 1.00 kg; x moment 0.322 kg*m -> x_cg = 0.322 m; z moment 0.001 -> z_cg = 0.001 m.
"""

from __future__ import annotations

import copy

import pytest

from app.schemas.agent_interface import AgentBalanceResult
from app.services import balance_service as bal
from app.services.agent_interface_service import AgentInterfaceError

MAC_M = 0.2


def installation(name: str, kind: str, mass: float | None, x: float | None) -> dict:
    entry: dict = {"name": name, "kind": kind, "source": "da3dalus", "quantity": 1}
    if mass is not None:
        entry["mass_kg"] = mass
    if x is not None:
        entry["position_m"] = [x, 0.0, 0.0]
        entry["placement"] = {"status": "proposed", "source": "balsa-konstruktion"}
    return entry


def structure(key: str, mass: float, x: float, device: str | None = None) -> dict:
    entry = {
        "attached_to": key,
        "mass_kg": mass,
        "cg_m": [x, 0.0, 0.0],
        "status": "proposed",
        "source": "balsa-konstruktion",
    }
    if device is not None:
        entry["device"] = device
    return entry


def document(x_forward: float | None = 0.30, x_aft: float | None = 0.34) -> dict:
    motor = installation("motor", "motor", 0.10, 0.0)
    motor["position_m"] = [0.0, 0.0, 0.01]
    motor["placement"] = {"status": "fixed", "source": "plan"}
    servo = installation("aileron_servo", "servo", 0.01, 0.5)
    servo["quantity"] = 2
    doc = {
        "name": "ref",
        "total_mass_kg": 1.0,
        "wings": {
            "main_wing": {"x_secs": [{"trailing_edge_device": {"role": "aileron"}}, {}]},
            "horizontal_tail": {"x_secs": [{"trailing_edge_device": {"role": "elevator"}}]},
        },
        "fuselages": {"body": {}},
        "installations": [motor, installation("battery", "battery", 0.20, 0.2), servo],
        "structure_mass": [
            structure("main_wing", 0.30, 0.30),
            structure("horizontal_tail", 0.05, 1.0),
            structure("body", 0.33, 0.40),
        ],
    }
    if x_forward is not None:
        doc["design_requirements"] = {
            "cg_target": {"x_forward_m": x_forward, "x_aft_m": x_aft, "source": "da3dalus"}
        }
    return doc


def evaluate(
    doc: dict, stroke=None, ballast_x=None, mac: float | None = MAC_M
) -> AgentBalanceResult:
    return bal.evaluate(doc, stroke, ballast_x, bal.MacValue(mac_m=mac, note=None))


# --- the pure arithmetic -------------------------------------------------------------------------


def test_centre_of_gravity_by_hand():
    points, unplaced, without_mass = bal.mass_points(document())
    assert unplaced == []
    assert without_mass == []
    total, cg = bal.centre_of_gravity(points)
    assert total == pytest.approx(1.0)
    assert cg == pytest.approx((0.322, 0.0, 0.001))


def test_a_quantity_of_two_counts_both_at_one_position():
    points, _, _ = bal.mass_points(document())
    servo = next(p for p in points if p.name == "aileron_servo")
    assert servo.mass_kg == pytest.approx(0.02)
    assert servo.position_m == pytest.approx((0.5, 0.0, 0.0))


def test_no_masses_give_no_centre_of_gravity():
    total, cg = bal.centre_of_gravity([])
    assert total == pytest.approx(0.0)
    assert cg is None


def test_target_shift_to_the_nearest_bound():
    assert bal.target_shift(0.322, 0.33, 0.36) == pytest.approx(0.008)
    assert bal.target_shift(0.37, 0.33, 0.36) == pytest.approx(-0.01)
    assert bal.target_shift(0.345, 0.33, 0.36) == pytest.approx(0.0)


def test_battery_shift_by_hand():
    # dx = (x_target - x_cg) * m_total / m_battery = 0.008 * 1.0 / 0.2
    assert bal.battery_shift(0.008, 1.0, 0.2) == pytest.approx(0.04)
    assert bal.battery_shift(-0.01, 1.0, 0.2) == pytest.approx(-0.05)


@pytest.mark.parametrize(
    ("required", "stroke", "sufficient", "used"),
    [
        (0.04, (0.01, 0.05), True, 0.04),
        (0.04, (0.01, 0.025), False, 0.025),
        (-0.05, (0.06, 0.0), True, -0.05),
        (-0.05, (0.02, 0.1), False, -0.02),
    ],
)
def test_stroke_limits_the_shift(required, stroke, sufficient, used):
    ok, shift = bal.stroke_limited_shift(required, stroke)
    assert ok is sufficient
    assert shift == pytest.approx(used)


def test_cg_after_moving_a_mass():
    # x_cg' = 0.322 + 0.2 * 0.025 / 1.0
    assert bal.cg_after_move(0.322, 1.0, 0.2, 0.025) == pytest.approx(0.327)


def test_ballast_mass_by_hand():
    # m = m_total (x_t - x_cg) / (x_b - x_t) = 1.0 * 0.003 / 0.67
    mass, reason = bal.ballast_mass(0.327, 1.0, 0.33, 1.0)
    assert mass == pytest.approx(0.003 / 0.67)
    assert reason is None


def test_ballast_on_the_wrong_side_cannot_reach_the_target():
    assert bal.ballast_mass(0.327, 1.0, 0.33, 0.1) == (None, "wrong_side")


def test_ballast_at_the_bound_has_no_lever():
    assert bal.ballast_mass(0.327, 1.0, 0.33, 0.33) == (None, "zero_lever")


def test_missing_structures_are_the_bodies_without_their_own_entry():
    doc = document()
    doc["structure_mass"] = [structure("main_wing", 0.018, 0.47, device="aileron")]
    # the device entry is the aileron alone, not the wing
    assert bal.structures_missing(doc) == ["main_wing", "horizontal_tail", "body"]
    assert bal.structures_missing(document()) == []


# --- the whole answer, from a document -----------------------------------------------------------


def test_complete_aircraft_inside_the_target():
    out = evaluate(document())
    assert out.complete is True
    assert out.completeness.startswith("Complete")
    assert out.total_mass_kg == pytest.approx(1.0)
    assert out.cg_m == pytest.approx([0.322, 0.0, 0.001])
    assert out.cg_target.status == "inside"
    assert out.cg_target.shift_to_target_mm is None
    assert out.battery_shift is None
    assert len(out.masses) == 6


def test_outside_the_target_the_battery_shift_is_given():
    out = evaluate(document(0.33, 0.36))
    target = out.cg_target
    assert target.status == "forward_of_target"
    assert target.nearest_bound_m == pytest.approx(0.33)
    assert target.shift_to_target_mm == pytest.approx(8.0)
    assert target.shift_to_target_percent_mac == pytest.approx(4.0)  # 8 mm / 200 mm
    assert target.mac_m == pytest.approx(MAC_M)
    shift = out.battery_shift
    assert shift.proposed is True
    assert shift.battery == "battery"
    assert shift.battery_mass_kg == pytest.approx(0.2)
    assert shift.required_shift_m == pytest.approx(0.04)
    assert shift.stroke_sufficient is None


def test_aft_of_the_target_the_shift_is_negative():
    out = evaluate(document(0.28, 0.31))
    assert out.cg_target.status == "aft_of_target"
    assert out.cg_target.shift_to_target_mm == pytest.approx(-12.0)
    assert out.battery_shift.required_shift_m == pytest.approx(-0.06)


def test_a_sufficient_stroke():
    shift = evaluate(document(0.33, 0.36), stroke=[0.01, 0.05]).battery_shift
    assert shift.stroke_m == pytest.approx([0.01, 0.05])
    assert shift.stroke_sufficient is True
    assert shift.shift_at_stop_m is None
    assert shift.cg_at_stop_m is None


def test_an_insufficient_stroke_gives_the_cg_at_the_stop():
    shift = evaluate(document(0.33, 0.36), stroke=[0.01, 0.025]).battery_shift
    assert shift.stroke_sufficient is False
    assert shift.shift_at_stop_m == pytest.approx(0.025)
    assert shift.cg_at_stop_m == pytest.approx([0.327, 0.0, 0.001])
    assert shift.ballast is None


def test_ballast_needed_at_the_stop():
    shift = evaluate(document(0.33, 0.36), stroke=[0.01, 0.025], ballast_x=1.0).battery_shift
    assert shift.ballast.x_m == pytest.approx(1.0)
    assert shift.ballast.mass_kg == pytest.approx(0.003 / 0.67)
    assert shift.ballast.reachable is True


def test_ballast_on_the_wrong_side_is_said():
    ballast = evaluate(
        document(0.33, 0.36), stroke=[0.01, 0.025], ballast_x=0.1
    ).battery_shift.ballast
    assert ballast.reachable is False
    assert ballast.mass_kg is None
    assert "side" in ballast.message


def test_an_unused_ballast_position_is_declared():
    out = evaluate(document(0.33, 0.36), ballast_x=1.0)
    assert out.battery_shift.ballast is None
    assert "notice:ballast_x_not_used" in {n.code for n in out.notices}


def test_an_unplaced_battery_makes_the_result_incomplete():
    # without the battery: 0.8 kg, x moment 0.282 -> x_cg 0.3525, forward of [0.36, 0.40]
    doc = document(0.36, 0.40)
    battery = doc["installations"][1]
    del battery["position_m"], battery["placement"]
    out = evaluate(doc)
    assert out.complete is False
    assert out.missing.unplaced_installations == ["battery"]
    assert "battery" in out.completeness
    assert "not the aircraft's" in out.completeness
    assert out.total_mass_kg == pytest.approx(0.8)
    assert out.cg_m[0] == pytest.approx(0.3525)
    assert out.battery_shift.proposed is False
    assert "not placed" in out.battery_shift.message


def test_a_wing_without_structure_mass_makes_the_result_incomplete():
    doc = document()
    doc["structure_mass"] = doc["structure_mass"][:1] + doc["structure_mass"][2:]
    out = evaluate(doc)
    assert out.complete is False
    assert out.missing.structures_without_mass == ["horizontal_tail"]
    assert "horizontal_tail" in out.completeness


def test_an_installation_without_mass_is_listed():
    doc = document()
    doc["installations"].append(installation("receiver", "receiver", None, 0.25))
    out = evaluate(doc)
    assert out.complete is False
    assert out.missing.installations_without_mass == ["receiver"]


def test_no_cg_target_gives_the_cg_with_a_notice():
    out = evaluate(document(None, None))
    assert out.cg_m == pytest.approx([0.322, 0.0, 0.001])
    assert out.cg_target.status == "no_target"
    assert out.battery_shift is None
    assert "notice:no_cg_target" in {n.code for n in out.notices}


def test_several_batteries_propose_no_shift():
    doc = document(0.33, 0.36)
    doc["installations"].append(installation("battery_2", "battery", 0.1, 0.25))
    shift = evaluate(doc).battery_shift
    assert shift.proposed is False
    assert shift.required_shift_m is None
    assert "2 batteries" in shift.message


def test_no_battery_proposes_no_shift():
    doc = document(0.36, 0.40)  # x_cg 0.3525 without the battery
    del doc["installations"][1]
    shift = evaluate(doc).battery_shift
    assert shift.proposed is False
    assert "no battery" in shift.message


@pytest.mark.parametrize("status", ["fixed", "measured"])
def test_a_fixed_or_measured_battery_proposes_no_shift(status):
    doc = document(0.33, 0.36)
    doc["installations"][1]["placement"] = {"status": status, "source": "user"}
    shift = evaluate(doc).battery_shift
    assert shift.proposed is False
    assert status in shift.message


def test_mass_comparison_with_the_stated_total():
    doc = document()
    doc["total_mass_kg"] = 1.1
    comparison = evaluate(doc).mass_comparison
    assert comparison.stated_total_mass_kg == pytest.approx(1.1)
    assert comparison.difference_kg == pytest.approx(-0.1)
    assert comparison.difference_percent == pytest.approx(-0.1 / 1.1 * 100.0)


def test_mass_comparison_without_a_stated_total():
    doc = document()
    del doc["total_mass_kg"]
    comparison = evaluate(doc).mass_comparison
    assert comparison.stated_total_mass_kg is None
    assert comparison.difference_kg is None
    assert "no total_mass_kg" in comparison.message


def test_without_a_mac_the_distance_is_in_mm_only():
    doc = document(0.33, 0.36)
    out = bal.evaluate(doc, None, None, bal.MacValue(mac_m=None, note="no aerosandbox"))
    assert out.cg_target.shift_to_target_mm == pytest.approx(8.0)
    assert out.cg_target.shift_to_target_percent_mac is None
    notice = next(n for n in out.notices if n.code == "notice:mac_unavailable")
    assert "no aerosandbox" in notice.message


def test_no_placed_mass_at_all():
    doc = document()
    doc["installations"] = []
    doc["structure_mass"] = []
    out = evaluate(doc)
    assert out.cg_m is None
    assert out.total_mass_kg == pytest.approx(0.0)
    assert out.cg_target.status == "no_masses"
    assert out.complete is False


def test_y_and_z_are_reported_not_judged():
    doc = document()
    doc["structure_mass"][2]["cg_m"] = [0.40, 0.3, -0.5]
    out = evaluate(doc)
    assert out.cg_m == pytest.approx([0.322, 0.099, 0.001 - 0.165])
    assert out.cg_target.status == "inside"


# --- input checks --------------------------------------------------------------------------------


@pytest.mark.parametrize("stroke", [[0.01], [0.01, -0.02], [0.01, 0.02, 0.03], [float("nan"), 0.0]])
def test_an_invalid_stroke_is_refused(stroke):
    with pytest.raises(AgentInterfaceError, match="battery_stroke_m"):
        bal.checked_stroke(stroke)


def test_a_valid_stroke_is_a_pair():
    assert bal.checked_stroke([0.0, 0.03]) == (0.0, 0.03)
    assert bal.checked_stroke(None) is None


def test_an_invalid_ballast_position_is_refused():
    infinite = float("inf")
    with pytest.raises(AgentInterfaceError, match="ballast_x_m"):
        bal.checked_ballast_x(infinite)


def test_evaluate_does_not_change_the_document():
    doc = document(0.33, 0.36)
    before = copy.deepcopy(doc)
    evaluate(doc, stroke=[0.0, 0.01], ballast_x=1.0)
    assert doc == before

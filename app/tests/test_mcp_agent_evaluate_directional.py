"""``evaluate`` shows the weathercock stability among the flown plan models (gh-1605).

The solver boundary is stubbed as in the static evaluate tests: the design's value per world is
fixed by the stub (0.030 / 0.032 / 0.034). The arithmetic is checked against a small injected
reference worked out by hand; one test reads the real committed reference for structure.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import evaluation_service
from app.tests import test_mcp_agent_evaluate as stub
from app.tests.test_mcp_agent_evaluate import WEATHERCOCK, stored
from app.tests.test_mcp_agent_evaluate import (  # noqa: F401  (fixtures used by name)
    airfoils_dir as airfoils_dir,
    factory as factory,
    kernel as kernel,
    session as session,
)
from app.tests.test_mcp_agent_put_geometry import call

TEXTBOOK, PAPPAS, AVL = (f"neutral-point={w}" for w in ("textbook", "pappas", "avl"))
REPO = Path(__file__).resolve().parents[2]


def member(name: str, mission_class: str | None, **worlds: float) -> dict:
    return {
        "member": name,
        "mission_class": mission_class,
        "worlds": {f"neutral-point={w}": v for w, v in worlds.items()},
    }


SMALL_REFERENCE = {
    "examples": {},
    "sources": {},
    "weathercock_stability_md": {
        "unit": "1/rad",
        "members": [
            member("A", "trainer", textbook=0.010, pappas=0.020, avl=0.030),
            member("B", None, textbook=0.031, pappas=0.033),
            member("C", "sport", textbook=0.050, pappas=0.100, avl=0.036),
            member("D", "slope", textbook=0.060, avl=0.090),
            member("E", None, textbook=0.020, pappas=0.030, avl=0.040),
        ],
    },
}


def evaluate(session, **extra) -> dict:
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    return call("evaluate", {"aircraft_id": plane["id"], **extra})


def names(world: dict) -> list[str]:
    return [n["name"] for n in world["nearest"]]


def test_design_value_per_world_with_statistics_and_nearest(
    airfoils_dir, factory, session, kernel, monkeypatch
):
    monkeypatch.setattr(evaluation_service, "reference", lambda: SMALL_REFERENCE)
    block = evaluate(session)["directional"]
    assert block["quantity"] == "weathercock-stability-md"
    assert block["unit"] == "1/rad"
    assert block["speed"] == "at the minimum-drag speed"
    assert block["axes"] == "stability axes"
    assert block["status"] == "ok"
    assert block["message"] is None
    assert block["design"]["worlds"] == pytest.approx(WEATHERCOCK)
    textbook, pappas, avl = (block["fleet"][w] for w in (TEXTBOOK, PAPPAS, AVL))
    assert (textbook["count"], pappas["count"], avl["count"]) == (5, 4, 4)
    assert textbook["median"] == pytest.approx(0.031)
    assert (textbook["minimum"], textbook["maximum"]) == pytest.approx((0.010, 0.060))
    assert (textbook["minimum_model"], textbook["maximum_model"]) == ("A", "D")
    assert (avl["minimum_model"], avl["maximum_model"]) == ("A", "D")
    assert pappas["median"] == pytest.approx(0.0315)
    assert avl["median"] == pytest.approx(0.038)
    assert names(textbook) == ["B", "E", "A"]
    assert names(pappas) == ["B", "E", "A"]
    assert names(avl) == ["C", "A", "E"]
    assert textbook["nearest"][0] == {"name": "B", "value": 0.031, "mission_class": None}
    assert avl["nearest"][0]["mission_class"] == "sport"
    assert "not measurements" in block["source"]
    assert "near zero" in block["caveat"]
    assert "sourced threshold" in block["caveat"]


def test_the_block_is_the_same_with_a_mission(airfoils_dir, factory, session, kernel, monkeypatch):
    monkeypatch.setattr(evaluation_service, "reference", lambda: SMALL_REFERENCE)
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    without = call("evaluate", {"aircraft_id": plane["id"]})["directional"]
    with_mission = call("evaluate", {"aircraft_id": plane["id"], "mission": "trainer"})
    assert with_mission["directional"] == without


def test_a_kernel_failure_gives_status_and_message_and_no_nearest(
    airfoils_dir, factory, session, kernel, monkeypatch
):
    monkeypatch.setattr(evaluation_service, "reference", lambda: SMALL_REFERENCE)
    kernel.weathercock_failed = True
    block = evaluate(session)["directional"]
    assert block["status"] == "error"
    assert block["design"] is None
    assert block["message"]["code"].endswith("internal")
    assert block["message"]["message"]
    assert block["fleet"][TEXTBOOK]["count"] == 5  # the statistics are still shown
    assert all(world["nearest"] == [] for world in block["fleet"].values())


def test_a_world_the_design_lacks_has_statistics_but_no_nearest(
    airfoils_dir, factory, session, kernel, monkeypatch
):
    monkeypatch.setattr(evaluation_service, "reference", lambda: SMALL_REFERENCE)
    monkeypatch.setattr(stub, "WEATHERCOCK", {TEXTBOOK: 0.030})
    block = evaluate(session)["directional"]
    assert names(block["fleet"][TEXTBOOK]) == ["B", "E", "A"]
    assert block["fleet"][AVL]["nearest"] == []
    assert block["fleet"][AVL]["count"] == 4


def test_the_real_reference_carries_the_plan_models(airfoils_dir, factory, session, kernel):
    block = evaluate(session)["directional"]
    textbook = block["fleet"][TEXTBOOK]
    assert textbook["count"] >= 20
    assert textbook["minimum"] <= textbook["median"] <= textbook["maximum"]
    assert len(textbook["nearest"]) == 3
    raw = json.loads(evaluation_service.REFERENCE_FILE.read_text(encoding="utf-8"))
    by_value = sorted(
        raw["weathercock_stability_md"]["members"], key=lambda m: m["worlds"][TEXTBOOK]
    )
    assert "VOODOO" in [m["member"] for m in by_value[:3]]  # among the smallest
    assert {TEXTBOOK, AVL} <= set(block["fleet"])


def test_existing_fields_are_unchanged(airfoils_dir, factory, session, kernel):
    out = evaluate(session)
    assert out["neutral_point"]["slug"] == "neutral-point"
    assert out["mean_aerodynamic_chord"]["slug"] == "mean-aerodynamic-chord"
    assert out["dynamic"] is None


def test_the_reference_build_check_passes():
    done = subprocess.run(
        [sys.executable, "scripts/build_evaluation_reference.py", "--check"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr

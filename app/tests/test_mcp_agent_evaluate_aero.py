"""``evaluate`` through the real kernel (gh-1565), aero tier: real AeroSandbox and AVL.

A fleet document is stored through ``put_geometry`` into the test database (never db/test.db) and
evaluated at its plan's CG mark. The neutral points must be those the generated fleet examples
carry (the plan-batch goldens, regression, not validation), and the static margin at the mark must
be the example's: the tool and the generated file read one authority.
"""

from __future__ import annotations

import pytest
from aero_kernel.reference_fleet import PLAN_CG_MARKS, FleetMember, reference_document

from app import mcp_agent_server
from app.services import create_wing_configuration, evaluation_service, geometry_import_service
from app.tests.test_mcp_agent_put_geometry import call

pytestmark = [pytest.mark.aero, pytest.mark.integration]

REL = 2e-3  # the regression tolerance of the fleet goldens


@pytest.fixture
def factory(client_and_db, tmp_path, monkeypatch):
    """The test database, and an airfoil directory of its own for the stored inline contours."""
    _, factory_ = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory_)
    directory = tmp_path / "components" / "airfoils"
    directory.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(geometry_import_service, "AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_airfoil_map", None)
    return factory_


def example(mission: str, member: FleetMember) -> dict:
    examples = evaluation_service.reference()["examples"][mission]
    return next(e for e in examples if e["member"] == member.name)


@pytest.mark.parametrize(
    ("member", "mission"),
    [(FleetMember.CLOUD_NINER, "sport"), (FleetMember.LITTLE_PLANK_III, "slope")],
    ids=["tailed", "tailless"],
)
def test_evaluate_a_fleet_member_at_its_plan_mark(factory, member, mission):
    created = call(
        "put_geometry", {"document": {**reference_document(member), "name": member.name}}
    )
    mark = PLAN_CG_MARKS[member].x_m
    out = call(
        "evaluate",
        {
            "aircraft_id": created["aircraft_id"],
            "mission": mission,
            "values": {
                "aircraft-mass": member.mass_kg,
                "altitude": 0.0,
                "centre-of-gravity-measured": mark,
            },
        },
    )
    expected = example(mission, member)
    worlds = out["neutral_point"]["interval"]["worlds"]
    assert set(worlds) == set(expected["neutral_point_m"])
    for key, x_np in expected["neutral_point_m"].items():
        assert worlds[key] == pytest.approx(x_np, rel=REL)
    (point,) = out["current_cg"]["points"]
    plan_mark = next(m for m in expected["marks"] if m["name"] == "plan mark")
    for key, margin in plan_mark["static_margin"].items():
        assert point["static_margin"]["worlds"][key] == pytest.approx(margin, abs=REL)
    target = next(m for m in out["measures"] if m["state"] == "target")
    assert target["cg_m"]["conservative_world"] == out["conservative_world"]
    assert any("fuselage_not_modelled" in n["code"] for n in out["notices"])

"""The ``balance`` tool of the agent MCP (gh-1535, step 3), end to end over a stored aircraft.

The arithmetic is checked by hand in ``test_balance_service``; here the tool reads the stored
document (installations from the component tree, ``structure_mass`` and ``cg_target`` from the
aeroplane), takes the main wing's MAC from the canon's ``mean-aerodynamic-chord`` (stubbed, the
fast tier has no AeroSandbox) and answers agent-suitable errors.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from aero_kernel.errors import ErrorCategory
from aero_kernel.schema import KernelError, Provenance, QuantityResult, QuantityStatus
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy.orm import Session

from app import mcp_agent_server
from app.schemas.canon import CanonComputeResponse
from app.services import agent_interface_service as svc
from app.services import create_wing_configuration, geometry_import_service
from app.tests.test_geometry_format_v7 import v7_document
from app.tests.test_mcp_agent_put_geometry import call, naca00xx, run, write_dat

MISSING_ID = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def airfoils_dir(client_and_db, tmp_path, monkeypatch) -> Path:
    """An airfoil directory of its own, as in test_mcp_agent_put_geometry."""
    directory = tmp_path / "components" / "airfoils"
    directory.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(geometry_import_service, "AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_airfoil_map", None)
    write_dat(directory / "testfoil.dat", naca00xx(0.12))
    return directory


@pytest.fixture
def session(client_and_db) -> Session:
    _, factory_ = client_and_db
    with factory_() as db:
        yield db


@pytest.fixture
def factory(client_and_db, monkeypatch):
    _, factory_ = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory_)
    return factory_


@pytest.fixture
def mac_stub(monkeypatch):
    """The canon answers mean-aerodynamic-chord = 0.25 m; the calls are recorded."""
    calls = []

    async def fake(request, db):
        calls.append(request)
        result = QuantityResult(
            slug="mean-aerodynamic-chord",
            status=QuantityStatus.OK,
            value=0.25,
            unit="m",
            tool="GEO",
            application="a",
        )
        return CanonComputeResponse(
            quantities=[result],
            input_errors=[],
            provenance=Provenance(build_digest="t"),
            verdicts=[],
            needs_confirmation=[],
            logs=[],
        )

    monkeypatch.setattr(svc.canon_service, "compute_canon", fake)
    return calls


def placed_document(session, x_forward: float, x_aft: float) -> dict:
    """The v7 document with a placed proposed battery and a cg_target; fin and canopy have no mass."""
    document = v7_document(session, "balanced")
    document["installations"] = [
        {
            "name": "battery",
            "kind": "battery",
            "source": "da3dalus",
            "mass_kg": 0.2,
            "position_m": [0.2, 0.0, 0.0],
            "placement": {"status": "proposed", "source": "balsa-konstruktion"},
            "attached_to": "Rumpf",
        }
    ]
    document["design_requirements"] = {
        "cg_target": {"x_forward_m": x_forward, "x_aft_m": x_aft, "source": "da3dalus"}
    }
    return document


def test_balance_is_listed_with_a_description():
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            return await client.list_tools()

    tool = next(t for t in run(go()) if t.name == "balance")
    for phrase in ("battery_stroke_m", "ballast_x_m", "positive", "complete", "metres"):
        assert phrase in tool.description


def test_balance_of_a_stored_aircraft(airfoils_dir, factory, session, mac_stub):
    created = call("put_geometry", {"document": placed_document(session, 0.6, 0.7)})
    out = call(
        "balance",
        {"aircraft_id": created["aircraft_id"], "battery_stroke_m": [0.0, 0.5], "ballast_x_m": 1.5},
    )
    # battery 0.2 + structure 0.312 + 0.018 + 0.041 + 0.24 = 0.811 kg
    assert out["total_mass_kg"] == pytest.approx(0.811)
    x_cg = (0.2 * 0.2 + 0.312 * 0.402 + 0.018 * 0.47 + 0.041 * 1.012 + 0.24 * 0.455) / 0.811
    assert out["cg_m"][0] == pytest.approx(x_cg)
    assert out["complete"] is False
    # the rich plane's fin and its canopy body (a fuselage of the document) have no entry
    assert out["missing"]["structures_without_mass"] == ["vertical_tail", "Haube"]
    assert out["state"] == call("get_geometry", {"aircraft_id": created["aircraft_id"]})["state"]
    target = out["cg_target"]
    assert target["status"] == "forward_of_target"
    assert target["mac_m"] == pytest.approx(0.25)
    assert target["shift_to_target_percent_mac"] == pytest.approx((0.6 - x_cg) / 0.25 * 100.0)
    assert out["battery_shift"]["required_shift_m"] == pytest.approx((0.6 - x_cg) * 0.811 / 0.2)
    assert [r.quantities for r in mac_stub] == [["mean-aerodynamic-chord"]]


def test_inside_the_target_the_mac_is_not_computed(airfoils_dir, factory, session, mac_stub):
    created = call("put_geometry", {"document": placed_document(session, 0.3, 0.5)})
    out = call("balance", {"aircraft_id": created["aircraft_id"]})
    assert out["cg_target"]["status"] == "inside"
    assert mac_stub == []


def test_a_mac_the_canon_cannot_compute_gives_mm_only(airfoils_dir, factory, session, monkeypatch):
    async def failing(request, db):
        result = QuantityResult(
            slug="mean-aerodynamic-chord",
            status=QuantityStatus.ERROR,
            error=KernelError(
                code="tool_unavailable",
                category=ErrorCategory.TOOL_UNAVAILABLE,
                message="AeroSandbox is not installed.",
                hint="Install aerosandbox.",
            ),
        )
        return CanonComputeResponse(
            quantities=[result],
            input_errors=[],
            provenance=Provenance(build_digest="t"),
            verdicts=[],
            needs_confirmation=[],
            logs=[],
        )

    monkeypatch.setattr(svc.canon_service, "compute_canon", failing)
    created = call("put_geometry", {"document": placed_document(session, 0.6, 0.7)})
    out = call("balance", {"aircraft_id": created["aircraft_id"]})
    assert out["cg_target"]["shift_to_target_mm"] > 0
    assert out["cg_target"]["shift_to_target_percent_mac"] is None
    notices = {n["code"]: n["message"] for n in out["notices"]}
    assert "AeroSandbox is not installed." in notices["notice:mac_unavailable"]


@pytest.mark.parametrize("aircraft_id", [MISSING_ID, "nonsense"])
def test_an_unknown_aircraft_names_list_aircraft(client_and_db, factory, aircraft_id):
    with pytest.raises(ToolError, match="list_aircraft"):
        call("balance", {"aircraft_id": aircraft_id})


def test_an_invalid_stroke_is_a_tool_error(airfoils_dir, factory, session, mac_stub):
    created = call("put_geometry", {"document": placed_document(session, 0.6, 0.7)})
    with pytest.raises(ToolError, match=r"battery_stroke_m must be \[forward, aft\]"):
        call("balance", {"aircraft_id": created["aircraft_id"], "battery_stroke_m": [0.1, -0.1]})


def test_balance_returns_the_total_inertia_about_the_cg(airfoils_dir, factory, session, mac_stub):
    document = placed_document(session, 0.3, 0.5)
    tensor = {"ixx": 0.01, "iyy": 0.004, "izz": 0.012, "ixy": 0.0, "ixz": 0.0005, "iyz": 0.0}
    document["structure_mass"][0]["inertia_kg_m2"] = tensor
    created = call("put_geometry", {"document": document})
    out = call("balance", {"aircraft_id": created["aircraft_id"]})
    inertia = out["inertia"]
    assert inertia["reference_cg_m"] == pytest.approx(out["cg_m"])
    assert inertia["complete"] is out["complete"] is False
    # the wing entry carries its own tensor (0.312 of 0.811 kg); battery and the rest are points
    assert inertia["own_tensor_mass_fraction"] == pytest.approx(0.312 / 0.811)
    assert "battery" in inertia["point_mass_only"]
    assert "main_wing" not in inertia["point_mass_only"]
    assert inertia["ixz"] != pytest.approx(0.0, abs=1e-9)
    # the wing's own tensor is in the total: the total is at least its Iyy
    assert inertia["iyy"] > tensor["iyy"]


def test_a_stored_aircraft_without_a_tensor_has_a_point_mass_total(
    airfoils_dir, factory, session, mac_stub
):
    created = call("put_geometry", {"document": placed_document(session, 0.3, 0.5)})
    inertia = call("balance", {"aircraft_id": created["aircraft_id"]})["inertia"]
    assert inertia["own_tensor_mass_fraction"] == pytest.approx(0.0)
    assert len(inertia["point_mass_only"]) == 5  # battery and the four structure entries

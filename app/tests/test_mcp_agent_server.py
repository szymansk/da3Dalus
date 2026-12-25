"""The agent-facing MCP server (gh-1536): tools, resources, failures; the kernel is stubbed."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import jsonschema
import pytest
from aero_kernel.schema import (
    ComputeResult,
    Interval,
    KernelError,
    ErrorCategory,
    Provenance,
    QuantityResult,
    QuantityStatus,
    Reason,
    ReasonCode,
)
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy.orm import Session

from app import mcp_agent_server
from app.main import create_app
from app.models.aeroplanemodel import WingModel
from app.schemas.canon import CanonComputeResponse
from app.services import agent_interface_service as svc
from app.tests.conftest import seed_integration_aeroplane
from app.tests.test_canon_aeroplane_input import assume_mass

SCHEMA = Path(__file__).resolve().parents[2] / "docs/geometry-format/airplane-geometry.schema.json"
MISSING_ID = "00000000-0000-4000-8000-000000000000"


@pytest.fixture
def session(client_and_db) -> Session:
    _, factory = client_and_db
    with factory() as db:
        yield db


@pytest.fixture
def plane(session, client_and_db, monkeypatch):
    _, factory = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory)
    return seed_integration_aeroplane(session)


@pytest.fixture
def stub_compute(monkeypatch):
    calls = []

    async def fake(request, db):
        calls.append(request)
        results = []
        for index, slug in enumerate(request.quantities):
            if index == 0 or len(request.quantities) == 1:
                results.append(
                    QuantityResult(
                        slug=slug,
                        unit="m/s",
                        status=QuantityStatus.OK,
                        value=7.5,
                        tool="APP",
                        application="a",
                    )
                )
            elif index == 1:
                results.append(
                    QuantityResult(
                        slug=slug,
                        unit="m",
                        status=QuantityStatus.OK,
                        tool="AVL",
                        application="a",
                        interval=Interval(min=0.1, max=0.2, worlds={"x=a": 0.1, "x=b": 0.2}),
                    )
                )
            elif index == 2:
                results.append(
                    QuantityResult(
                        slug=slug,
                        status=QuantityStatus.SKIPPED,
                        reason=Reason(code=ReasonCode.LONG_RUN_NOT_INCLUDED, message="minutes"),
                    )
                )
            else:
                results.append(
                    QuantityResult(
                        slug=slug,
                        status=QuantityStatus.ERROR,
                        error=KernelError(
                            code="missing_input",
                            category=ErrorCategory.INVALID_INPUT,
                            message="no mass",
                            hint="Pass aircraft-mass.",
                        ),
                    )
                )
        return CanonComputeResponse(
            quantities=results,
            input_errors=[],
            provenance=Provenance(build_digest="t"),
            verdicts=[],
            needs_confirmation=[request.quantities[min(2, len(request.quantities) - 1)]],
            logs=[],
        )

    monkeypatch.setattr(svc.canon_service, "compute_canon", fake)
    return calls


def run(coro):
    return asyncio.run(coro)


def call(name: str, args: dict | None = None):
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            result = await client.call_tool(name, args or {})
            return result.structured_content or json.loads(result.content[0].text)

    return run(go())


def computable(limit: int = 3) -> list[str]:
    return [q.slug for q in svc.list_quantities(None)][:limit]


def test_exactly_seven_tools_and_two_resources():
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            return await client.list_tools(), await client.list_resources()

    listed, resources = run(go())
    tools = {t.name: t for t in listed}
    assert set(tools) == {
        "list_aircraft",
        "get_geometry",
        "put_geometry",  # gh-1540
        "list_quantities",
        "compute",
        "balance",  # gh-1535 step 3
        "evaluate",  # gh-1565
    }
    assert all(t.description for t in tools.values())
    assert len(resources) == 2


def test_resources_serve_guide_and_schema():
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            uris = [str(r.uri) for r in await client.list_resources()]
            return [(await client.read_resource(u))[0].text for u in uris]

    texts = run(go())
    assert any("AIRPLANE-GEOMETRY" in t or "format" in t.lower() for t in texts)
    assert any(json.loads(t).get("$schema") for t in texts if t.lstrip().startswith("{"))


def test_main_mounts_both_servers():
    paths = [getattr(r, "path", "") for r in create_app().routes]
    assert "/mcp" in paths and "/mcp-agent" in paths


def test_list_aircraft(plane, session):
    assume_mass(session, plane.id, 1.5, None, "estimate")
    out = call("list_aircraft")
    entry = out["aircraft"][0]
    assert entry["id"] == str(plane.uuid)
    assert entry["mass_kg"] == 1.5
    assert {"main_wing", "horizontal_tail", "vertical_tail"} <= set(entry["surface_types"])


def test_get_geometry_validates_against_schema(plane):
    out = call("get_geometry", {"aircraft_id": str(plane.uuid)})
    jsonschema.validate(out["geometry"], json.loads(SCHEMA.read_text()))
    assert out["format_version"] == 7  # gh-1535 step 3: structure_mass
    assert out["state"]["format_version"] == 7
    assert out["state"]["canon_version"].startswith("sha256:")


def test_unknown_aircraft_is_a_tool_error_naming_list_aircraft(plane):
    for tool, args in (
        ("get_geometry", {"aircraft_id": MISSING_ID}),
        ("get_geometry", {"aircraft_id": "nonsense"}),
        ("compute", {"aircraft_id": MISSING_ID, "quantities": ["stall-speed"]}),
    ):
        with pytest.raises(ToolError, match="list_aircraft"):
            call(tool, args)


def test_list_quantities_comes_from_canon_and_filters():
    out = call("list_quantities")
    slugs = {q["slug"] for q in out["quantities"]}
    assert len(slugs) > 50
    first = out["quantities"][0]
    assert first["unit"] and "meaning" in first and "inputs" in first and "long_run" in first
    some = sorted(slugs)[0]
    filtered = call("list_quantities", {"filter": some})
    assert some in {q["slug"] for q in filtered["quantities"]}
    assert len(filtered["quantities"]) < len(slugs)


def test_compute_shapes_ok_interval_error_and_long_runs(plane, stub_compute):
    qs = computable(4)
    out = call(
        "compute",
        {
            "aircraft_id": str(plane.uuid),
            "quantities": qs,
            "values": {"aircraft-mass": 2.0},
        },
    )
    by = {q["slug"]: q for q in out["quantities"]}
    assert by[qs[0]]["value"] == 7.5 and by[qs[0]]["unit"] == "m/s"
    assert by[qs[1]]["interval"]["max"] == 0.2
    assert by[qs[3]]["error"] == {
        "code": "missing_input",
        "message": "no mass",
        "hint": "Pass aircraft-mass.",
    }
    assert out["needs_confirmation"] == [qs[2]]
    assert "logs" not in out and "timing" not in by[qs[0]]
    assert stub_compute[0].values == {"aircraft-mass": 2.0}
    assert stub_compute[0].include_long_runs is False


def test_compute_unknown_slug_is_answered_per_quantity_not_refused(plane, stub_compute):
    """gh-1547: was a refusal of the whole call (ToolError naming list_quantities)."""
    out = call("compute", {"aircraft_id": str(plane.uuid), "quantities": ["no-such-thing"]})
    error = out["quantities"][0]["error"]
    assert (out["quantities"][0]["status"], error["code"]) == ("error", "unknown_quantity")
    assert "list_quantities" in error["hint"]
    assert stub_compute == []


def test_state_hash_is_equal_in_both_tools_and_follows_geometry(plane, stub_compute, session):
    slug = computable(1)
    args = {"aircraft_id": str(plane.uuid)}
    geo = call("get_geometry", args)
    comp = call("compute", {**args, "quantities": slug})
    assert geo["state"]["geometry_sha256"] == comp["state"]["geometry_sha256"]
    assert comp["state"]["canon_version"] == geo["state"]["canon_version"]

    wing = session.query(WingModel).filter(WingModel.aeroplane_id == plane.id).first()
    wing.symmetric = not wing.symmetric
    session.commit()
    again = call("get_geometry", args)
    assert again["state"]["geometry_sha256"] != geo["state"]["geometry_sha256"]


def test_compute_rejects_invalid_geometry_as_message(plane, session, stub_compute, monkeypatch):
    from app.core.exceptions import ValidationError

    def boom(*_a, **_k):
        raise ValidationError("cannot convert", {})

    monkeypatch.setattr(svc.canon_aeroplane_input, "geometry_document", boom)
    with pytest.raises(svc.AgentInterfaceError, match="cannot convert"):
        svc.geometry_state(session, str(plane.uuid))


def test_compute_hands_the_kernel_the_stored_aeroplane_with_inline_airfoils(
    plane, session, monkeypatch
):
    """The kernel input is the Expert View's own (inline contours), not the reference document."""
    from app.services import canon_service

    seen = []

    class Facade:
        async def compute(self, aircraft, request):
            seen.append(aircraft)
            error = KernelError(
                code="invalid_input", category=ErrorCategory.INVALID_INPUT, message="m", hint="h"
            )
            return ComputeResult(
                quantities=(), input_errors=(error, error), provenance=Provenance(build_digest="t")
            )

    monkeypatch.setattr(canon_service, "KERNEL", Facade())
    out = call("compute", {"aircraft_id": str(plane.uuid), "quantities": computable(1)})
    airfoils = [x.airfoil for w in seen[0].airplane.wings.values() for x in w.x_secs]
    assert airfoils and not any(isinstance(a, str) and a.endswith(".dat") for a in airfoils)
    assert [e["code"] for e in out["input_errors"]] == ["invalid_input"]


def test_compute_passes_the_stored_aeroplane_request_not_a_document(plane, stub_compute):
    call("compute", {"aircraft_id": str(plane.uuid), "quantities": computable(1)})
    assert stub_compute[0].aircraft.aeroplane == plane.uuid

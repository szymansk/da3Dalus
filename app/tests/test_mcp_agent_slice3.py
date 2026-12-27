"""Agent MCP slice 3 (gh-1547): per-quantity errors, inputs echoed, surface selection, grouped notices."""

from __future__ import annotations

import asyncio
import json

import pytest
from aero_kernel.errors import ErrorCategory, KernelError
from aero_kernel.schema import (
    ComputeResult,
    DefaultUsed,
    KernelWarning,
    Provenance,
    QuantityResult,
    QuantityStatus,
)
from fastmcp import Client

from app import mcp_agent_server
from app.services import agent_interface_service as svc
from app.services import canon_service, geometry_import_service
from app.tests.conftest import seed_integration_aeroplane
from app.tests.test_canon_aeroplane_input import assume_mass


def call(name: str, args: dict | None = None):
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            result = await client.call_tool(name, args or {})
            return result.structured_content or json.loads(result.content[0].text)

    return asyncio.run(go())


@pytest.fixture
def session(client_and_db):
    _, factory = client_and_db
    with factory() as db:
        yield db


@pytest.fixture
def plane(session, client_and_db, monkeypatch):
    _, factory = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory)
    return seed_integration_aeroplane(session)


def _section_warning(index: int) -> KernelWarning:
    section = f'airplane.fuselages["F"].x_secs[{index}]'
    return KernelWarning.of(
        "fuselage_section_equivalent",
        f"The fuselage section {section} has the exponent 2 above and 3 below.",
        origin="airplane",
        detail={"section": section, "n": 2},
    )


class Kernel:
    """Stands in for ``canon_service.KERNEL``; records what it was asked."""

    def __init__(self, results, defaults=()):
        self.results, self.defaults, self.seen = results, defaults, []

    async def compute(self, aircraft, request):
        self.seen.append((aircraft, request))
        wanted = {q.slug: q for q in self.results}
        return ComputeResult(
            quantities=tuple(wanted[s] for s in request.quantities),
            provenance=Provenance(build_digest="t", defaults_used=tuple(self.defaults)),
        )


def _ok(slug: str, **kw) -> QuantityResult:
    return QuantityResult(
        slug=slug, unit="1", status=QuantityStatus.OK, value=1.0, tool="APP", application="a", **kw
    )


def test_unknown_input_and_unserved_slugs_are_answered_per_quantity(plane, monkeypatch):
    kernel = Kernel([_ok("stall-speed")])
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    out = call(
        "compute",
        {
            "aircraft_id": str(plane.uuid),
            "quantities": ["stall-speed", "limit-load-factor", "nonsense", "cg-envelope-over-mass"],
        },
    )
    by = {q["slug"]: q for q in out["quantities"]}
    assert [q["slug"] for q in out["quantities"]] == [
        "stall-speed",
        "limit-load-factor",
        "nonsense",
        "cg-envelope-over-mass",
    ]
    assert by["stall-speed"]["status"] == "ok"
    assert by["nonsense"]["error"]["code"] == "unknown_quantity"
    assert "list_quantities" in by["nonsense"]["error"]["hint"]
    assert by["limit-load-factor"]["error"]["code"] == "input_not_output"
    assert "values" in by["limit-load-factor"]["error"]["message"]
    assert by["cg-envelope-over-mass"]["error"]["code"] == "not_served"
    assert "curve_pair" in by["cg-envelope-over-mass"]["error"]["message"]
    assert kernel.seen[0][1].quantities == ("stall-speed",)


def test_only_unservable_slugs_run_no_kernel(plane, monkeypatch):
    kernel = Kernel([])
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    out = call(
        "compute", {"aircraft_id": str(plane.uuid), "quantities": ["x", "limit-load-factor"]}
    )
    assert [q["status"] for q in out["quantities"]] == ["error", "error"]
    assert kernel.seen == [] and out["needs_confirmation"] == []


def test_list_quantities_can_include_inputs_with_unit_and_default():
    outputs = call("list_quantities")["quantities"]
    assert {"limit-load-factor", "flight-speed"}.isdisjoint(q["slug"] for q in outputs)
    assert all(q["kind"] == "output" for q in outputs)
    listed = {q["slug"]: q for q in call("list_quantities", {"include_inputs": True})["quantities"]}
    target = listed["limit-load-factor"]
    assert (target["kind"], target["unit"], target["default"]) == ("target", "1", 10.0)
    assert listed["flight-speed"]["kind"] == "input" and listed["flight-speed"]["unit"] == "m/s"
    only = call("list_quantities", {"filter": "limit-load", "include_inputs": True})["quantities"]
    assert "limit-load-factor" in {q["slug"] for q in only}


def test_computed_quantity_echoes_its_inputs_with_their_origin(plane, session, monkeypatch):
    assume_mass(session, plane.id, 1.5, None, "estimate")
    default = DefaultUsed(slug="load-factor", value=1.0, unit="1", source="definition")
    kernel = Kernel([_ok("spanwise-bending-moment")], defaults=[default])
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    out = call(
        "compute",
        {
            "aircraft_id": str(plane.uuid),
            "quantities": ["spanwise-bending-moment"],
            "values": {"flight-speed": 15},
        },
    )
    used = {i["slug"]: i for i in out["quantities"][0]["inputs_used"]}
    assert used["flight-speed"] == {
        "slug": "flight-speed",
        "value": 15.0,
        "unit": "m/s",
        "origin": "caller",
        "source": None,
    }
    assert (used["aircraft-mass"]["origin"], used["aircraft-mass"]["value"]) == ("aircraft", 1.5)
    assert used["load-factor"]["origin"] == "canon_default" and used["load-factor"]["source"]
    assert "airplane" not in used


def test_failed_quantity_has_no_inputs_used(plane, monkeypatch):
    skipped = QuantityResult(
        slug="stall-speed",
        status=QuantityStatus.NOT_APPLICABLE,
        reason={"code": "condition_not_met", "message": "x"},
    )
    monkeypatch.setattr(canon_service, "KERNEL", Kernel([skipped]))
    out = call("compute", {"aircraft_id": str(plane.uuid), "quantities": ["stall-speed"]})
    assert out["quantities"][0]["inputs_used"] == []


def test_hinge_moment_documents_roles_and_is_requested_by_deflection_inputs(plane, monkeypatch):
    listed = {q["slug"]: q for q in call("list_quantities")["quantities"]}
    selection = listed["hinge-moment"]["surface_selection"]
    roles = {r["application"]: r["deflection_input"] for r in selection["roles"]}
    assert roles == {
        "aileron": "aileron-deflection",
        "elevator_up": "elevator-deflection-up",
        "elevator_down": "elevator-deflection-down",
        "rudder": "rudder-deflection",
        "flap_takeoff": "flap-deflection-takeoff",
        "flap_landing": "flap-deflection-landing",
    }
    assert "<wing>.<device>" in selection["result_key"]
    assert all(q["surface_selection"] is None for s, q in listed.items() if s != "hinge-moment")

    hinge = QuantityResult(
        slug="hinge-moment",
        unit="N*m",
        status=QuantityStatus.OK,
        surfaces={"Fin.rudder": {"rudder": 0.12}},
        tool="AVL",
        application="rudder",
    )
    kernel = Kernel([hinge])
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    values = {"rudder-deflection": 25, "flight-speed": 15}
    out = call(
        "compute",
        {"aircraft_id": str(plane.uuid), "quantities": ["hinge-moment"], "values": values},
    )
    assert out["quantities"][0]["per_surface"] == {"Fin.rudder": {"rudder": 0.12}}
    assert kernel.seen[0][0].values["rudder-deflection"] == 25.0
    used = {i["slug"] for i in out["quantities"][0]["inputs_used"]}
    assert {"rudder-deflection", "flight-speed", "load-factor"} <= used


def test_group_warnings_merges_notices_that_differ_only_by_location():
    grouped = svc.group_warnings([_section_warning(i) for i in range(3)])
    assert len(grouped) == 1
    only = grouped[0]
    assert only.code == "notice:fuselage_section_equivalent"
    assert only.locations == [f'section=airplane.fuselages["F"].x_secs[{i}], n=2' for i in range(3)]
    assert "<section>" in only.message and "exponent <n> above" in only.message


def test_group_warnings_masks_values_so_sections_with_other_exponents_still_merge():
    def warning(index: int, n: float) -> KernelWarning:
        return KernelWarning.of(
            "fuselage_section_equivalent",
            f"Section {index} has the exponent {n}.",
            origin="airplane",
            detail={"index": index, "n": n},
        )

    grouped = svc.group_warnings([warning(4, 2.5), warning(5, 3.25)])
    assert len(grouped) == 1 and grouped[0].locations == ["index=4, n=2.5", "index=5, n=3.25"]


def test_group_warnings_keeps_a_single_notice_and_different_messages_apart():
    single = svc.group_warnings([_section_warning(1)])
    assert single[0].locations is None and "x_secs[1]" in single[0].message
    other = KernelWarning.of("canopy_off_centre", "elsewhere", origin="airplane")
    assert len(svc.group_warnings([_section_warning(1), other, _section_warning(2), other])) == 2


def test_compute_groups_identical_warnings_of_a_quantity(plane, monkeypatch):
    result = _ok("stall-speed", warnings=tuple(_section_warning(i) for i in range(4)))
    monkeypatch.setattr(canon_service, "KERNEL", Kernel([result]))
    out = call("compute", {"aircraft_id": str(plane.uuid), "quantities": ["stall-speed"]})
    warnings = out["quantities"][0]["warnings"]
    assert len(warnings) == 1 and len(warnings[0]["locations"]) == 4


def test_put_geometry_groups_identical_notices(plane, monkeypatch):
    created = geometry_import_service.CreatedAircraft(
        uuid=plane.uuid, warnings=tuple(_section_warning(i) for i in range(26))
    )
    monkeypatch.setattr(geometry_import_service, "create_aircraft", lambda db, doc: created)
    out = call("put_geometry", {"document": {}})
    assert len(out["warnings"]) == 1 and len(out["warnings"][0]["locations"]) == 26


def test_sign_conventions_are_documented_where_the_tool_emits_them():
    listed = {q["slug"]: q for q in call("list_quantities")["quantities"]}
    signs = {
        r["application"]: r["sign"] for r in listed["hinge-moment"]["surface_selection"]["roles"]
    }
    assert "NEGATIVE" in signs["elevator_up"] and "down" in signs["elevator_down"]
    assert "right trailing edge up" in signs["aileron"] and "yaw to the right" in signs["rudder"]
    assert all(signs.values())

    async def description():
        async with Client(mcp_agent_server.mcp) as client:
            return {t.name: t.description for t in await client.list_tools()}["compute"]

    text = asyncio.run(description())
    assert "NEGATIVE" in text and '"elevator-deflection-up": -20' in text


def _failed(slug: str, error: KernelError) -> QuantityResult:
    return QuantityResult(slug=slug, status=QuantityStatus.ERROR, error=error)


def _table_end_error() -> KernelError:
    return KernelError(
        code="outside_propeller_table",
        category=ErrorCategory.UNSUPPORTED_CONFIGURATION,
        message="max-level-speed: the propeller table ends above 19.5 m/s.",
        hint="Use a propeller whose table covers the speeds of this flight.",
        detail={
            "v_last_covered_m_s": 19.5,
            "thrust_excess_n": 1.25,
            "wing": "Main Wing",  # a plain string: not a numeric fact, stays out
            "inputs": ["a", "b"],  # a structure: stays out
            "flag": True,  # a bool is not a number
        },
    )


def test_agent_error_carries_the_numeric_facts_of_the_kernel_detail(plane, monkeypatch):
    """gh-1593: an agent reads the table bound from `error.detail`, not from the message text."""
    kernel = Kernel([_failed("max-level-speed", _table_end_error())])
    monkeypatch.setattr(canon_service, "KERNEL", kernel)
    out = call("compute", {"aircraft_id": str(plane.uuid), "quantities": ["max-level-speed"]})
    result = out["quantities"][0]
    assert result["status"] == "error"
    assert result["value"] is None  # ADR 0020: nothing substituted, the bound is information only
    assert result["error"]["code"] == "outside_propeller_table"
    assert result["error"]["detail"] == {"v_last_covered_m_s": 19.5, "thrust_excess_n": 1.25}


def test_agent_error_without_numeric_detail_has_no_detail_key(plane, monkeypatch):
    bare = KernelError(
        code="outside_propeller_table",
        category=ErrorCategory.UNSUPPORTED_CONFIGURATION,
        message="m",
        hint="h",
        detail={"wing": "Main Wing"},
    )
    monkeypatch.setattr(canon_service, "KERNEL", Kernel([_failed("max-level-speed", bare)]))
    out = call("compute", {"aircraft_id": str(plane.uuid), "quantities": ["max-level-speed"]})
    assert "detail" not in out["quantities"][0]["error"]

"""The ``evaluate`` tool of the agent MCP (gh-1565): static margin per mission, end to end.

The solver boundary is stubbed: ``canon_service.compute_canon`` answers as the kernel would for a
neutral point with three worlds, a mean aerodynamic chord and the two canon formulas
``static-margin`` and ``cg-for-target-margin`` (the fast tier has no AeroSandbox). Every number the
tests expect is worked out by hand from the stub's neutral points and chord.
"""

from __future__ import annotations

import math

import pytest
from aero_kernel.errors import internal_error
from aero_kernel.schema import (
    Interval,
    KernelWarning,
    Provenance,
    QuantityResult,
    QuantityStatus,
)
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy.orm import Session

from app import mcp_agent_server
from app.schemas.canon import CanonComputeResponse
from app.services import agent_interface_service as svc
from app.services import create_wing_configuration, evaluation_service, geometry_import_service
from app.services import static_margin_sources as sources
from app.services.agent_interface_service import AgentInterfaceError
from app.tests.test_geometry_format_v7 import structure_mass, v7_document
from app.tests.test_mcp_agent_put_geometry import call, naca00xx, run, write_dat

MAC = 0.20
SPAN = 1.0
AREA = 0.2
CL_ALPHA = 4.8
TAILED_NP = {
    "neutral-point=textbook": 0.30,
    "neutral-point=pappas": 0.31,
    "neutral-point=avl": 0.32,
}
FORWARD = "neutral-point=textbook"
WEATHERCOCK = {
    "neutral-point=textbook": 0.030,
    "neutral-point=pappas": 0.032,
    "neutral-point=avl": 0.034,
}


@pytest.fixture
def airfoils_dir(client_and_db, tmp_path, monkeypatch):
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


def _interval(worlds: dict[str, float]) -> Interval:
    return Interval(min=min(worlds.values()), max=max(worlds.values()), worlds=worlds)


def _ok(slug: str, unit: str, *, value=None, worlds=None, warnings=()) -> QuantityResult:
    return QuantityResult(
        slug=slug,
        status=QuantityStatus.OK,
        value=value,
        interval=None if worlds is None else _interval(worlds),
        unit=unit,
        tool="APP",
        application="a",
        warnings=tuple(warnings),
    )


def _failed(slug: str) -> QuantityResult:
    return QuantityResult(
        slug=slug,
        status=QuantityStatus.ERROR,
        unit="1/rad",
        tool="APP",
        application="a",
        error=internal_error(RuntimeError("no convergence"), quantity=slug),
    )


FUSELAGE = KernelWarning.of(
    "fuselage_not_modelled",
    "The fuselage is not included in the neutral point (a declared simplification).",
    origin="neutral-point",
)


class Kernel:
    """Stands in for compute_canon: the canon formulas over fixed neutral points and chord."""

    def __init__(self, neutral_points: dict[str, float]):
        self.neutral_points = neutral_points
        self.weathercock_failed = False
        self.cl_alpha: float | None = CL_ALPHA  # None: the kernel cannot compute it
        self.requests = []

    def result(self, slug: str, values: dict[str, float]) -> QuantityResult:
        nps = self.neutral_points
        if slug == "weathercock-stability-md":
            if self.weathercock_failed:
                return _failed(slug)
            return _ok(slug, "1/rad", worlds=dict(WEATHERCOCK))
        if slug == "lift-curve-slope-best-glide":
            if self.cl_alpha is None:
                return _failed(slug)
            return _ok(slug, "1/rad", value=self.cl_alpha)
        if slug == "neutral-point":
            return _ok(slug, "m", worlds=dict(nps), warnings=[FUSELAGE])
        if slug == "mean-aerodynamic-chord":
            return _ok(slug, "m", value=MAC)
        if slug == "wing-span":
            return _ok(slug, "m", value=SPAN)
        if slug == "wing-reference-area":
            return _ok(slug, "m2", value=AREA)
        if slug == "static-margin-measured":
            x_cg = values["centre-of-gravity-measured"]
            margins = {k: (x - x_cg) / MAC for k, x in nps.items()}
            return _ok(slug, "1", worlds=margins, warnings=[FUSELAGE])
        target = values.get("static-margin-target", 0.10)
        return _ok(slug, "m", worlds={k: x - target * MAC for k, x in nps.items()})

    async def __call__(self, request, db):
        self.requests.append(request)
        return CanonComputeResponse(
            quantities=[self.result(s, request.values) for s in request.quantities],
            input_errors=[],
            provenance=Provenance(build_digest="t"),
            verdicts=[],
            needs_confirmation=[],
            logs=[],
        )


@pytest.fixture
def kernel(monkeypatch) -> Kernel:
    fake = Kernel(TAILED_NP)
    monkeypatch.setattr(svc.canon_service, "compute_canon", fake)
    return fake


BATTERY = {
    "name": "battery",
    "kind": "battery",
    "source": "da3dalus",
    "mass_kg": 0.2,
    "position_m": [0.2, 0.0, 0.0],
    "placement": {"status": "proposed", "source": "balsa-konstruktion"},
    "attached_to": "Rumpf",
}
# the rich plane's fin and canopy body, so that every wing and body has its entry
COMPLETING = [
    {
        "attached_to": "vertical_tail",
        "mass_kg": 0.02,
        "cg_m": [1.0, 0.0, 0.05],
        "status": "proposed",
        "source": "user",
    },
    {
        "attached_to": "Haube",
        "mass_kg": 0.01,
        "cg_m": [0.3, 0.0, 0.05],
        "status": "proposed",
        "source": "user",
    },
]


def stored(session, *, complete: bool, cg_target: tuple[float, float] | None) -> dict:
    """Store the v7 document with a placed battery; returns put_geometry's answer and document."""
    document = v7_document(session, "evaluated")
    document["installations"] = [BATTERY]
    if complete:
        document["structure_mass"] = structure_mass() + COMPLETING
    if cg_target is not None:
        document["design_requirements"] = {
            "cg_target": {"x_forward_m": cg_target[0], "x_aft_m": cg_target[1], "source": "plan"}
        }
    created = call("put_geometry", {"document": document})
    return {"id": created["aircraft_id"], "document": document}


def balance_cg(document: dict) -> tuple[float, float]:
    """x of the summed masses and their total, by hand from the document."""
    points = [(BATTERY["mass_kg"], BATTERY["position_m"][0])]
    points += [(e["mass_kg"], e["cg_m"][0]) for e in document["structure_mass"]]
    total = sum(m for m, _ in points)
    return sum(m * x for m, x in points) / total, total


def root_le_x(document: dict) -> float:
    (main,) = [w for w in document["wings"].values() if w["surface_type"] == "main_wing"]
    return main["x_secs"][0]["xyz_le"][0]


def codes(answer: dict) -> list[str]:
    return [n["code"] for n in answer["notices"]]


# --- registration --------------------------------------------------------------------------------


def test_evaluate_is_listed_with_a_description():
    async def go():
        async with Client(mcp_agent_server.mcp) as client:
            return await client.list_tools()

    tool = next(t for t in run(go()) if t.name == "evaluate")
    for phrase in ("mission", "static_margin_target", "neutral-point world", "first flight"):
        assert phrase in tool.description


def test_the_guide_tells_an_agent_how_to_use_evaluate():
    text = svc.FORMAT_GUIDE.read_text(encoding="utf-8")
    assert "evaluate(aircraft_id, mission" in text
    assert "no position" in text


# --- without a mission ---------------------------------------------------------------------------


def test_without_a_mission_only_values_and_the_statement(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    out = call("evaluate", {"aircraft_id": plane["id"]})
    assert out["mission"] is None
    assert out["mission_position"] is None
    assert out["measures"] == []
    assert "no position" in out["position_statement"]
    assert out["neutral_point"]["interval"]["worlds"] == pytest.approx(TAILED_NP)
    assert out["conservative_world"] == FORWARD
    current = out["current_cg"]
    assert current["origin"] == "cg_target"
    (point,) = current["points"]
    margin = point["static_margin"]
    assert margin["conservative"] == pytest.approx((0.30 - 0.28) / MAC)
    assert margin["max"] == pytest.approx((0.32 - 0.28) / MAC)
    assert point["behind_root_le_mm"] == pytest.approx((0.28 - root_le_x(plane["document"])) * 1e3)
    assert {"notice:cg_from_target", "notice:balance_incomplete"} <= set(codes(out))
    # the kernel's own caveat is passed through, and the power effect is named
    assert "warning:fuselage_not_modelled" in codes(out) or any(
        "fuselage_not_modelled" in c for c in codes(out)
    )
    assert "notice:power_effects_not_in_worlds" in codes(out)
    assert out["flight_testing"]["url"].startswith("https://charlesriverrc.org/")
    assert out["state"] == call("get_geometry", {"aircraft_id": plane["id"]})["state"]


def test_a_target_range_gives_both_bounds(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=(0.27, 0.29))
    out = call("evaluate", {"aircraft_id": plane["id"]})
    points = out["current_cg"]["points"]
    assert [p["x_m"] for p in points] == pytest.approx([0.27, 0.29])
    assert points[1]["static_margin"]["conservative"] == pytest.approx((0.30 - 0.29) / MAC)


def test_without_any_cg_the_answer_says_so(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=None)
    out = call("evaluate", {"aircraft_id": plane["id"], "static_margin_target": 0.05})
    assert out["current_cg"]["origin"] == "none"
    assert out["current_cg"]["points"] == []
    assert "notice:no_cg" in codes(out)
    (measure,) = out["measures"]
    assert measure["origin"] == "caller"
    assert measure["cg_m"]["conservative"] == pytest.approx(0.30 - 0.05 * MAC)
    assert measure["shifts"] == []
    assert measure["balance"] is None
    assert measure["balance_note"]


# --- with a mission ------------------------------------------------------------------------------


def test_sport_mission_with_a_complete_balance(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=True, cg_target=None)
    out = call(
        "evaluate",
        {"aircraft_id": plane["id"], "mission": "sport", "battery_stroke_m": [0.5, 0.5]},
    )
    x_cg, total = balance_cg(plane["document"])
    current = out["current_cg"]
    assert current["origin"] == "balance"
    assert current["points"][0]["x_m"] == pytest.approx(x_cg)

    position = out["mission_position"]
    start = position["start_value"]
    assert start["static_margin"] == pytest.approx(0.10)
    assert start["origin"] == "mission_preset"
    assert "sport" in start["authority"]
    ids = {state: [s["id"] for s in position["sources"][state]] for state in position["sources"]}
    assert ids == {
        "first_flight": ["rcplanedesigner_first_flight"],
        "trimmed": ["rcplanedesigner_sport"],
        "general": ["lennon_ch6_sport"],
    }
    general = position["general_sources"]
    assert [s["id"] for s in general["first_flight"]] == ["model_aviation_2004_start"]
    assert [s["id"] for s in general["general"]] == ["drela_2009", "model_aviation_2004_range"]
    assert position["no_source_statement"] is None
    members = [e["member"] for e in position["fleet_examples"]]
    assert "AERONCA_CHAMP" in members and "CLOUD_NINER" in members
    cloud = next(e for e in position["fleet_examples"] if e["member"] == "CLOUD_NINER")
    assert "OPTIMUM BALANCE POINT" in [m["name"] for m in cloud["marks"]]

    by_margin = {round(m["static_margin"], 4): m for m in out["measures"]}
    assert set(by_margin) == {0.05, 0.10, 0.15}
    target = by_margin[0.10]
    assert target["state"] == "target"
    x_target = 0.30 - 0.10 * MAC
    assert target["cg_m"]["conservative"] == pytest.approx(x_target)
    assert target["cg_m"]["conservative_world"] == FORWARD
    root = root_le_x(plane["document"])
    assert target["behind_root_le_mm"]["conservative"] == pytest.approx((x_target - root) * 1e3)
    assert target["shifts"][0]["shift_mm"] == pytest.approx((x_target - x_cg) * 1e3)
    shift = target["balance"]
    assert shift["required_shift_m"] == pytest.approx((x_target - x_cg) * total / 0.2)
    first = by_margin[0.15]
    assert first["state"] == "first_flight"
    assert first["origins"] == ["model_aviation_2004_start"]


def test_the_static_margin_of_a_source_value_is_compared_by_difference(
    airfoils_dir, factory, session, kernel
):
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    out = call("evaluate", {"aircraft_id": plane["id"], "mission": "trainer"})
    trainer = next(
        s
        for s in out["mission_position"]["sources"]["trimmed"]
        if s["id"] == "rcplanedesigner_trainer"
    )
    conservative = (0.30 - 0.28) / MAC
    for value in trainer["values"]:
        assert value["conservative_margin_minus_value"] == pytest.approx(
            conservative - value["static_margin"]
        )


def test_a_target_overrides_the_mission_start_value(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    out = call(
        "evaluate", {"aircraft_id": plane["id"], "mission": "sport", "static_margin_target": 0.07}
    )
    start = out["mission_position"]["start_value"]
    assert start["static_margin"] == pytest.approx(0.07)
    assert start["origin"] == "caller"
    assert start["preset_static_margin"] == pytest.approx(0.10)
    targets = [m for m in out["measures"] if m["state"] == "target"]
    assert [m["static_margin"] for m in targets] == pytest.approx([0.07])
    # the CG is not the balance's, so balance is not asked for a battery shift
    assert targets[0]["balance"] is None
    assert targets[0]["shifts"][0]["shift_mm"] == pytest.approx((0.30 - 0.07 * MAC - 0.28) * 1e3)


def test_a_mission_without_sources_or_preset_says_so(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    out = call("evaluate", {"aircraft_id": plane["id"], "mission": "speed"})
    position = out["mission_position"]
    assert position["sources"]["first_flight"] == []
    assert position["sources"]["trimmed"] == []
    assert position["no_source_statement"]
    assert position["start_value"]["static_margin"] is None
    assert position["fleet_examples"] == []
    assert position["fleet_statement"]
    # the general sources still apply
    assert "drela_2009" in [s["id"] for s in position["general_sources"]["general"]]
    assert "notice:no_mission_preset" in codes(out)
    # first-flight measure from the general source only
    assert [m["origins"] for m in out["measures"]] == [["model_aviation_2004_start"]]


def test_the_caller_cg_comes_first(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=True, cg_target=(0.28, 0.28))
    out = call(
        "evaluate",
        {"aircraft_id": plane["id"], "values": {"centre-of-gravity-measured": 0.29}},
    )
    current = out["current_cg"]
    assert current["origin"] == "caller"
    assert current["points"][0]["static_margin"]["conservative"] == pytest.approx(0.05)
    sent = [r.values for r in kernel.requests if "static-margin-measured" in r.quantities]
    assert sent[0]["centre-of-gravity-measured"] == pytest.approx(0.29)


def test_the_most_forward_neutral_point_is_the_conservative_world(
    airfoils_dir, factory, session, monkeypatch
):
    fake = Kernel({"neutral-point=textbook": 0.31, "neutral-point=avl": 0.295})
    monkeypatch.setattr(svc.canon_service, "compute_canon", fake)
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    out = call("evaluate", {"aircraft_id": plane["id"], "mission": "trainer"})
    assert out["conservative_world"] == "neutral-point=avl"
    margin = out["current_cg"]["points"][0]["static_margin"]
    assert margin["conservative"] == pytest.approx((0.295 - 0.28) / MAC)
    assert set(margin["worlds"]) == {"neutral-point=textbook", "neutral-point=avl"}
    target = next(m for m in out["measures"] if m["state"] == "target")
    assert target["cg_m"]["conservative"] == pytest.approx(0.295 - 0.15 * MAC)


def test_an_aerobatic_mission_reads_the_3d_acro_preset(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=(0.28, 0.28))
    out = call("evaluate", {"aircraft_id": plane["id"], "mission": "aerobatic"})
    start = out["mission_position"]["start_value"]
    assert "acro_3d" in start["authority"]
    assert start["static_margin"] == pytest.approx(0.0)


# --- refusals ------------------------------------------------------------------------------------


def test_an_unknown_mission_is_refused_with_the_valid_ones(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=None)
    with pytest.raises(ToolError, match="glider_trainer"):
        call("evaluate", {"aircraft_id": plane["id"], "mission": "airliner"})


def test_the_target_is_not_taken_from_values(airfoils_dir, factory, session, kernel):
    plane = stored(session, complete=False, cg_target=None)
    with pytest.raises(ToolError, match="static_margin_target"):
        call(
            "evaluate",
            {"aircraft_id": plane["id"], "values": {"static-margin-target": 0.1}},
        )


def test_a_non_finite_target_is_refused():
    # JSON carries no infinity, so the check is the service's own
    with pytest.raises(AgentInterfaceError, match="finite"):
        evaluation_service.checked_target(math.inf)


def test_an_unknown_aircraft_is_refused(factory, kernel):
    with pytest.raises(ToolError, match="list_aircraft"):
        call("evaluate", {"aircraft_id": "00000000-0000-0000-0000-000000000000"})


# --- the sourced table and the mapping -----------------------------------------------------------


def test_every_source_carries_its_text_kind_and_values():
    for entry in sources.STATIC_MARGIN_SOURCES:
        assert entry.text and entry.kind in sources.SOURCE_KINDS
        assert entry.values
        assert entry.state in ("first_flight", "trimmed", "general")


def test_missions_with_and_without_a_specific_source():
    without = {m.value for m in evaluation_service.MissionClass if not sources.specific_sources(m)}
    assert without == {"aileron_trainer", "3d", "speed", "scale", "park", "racer"}


def test_the_preset_mapping_names_only_unambiguous_missions():
    assert evaluation_service.PRESET_OF_MISSION == {
        "trainer": "trainer",
        "sport": "sport",
        "aerobatic": "acro_3d",
        "3d": "acro_3d",
        "slope": "slope_soarer",
        "thermal": "sailplane",
        "flying_wing": "flying_wing",
    }


# --- balance aimed at a given x ------------------------------------------------------------------


def _delivery_document() -> dict:
    return {
        "installations": [BATTERY],
        "structure_mass": [
            {
                "attached_to": "w",
                "mass_kg": 0.6,
                "cg_m": [0.4, 0.0, 0.0],
                "status": "proposed",
                "source": "user",
            }
        ],
        "wings": {"w": {}},
    }


def test_battery_delivery_aims_at_the_given_x():
    # CG = (0.2 * 0.2 + 0.6 * 0.4) / 0.8 = 0.35 m; to 0.33 m the battery moves -0.02 * 0.8 / 0.2
    shift = evaluation_service.balance_service.battery_delivery(
        _delivery_document(), 0.33, [0.05, 0.0], 0.0
    )
    assert shift.required_shift_m == pytest.approx(-0.08)
    assert "x = 0.33 m" in shift.message
    assert shift.stroke_sufficient is False
    assert shift.shift_at_stop_m == pytest.approx(-0.05)
    x_stop = 0.35 + 0.2 * -0.05 / 0.8
    assert shift.ballast.mass_kg == pytest.approx(0.8 * (0.33 - x_stop) / (0.0 - 0.33))


def test_battery_delivery_without_masses_is_none():
    assert evaluation_service.balance_service.battery_delivery({}, 0.3, None, None) is None


# --- pure helpers --------------------------------------------------------------------------------


def test_world_values_of_a_single_value_and_of_nothing():
    single = evaluation_service.world_values({"single": 0.25})
    assert single.conservative_world == "single"
    assert single.min == pytest.approx(single.max)
    assert evaluation_service.world_values({}) is None


def test_an_aircraft_without_main_wing_has_no_root_distance():
    assert evaluation_service.root_leading_edge_x({"wings": {}}) is None
    assert evaluation_service.behind_root_mm(0.3, None) is None

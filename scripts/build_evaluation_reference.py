"""Build the fleet examples of the evaluation layer (gh-1565): app/data/evaluation_reference.json.

The ``evaluate`` tool of the agent interface shows, per mission, the flown plan models of that
mission as examples: the designer's centre-of-gravity marks and the static margin each mark has
per neutral-point world. Production code reads only the generated file; this script is the one
place that reads the fleet tables and the regression goldens.

Every number carries where it came from:
- the mission: ``aero_kernel/reference_fleet.py`` ``PLAN_MISSIONS`` (a member without a
  ``mission_class`` feeds no example);
- the marks: ``PLAN_CG_MARKS`` (a mark that is not ``model_specific`` feeds no example; a named
  mark without a document x, or of another geometry, is left out);
- the neutral point per world: the plan-batch goldens (``aero_kernel/tests/test_plan_batch_fleet.py``
  ``GOLDEN``), regression pins of this build, not validated;
- the mean aerodynamic chord: ``FleetMember.asb_reference`` (AeroSandbox, frozen);
- the static margin of a mark: the canon formula ``static-margin`` on the two above.

The number of neutral-point worlds is read from the goldens, never assumed.

Run:   poetry run python scripts/build_evaluation_reference.py
Check: poetry run python scripts/build_evaluation_reference.py --check   (CI: fails if stale)
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
from typing import Any

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))  # the script runs from scripts/, the packages sit at the root

from aero_kernel.formulas.static_margin import static_margin  # noqa: E402
from aero_kernel.reference_fleet import (  # noqa: E402
    PLAN_CG_MARKS,
    PLAN_MISSIONS,
    ClassBasis,
    FleetMember,
    NamedCgMark,
    PlanCgMark,
    PlanMission,
)
from aero_kernel.tests.formula_builders import StubAtmosphere, context_with  # noqa: E402
from aero_kernel.tests.test_plan_batch_fleet import GOLDEN, neutral_point_worlds  # noqa: E402

OUT_PATH = REPO / "app" / "data" / "evaluation_reference.json"
NEUTRAL_POINT = "neutral-point"
WEATHERCOCK = "weathercock-stability-md"

SOURCES = {
    "mission": "aero_kernel/reference_fleet.py PLAN_MISSIONS (mission_class, class_basis)",
    "marks": "aero_kernel/reference_fleet.py PLAN_CG_MARKS (model_specific marks only)",
    "neutral_point_m": (
        "aero_kernel/tests/test_plan_batch_fleet.py GOLDEN['neutral-point']: regression pins of "
        "this build at the masses of the reference README, not validated"
    ),
    "mean_aerodynamic_chord_m": (
        "aero_kernel/reference_fleet.py FleetMember.asb_reference[2]: AeroSandbox's "
        "mean_aerodynamic_chord() of the main wing, frozen"
    ),
    "weathercock_stability_md": (
        "aero_kernel/tests/test_plan_batch_fleet.py GOLDEN['weathercock-stability-md']: kernel "
        "regression values of the plan documents as delivered, not measurements; a member whose "
        "golden is not a value per world (not applicable, failed) is left out"
    ),
    "static_margin": (
        "canon formula static-margin (aero_kernel/formulas/static_margin.py), "
        "(x_NP - x_mark) / c_MAC per neutral-point world"
    ),
}


def world_key(world: str) -> str:
    """The world key as the kernel writes it in an interval (``neutral-point=<world>``)."""
    return f"{NEUTRAL_POINT}={world}"


def neutral_points(member: FleetMember) -> dict[str, float]:
    """The member's neutral point per world from the goldens, keyed as the kernel keys them."""
    golden = GOLDEN[member][NEUTRAL_POINT]
    if not isinstance(golden, tuple):
        raise SystemExit(f"{member.name}: the neutral-point golden is not a value per world")
    return {
        world_key(world): float(value)
        for world, value in zip(neutral_point_worlds(member), golden, strict=True)
    }


def margin(x_np: float, x_mark: float, c_mac: float) -> float:
    """The static margin of a mark through the canon formula ``static-margin``."""
    inputs = {"x_np": x_np, "x_cg": x_mark, "c_mac": c_mac}
    result = asyncio.run(static_margin(inputs, context_with(StubAtmosphere({}))))
    return result["sm"]


def _named(mark: NamedCgMark) -> dict[str, Any] | None:
    if mark.x_m is None or not mark.applies_to_exported_geometry:
        return None
    return {
        "name": mark.name,
        "x_m": mark.x_m,
        "condition": mark.condition,
        "source": f"PLAN_CG_MARKS named mark {mark.name!r}"
        + ("" if mark.note is None else f"; {mark.note}"),
    }


def marks(mark: PlanCgMark) -> list[dict[str, Any]]:
    """The marks of one plan: the main mark, the ends of a stated range, the named marks."""
    found = [{"name": "plan mark", "x_m": mark.x_m, "condition": None, "source": mark.source}]
    labels = mark.range_labels or ("forward end of the stated range", "aft end of the stated range")
    if mark.x_forward_m is not None and mark.x_aft_m is not None:
        for label, x in zip(labels, (mark.x_forward_m, mark.x_aft_m), strict=True):
            found.append({"name": label, "x_m": x, "condition": None, "source": mark.source})
    for named in mark.named_marks:
        entry = _named(named)
        if entry is not None and entry["name"] not in labels:
            found.append(entry)
    return found


def _mission(mission: PlanMission) -> dict[str, Any]:
    basis = mission.class_basis.value if mission.class_basis is not None else None
    if mission.class_basis is ClassBasis.ASSESSED:
        reasons = "; ".join(f"{s.url}: {s.read}" for s in mission.sources)
        return {"class_basis": basis, "wording": mission.reasoning, "where": reasons}
    if mission.plan_text is not None:
        return {"class_basis": basis, "wording": mission.plan_text, "where": mission.location}
    source = mission.published_source
    return {
        "class_basis": basis,
        "wording": mission.published_text,
        "where": None if source is None else f"{source.publication}, {source.url}",
    }


def example(member: FleetMember, mission: PlanMission, mark: PlanCgMark) -> dict[str, Any]:
    """One fleet example: the member, its mission wording, its marks with their margins."""
    c_mac = member.asb_reference[2]
    worlds = neutral_points(member)
    entries = []
    for entry in marks(mark):
        margins = {key: margin(x_np, entry["x_m"], c_mac) for key, x_np in worlds.items()}
        entries.append({**entry, "static_margin": margins})
    return {
        "member": member.name,
        "mission": _mission(mission),
        "mean_aerodynamic_chord_m": c_mac,
        "neutral_point_m": worlds,
        "marks": entries,
    }


def weathercock_members() -> list[dict[str, Any]]:
    """The plan models' ``weathercock-stability-md`` per world, in fleet order (gh-1605).

    The worlds are the neutral-point worlds the kernel keys the quantity by; a member without a
    value per world in the goldens carries no entry.
    """
    found = []
    for member, golden in GOLDEN.items():
        value = golden.get(WEATHERCOCK)
        if not isinstance(value, tuple):
            continue
        mission = PLAN_MISSIONS.get(member)
        mission_class = (
            None if mission is None or mission.mission_class is None else mission.mission_class
        )
        worlds = {
            world_key(world): float(number)
            for world, number in zip(neutral_point_worlds(member), value, strict=True)
        }
        found.append(
            {
                "member": member.name,
                "mission_class": None if mission_class is None else mission_class.value,
                "worlds": worlds,
            }
        )
    return found


def build() -> dict[str, Any]:
    """The file's content: examples per mission, members in fleet order."""
    examples: dict[str, list[dict[str, Any]]] = {}
    for member, mission in PLAN_MISSIONS.items():
        mark = PLAN_CG_MARKS.get(member)
        if mission.mission_class is None or mark is None or not mark.model_specific:
            continue
        examples.setdefault(mission.mission_class.value, []).append(example(member, mission, mark))
    return {
        "generated_by": "scripts/build_evaluation_reference.py",
        "sources": SOURCES,
        "examples": dict(sorted(examples.items())),
        "weathercock_stability_md": {"unit": "1/rad", "members": weathercock_members()},
    }


def render(content: dict[str, Any]) -> str:
    return json.dumps(content, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> None:
    text = render(build())
    if "--check" in argv:
        if not OUT_PATH.exists() or OUT_PATH.read_text(encoding="utf-8") != text:
            raise SystemExit(
                f"{OUT_PATH.relative_to(REPO)} is stale: run "
                "`poetry run python scripts/build_evaluation_reference.py` and commit the result"
            )
        print("evaluation reference is current")
        return
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(text, encoding="utf-8")
    print(f"-> {OUT_PATH.relative_to(REPO)}")


if __name__ == "__main__":
    main(sys.argv[1:])

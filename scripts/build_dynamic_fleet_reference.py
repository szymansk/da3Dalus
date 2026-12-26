"""Build the dynamic fleet figures (gh-1597): app/data/dynamic_fleet_reference.json.

``evaluate`` places the dynamic figures of a design among the flown plan models. The fleet is the
Simulations-Agent's key figures (szymansk/da3Dalus_simulation, ``key_figures/``): one JSON per
aircraft plus a README whose table gives mass, span, mean chord, wing area, speed and the document
hash per aircraft. Production code reads only the generated file; this script is the one place that
reads those records.

Every number carries where it came from:
- figures, speeds, estimated inputs, core version: ``key_figures/<model>.json``;
- mass, span, mean chord, wing area, document hash: the README table of the same commit;
- the mission class: ``aero_kernel/reference_fleet.py`` ``PLAN_MISSIONS``, by member name at build
  time (null where the plan model has none or is not a ``FleetMember``).

Only the figures of the comparison table (``app/services/dynamic_fleet_comparison.py``) are kept.

Run:   poetry run python scripts/build_dynamic_fleet_reference.py <key_figures_dir> --commit <sha>
Check: poetry run python scripts/build_dynamic_fleet_reference.py --check   (CI: fails if stale;
       it checks the committed file's shape and its mission classes, not the downloaded records)
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
from typing import Any

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))  # the script runs from scripts/, the packages sit at the root

from aero_kernel.reference_fleet import PLAN_MISSIONS, FleetMember  # noqa: E402
from app.services.dynamic_fleet_comparison import (  # noqa: E402
    FIGURE_RULES,
    VERSION_SEPARATOR,
)

OUT_PATH = REPO / "app" / "data" / "dynamic_fleet_reference.json"
REPOSITORY = "szymansk/da3Dalus_simulation"
ROW = re.compile(
    r"^\| \[(?P<name>[^\]]+)\]\((?P<file>[^)]+)\) \| (?P<mass>[\d.]+) \| (?P<span>[\d.]+) \| "
    r"(?P<mac>[\d.]+) \| (?P<area>[\d.]+) \| (?P<speed>[\d.]+) \| (?P<inputs>[^|]*) \| "
    r"(?P<count>\d+) \| `(?P<sha>[0-9a-f]{64})` \|$"
)


def readme_rows(directory: pathlib.Path) -> list[dict[str, str]]:
    """The rows of the README's overview table."""
    rows = [
        m.groupdict()
        for line in (directory / "README.md").read_text().splitlines()
        if (m := ROW.match(line))
    ]
    if not rows:
        raise SystemExit("no model rows found in the README table")
    return rows


def mission_class(name: str) -> str | None:
    """The mission class of the plan model from ``PLAN_MISSIONS``, or ``None``."""
    member = FleetMember.__members__.get(name.replace("-", ""))
    mission = None if member is None else PLAN_MISSIONS.get(member)
    return None if mission is None or mission.mission_class is None else mission.mission_class.value


def figures_of(record: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The figures of the comparison table, with confidence and the speed they were taken at."""
    return {
        f["name"]: {
            "value": f["value"],
            "confidence": f["confidence"],
            "speed_m_s": f["conditions"]["speed_m_s"],
        }
        for f in sorted(record["figures"], key=lambda f: f["name"])
        if f["name"] in FIGURE_RULES
    }


def model_entry(directory: pathlib.Path, row: dict[str, str]) -> tuple[dict[str, Any], set[str]]:
    """One model of the file and the core versions its figures carry."""
    record = json.loads((directory / row["file"]).read_text())
    inputs = [i.strip() for i in row["inputs"].split(",") if i.strip()]
    entry = {
        "name": row["name"],
        "mass_kg": float(row["mass"]),
        "span_m": float(row["span"]),
        "mean_chord_m": float(row["mac"]),
        "wing_area_m2": float(row["area"]),
        "speed_m_s": float(row["speed"]),
        "document_sha256": row["sha"],
        "estimated_inputs": inputs,
        "mission_class": mission_class(row["name"]),
        "figures": figures_of(record),
    }
    return entry, {f["core_version"] for f in record["figures"]}


def build(directory: pathlib.Path, commit: str) -> dict[str, Any]:
    """The file's content, models sorted by name."""
    models, versions = [], set()
    for row in readme_rows(directory):
        entry, found = model_entry(directory, row)
        models.append(entry)
        versions |= found
    if not versions:
        raise SystemExit("no core version in the records")
    return {
        "generated_by": "scripts/build_dynamic_fleet_reference.py",
        "source": {
            "repository": REPOSITORY,
            "commit": commit,
            "core_version": VERSION_SEPARATOR.join(sorted(versions)),
        },
        "models": sorted(models, key=lambda m: m["name"]),
    }


def render(content: dict[str, Any]) -> str:
    return json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def check() -> None:
    """The committed file is well-formed and its mission classes agree with ``PLAN_MISSIONS``."""
    if not OUT_PATH.exists():
        raise SystemExit(f"{OUT_PATH.relative_to(REPO)} is missing")
    text = OUT_PATH.read_text(encoding="utf-8")
    data = json.loads(text)
    if text != render(data):
        raise SystemExit(f"{OUT_PATH.relative_to(REPO)} is not in the generated format")
    stale = [m["name"] for m in data["models"] if m["mission_class"] != mission_class(m["name"])]
    if stale:
        raise SystemExit(
            f"mission classes are stale for {stale}: rebuild with the key_figures directory and "
            f"commit {data['source']['commit']}"
        )
    print("dynamic fleet reference is current")


def main(argv: list[str]) -> None:
    if "--check" in argv:
        check()
        return
    if len(argv) != 3 or argv[1] != "--commit":
        raise SystemExit(__doc__)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(render(build(pathlib.Path(argv[0]), argv[2])), encoding="utf-8")
    print(f"-> {OUT_PATH.relative_to(REPO)}")


if __name__ == "__main__":
    main(sys.argv[1:])

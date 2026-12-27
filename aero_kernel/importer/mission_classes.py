"""Read the mission class table from its YAML file and write the shipped JSON and schema (dev time).

Like the rule table import: the runtime (``aero_kernel.evaluation``) works on a validated
``MissionClassTable`` and never reads YAML. The simulation project reads the JSON and its schema at
a fixed commit. The importer also refuses a table that names a canon quantity the canon lacks, a
unit pair outside the fixed conversion table, a family that is no ``MissionClass`` value, or an
extract file that does not exist.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import yaml
from aero_kernel.canon.load import load_canon_model
from aero_kernel.evaluation import mission_classes as module
from aero_kernel.evaluation.mission_classes import MissionClassTable, check_mission_classes
from aero_kernel.reference_fleet import MissionClass

__all__ = [
    "load_mission_classes",
    "main",
    "missing_extracts",
    "render_mission_classes",
    "render_schema",
]

DEFAULT_YAML = Path("_reversa_sdd/calculations/evaluation/mission_classes.yaml")
REPO = Path(__file__).resolve().parents[2]
JSON_NAME = "mission_classes.json"
SCHEMA_NAME = "mission_classes.schema.json"


def _checked(path: Path) -> Path:
    """Resolve a path and require a YAML file inside the working directory (path-injection guard)."""
    resolved = path.resolve()
    base = Path.cwd().resolve()
    if resolved.suffix not in (".yaml", ".yml") or not resolved.is_relative_to(base):
        msg = f"{path} is not a YAML file inside {base}"
        raise ValueError(msg)
    return resolved


def load_mission_classes(path: Path) -> MissionClassTable:
    """Read and validate the table.

    Args:
        path: A YAML file with ``documents`` and ``classes``.

    Returns:
        The validated table.

    Raises:
        ValueError: If the path is not a YAML file inside the current working directory.
        pydantic.ValidationError: If the file does not describe a valid table.
    """
    return MissionClassTable.model_validate(
        yaml.safe_load(_checked(path).read_text(encoding="utf-8"))
    )


def missing_extracts(table: MissionClassTable, repo: Path) -> list[str]:
    """The documents whose extract file is not under ``docs/mission-classes/``."""
    folder = repo / "docs" / "mission-classes"
    return [
        f"document {key}: the extract {document.extract} is not in docs/mission-classes/"
        for key, document in table.documents.items()
        if not (folder / document.extract).is_file()
    ]


def render_mission_classes(table: MissionClassTable) -> str:
    """The shipped JSON text: indented, stable across runs, with a trailing newline."""
    return table.model_dump_json(indent=2, exclude_none=True) + "\n"


def render_schema() -> str:
    """The JSON schema of the table, as text with a trailing newline."""
    return json.dumps(MissionClassTable.model_json_schema(), indent=2) + "\n"


def _stale(target: Path, fresh: str) -> bool:
    current = target.read_text(encoding="utf-8") if target.exists() else ""
    return current != fresh


def main(argv: Sequence[str] | None = None) -> int:
    """Write the JSON and the schema from the YAML, or check that they are current.

    Args:
        argv: Command-line arguments; ``None`` means ``sys.argv[1:]``.

    Returns:
        ``0`` on success, ``1`` if the table is inconsistent or ``--check`` finds a file stale.
    """
    parser = argparse.ArgumentParser(
        prog="python -m aero_kernel.importer.mission_classes",
        description="Generate the shipped mission class JSON and schema from the YAML.",
    )
    parser.add_argument("yaml_file", type=Path, nargs="?", default=DEFAULT_YAML)
    parser.add_argument("--check", action="store_true", help="write nothing; fail if stale")
    parser.add_argument("--out-dir", type=Path, default=Path(module.__file__).resolve().parent)
    parser.add_argument("--no-extract-check", action="store_true", help="skip the extract files")
    arguments = parser.parse_args(argv)
    table = load_mission_classes(arguments.yaml_file)
    problems = check_mission_classes(
        table, load_canon_model(), {family.value for family in MissionClass}
    )
    if not arguments.no_extract_check:
        problems += missing_extracts(table, REPO)
    if problems:
        print("\n".join(problems))
        return 1
    outputs = {
        arguments.out_dir / JSON_NAME: render_mission_classes(table),
        arguments.out_dir / SCHEMA_NAME: render_schema(),
    }
    if arguments.check:
        stale = [target.name for target, text in outputs.items() if _stale(target, text)]
        if stale:
            print(f"{', '.join(stale)} stale: run `python -m aero_kernel.importer.mission_classes`")
            return 1
        print("mission_classes.json and its schema are current")
        return 0
    for target, text in outputs.items():
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

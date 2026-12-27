"""The mission class table: models, validation against the canon, the importer and the shipped JSON."""

import json
import math
from pathlib import Path

import pytest
import yaml
from aero_kernel.canon.load import load_canon_model
from aero_kernel.evaluation import mission_classes as module
from aero_kernel.evaluation.mission_classes import (
    MissionClassTable,
    check_mission_classes,
    shipped_mission_classes,
    to_canon_unit,
)
from aero_kernel.importer import mission_classes as importer
from aero_kernel.reference_fleet import MissionClass
from aero_kernel.tests.mission_class_builders import class_dict, limit_dict, table_dict, table_of
from pydantic import ValidationError

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "_reversa_sdd" / "calculations" / "evaluation" / "mission_classes.yaml"
FAMILIES = {m.value for m in MissionClass}


def problems(table: MissionClassTable) -> list[str]:
    return check_mission_classes(table, load_canon_model(), FAMILIES)


def test_a_valid_table_round_trips_through_json() -> None:
    table = table_of()
    text = importer.render_mission_classes(table)
    assert MissionClassTable.model_validate_json(text) == table


def test_a_valid_table_has_no_problems() -> None:
    assert problems(table_of()) == []


def test_an_unknown_quantity_slug_is_a_problem() -> None:
    table = table_of(class_dict([limit_dict(quantity="no-such-quantity")]))
    assert any("no-such-quantity" in p for p in problems(table))


def test_a_stated_limit_needs_paragraph_and_page() -> None:
    bad = limit_dict()
    del bad["paragraph"]
    with pytest.raises(ValidationError, match="paragraph"):
        table_of(class_dict([bad]))


def test_a_stated_limit_needs_a_page() -> None:
    bad = limit_dict()
    del bad["page"]
    with pytest.raises(ValidationError, match="page"):
        table_of(class_dict([bad]))


def test_an_unknown_unit_pair_is_a_problem() -> None:
    table = table_of(class_dict([limit_dict(unit="furlong")]))
    assert any("furlong" in p for p in problems(table))


def test_an_unknown_unit_pair_fails_the_conversion() -> None:
    with pytest.raises(ValueError, match="furlong"):
        to_canon_unit(1.0, "furlong", "m")


@pytest.mark.parametrize(
    ("value", "source", "canon", "expected"),
    [
        (1500.0, "mm", "m", 1.5),
        (600.0, "g", "kg", 0.6),
        (150.0, "dm^2", "m^2", 1.5),
        (2.0, "m", "m", 2.0),
    ],
)
def test_the_fixed_unit_table(value: float, source: str, canon: str, expected: float) -> None:
    assert math.isclose(to_canon_unit(value, source, canon), expected)


def test_duplicate_ids_fail_case_insensitively() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        table_of(class_dict(id="F3K"), class_dict(id="f3k"))


def test_two_documents_of_one_title_are_two_editions_of_one_class_family() -> None:
    data = table_dict()
    data["documents"]["doc-b"] = {
        **data["documents"][next(iter(data["documents"]))],
        "edition": "2023",
    }
    with pytest.raises(ValidationError, match="edition"):
        MissionClassTable.model_validate(data)


def test_an_unknown_family_is_a_problem() -> None:
    assert any("family" in p for p in problems(table_of(class_dict(family="nonsense"))))


def test_a_class_naming_an_unknown_document_fails() -> None:
    with pytest.raises(ValidationError, match="document"):
        table_of(class_dict(document="missing"))


def test_a_canon_limit_needs_a_quantity() -> None:
    with pytest.raises(ValidationError, match="quantity"):
        table_of(class_dict([limit_dict(quantity=None)]))


def test_a_between_limit_needs_both_ends() -> None:
    with pytest.raises(ValidationError, match="between"):
        table_of(class_dict([limit_dict(comparator="between", value=None, min=1.0)]))


def test_a_not_stated_limit_carries_no_number() -> None:
    entry = {
        "id": "area",
        "title": "Surface area",
        "stated": False,
        "checkable": "information",
    }
    assert problems(table_of(class_dict([entry]))) == []
    with pytest.raises(ValidationError, match="not stated"):
        table_of(class_dict([{**entry, "value": 3.0, "comparator": "<=", "unit": "m"}]))


def test_the_shipped_json_equals_the_yaml() -> None:
    assert shipped_mission_classes() == importer.load_mission_classes(SOURCE)


def test_the_shipped_table_is_consistent_with_the_canon_and_the_extracts() -> None:
    table = importer.load_mission_classes(SOURCE)
    assert check_mission_classes(table, load_canon_model(), FAMILIES) == []
    assert importer.missing_extracts(table, REPO) == []


def test_the_shipped_schema_is_the_models_schema() -> None:
    shipped = json.loads((Path(module.__file__).parent / "mission_classes.schema.json").read_text())
    assert shipped == MissionClassTable.model_json_schema()


def test_the_check_passes_on_the_shipped_files() -> None:
    assert importer.main([str(SOURCE), "--check"]) == 0


def test_the_check_fails_on_a_stale_file(tmp_path: Path) -> None:
    assert importer.main([str(SOURCE), "--out-dir", str(tmp_path)]) == 0
    assert importer.main([str(SOURCE), "--out-dir", str(tmp_path), "--check"]) == 0
    (tmp_path / "mission_classes.json").write_text("{}\n", encoding="utf-8")
    assert importer.main([str(SOURCE), "--out-dir", str(tmp_path), "--check"]) == 1


def test_the_check_fails_on_a_stale_schema(tmp_path: Path) -> None:
    importer.main([str(SOURCE), "--out-dir", str(tmp_path)])
    (tmp_path / "mission_classes.schema.json").write_text("{}\n", encoding="utf-8")
    assert importer.main([str(SOURCE), "--out-dir", str(tmp_path), "--check"]) == 1


def test_the_importer_refuses_an_invalid_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(table_dict(class_dict([limit_dict(quantity="no-such")]))))
    assert importer.main([str(bad), "--out-dir", str(tmp_path), "--no-extract-check"]) == 1


def test_every_mission_but_flying_wing_has_a_non_competition_entry() -> None:
    table = shipped_mission_classes()
    plain = {c.id for c in table.classes if c.kind == "non_competition"}
    assert plain == FAMILIES - {"flying_wing"}


def test_f3k_is_entered_as_the_volume_states_it() -> None:
    f3k = next(c for c in shipped_mission_classes().classes if c.id == "F3K")
    assert (f3k.kind, f3k.status, f3k.family) == ("competition", "official", "throw_glider")
    by_id = {limit.id: limit for limit in f3k.limits}
    assert (by_id["wingspan"].value, by_id["wingspan"].unit) == (1500.0, "mm")
    assert (by_id["wingspan"].paragraph, by_id["wingspan"].page) == ("F3K.2.1", "42")
    assert (by_id["mass"].value, by_id["mass"].quantity) == (600.0, "aircraft-mass")
    assert by_id["surface-area"].stated is False

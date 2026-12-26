"""The generated fleet examples of the evaluation layer (gh-1565): current, sourced, per mission."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest
from aero_kernel.reference_fleet import PLAN_CG_MARKS, PLAN_MISSIONS, FleetMember

from app.services import evaluation_service

SCRIPTS = pathlib.Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_evaluation_reference as generator  # noqa: E402


@pytest.fixture(scope="module")
def built() -> dict:
    return generator.build()


def test_the_committed_file_is_current(built):
    committed = evaluation_service.REFERENCE_FILE.read_text(encoding="utf-8")
    assert generator.render(built) == committed


def test_the_check_mode_passes_on_the_committed_file(capsys):
    generator.main(["--check"])
    assert "current" in capsys.readouterr().out


def test_the_check_mode_fails_on_a_stale_file(tmp_path, monkeypatch):
    stale = tmp_path / "evaluation_reference.json"
    stale.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(generator, "OUT_PATH", stale)
    monkeypatch.setattr(generator, "REPO", tmp_path)
    with pytest.raises(SystemExit, match="stale"):
        generator.main(["--check"])


def test_only_members_with_a_mission_and_a_specific_mark_feed_examples(built):
    listed = {e["member"] for examples in built["examples"].values() for e in examples}
    expected = {
        member.name
        for member, mission in PLAN_MISSIONS.items()
        if mission.mission_class is not None
        and member in PLAN_CG_MARKS
        and PLAN_CG_MARKS[member].model_specific
    }
    assert listed == expected
    for mission, examples in built["examples"].items():
        for example in examples:
            assert PLAN_MISSIONS[FleetMember[example["member"]]].mission_class.value == mission


def test_every_number_carries_its_source_and_the_worlds_come_from_the_goldens(built):
    assert set(built["sources"]) == {
        "mission",
        "marks",
        "neutral_point_m",
        "mean_aerodynamic_chord_m",
        "static_margin",
        "weathercock_stability_md",
    }
    for examples in built["examples"].values():
        for example in examples:
            worlds = generator.neutral_points(FleetMember[example["member"]])
            assert example["neutral_point_m"] == worlds
            for mark in example["marks"]:
                assert mark["source"]
                assert set(mark["static_margin"]) == set(worlds)


def test_a_mark_margin_is_the_canon_formula():
    assert generator.margin(0.30, 0.28, 0.2) == pytest.approx(0.1)


def test_the_file_is_valid_json_read_by_the_service():
    evaluation_service.reference.cache_clear()
    assert evaluation_service.reference() == json.loads(
        evaluation_service.REFERENCE_FILE.read_text(encoding="utf-8")
    )

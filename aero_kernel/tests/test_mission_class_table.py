"""The competition classes of the shipped mission class table (gh-1620, step 2, slice 2a).

Table-level checks that hold for every class, spot checks of single limits against the extracts so a
typo in the data fails a test, and the schema fields added for this slice.
"""

import math

import pytest
from aero_kernel.canon.load import load_canon_model
from aero_kernel.evaluation.mission_classes import (
    Checkable,
    ClassKind,
    LandingBonusStep,
    Limit,
    MissionClassEntry,
    Needs,
    StartHeightDeduction,
    shipped_mission_classes,
    to_canon_unit,
)
from aero_kernel.reference_fleet import PLAN_MISSIONS, MissionClass
from aero_kernel.tests.mission_class_builders import class_dict, limit_dict, table_of
from pydantic import ValidationError

TABLE = shipped_mission_classes()
COMPETITION = [c for c in TABLE.classes if c.kind is ClassKind.COMPETITION]
FAMILIES = {m.value for m in MissionClass}

DECIDED = {
    "F3F": ("official", "slope"),
    "F3J": ("official", "thermal"),
    "F3L": ("provisional", "thermal"),
    "F3B": ("official", None),
    "F3G": ("official", "electric_glider"),
    "F3K": ("official", "throw_glider"),
    "F5J": ("official", "thermal"),
    "F5B": ("official", None),
    "F5K": ("provisional", "throw_glider"),
    "F5L": ("provisional", "thermal"),
    "F5A": ("provisional", None),
    "F5E": ("provisional", None),
    "F5F": ("provisional", None),
    "F5G": ("provisional", "thermal"),
    "F3D": ("official", "speed"),
    "F3E": ("official", "speed"),
    "F3R": ("provisional", "speed"),
    "F3T": ("provisional", "speed"),
    "F3A": ("official", "aerobatic"),
    "F3P": ("official", None),
    "F3M": ("official", "aerobatic"),
    "F3S": ("provisional", "aerobatic"),
    "F4C": ("official", "scale"),
    "F4H": ("official", "scale"),
    "F4G": ("provisional", "scale"),
    "F4J": ("provisional", "scale"),
}


def entry(class_id: str) -> MissionClassEntry:
    return next(c for c in TABLE.classes if c.id == class_id)


def limit(class_id: str, limit_id: str) -> Limit:
    return next(x for x in entry(class_id).limits if x.id == limit_id)


def test_the_decided_classes_are_entered_with_status_and_family() -> None:
    assert {c.id: (c.status.value, c.family) for c in COMPETITION} == DECIDED


def test_no_multirotor_and_no_record_class_is_entered() -> None:
    assert all(c.kind is not ClassKind.RECORD for c in TABLE.classes)
    assert not {c.id for c in TABLE.classes} & {"F9U", "F9A"}


def test_class_ids_are_unique_ignoring_case() -> None:
    ids = [c.id.casefold() for c in TABLE.classes]
    assert len(ids) == len(set(ids))


def test_every_family_is_a_mission_class_value_or_null() -> None:
    assert all(c.family is None or c.family in FAMILIES for c in TABLE.classes)


def test_every_stated_limit_has_paragraph_and_page() -> None:
    for c in COMPETITION:
        for x in c.limits:
            if x.stated:
                assert x.paragraph, (c.id, x.id)
                assert x.page, (c.id, x.id)


def test_every_not_stated_limit_names_where_it_is_missing() -> None:
    for c in COMPETITION:
        for x in c.limits:
            if not x.stated:
                assert x.paragraph, (c.id, x.id)
                assert x.page, (c.id, x.id)


def test_every_canon_quantity_is_a_slug_of_the_shipped_canon_model() -> None:
    slugs = {slug for ns in load_canon_model().namespaces.values() for slug in ns.quantities}
    for c in COMPETITION:
        for x in c.limits:
            if x.quantity is not None:
                assert x.quantity in slugs, (c.id, x.id)


def test_canon_limits_use_only_the_three_quantities_of_this_slice() -> None:
    used = {x.quantity for c in COMPETITION for x in c.limits if x.checkable is Checkable.CANON}
    assert used == {"wing-span", "aircraft-mass", "battery-mass"}


def test_only_information_limits_say_what_they_need() -> None:
    for c in COMPETITION:
        for x in c.limits:
            if x.needs is not None:
                assert x.checkable is Checkable.INFORMATION, (c.id, x.id)
            if x.checkable is Checkable.INFORMATION and x.stated:
                assert x.needs is not None, (c.id, x.id)


def test_the_fai_area_and_loading_limits_wait_for_the_formulas() -> None:
    needing = {
        x.needs
        for c in COMPETITION
        for x in c.limits
        if x.needs in (Needs.FAI_SURFACE_AREA, Needs.FAI_LOADING)
    }
    assert needing == {Needs.FAI_SURFACE_AREA, Needs.FAI_LOADING}
    for c in COMPETITION:
        for x in c.limits:
            if x.unit in ("dm^2", "g/dm^2") and x.needs not in (None, Needs.NONE):
                assert x.checkable is Checkable.INFORMATION


def test_every_competition_class_has_a_document_with_an_extract() -> None:
    for c in COMPETITION:
        assert c.document in TABLE.documents


def test_the_competition_classes_have_launch_task_and_scoring() -> None:
    for c in COMPETITION:
        assert c.launch is not None, c.id
        assert c.task is not None, c.id
        assert c.scoring is not None, c.id


def test_the_plan_mission_hints_are_ids_of_the_table() -> None:
    ids = {c.id for c in TABLE.classes}
    hints = {
        e.nearest_competition_class for e in PLAN_MISSIONS.values() if e.nearest_competition_class
    }
    assert hints <= ids


@pytest.mark.parametrize(
    ("class_id", "limit_id", "bounds", "unit"),
    [
        ("F3J", "loading", (20.0, 75.0), "g/dm^2"),
        ("F3D", "mass", (2250.0, 3000.0), "g"),
        ("F5J", "loading", (12.0, 75.0), "g/dm^2"),
    ],
)
def test_between_limits_against_the_extract(
    class_id: str, limit_id: str, bounds: tuple[float, float], unit: str
) -> None:
    x = limit(class_id, limit_id)
    assert x.comparator == "between"
    assert (x.min, x.max, x.unit) == (*bounds, unit)


@pytest.mark.parametrize(
    ("class_id", "limit_id", "comparator", "value", "unit"),
    [
        ("F5J", "wingspan", "<=", 4.0, "m"),
        ("F3A", "mass", "<=", 5500.0, "g"),
        ("F3L", "wingspan", "<=", 2.0, "m"),
        ("F3F", "mass", "<=", 5.0, "kg"),
        ("F3G", "wingspan", ">=", 2.8, "m"),
        ("F5B", "battery-mass-min", ">=", 400.0, "g"),
        ("F3E", "loading-max", "<=", 65.0, "g/dm^2"),
    ],
)
def test_one_sided_limits_against_the_extract(
    class_id: str, limit_id: str, comparator: str, value: float, unit: str
) -> None:
    x = limit(class_id, limit_id)
    assert (x.comparator, x.value, x.unit) == (comparator, value, unit)


def test_f3l_states_no_area_mass_or_loading() -> None:
    for limit_id in ("surface-area", "mass", "loading"):
        assert limit("F3L", limit_id).stated is False


def test_the_battery_mass_limits_are_canon() -> None:
    assert limit("F5B", "battery-mass-min").checkable is Checkable.CANON
    assert limit("F5F", "battery-mass-min").quantity == "battery-mass"


def test_f3f_is_complete_enough_to_rebuild_the_task() -> None:
    f3f = entry("F3F")
    assert f3f.task is not None
    assert (f3f.task.course_length_m, f3f.task.legs) == (100.0, 10)
    assert (f3f.task.min_wind_m_s, f3f.task.max_wind_m_s) == (3.0, 25.0)
    assert f3f.scoring is not None
    assert f3f.scoring.normalised_to == 1000.0
    assert [(d.rounds_at_least, d.dropped) for d in f3f.scoring.discards] == [(4, 1), (15, 2)]
    assert any("not where it ends" in a for a in f3f.ambiguities)


def test_f5j_is_complete_enough_to_rebuild_the_task() -> None:
    f5j = entry("F5J")
    assert f5j.launch is not None
    assert f5j.launch.motor_run_max_s == 30.0
    assert f5j.task is not None
    assert (f5j.task.working_time_s, f5j.task.target_time_s) == ((600.0, 900.0), 600.0)
    scoring = f5j.scoring
    assert scoring is not None
    assert scoring.points_per_second == 1.0
    assert scoring.start_height_deduction == StartHeightDeduction(
        unit="points", points_per_m=0.5, breakpoint_m=200.0, points_per_m_above=3.0
    )
    assert scoring.landing_bonus[0] == LandingBonusStep(up_to_m=1.0, points=50.0)
    assert scoring.landing_bonus[-1] == LandingBonusStep(up_to_m=10.0, points=5.0)
    assert scoring.landing_bonus_max == 50.0
    assert scoring.landing_bonus_beyond_points == 0.0
    assert (scoring.normalised_to, [d.dropped for d in scoring.discards]) == (1000.0, [1])


def test_the_landing_bonus_tables_fall_with_the_distance() -> None:
    for c in COMPETITION:
        assert c.scoring is not None
        steps = c.scoring.landing_bonus
        if not steps:
            continue
        assert [s.up_to_m for s in steps] == sorted(s.up_to_m for s in steps), c.id
        assert [s.points for s in steps] == sorted((s.points for s in steps), reverse=True), c.id
        assert steps[0].points == c.scoring.landing_bonus_max, c.id


def test_f3j_leaves_the_rate_of_flight_points_open() -> None:
    f3j = entry("F3J")
    assert f3j.scoring is not None
    assert f3j.scoring.points_per_second is None
    assert any("never stated" in a for a in f3j.ambiguities)


def test_the_canon_limits_convert_to_the_canon_unit() -> None:
    canon_unit = {"wing-span": "m", "aircraft-mass": "kg", "battery-mass": "kg"}
    for c in COMPETITION:
        for x in c.limits:
            if x.checkable is Checkable.CANON and x.unit is not None and x.quantity is not None:
                assert math.isfinite(to_canon_unit(1.0, x.unit, canon_unit[x.quantity])), (
                    c.id,
                    x.id,
                )


def test_needs_is_refused_on_a_canon_limit() -> None:
    with pytest.raises(ValidationError, match="only an information limit"):
        table_of(class_dict([limit_dict(needs="fai_loading")]))


def test_an_unknown_need_is_refused() -> None:
    with pytest.raises(ValidationError):
        table_of(class_dict([limit_dict(checkable="information", quantity=None, needs="magic")]))


def test_a_start_height_deduction_names_breakpoint_and_rate_together() -> None:
    with pytest.raises(ValidationError, match="together"):
        StartHeightDeduction(unit="points", points_per_m=0.5, breakpoint_m=200.0)
    with pytest.raises(ValidationError, match="together"):
        StartHeightDeduction(unit="points", points_per_m=0.5, points_per_m_above=3.0)
    assert StartHeightDeduction(unit="points", points_per_m=0.5).breakpoint_m is None

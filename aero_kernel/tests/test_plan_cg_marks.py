"""The designers' CG marks of the plan models (``PLAN_CG_MARKS``, gh-1448), checked without a solver.

Fast tier. A mark is read off a building plan by the plugin that digitised it; this module checks
that the table is consistent with the fleet's own documents: the mark's x, the distance "behind the
root nose" the plan states and the root leading edge of the main wing in the fleet's document must
agree within 0.2 mm, and the stated ranges likewise. The comparison with the kernel's neutral point
is in ``test_plan_batch_golden_relations.py`` (recorded goldens) and ``test_plan_comparison_fleet.py``
(real solvers).
"""

import pytest
from aero_kernel.tests.reference_fleet import (
    COMPARISON_TAILLESS,
    PLAN_BATCH,
    PLAN_CG_MARKS,
    PLAN_COMPARISON,
    FleetMember,
    PlanCgMark,
    reference_document,
)

AGREEMENT_M = 0.2e-3  # the 0.2 mm within which mark, stated distance and document must agree

# Plan models without a designer's mark: the plugin assumed a position (a fraction of the mean
# chord), which is no designer's choice and must not be compared with.
ASSUMED_MARKS = (
    FleetMember.EXTRA_300_EP,
    FleetMember.F3A_COMPETICION,
    FleetMember.ULTRA_MINI_STICK,
    FleetMember.P39,
)
# The plan text and the document's mark differ by 3.3 mm (README), so the mark is not taken over.
MARK_NOT_TAKEN_OVER = (FleetMember.MINI_FUNTANA,)
RANGE_MEMBERS = (
    FleetMember.FORCE_5,
    FleetMember.SONAS_40,
    FleetMember.SPIRIT_100,
    FleetMember.VOODOO,
)


def root_nose_x(member: FleetMember, mark: PlanCgMark) -> float:
    """x of the main wing's root leading edge in the fleet's document, in metres."""
    wings = reference_document(member)["wings"].values()
    (main,) = [w for w in wings if w["surface_type"] == "main_wing"]
    return float(main["x_secs"][mark.root_nose_section]["xyz_le"][0])


def test_the_table_is_the_plan_batch_less_the_unmarked_plus_the_comparison_models() -> None:
    """24 of the 28 plan models have a mark, less MINI_FUNTANA whose mark fails the cross-check, and
    the three comparison models each have one."""
    assert set(PLAN_CG_MARKS) == (
        (set(PLAN_BATCH) - set(ASSUMED_MARKS) - set(MARK_NOT_TAKEN_OVER)) | set(PLAN_COMPARISON)
    )
    assert len(PLAN_CG_MARKS) == 26


@pytest.mark.parametrize("member", ASSUMED_MARKS + MARK_NOT_TAKEN_OVER, ids=lambda m: m.name)
def test_an_assumed_or_unconfirmed_mark_is_not_in_the_table(member: FleetMember) -> None:
    assert member not in PLAN_CG_MARKS


@pytest.mark.parametrize("member", PLAN_CG_MARKS, ids=lambda m: m.name)
def test_the_mark_is_the_stated_distance_behind_the_root_nose_of_the_document(
    member: FleetMember,
) -> None:
    """x_m = x of the main wing's root leading edge + the distance the plan states behind the root
    nose, to 0.2 mm."""
    mark = PLAN_CG_MARKS[member]
    nose = root_nose_x(member, mark)
    assert abs(mark.x_m - (nose + mark.behind_root_nose_mm / 1000.0)) <= AGREEMENT_M


@pytest.mark.parametrize("member", RANGE_MEMBERS, ids=lambda m: m.name)
def test_a_stated_range_is_the_stated_distances_behind_the_root_nose(member: FleetMember) -> None:
    mark = PLAN_CG_MARKS[member]
    assert mark.range_behind_root_nose_mm is not None
    assert mark.x_forward_m is not None
    assert mark.x_aft_m is not None
    forward_mm, aft_mm = mark.range_behind_root_nose_mm
    nose = root_nose_x(member, mark)
    assert abs(mark.x_forward_m - (nose + forward_mm / 1000.0)) <= AGREEMENT_M
    assert abs(mark.x_aft_m - (nose + aft_mm / 1000.0)) <= AGREEMENT_M
    assert forward_mm < aft_mm


def test_only_the_plans_that_state_a_range_have_one() -> None:
    """DARDO's range is stated in % MAC and not turned into document x with certainty (README)."""
    assert {m for m, mark in PLAN_CG_MARKS.items() if mark.x_aft_m is not None} == set(
        RANGE_MEMBERS
    )
    assert PLAN_CG_MARKS[FleetMember.DARDO].x_aft_m is None


def test_only_sting_ray_has_a_root_nose_other_than_its_first_section() -> None:
    """STING_RAY's first section is a 0.06 mm stub whose twisted leading edge lies 1.4 mm behind
    the root rib's; the plan's 100.2 mm is measured from the root rib."""
    assert {m for m, mark in PLAN_CG_MARKS.items() if mark.root_nose_section != 0} == {
        FleetMember.STING_RAY
    }


@pytest.mark.parametrize("member", PLAN_CG_MARKS, ids=lambda m: m.name)
def test_every_mark_has_its_source_and_lies_on_the_wing_chord(member: FleetMember) -> None:
    """The mark is a position on the root chord (0 to 100 % of the main wing's root chord behind the
    root nose, with the 30 mm of the warbird series as the smallest); the source is stated."""
    mark = PLAN_CG_MARKS[member]
    assert mark.source
    wings = reference_document(member)["wings"].values()
    (main,) = [w for w in wings if w["surface_type"] == "main_wing"]
    root_chord = float(main["x_secs"][mark.root_nose_section]["chord"])
    assert 0.0 < mark.behind_root_nose_mm / 1000.0 < root_chord


@pytest.mark.parametrize("member", COMPARISON_TAILLESS, ids=lambda m: m.name)
def test_a_tailless_comparison_model_has_no_pitch_trimming_tail(member: FleetMember) -> None:
    with pytest.raises(ValueError, match="not enough values to unpack"):
        _ = member.tail_name


def test_the_comparison_models_are_not_in_the_plan_batch() -> None:
    """They have no golden cell: ``test_plan_batch_fleet.GOLDEN`` is the plan batch only."""
    assert set(PLAN_COMPARISON).isdisjoint(PLAN_BATCH)
    assert len(PLAN_BATCH) == 28

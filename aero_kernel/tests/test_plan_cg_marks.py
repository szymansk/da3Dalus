"""The designers' CG marks of the plan models (``PLAN_CG_MARKS``, gh-1448), checked without a solver.

Fast tier. A mark is read off a building plan by the plugin that digitised it; this module checks
that the table is consistent with the fleet's own documents: the mark's x is the document's ``xyz_ref``
x, and the mark, the distance "behind the root nose" the plan states and the root leading edge of the
main wing in the fleet's document agree within 0.2 mm, and the stated ranges likewise. The comparison with the kernel's neutral point
is in ``test_plan_batch_golden_relations.py`` (recorded goldens) and ``test_plan_comparison_fleet.py``
(real solvers).
"""

import itertools
from typing import Any, cast

import pytest
from aero_kernel.tests.reference_fleet import (
    COMPARISON_TAILLESS,
    PLAN_BATCH,
    PLAN_CG_MARKS,
    PLAN_COMPARISON,
    PLAN_GOLDEN,
    FleetMember,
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
# The plan states the distance behind the nose at the fuselage side, not at the centre line (README).
STATED_AT_FUSELAGE_SIDE = (FleetMember.MINI_FUNTANA,)
RANGE_MEMBERS = (
    FleetMember.FORCE_5,
    FleetMember.SONAS_40,
    FleetMember.SPIRIT_100,
    FleetMember.VOODOO,
    FleetMember.ME_163B,
    FleetMember.CLOUD_NINER,
)


def main_wing_sections(member: FleetMember) -> list[dict[str, Any]]:
    """The sections of the main wing in the fleet's document."""
    wings = reference_document(member)["wings"].values()
    (main,) = [w for w in wings if w["surface_type"] == "main_wing"]
    return cast("list[dict[str, Any]]", main["x_secs"])


def root_nose_x(member: FleetMember) -> float:
    """x of the main wing's root leading edge (first section, y = 0) in the fleet's document, in metres."""
    return float(main_wing_sections(member)[0]["xyz_le"][0])


def leading_edge_x_at(member: FleetMember, y_m: float) -> float:
    """x of the main wing's leading edge at half-span ``y_m``, linear between the two sections."""
    sections = main_wing_sections(member)
    for inner, outer in itertools.pairwise(sections):
        (x0, y0, _), (x1, y1, _) = inner["xyz_le"], outer["xyz_le"]
        if y0 <= y_m <= y1:
            return float(x0 + (x1 - x0) * (y_m - y0) / (y1 - y0))
    raise AssertionError(f"y = {y_m} m is outside the main wing of {member.name}")


def test_the_table_is_the_plan_batch_less_the_unmarked_plus_the_comparison_models() -> None:
    """24 of the 28 plan models have a mark (all but the four whose mark the plugin assumed), and the
    seven comparison models each have one."""
    assert set(PLAN_CG_MARKS) == ((set(PLAN_BATCH) - set(ASSUMED_MARKS)) | set(PLAN_COMPARISON))
    assert len(PLAN_CG_MARKS) == 31


@pytest.mark.parametrize("member", ASSUMED_MARKS, ids=lambda m: m.name)
def test_an_assumed_mark_is_not_in_the_table(member: FleetMember) -> None:
    assert member not in PLAN_CG_MARKS


@pytest.mark.parametrize("member", PLAN_CG_MARKS, ids=lambda m: m.name)
def test_the_mark_is_the_x_of_the_documents_reference_point(member: FleetMember) -> None:
    """The export carries the designer's mark as ``xyz_ref``; the table is the same number."""
    xyz_ref = reference_document(member)["xyz_ref"]
    assert abs(xyz_ref[0] - PLAN_CG_MARKS[member].x_m) <= 1e-9


@pytest.mark.parametrize("member", PLAN_CG_MARKS, ids=lambda m: m.name)
def test_the_mark_is_the_stated_distance_behind_the_root_nose_of_the_document(
    member: FleetMember,
) -> None:
    """x_m = x of the main wing's root leading edge + the distance the plan states behind the root
    nose, to 0.2 mm."""
    mark = PLAN_CG_MARKS[member]
    nose = root_nose_x(member)
    assert abs(mark.x_m - (nose + mark.behind_root_nose_mm / 1000.0)) <= AGREEMENT_M


@pytest.mark.parametrize("member", STATED_AT_FUSELAGE_SIDE, ids=lambda m: m.name)
def test_a_distance_stated_at_the_fuselage_side_is_measured_from_the_swept_leading_edge(
    member: FleetMember,
) -> None:
    """MINI_FUNTANA: the plan's 79.2 mm is behind the nose at the fuselage side (y = the fuselage's
    half-width), where the leading edge is swept back; the mark lies that far behind the leading edge
    at that y, and the fuselage section there has that half-width. The sweep to that y is the
    difference of the two distances (3.3 mm)."""
    mark = PLAN_CG_MARKS[member]
    assert mark.stated_behind_nose_at_fuselage_side_mm is not None
    assert mark.fuselage_side_y_m is not None
    nose_at_side = leading_edge_x_at(member, mark.fuselage_side_y_m)
    assert (
        abs(mark.x_m - (nose_at_side + mark.stated_behind_nose_at_fuselage_side_mm / 1000.0))
        <= AGREEMENT_M
    )
    sweep_mm = (nose_at_side - root_nose_x(member)) * 1000.0
    assert (
        abs(sweep_mm - (mark.behind_root_nose_mm - mark.stated_behind_nose_at_fuselage_side_mm))
        < 0.2
    )
    half_widths = [
        s["a"]
        for body in reference_document(member)["fuselages"].values()
        for s in body["x_secs"]
        if abs(mark.fuselage_side_y_m - s["a"]) < 1e-5
    ]
    assert half_widths, "no fuselage section has the stated half-width"


@pytest.mark.parametrize("member", RANGE_MEMBERS, ids=lambda m: m.name)
def test_a_stated_range_is_the_stated_distances_behind_the_root_nose(member: FleetMember) -> None:
    mark = PLAN_CG_MARKS[member]
    assert mark.range_behind_root_nose_mm is not None
    assert mark.x_forward_m is not None
    assert mark.x_aft_m is not None
    forward_mm, aft_mm = mark.range_behind_root_nose_mm
    nose = root_nose_x(member)
    assert abs(mark.x_forward_m - (nose + forward_mm / 1000.0)) <= AGREEMENT_M
    assert abs(mark.x_aft_m - (nose + aft_mm / 1000.0)) <= AGREEMENT_M
    assert forward_mm < aft_mm


def test_only_the_plans_that_state_a_range_have_one() -> None:
    """DARDO's range is stated in % MAC and not turned into document x with certainty (README)."""
    assert {m for m, mark in PLAN_CG_MARKS.items() if mark.x_aft_m is not None} == set(
        RANGE_MEMBERS
    )
    assert PLAN_CG_MARKS[FleetMember.DARDO].x_aft_m is None


def test_only_the_plan_that_states_the_distance_at_the_fuselage_side_has_that_field() -> None:
    assert {
        m for m, mark in PLAN_CG_MARKS.items() if mark.stated_behind_nose_at_fuselage_side_mm
    } == set(STATED_AT_FUSELAGE_SIDE)


def test_sting_rays_main_wing_has_no_stub_first_section() -> None:
    """The wing has 30 sections and no stub section in front of the root rib: the first two sections
    are at least 3 mm apart in span. The export of ``9d80058`` began the wing with a section at
    y = 0.063 mm and the root rib 2.2 mm behind it (31 sections), an artefact of tracing the
    chamfered root corner of the outline. 3 mm is the digitising tool's own stub rule
    (bpd 2.8.5, szymansk/da3Dalus-plugins#60); the exports of ``dc83662``
    (50.06 mm) and ``d657dba`` (52.26 mm) pass, the rejected ``9d80058`` (2.20 mm) does not."""
    sections = main_wing_sections(FleetMember.STING_RAY)
    assert len(sections) == 30
    spanwise_gap_m = sections[1]["xyz_le"][1] - sections[0]["xyz_le"][1]
    assert spanwise_gap_m >= 3e-3


@pytest.mark.parametrize("member", PLAN_CG_MARKS, ids=lambda m: m.name)
def test_every_mark_has_its_source_and_lies_on_the_wing_chord(member: FleetMember) -> None:
    """The mark is a position on the root chord (0 to 100 % of the main wing's root chord behind the
    root nose, with the 30 mm of the warbird series as the smallest); the source is stated."""
    mark = PLAN_CG_MARKS[member]
    assert mark.source
    wings = reference_document(member)["wings"].values()
    (main,) = [w for w in wings if w["surface_type"] == "main_wing"]
    root_chord = float(main["x_secs"][0]["chord"])
    assert 0.0 < mark.behind_root_nose_mm / 1000.0 < root_chord


@pytest.mark.parametrize("member", COMPARISON_TAILLESS, ids=lambda m: m.name)
def test_a_tailless_comparison_model_has_no_pitch_trimming_tail(member: FleetMember) -> None:
    with pytest.raises(ValueError, match="not enough values to unpack"):
        _ = member.tail_name


def test_the_comparison_models_are_their_own_group_next_to_the_plan_batch() -> None:
    """They are not in ``PLAN_BATCH`` (still the 28 of #1372, and the group with a CG mark of its
    own), but since 2026-12-25 they have golden cells like it: ``PLAN_GOLDEN`` is both groups."""
    assert set(PLAN_COMPARISON).isdisjoint(PLAN_BATCH)
    assert len(PLAN_BATCH) == 28
    assert set(PLAN_GOLDEN) == set(PLAN_BATCH) | set(PLAN_COMPARISON)
    assert len(PLAN_GOLDEN) == 35

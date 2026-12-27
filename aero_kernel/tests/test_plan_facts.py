"""What the plans of the plan models state: weight, mission and CG marks (gh-1565), checked without a solver.

Fast tier. The facts are the digitising team's reading of the plans (szymansk/da3Dalus-plugins#51); this
module checks that they are complete for every plan model, that the fleet's masses agree with the
stated weights (the exceptions are named and explained), that the README quotes them, and that the
extra CG marks agree with the fleet's documents like the main marks do.
"""

from collections import Counter
from collections.abc import Callable
from typing import Any, cast

import pytest
from aero_kernel.reference_fleet import (
    ESTIMATED_MASS_SOURCE,
    PLAN_MASS_SOURCES,
    PLAN_MISSIONS,
    AssessmentSource,
    ClassBasis,
    MassKind,
    MissionClass,
    PlanMission,
    PublishedSource,
)
from aero_kernel.tests.reference_fleet import (
    PLAN_BATCH,
    PLAN_CG_MARKS,
    PLAN_COMPARISON,
    FleetMember,
)
from aero_kernel.tests.test_plan_cg_marks import (
    AGREEMENT_M,
    ASSUMED_MARKS,
    RANGE_MEMBERS,
    root_nose_x,
)
from aero_kernel.tests.test_reference_fleet import ESTIMATE_WORDS, readme_mass_cells

PLAN_MODELS = PLAN_BATCH + PLAN_COMPARISON
ROUNDING = (
    0.005  # relative: the fleet's figure is the plan's, rounded to the digits the fleet keeps
)
WARBIRDS = (
    FleetMember.A6M2_ZERO,
    FleetMember.BF109_E,
    FleetMember.D520_DEWOITINE,
    FleetMember.FW190_A8,
    FleetMember.P36_HAWK,
)
TEMPLATE_MASSES = (*WARBIRDS, FleetMember.MILES_MAGISTER)
STATES_A_WEIGHT = tuple(
    m
    for m, s in PLAN_MASS_SOURCES.items()
    if s.kind not in (MassKind.ESTIMATE, MassKind.PUBLISHED_DRY, MassKind.UNVERIFIED_DB)
)
PLANS_WITHOUT_A_WEIGHT = sorted(set(PLAN_MODELS) - set(STATES_A_WEIGHT), key=lambda m: m.name)

# pytest.approx is partially typed under pyright strict; one alias keeps the call sites unchanged.
approx: Callable[..., Any] = cast(Any, pytest).approx


def test_every_plan_model_has_a_mass_source_and_a_mission_entry() -> None:
    assert set(PLAN_MASS_SOURCES) == set(PLAN_MODELS)
    assert set(PLAN_MISSIONS) == set(PLAN_MODELS)
    assert len(PLAN_MODELS) == 35


def test_the_kinds_are_counted_as_the_digitising_team_counted() -> None:
    """19 of the 31 plans of the first table state a weight (Gee Bee only an estimate, Super Trident
    without R/C); the five comparison models of the second table state none."""
    assert Counter(s.kind for s in PLAN_MASS_SOURCES.values()) == {
        MassKind.PLAN: 11,
        MassKind.PLAN_DRY_ESTIMATE: 1,
        MassKind.PLAN_WITHOUT_RC: 1,
        MassKind.SERIES_TEMPLATE: 6,
        MassKind.ESTIMATE: 13,
        MassKind.PUBLISHED_DRY: 1,
        MassKind.UNVERIFIED_DB: 2,
    }
    assert len(STATES_A_WEIGHT) == 19
    unstated = set(PLAN_MODELS) - set(STATES_A_WEIGHT)
    assert len(unstated) == 16
    assert {
        FleetMember.RCM_FLYING_WING,
        FleetMember.ME_163B,
        FleetMember.MAGNUM_60,
        FleetMember.CLOUD_NINER,
    } <= unstated


def test_the_series_template_set_is_the_five_warbirds_and_the_magister() -> None:
    template = {m for m, s in PLAN_MASS_SOURCES.items() if s.kind is MassKind.SERIES_TEMPLATE}
    assert template == set(TEMPLATE_MASSES)
    for member in template:
        assert PLAN_MASS_SOURCES[member].assessment, member.name  # labelled as the team's judgement


@pytest.mark.parametrize("member", STATES_A_WEIGHT, ids=lambda m: m.name)
def test_a_stated_weight_has_its_verbatim_quote_and_place(member: FleetMember) -> None:
    source = PLAN_MASS_SOURCES[member]
    assert source.plan_quote
    assert source.plan_quote.strip() == source.plan_quote
    assert source.location


@pytest.mark.parametrize("member", PLANS_WITHOUT_A_WEIGHT)
def test_a_plan_without_a_weight_stores_none(member: FleetMember) -> None:
    source = PLAN_MASS_SOURCES[member]
    assert source.plan_quote is None
    assert source.location is None
    assert source.plan_kg is None
    assert source.basis


@pytest.mark.parametrize(
    "member",
    [m for m in STATES_A_WEIGHT if m is not FleetMember.SUPER_TRIDENT],
    ids=lambda m: m.name,
)
def test_the_fleet_mass_lies_within_the_stated_weight(member: FleetMember) -> None:
    """The fleet's mass is the plan's single value or inside its range, to a rounding of 0.5 %.
    No member of the fleet is an exception (the one that is not a flying weight is the next test)."""
    source = PLAN_MASS_SOURCES[member]
    assert source.plan_kg is not None
    lower, upper = source.plan_kg
    assert lower * (1 - ROUNDING) <= member.mass_kg <= upper * (1 + ROUNDING)


def test_super_tridents_plan_weight_is_without_rc_so_the_fleet_mass_is_above_it() -> None:
    """Named exception: 0.85 kg is the weight WITHOUT R/C equipment, no flying weight. The fleet's
    1.05 kg is an assumption 0.20 kg above it; the test pins both numbers."""
    source = PLAN_MASS_SOURCES[FleetMember.SUPER_TRIDENT]
    assert source.kind is MassKind.PLAN_WITHOUT_RC
    assert source.plan_kg == (0.85, 0.85)
    assert FleetMember.SUPER_TRIDENT.mass_kg == approx(0.85 + 0.20)
    assert "assumption" in (source.basis or "")


def test_the_gee_bee_estimate_is_the_plans_dry_weight_not_a_flying_weight() -> None:
    source = PLAN_MASS_SOURCES[FleetMember.GEE_BEE_R3]
    assert source.kind is MassKind.PLAN_DRY_ESTIMATE
    assert source.plan_quote == "Estimated weight dry: 26 - 28 pounds"
    assert source.plan_kg == approx((11.79, 12.70), abs=0.01)
    assert FleetMember.GEE_BEE_R3 in ESTIMATED_MASS_SOURCE


def test_me_163bs_mass_is_the_articles_published_dry_weight_not_an_estimate() -> None:
    """The plan states no weight; the article it belongs to does ("7 lbs dry less take-off dolly",
    quoted by Outerzone). The kind is its own, so the mass is neither a plan weight nor an estimate."""
    source = PLAN_MASS_SOURCES[FleetMember.ME_163B]
    assert source.kind is MassKind.PUBLISHED_DRY
    assert source.plan_quote is None
    assert source.plan_kg is None
    assert source.published_quote == "7 lbs dry less take-off dolly"
    assert source.published_url == "https://outerzone.co.uk/plan_details.asp?ID=7303"
    assert source.published_kg == approx(3.175, abs=1e-3)
    assert FleetMember.ME_163B.mass_kg == 3.18
    assert FleetMember.ME_163B.mass_kg == approx(source.published_kg, rel=ROUNDING)
    assert FleetMember.ME_163B not in ESTIMATED_MASS_SOURCE
    assert source.basis is not None
    assert "dry (no fuel), without the take-off dolly" in source.basis
    assert "summarising fetch tool, wording not checked against a scan" in source.basis
    cell = readme_mass_cells()[FleetMember.ME_163B]
    assert source.published_quote in cell
    assert source.published_url in cell
    assert not ESTIMATE_WORDS.search(cell)


def test_a_published_weight_belongs_to_its_kind_only() -> None:
    from aero_kernel.reference_fleet import PlanMassSource

    with pytest.raises(ValueError, match="published"):
        PlanMassSource(kind=MassKind.ESTIMATE, basis="x", published_kg=1.0)
    with pytest.raises(ValueError, match="published"):
        PlanMassSource(kind=MassKind.PUBLISHED_DRY, basis="x", published_quote="q")


def test_the_estimated_mass_table_is_derived_from_the_one_table() -> None:
    """Every estimate of ``PLAN_MASS_SOURCES`` (and the Gee Bee) is in ``ESTIMATED_MASS_SOURCE`` with
    the table's own basis; a plan-stated or unverified mass is not."""
    for member, source in PLAN_MASS_SOURCES.items():
        derived = source.kind in (MassKind.ESTIMATE, MassKind.PLAN_DRY_ESTIMATE)
        assert (member in ESTIMATED_MASS_SOURCE) == derived, member.name
        if derived:
            assert ESTIMATED_MASS_SOURCE[member] == source.basis


@pytest.mark.parametrize("member", PLAN_MODELS, ids=lambda m: m.name)
def test_the_readme_mass_cell_quotes_the_plan_where_it_states_a_weight(member: FleetMember) -> None:
    """The mass cell is not "unverified" where the plan gives the weight; it quotes the plan."""
    cell = readme_mass_cells()[member]
    source = PLAN_MASS_SOURCES[member]
    if source.plan_quote:
        assert source.plan_quote in cell
        assert "unverified" not in cell
        if source.kind in (MassKind.PLAN, MassKind.SERIES_TEMPLATE, MassKind.PLAN_WITHOUT_RC):
            assert not ESTIMATE_WORDS.search(cell)
    else:
        assert source.basis
        if source.kind is MassKind.UNVERIFIED_DB:
            assert "unverified" in cell
            assert "plan states no weight" in cell
    if source.kind is MassKind.SERIES_TEMPLATE:
        assert "assesses" in cell


# --- mission ---------------------------------------------------------------------------------------

# The classes the plan's own words give, and the classes published wording gives where the plan is
# silent (two tiers, kept apart: ``class_basis``).
EXPECTED_PLAN_CLASS = {
    FleetMember.AERONCA_CHAMP: MissionClass.SPORT,
    FleetMember.SONAS_40: MissionClass.SPORT,
    FleetMember.RCM_FLYING_WING: MissionClass.SPORT,
    FleetMember.SPRITE: MissionClass.AEROBATIC,
    FleetMember.FORCE_FOUR: MissionClass.SLOPE,
    FleetMember.VOODOO: MissionClass.SLOPE,
    FleetMember.ESTRELA: MissionClass.RACER,
    FleetMember.KASTAWAY: MissionClass.LAUNCH_GLIDER,
}
EXPECTED_PUBLISHED_CLASS = {
    FleetMember.CLOUD_NINER: MissionClass.SPORT,
    FleetMember.ME_163B: MissionClass.SCALE,
    FleetMember.LITTLE_PLANK_III: MissionClass.SLOPE,
    FleetMember.WRISTOCRAT: MissionClass.GLIDER_TRAINER,
}
# gh-1620: classes set by a reasoned assessment (maintainer, 2026-12-27: research first, then reason).
EXPECTED_ASSESSED_CLASS = {
    FleetMember.SNOOPY: MissionClass.THERMAL,
    FleetMember.WINDFREAK: MissionClass.THERMAL,
    FleetMember.DARDO: MissionClass.SLOPE,
    FleetMember.F3A_COMPETICION: MissionClass.AEROBATIC,
    FleetMember.MILES_MAGISTER: MissionClass.SCALE,
    FleetMember.P39: MissionClass.SCALE,
    FleetMember.GEE_BEE_R3: MissionClass.SCALE,
    FleetMember.A6M2_ZERO: MissionClass.SCALE,
    FleetMember.BF109_E: MissionClass.SCALE,
    FleetMember.D520_DEWOITINE: MissionClass.SCALE,
    FleetMember.FW190_A8: MissionClass.SCALE,
    FleetMember.P36_HAWK: MissionClass.SCALE,
}
EXPECTED_CLASS = {**EXPECTED_PLAN_CLASS, **EXPECTED_PUBLISHED_CLASS, **EXPECTED_ASSESSED_CLASS}


def test_the_mission_classes_are_the_ones_the_plans_words_give() -> None:
    assert {
        m: e.mission_class
        for m, e in PLAN_MISSIONS.items()
        if e.mission_class and e.class_basis is ClassBasis.PLAN
    } == EXPECTED_PLAN_CLASS


def test_the_published_classes_are_the_ones_published_wording_gives_where_the_plan_is_silent() -> (
    None
):
    published = {
        m: e.mission_class
        for m, e in PLAN_MISSIONS.items()
        if e.mission_class and e.class_basis is ClassBasis.PUBLISHED
    }
    assert published == EXPECTED_PUBLISHED_CLASS
    for member in published:
        assert PLAN_MISSIONS[member].plan_text is None, member.name


def test_every_class_names_its_tier_and_the_tier_has_its_words() -> None:
    for member, entry in PLAN_MISSIONS.items():
        if entry.mission_class is None:
            assert entry.class_basis is None, member.name
        elif entry.class_basis is ClassBasis.PLAN:
            assert entry.plan_text, member.name
        elif entry.class_basis is ClassBasis.ASSESSED:
            assert entry.reasoning, member.name
            assert entry.sources, member.name
        else:
            assert entry.class_basis is ClassBasis.PUBLISHED, member.name
            assert entry.published_text, member.name


def test_the_classes_of_the_fleet_are_the_union_of_both_tiers() -> None:
    assert {m for m, e in PLAN_MISSIONS.items() if e.mission_class} == set(EXPECTED_CLASS)
    assert len(EXPECTED_CLASS) == 24


def test_the_assessed_classes_are_the_ones_the_research_gives() -> None:
    assessed = {
        m: e.mission_class
        for m, e in PLAN_MISSIONS.items()
        if e.mission_class and e.class_basis is ClassBasis.ASSESSED
    }
    assert assessed == EXPECTED_ASSESSED_CLASS


def test_every_assessed_entry_has_reasoning_and_sources() -> None:
    for member, entry in PLAN_MISSIONS.items():
        if entry.class_basis is not ClassBasis.ASSESSED:
            continue
        assert entry.reasoning, member.name
        assert entry.reasoning.strip() == entry.reasoning, member.name
        assert entry.sources, member.name
        for source in entry.sources:
            assert source.url, member.name
            assert source.read, member.name


def test_the_nearest_competition_class_hints() -> None:
    hints = {m: e.nearest_competition_class for m, e in PLAN_MISSIONS.items()}
    assert {m: h for m, h in hints.items() if h} == {
        FleetMember.SNOOPY: "F3J",
        FleetMember.WINDFREAK: "F3J",
        FleetMember.DARDO: "F3F",
        FleetMember.F3A_COMPETICION: "F3A",
    }


def test_the_recorded_slope_plank_assessment_of_windfreak_is_replaced() -> None:
    entry = PLAN_MISSIONS[FleetMember.WINDFREAK]
    assert entry.assessment is None
    assert "slope plank" in (entry.note or "")
    assert "no support" in (entry.note or "")


PUBLISHED_ENTRIES = {
    FleetMember.CLOUD_NINER: (".60 - .65 powered sport flier with old-timer appeal", "6543"),
    FleetMember.STING_RAY: ("Radio control sport aerobatic model", "8082"),
    FleetMember.ME_163B: ("Scale IC R/C Military Fighter", "7303"),
    FleetMember.SPECTRE: (
        "A 92in wingspan powered glider for lightweight single channel radio",
        "7805",
    ),
    FleetMember.LITTLE_PLANK_III: ("Radio control slope soarer, for electric power", "12697"),
    FleetMember.SNOOPY: (
        "high performance sailplane designed for duration and precision events",
        "7972",
    ),
    FleetMember.SPIRIT_100: ("Versatile Sailplane Performance made affordable", "10312"),
    FleetMember.EXTRA_300_EP: ("Radio control scale aerobatic model.", "3606"),
    FleetMember.KASTAWAY: ("Radio control grenade-launch glider model.", "10533"),
    FleetMember.FORCE_FOUR: ("Radio control slope soarer model for 2 function RC.", "7538"),
    FleetMember.WRISTOCRAT: ("recommends the Wristocrat as a first R/C aircraft", None),
}


@pytest.mark.parametrize("member", PUBLISHED_ENTRIES, ids=lambda m: m.name)
def test_a_published_entry_has_its_quote_url_and_the_reading_note(member: FleetMember) -> None:
    text, outerzone_id = PUBLISHED_ENTRIES[member]
    entry = PLAN_MISSIONS[member]
    assert entry.published_text is not None
    assert text in entry.published_text
    assert entry.published_source is not None
    if outerzone_id is not None:
        assert entry.published_source.url == (
            f"https://outerzone.co.uk/plan_details.asp?ID={outerzone_id}"
        )
    assert entry.published_source.publication
    assert "summarising fetch tool" in entry.published_source.read_through
    assert "not checked against a scan" in entry.published_source.read_through


def test_windfreak_has_both_published_quotes_and_an_assessed_class() -> None:
    entry = PLAN_MISSIONS[FleetMember.WINDFREAK]
    assert entry.published_text is not None
    assert '"Glider R/C"' in entry.published_text
    assert (
        "an advanced flying wing sailplane design that will match the duration of the best "
        "conventional designs" in entry.published_text
    )
    assert entry.mission_class is MissionClass.THERMAL
    assert entry.class_basis is ClassBasis.ASSESSED
    assert entry.note


def test_only_the_entries_named_here_have_published_wording() -> None:
    assert {m for m, e in PLAN_MISSIONS.items() if e.published_text} == {
        *PUBLISHED_ENTRIES,
        FleetMember.WINDFREAK,
    }


@pytest.mark.parametrize(
    "member",
    [
        FleetMember.STING_RAY,  # sport and aerobatic in one phrase
        FleetMember.EXTRA_300_EP,  # scale and aerobatic in one phrase
        FleetMember.SPECTRE,  # glow-powered glider: no band
        FleetMember.SPIRIT_100,  # names no mission
    ],
    ids=lambda m: m.name,
)
def test_published_wording_that_names_two_missions_or_none_gives_no_class_and_says_why(
    member: FleetMember,
) -> None:
    entry = PLAN_MISSIONS[member]
    assert entry.published_text
    assert entry.mission_class is None
    assert entry.note


def test_the_plan_confirming_published_entries_keep_the_plans_basis() -> None:
    for member in (FleetMember.KASTAWAY, FleetMember.FORCE_FOUR):
        entry = PLAN_MISSIONS[member]
        assert entry.published_text
        assert entry.plan_text
        assert entry.class_basis is ClassBasis.PLAN
    assert "single channel slope soarer" in (PLAN_MISSIONS[FleetMember.FORCE_FOUR].note or "")


def test_little_plank_iiis_published_page_is_the_fleet_documents_design() -> None:
    """Span 60 in and 812 sq in of the page against the document's 1.524 m and its planform area."""
    _, span_m, _ = FleetMember.LITTLE_PLANK_III.asb_reference
    area_m2 = FleetMember.LITTLE_PLANK_III.asb_reference[0]
    assert span_m / 0.0254 == approx(60.0, abs=0.01)
    assert area_m2 / 0.00064516 == approx(812.0, rel=0.02)


def test_a_published_class_needs_published_words_and_a_silent_plan() -> None:
    with pytest.raises(ValueError, match="names the tier"):
        PlanMission(
            published_text="t",
            published_source=PublishedSource(url="u", publication="p"),
            mission_class=MissionClass.SPORT,
        )
    with pytest.raises(ValueError, match="published words"):
        PlanMission(mission_class=MissionClass.SPORT, class_basis=ClassBasis.PUBLISHED)
    with pytest.raises(ValueError, match="plan is silent"):
        PlanMission(
            plan_text="t",
            location="l",
            published_text="t",
            published_source=PublishedSource(url="u", publication="p"),
            mission_class=MissionClass.SPORT,
            class_basis=ClassBasis.PUBLISHED,
        )
    with pytest.raises(ValueError, match="come together"):
        PlanMission(published_text="t")
    with pytest.raises(ValueError, match="class basis belongs"):
        PlanMission(assessment="a", class_basis=ClassBasis.PLAN)
    with pytest.raises(ValueError, match="plan's words"):
        PlanMission(assessment="a", mission_class=MissionClass.SPORT, class_basis=ClassBasis.PLAN)


SOURCE = AssessmentSource(url="https://example.org/p", read="the page says duration events")


def test_an_assessed_class_needs_reasoning_and_a_source() -> None:
    with pytest.raises(ValueError, match="reasoning"):
        PlanMission(
            mission_class=MissionClass.THERMAL, class_basis=ClassBasis.ASSESSED, sources=(SOURCE,)
        )
    with pytest.raises(ValueError, match="reasoning"):
        PlanMission(
            mission_class=MissionClass.THERMAL,
            class_basis=ClassBasis.ASSESSED,
            reasoning="  ",
            sources=(SOURCE,),
        )
    with pytest.raises(ValueError, match="source"):
        PlanMission(
            mission_class=MissionClass.THERMAL,
            class_basis=ClassBasis.ASSESSED,
            reasoning="Duration events with a tow hook are the thermal task.",
        )
    entry = PlanMission(
        mission_class=MissionClass.THERMAL,
        class_basis=ClassBasis.ASSESSED,
        reasoning="Duration events with a tow hook are the thermal task.",
        sources=(SOURCE,),
        nearest_competition_class="F3J",
    )
    assert entry.mission_class is MissionClass.THERMAL


def test_reasoning_sources_and_hint_belong_to_an_assessed_class() -> None:
    with pytest.raises(ValueError, match="assessed class"):
        PlanMission(reasoning="r")
    with pytest.raises(ValueError, match="assessed class"):
        PlanMission(sources=(SOURCE,))
    with pytest.raises(ValueError, match="assessed class"):
        PlanMission(nearest_competition_class="F3J")


def test_the_mission_vocabulary_is_the_selection_graphs_plus_three_without_a_band() -> None:
    assert len(MissionClass) == 18
    assert {c for c in MissionClass if not c.has_band} == {
        MissionClass.RACER,
        MissionClass.LAUNCH_GLIDER,
        MissionClass.FPV,
    }


def test_park_is_the_slow_flyer_and_fpv_is_a_mission() -> None:
    assert MissionClass("slow_flyer") is MissionClass.SLOW_FLYER
    assert MissionClass.FPV.value == "fpv"
    assert "park" not in {c.value for c in MissionClass}
    assert not hasattr(MissionClass, "PARK")


def test_no_plan_model_is_assigned_the_flying_wing_mission() -> None:
    """A flying wing is a layout, not a mission (maintainer, 2026-12-27)."""
    assert MissionClass.FLYING_WING not in {e.mission_class for e in PLAN_MISSIONS.values()}


@pytest.mark.parametrize("member", PLAN_MODELS, ids=lambda m: m.name)
def test_a_mission_entry_is_the_plans_words_or_none(member: FleetMember) -> None:
    entry = PLAN_MISSIONS[member]
    if entry.plan_text is None:
        assert entry.location is None
        if entry.mission_class is not None and entry.class_basis is not ClassBasis.ASSESSED:
            assert entry.class_basis is ClassBasis.PUBLISHED  # a class without the plan's words
            assert entry.published_text
    else:
        assert entry.plan_text.strip() == entry.plan_text
        assert entry.location
    assert entry.assessment or entry.plan_text or entry.note, "a row says nothing"


def test_a_member_without_words_has_a_class_only_as_a_reasoned_assessment() -> None:
    for member, entry in PLAN_MISSIONS.items():
        wordless = entry.plan_text is None and entry.published_text is None
        if wordless and entry.mission_class is not None:
            assert entry.class_basis is ClassBasis.ASSESSED, member.name


def test_the_hesitations_are_left_without_a_class_and_say_why() -> None:
    for member in (
        FleetMember.MINI_FUNTANA,
        FleetMember.FORCE_5,
        FleetMember.SUPER_TRIDENT,
    ):
        entry = PLAN_MISSIONS[member]
        assert entry.plan_text
        assert entry.mission_class is None
        assert entry.note, member.name


def test_every_model_with_a_mission_class_has_a_model_specific_mark() -> None:
    """What feeds the evaluation ranges: per class the models whose plan (or, where the plan is silent,
    published wording) names the mission and whose mark is the designer's own. All twelve have one;
    none is a template warbird. The assessed classes need no mark."""
    for member in {**EXPECTED_PLAN_CLASS, **EXPECTED_PUBLISHED_CLASS}:
        assert member in PLAN_CG_MARKS, member.name
        assert PLAN_CG_MARKS[member].model_specific
    assert Counter(EXPECTED_PLAN_CLASS.values()) == {
        MissionClass.SPORT: 3,
        MissionClass.AEROBATIC: 1,
        MissionClass.SLOPE: 2,
        MissionClass.RACER: 1,
        MissionClass.LAUNCH_GLIDER: 1,
    }
    assert Counter(EXPECTED_PUBLISHED_CLASS.values()) == {
        MissionClass.SPORT: 1,
        MissionClass.SCALE: 1,
        MissionClass.SLOPE: 1,
        MissionClass.GLIDER_TRAINER: 1,
    }
    assert Counter(EXPECTED_ASSESSED_CLASS.values()) == {
        MissionClass.THERMAL: 2,
        MissionClass.SLOPE: 1,
        MissionClass.AEROBATIC: 1,
        MissionClass.SCALE: 8,
    }


# --- CG marks --------------------------------------------------------------------------------------


def test_the_warbird_marks_are_the_one_template_symbol_not_a_model_specific_value() -> None:
    assert {m for m, mark in PLAN_CG_MARKS.items() if not mark.model_specific} == set(WARBIRDS)
    for member in WARBIRDS:
        assert PLAN_CG_MARKS[member].behind_root_nose_mm == 30.0


def test_the_second_sheet_marks_of_the_warbird_plans() -> None:
    second = {m: mark.second_sheet_behind_root_nose_mm for m, mark in PLAN_CG_MARKS.items()}
    assert {m: v for m, v in second.items() if v is not None} == {
        FleetMember.A6M2_ZERO: (
            33.6,
            35.5,
        ),  # 3.6 to 5.5 mm further aft than the first sheet's 30.0
        FleetMember.D520_DEWOITINE: (35.1, 35.5),
        FleetMember.FW190_A8: (28.7, 28.7),  # 1.3 mm further forward
        FleetMember.P36_HAWK: (35.7, 35.7),
    }
    assert second[FleetMember.BF109_E] is None  # sheet 2 has no mark


def test_a_second_sheet_mark_is_not_the_first_sheets_30_mm() -> None:
    for member, mark in PLAN_CG_MARKS.items():
        if mark.second_sheet_behind_root_nose_mm is not None:
            assert not mark.model_specific
            lower, upper = mark.second_sheet_behind_root_nose_mm
            assert lower <= upper
            assert mark.second_sheet_behind_root_nose_mm != (30.0, 30.0), member.name


@pytest.mark.parametrize("member", ASSUMED_MARKS, ids=lambda m: m.name)
def test_the_assumed_marks_stay_out_of_the_table(member: FleetMember) -> None:
    assert member not in PLAN_CG_MARKS


NAMED = [(m, n) for m, mark in PLAN_CG_MARKS.items() for n in mark.named_marks]


def test_the_plans_with_further_named_marks() -> None:
    assert {m for m, _ in NAMED} == {
        FleetMember.DARDO,
        FleetMember.FORCE_FOUR,
        FleetMember.MINI_FUNTANA,
        FleetMember.CLOUD_NINER,
    }


@pytest.mark.parametrize(("member", "named"), NAMED, ids=lambda x: getattr(x, "name", str(x)))
def test_a_named_mark_agrees_with_the_document_and_lies_on_the_wing_chord(
    member: FleetMember, named: object
) -> None:
    from aero_kernel.reference_fleet import NamedCgMark
    from aero_kernel.tests.test_plan_cg_marks import main_wing_sections

    assert isinstance(named, NamedCgMark)
    root_chord = float(main_wing_sections(member)[0]["chord"])
    if named.behind_root_nose_mm is not None:
        assert 0.0 < named.behind_root_nose_mm / 1000.0 < root_chord
    if named.percent_of_root_chord is not None:
        assert 0.0 < named.percent_of_root_chord < 100.0
    if named.x_m is None:
        assert named.note  # not converted, and why
        return
    assert named.behind_root_nose_mm is not None
    nose = root_nose_x(member) + named.reference_offset_mm / 1000.0
    assert abs(named.x_m - (nose + named.behind_root_nose_mm / 1000.0)) <= AGREEMENT_M


def test_dardos_symbols_are_ordered_forward_to_aft_around_the_main_mark() -> None:
    mark = PLAN_CG_MARKS[FleetMember.DARDO]
    forward, aft = mark.named_marks
    assert (forward.name, aft.name) == ("MIN.", "MAX.")
    assert forward.x_m is not None
    assert aft.x_m is not None
    assert forward.x_m < mark.x_m <= aft.x_m
    assert mark.x_aft_m is None  # no range of the table: the golden relations are unchanged


def test_dardos_symbols_and_mark_have_different_noses() -> None:
    """The team's 400 dpi values 130.8 / 143.8 mm are behind the nose of the root rib (s = 35.4 mm),
    the document's 143.2 mm behind the wing nose extended to the centre line; the nose is swept back
    5.70 mm in between (szymansk/da3Dalus-plugins#51).

    Tolerance of the mid-point check, 0.3 mm: the symbols are read to 0.1 mm, the team's own sweep
    figure to 0.01 mm, and the team's two readings of the same symbols (131.0 / 144.1 before, 130.8 /
    143.8 now) differ by 0.2 and 0.3 mm, so a plan reading is not better than about 0.3 mm. The
    arithmetic mid point of 130.8 and 143.8 is 137.3 mm; the team writes 137.5 (137.52 + 5.70 =
    143.22): 0.2 mm of the team's own rounding, inside the tolerance and stated here, not hidden."""
    mark = PLAN_CG_MARKS[FleetMember.DARDO]
    forward, aft = mark.named_marks
    for named, mm in ((forward, 130.8), (aft, 143.8)):
        assert named.behind_root_nose_mm == mm
        assert named.measured_from == "root-rib nose (s = 35.4 mm)"
        assert named.reference_offset_mm == 5.70
    assert forward.behind_root_nose_mm is not None
    assert aft.behind_root_nose_mm is not None
    mid_mm = (forward.behind_root_nose_mm + aft.behind_root_nose_mm) / 2.0
    assert mid_mm == approx(137.3)
    assert mid_mm + forward.reference_offset_mm == approx(mark.behind_root_nose_mm, abs=0.3)
    assert abs(mid_mm + forward.reference_offset_mm - mark.behind_root_nose_mm) == approx(
        0.20, abs=0.01
    )  # the residual, pinned so it is not lost


def test_dardos_stated_sweep_to_the_root_rib_is_checked_against_the_document() -> None:
    """The team's 5.70 mm against the document's own leading edge at the root rib (its second
    section, y = 35.4 mm): the document sweeps 5.43 mm there, 0.27 mm less than the team's figure.
    Recorded as it is: the figure is the team's, the difference is a question to them."""
    from aero_kernel.tests.test_plan_cg_marks import main_wing_sections

    sections = main_wing_sections(FleetMember.DARDO)
    assert sections[1]["xyz_le"][1] == approx(0.0354, abs=1e-4)
    sweep_mm = (sections[1]["xyz_le"][0] - sections[0]["xyz_le"][0]) * 1000.0
    assert sweep_mm == approx(5.43, abs=0.01)
    assert abs(sweep_mm - 5.70) == approx(0.27, abs=0.01)
    assert abs(sweep_mm - 5.70) < 0.3


def test_force_fours_two_marks_are_27_and_36_percent_of_the_root_chord() -> None:
    from aero_kernel.tests.test_plan_cg_marks import main_wing_sections

    mark = PLAN_CG_MARKS[FleetMember.FORCE_FOUR]
    root_chord_mm = float(main_wing_sections(FleetMember.FORCE_FOUR)[0]["chord"]) * 1000.0
    assert mark.behind_root_nose_mm / root_chord_mm == approx(0.27, abs=0.002)
    (aft,) = mark.named_marks
    assert aft.percent_of_root_chord == 36.0
    assert aft.percent_of_root_chord is not None
    assert aft.percent_of_root_chord > 100.0 * mark.behind_root_nose_mm / root_chord_mm
    assert aft.x_m is None
    assert aft.behind_root_nose_mm is None  # per cent only; not converted


def test_mini_funtanas_3d_mark_is_recorded_as_not_applicable_to_the_exported_geometry() -> None:
    mark = PLAN_CG_MARKS[FleetMember.MINI_FUNTANA]
    (three_d,) = mark.named_marks
    assert three_d.name == "3.44 Balance Point for 3D"
    assert three_d.behind_root_nose_mm == 87.4
    assert three_d.applies_to_exported_geometry is False
    assert three_d.x_m is None  # never converted, so nobody evaluates it
    assert "another place of the wing" in (three_d.note or "")
    assert "digitising team's, not the plan's" in (three_d.note or "")
    assert three_d.behind_root_nose_mm is not None
    assert three_d.behind_root_nose_mm > (mark.stated_behind_nose_at_fuselage_side_mm or 0.0)


def test_only_the_mini_funtana_3d_mark_is_foreign_to_its_geometry() -> None:
    assert {(m, n.name) for m, n in NAMED if not n.applies_to_exported_geometry} == {
        (FleetMember.MINI_FUNTANA, "3.44 Balance Point for 3D")
    }


def test_voodoos_range_has_the_plans_labels_and_the_ranges_are_unchanged() -> None:
    assert {m for m, mark in PLAN_CG_MARKS.items() if mark.range_labels} == {
        FleetMember.VOODOO,
        FleetMember.CLOUD_NINER,
    }
    voodoo = PLAN_CG_MARKS[FleetMember.VOODOO]
    assert voodoo.range_labels == ("Dead safe C.G.", "Max aft C.G. position")
    assert voodoo.range_behind_root_nose_mm == (115.4, 173.7)
    assert voodoo.range_behind_root_nose_mm is not None
    assert voodoo.range_behind_root_nose_mm[0] < voodoo.behind_root_nose_mm == 133.0
    assert {m for m, mark in PLAN_CG_MARKS.items() if mark.x_aft_m is not None} == set(
        RANGE_MEMBERS
    )


def test_cloud_niners_range_runs_from_the_optimum_to_the_rear_limit() -> None:
    """The plan names two marks: "OPTIMUM BALANCE POINT" (first flight, the exported mark) and "REAR
    BALANCE LIMIT" (aft limit, not in the document); it states no forward limit. The team's
    percentages (31.4 / 34.6 % of the root chord) differ from distance / root chord (31.2 / 34.4 %
    of 334.5 mm): kept as the team's numbers and flagged in the notes, an open question."""
    mark = PLAN_CG_MARKS[FleetMember.CLOUD_NINER]
    assert mark.range_labels == ("OPTIMUM BALANCE POINT", "REAR BALANCE LIMIT")
    assert mark.range_behind_root_nose_mm == (104.4, 115.1)
    assert mark.behind_root_nose_mm == 104.4
    optimum, rear = mark.named_marks
    assert (optimum.condition, rear.condition) == ("first flight", "aft limit")
    assert (optimum.percent_of_root_chord, rear.percent_of_root_chord) == (31.4, 34.6)
    assert optimum.note is not None
    assert rear.note is not None
    assert "104.4 / 334.5 = 31.2 %" in optimum.note
    assert "115.1 / 334.5 = 34.4 %" in rear.note
    assert mark.x_forward_m is not None
    assert mark.x_aft_m is not None
    assert mark.x_forward_m < mark.x_aft_m


def test_albatros_4_has_one_mark_and_no_disputed_alternative_and_no_range() -> None:
    """The 110.4 mm was an earlier mis-reading, withdrawn; the ellipse width is not a range."""
    albatros = PLAN_CG_MARKS[FleetMember.ALBATROS_4]
    assert "disputed_alternative_behind_root_nose_mm" not in type(albatros).model_fields
    assert albatros.behind_root_nose_mm == 128.2
    assert albatros.range_behind_root_nose_mm is None
    assert albatros.x_forward_m is None
    assert albatros.x_aft_m is None
    assert not albatros.named_marks
    assert "126.8" in albatros.source
    assert "not a range" in albatros.source


def test_albatros_4_export_nose_is_1_4_mm_ahead_of_the_plans() -> None:
    """The team's re-measurement: cross at 551.9 mm, plan nose at 425.1 mm -> 126.8 mm. The export has
    the nose at 423.7 mm, so its distance is 1.4 mm longer (128.2); xyz_ref is the same absolute x."""
    mark = PLAN_CG_MARKS[FleetMember.ALBATROS_4]
    plan_nose_mm = 425.1
    export_nose_mm = root_nose_x(FleetMember.ALBATROS_4) * 1000.0
    assert export_nose_mm == approx(423.7, abs=0.05)
    assert mark.x_m * 1000.0 - plan_nose_mm == approx(126.8, abs=0.1)
    assert mark.x_m * 1000.0 - export_nose_mm == approx(128.2, abs=0.05)
    assert plan_nose_mm - export_nose_mm == approx(1.4, abs=0.05)
    assert approx(0.354, abs=0.001) == 126.8 / 358.2


def test_the_main_marks_are_the_teams_numbers() -> None:
    """The mm column of the team's table (#51) against the table of the fleet: every main mark
    equals it (DARDO's 143.2 mm is measured from the extended wing nose, its symbols from the root rib)."""
    team_mm = {
        FleetMember.AERONCA_CHAMP: 47.6, FleetMember.ALBATROS_4: 128.2, FleetMember.BARRACUDA: 51.1,
        FleetMember.BF109_E: 30.0, FleetMember.D520_DEWOITINE: 30.0, FleetMember.DARDO: 143.2,
        FleetMember.ESTRELA: 75.8, FleetMember.FORCE_5: 85.7, FleetMember.FORCE_FOUR: 37.4,
        FleetMember.FW190_A8: 30.0, FleetMember.GEE_BEE_R3: 158.6, FleetMember.KASTAWAY: 62.4,
        FleetMember.MILES_MAGISTER: 40.5, FleetMember.P36_HAWK: 30.0, FleetMember.A6M2_ZERO: 30.0,
        FleetMember.SNOOPY: 87.5, FleetMember.SONAS_40: 72.4, FleetMember.SPIRIT_100: 92.5,
        FleetMember.SPRITE: 82.5, FleetMember.SUPER_TRIDENT: 55.5, FleetMember.VOODOO: 133.0,
        FleetMember.WINDFREAK: 81.2, FleetMember.WRISTOCRAT: 53.8, FleetMember.LITTLE_PLANK_III: 76.2,
        FleetMember.SPECTRE: 320.8, FleetMember.STING_RAY: 100.2, FleetMember.RCM_FLYING_WING: 57.15,
        FleetMember.ME_163B: 215.4, FleetMember.MAGNUM_60: 94.2,
        FleetMember.CLOUD_NINER: 104.4,
    }  # fmt: skip
    for member, mm in team_mm.items():
        assert PLAN_CG_MARKS[member].behind_root_nose_mm == mm, member.name
    # MINI_FUNTANA: the team's 79.2 mm is the distance at the fuselage side
    assert PLAN_CG_MARKS[FleetMember.MINI_FUNTANA].stated_behind_nose_at_fuselage_side_mm == 79.2
    assert set(team_mm) | {FleetMember.MINI_FUNTANA} == set(PLAN_CG_MARKS)

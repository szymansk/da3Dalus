"""The ``evaluate`` query of the agent interface, first slice: static margin / CG (gh-1565).

Evaluation lives outside the canon, which computes and never judges (A10). It is always per mission:
an aerobatic model may be neutrally stable, a trainer should not be (maintainer, 2026-12-25).
Without a mission the answer gives the values and says that no position can be stated.

**One authority per number (ADR 0022).** This module produces no aerodynamic number of its own:
the neutral point, the mean aerodynamic chord, the static margin at a CG
(``static-margin-measured``) and the CG for a target margin (``centre-of-gravity-design``) come
from the ``compute`` path of the agent interface; the CG of the placed masses and what the battery
and ballast can deliver come from :mod:`app.services.balance_service`; the target margin of a
mission comes from its mission preset (the single author of mission default values, ADR 0022
corollary 5); published values come from :mod:`app.services.static_margin_sources`; the fleet
examples come from the generated ``app/data/evaluation_reference.json``. What it adds is
arithmetic on shown numbers only: a CG shift (target minus current), a distance behind the root
leading edge and the difference between the conservative margin and a source's value.

**Conservative world.** Every per-world value is reported with its interval and the value in the
world of the most forward neutral point; statements about a first flight use that world, with no
allowance added on top.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

from aero_kernel.evaluation import class_rules
from aero_kernel.evaluation.mission_classes import (
    Checkable,
    ClassKind,
    ClassStatus,
    MissionClassEntry,
    MissionClassTable,
    find_class,
    shipped_mission_classes,
)
from aero_kernel.reference_fleet import MissionClass
from sqlalchemy.orm import Session

from app.schemas.agent_evaluation import (
    AgentClassDocument,
    AgentClassRules,
    AgentDynamic,
    DynamicFigure,
    DynamicFigures,
    DampingBoundShown,
    DampingPosition,
    FrequencyBoundShown,
    FrequencyInputs,
    FrequencyPosition,
    LabelledDynamicFigure,
    AgentCgPoint,
    AgentCgShift,
    AgentCurrentCg,
    AgentEvaluation,
    AgentFleetExample,
    AgentFleetMark,
    AgentFlightTesting,
    AgentMeasure,
    AgentMissionPosition,
    AgentSource,
    AgentSourcesByState,
    AgentSourceValue,
    AgentStartValue,
    AgentWorldValues,
)
from app.schemas.agent_interface import AgentBalance, AgentMessage, AgentQuantityResult
from app.services import (
    agent_interface_service,
    balance_service,
    directional_stability,
    dynamic_fleet_comparison,
    mission_objective_service,
)
from app.services import static_margin_sources as sources
from app.services import canon_aeroplane_input
from app.services.agent_interface_service import AgentInterfaceError
from app.services.dynamic_damping_sources import (
    STATIC_N_PER_ALPHA,
    ASSUMED_CATEGORY,
    BAND_NAME,
    CATEGORIES,
    CATEGORY_BASIS,
    DAMPING_BOUNDS,
    FOSTER_SOURCE,
    FREQUENCY_ASSUMPTIONS,
    FREQUENCY_CATEGORY,
    FREQUENCY_CAVEAT,
    LEVEL_1_LOWER,
    LEVEL_2_LOWER,
    MINIMUM_NAME,
    REFERENCE_SPAN_M,
)

NEUTRAL_POINT = "neutral-point"
MAC = "mean-aerodynamic-chord"
MARGIN = "static-margin-measured"
DESIGN_CG = "centre-of-gravity-design"
CG_INPUT = "centre-of-gravity-measured"
TARGET_INPUT = "static-margin-target"
SINGLE_WORLD = "single"
CALLER = "caller"
BALANCE = "balance"
CG_TARGET = "cg_target"
REFERENCE_FILE = Path(__file__).resolve().parents[1] / "data" / "evaluation_reference.json"

# The mission presets (app/services/mission_preset_seed.py, 9 ids) carry the start values of the
# missions (Q-MS-14). Only the missions that name one preset unambiguously are mapped; the others
# have no preset today (the presets are to follow the selection graph's missions, auswahl README
# §4) and get no start value: aileron_trainer, speed (wing_racer is pylon/FPV, not asserted to be
# BAENDER's Speed), electric_glider (motor_glider is a self-launching sailplane), scale, slow_flyer,
# glider_trainer, throw_glider, scale_glider (the sailplane preset names a thermal glider), racer,
# launch_glider, fpv.
PRESET_OF_MISSION: dict[str, str] = {
    MissionClass.TRAINER.value: "trainer",
    MissionClass.SPORT.value: "sport",
    MissionClass.AEROBATIC.value: "acro_3d",
    MissionClass.THREE_D.value: "acro_3d",
    MissionClass.SLOPE.value: "slope_soarer",
    MissionClass.THERMAL.value: "sailplane",
    MissionClass.FLYING_WING.value: "flying_wing",
}

NO_JUDGEMENT = (
    "No judgement of the design is made; the limits of a competition class are compared as "
    "published."
)

_NO_MISSION = (
    "No mission was given, so no position can be stated: evaluation is per mission (an aerobatic "
    "model may be neutrally stable, a trainer should not be). The values are given; pass `mission` "
    "for the start value, the published values and the fleet examples of that mission."
)


# --- inputs --------------------------------------------------------------------------------------


class ChosenMission(NamedTuple):
    """What ``mission`` resolved to: the family everything family-keyed uses, and the class if any."""

    family: MissionClass | None
    mission_class: MissionClassEntry | None


def checked_mission(mission: str | None) -> ChosenMission:
    """The mission as a family and, for a competition class, the class; or an error listing both vocabularies.

    ``mission`` is a class id (``F3K``, any case) or a family value (``throw_glider``). A class
    resolves to (class, family); a family alone has no class.
    """
    if mission is None:
        return ChosenMission(None, None)
    table = shipped_mission_classes()
    entry = find_class(table, mission)
    if entry is not None and entry.kind is not ClassKind.NON_COMPETITION:
        family = None if entry.family is None else MissionClass(entry.family)
        return ChosenMission(family, entry)
    try:
        return ChosenMission(MissionClass(mission), None)
    except ValueError as exc:
        classes = ", ".join(c.id for c in table.classes if c.kind is not ClassKind.NON_COMPETITION)
        families = ", ".join(m.value for m in MissionClass)
        raise AgentInterfaceError(
            f"`{mission}` is no mission; use a class id (one of: {classes}) or a family (one of: "
            f"{families})."
        ) from exc


def checked_target(target: float | None) -> float | None:
    if target is not None and not math.isfinite(target):
        raise AgentInterfaceError(
            f"static_margin_target must be a finite fraction of the MAC (0.10 = 10 %); got {target}."
        )
    return target


def checked_values(values: dict[str, float] | None) -> dict[str, float]:
    given = dict(values or {})
    if TARGET_INPUT in given:
        raise AgentInterfaceError(
            "Pass the target static margin as static_margin_target, not in `values`: evaluate "
            "computes the CG for several target margins."
        )
    return given


# --- per-world values ----------------------------------------------------------------------------


def worlds_of(result: AgentQuantityResult) -> dict[str, float]:
    """The values per world of a computed quantity; ``single`` for one without worlds."""
    if result.interval is not None:
        return dict(result.interval.worlds)
    if result.value is not None:
        return {SINGLE_WORLD: result.value}
    return {}


def world_values(worlds: dict[str, float]) -> AgentWorldValues | None:
    """The values with interval and the conservative one.

    The conservative world is the one with the smallest value. For the neutral point, the static
    margin at a CG and the CG for a target margin this is the same world, the most forward
    neutral point: the margin and the CG fall with x_NP at one chord.
    """
    if not worlds:
        return None
    world = min(worlds, key=lambda key: worlds[key])
    return AgentWorldValues(
        worlds=worlds,
        min=min(worlds.values()),
        max=max(worlds.values()),
        conservative_world=world,
        conservative=worlds[world],
    )


def behind_root_mm(x_m: float, root_x: float | None) -> float | None:
    return None if root_x is None else (x_m - root_x) * 1000.0


def root_leading_edge_x(document: dict[str, Any]) -> float | None:
    """x of the main wing's root leading edge (first section) in the document, m."""
    for wing in (document.get("wings") or {}).values():
        if wing.get("surface_type") == "main_wing" and wing.get("x_secs"):
            return float(wing["x_secs"][0]["xyz_le"][0])
    return None


# --- the current centre of gravity ---------------------------------------------------------------


def current_cg_points(
    values: dict[str, float], balance: AgentBalance, document: dict[str, Any]
) -> tuple[str, list[tuple[str, float]], str]:
    """Which CG the margin is given for: origin, (label, x) per point, and a sentence."""
    if CG_INPUT in values:
        return CALLER, [(CALLER, values[CG_INPUT])], (f"The CG passed in values ({CG_INPUT}).")
    if balance.complete and balance.cg_m is not None:
        return (
            BALANCE,
            [(BALANCE, balance.cg_m[0])],
            ("The CG of the placed masses: balance is complete."),
        )
    target = (document.get("design_requirements") or {}).get(CG_TARGET)
    if target is not None:
        source = target.get("source")
        sentence = f"design_requirements.cg_target (source {source}): a target, not a measured CG."
        forward, aft = target["x_forward_m"], target["x_aft_m"]
        if math.isclose(forward, aft, abs_tol=1e-9):
            return CG_TARGET, [(CG_TARGET, forward)], sentence
        return (
            CG_TARGET,
            [("cg_target forward bound", forward), ("cg_target aft bound", aft)],
            sentence,
        )
    return (
        "none",
        [],
        (
            "No CG is known: balance is incomplete and the aircraft has no cg_target. The neutral "
            "points and the CG for each target margin are given."
        ),
    )


def cg_notices(origin: str, balance: AgentBalance) -> list[AgentMessage]:
    notices = []
    if origin in (CG_TARGET, "none") and not balance.complete:
        notices.append(AgentMessage(code="notice:balance_incomplete", message=balance.completeness))
    if origin == CG_TARGET:
        notices.append(
            AgentMessage(
                code="notice:cg_from_target",
                message="The static margin is given at design_requirements.cg_target in place of "
                "a measured CG; pass centre-of-gravity-measured in `values` or complete the "
                "balance for the aircraft's own CG.",
            )
        )
    if origin == "none":
        notices.append(
            AgentMessage(
                code="notice:no_cg",
                message="No CG is known, so no static margin is given at the current CG.",
            )
        )
    return notices


# --- the mission ---------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def reference() -> dict[str, Any]:
    """The generated fleet examples (scripts/build_evaluation_reference.py)."""
    return json.loads(REFERENCE_FILE.read_text(encoding="utf-8"))


def start_value(
    db: Session, mission: MissionClass | None, target: float | None
) -> AgentStartValue | None:
    """The target margin the measures aim at: the caller's, else the mission preset's."""
    preset_id = None if mission is None else PRESET_OF_MISSION.get(mission.value)
    preset_value = None
    if preset_id is not None:
        presets = {p.id: p for p in mission_objective_service.list_mission_presets(db)}
        preset = presets.get(preset_id)
        preset_value = None if preset is None else preset.suggested_estimates.target_static_margin
    if target is not None:
        return AgentStartValue(
            static_margin=target,
            origin=CALLER,
            authority="static_margin_target of this call",
            preset_static_margin=preset_value,
        )
    if mission is None:
        return None
    if preset_value is not None:
        return AgentStartValue(
            static_margin=preset_value,
            origin="mission_preset",
            authority=f"mission preset `{preset_id}` (target_static_margin), the single author "
            "of mission default values (ADR 0022)",
            preset_static_margin=preset_value,
        )
    return AgentStartValue(
        static_margin=None,
        origin="none",
        authority=f"No mission preset carries the mission `{mission.value}`; pass "
        "static_margin_target for a target.",
    )


def _source(entry: sources.StaticMarginSource, margin: float | None) -> AgentSource:
    return AgentSource(
        id=entry.id,
        state=entry.state,
        missions=None if entry.missions is None else [m.value for m in entry.missions],
        values=[
            AgentSourceValue(
                label=label,
                static_margin=value,
                conservative_margin_minus_value=None if margin is None else margin - value,
            )
            for label, value in entry.values
        ],
        text=entry.text,
        url=entry.url,
        kind=entry.kind,
    )


def by_state(
    entries: Sequence[sources.StaticMarginSource], margin: float | None
) -> AgentSourcesByState:
    shaped = [_source(entry, margin) for entry in entries]
    return AgentSourcesByState(
        first_flight=[s for s in shaped if s.state == sources.FIRST_FLIGHT],
        trimmed=[s for s in shaped if s.state == sources.TRIMMED],
        general=[s for s in shaped if s.state == sources.GENERAL],
    )


def _example(raw: dict[str, Any]) -> AgentFleetExample:
    marks = []
    for mark in raw["marks"]:
        margin = world_values(mark["static_margin"])
        if margin is None:
            continue
        marks.append(
            AgentFleetMark(
                name=mark["name"],
                x_m=mark["x_m"],
                condition=mark["condition"],
                source=mark["source"],
                static_margin=margin,
            )
        )
    mission = raw["mission"]
    return AgentFleetExample(
        member=raw["member"],
        class_basis=mission["class_basis"],
        wording=mission["wording"],
        where=mission["where"],
        mean_aerodynamic_chord_m=raw["mean_aerodynamic_chord_m"],
        neutral_point_m=raw["neutral_point_m"],
        marks=marks,
    )


def fleet_examples(mission: MissionClass) -> tuple[list[AgentFleetExample], str]:
    examples = [_example(raw) for raw in reference()["examples"].get(mission.value, [])]
    if not examples:
        return examples, (
            f"No flown plan model of the mission `{mission.value}` with a designer's CG mark is in "
            "the reference fleet: no example."
        )
    return examples, (
        f"{len(examples)} flown plan model(s) of the mission `{mission.value}` with the "
        "designer's CG mark(s), each mark's static margin per neutral-point world. Examples, not "
        "a range."
    )


def mission_position(
    mission: MissionClass, start: AgentStartValue, margin: float | None
) -> AgentMissionPosition:
    specific = sources.specific_sources(mission)
    examples, statement = fleet_examples(mission)
    return AgentMissionPosition(
        mission=mission.value,
        start_value=start,
        sources=by_state(specific, margin),
        general_sources=by_state(sources.general_sources(), margin),
        no_source_statement=None
        if specific
        else f"No source names the mission `{mission.value}`: there is no band for it; only the "
        "general sources apply.",
        fleet_examples=examples,
        fleet_statement=statement,
        data_sources=reference()["sources"],
    )


# --- measures ------------------------------------------------------------------------------------


def measure_targets(
    mission: MissionClass | None, start: AgentStartValue | None
) -> list[tuple[str, float, list[str]]]:
    """The margins to give a CG for: the start value, then the first-flight values by value."""
    targets: list[tuple[str, float, list[str]]] = []
    if start is not None and start.static_margin is not None:
        targets.append(("target", start.static_margin, [start.origin]))
    if mission is None:
        return targets
    first: dict[float, list[str]] = {}
    for entry in sources.specific_sources(mission) + sources.general_sources():
        if entry.state == sources.FIRST_FLIGHT:
            for _label, value in entry.values:
                first.setdefault(value, []).append(entry.id)
    targets += [(sources.FIRST_FLIGHT, value, ids) for value, ids in sorted(first.items())]
    return targets


def _balance_delivery(
    origin: str,
    document: dict[str, Any],
    x_target: float | None,
    stroke: Sequence[float] | None,
    ballast_x: float | None,
) -> tuple[Any, str | None]:
    if x_target is None:
        return None, "No CG for this margin was computed."
    if origin != BALANCE:
        return None, (
            "What the battery can deliver is given only when the current CG is the complete "
            "balance of the placed masses."
        )
    return balance_service.battery_delivery(document, x_target, stroke, ballast_x), None


# --- the query -----------------------------------------------------------------------------------


class _Context:
    """What one evaluation call carries between its steps."""

    def __init__(
        self,
        db: Session,
        aircraft_id: str,
        values: dict[str, float],
        document: dict[str, Any],
    ) -> None:
        self.db = db
        self.aircraft_id = aircraft_id
        self.values = values
        self.document = document
        self.root_x = root_leading_edge_x(document)
        self.notices: list[AgentMessage] = []
        self.warnings: list[AgentMessage] = []

    async def compute(self, slugs: list[str], extra: dict[str, float]) -> list[AgentQuantityResult]:
        answer = await agent_interface_service.compute(
            self.db, self.aircraft_id, slugs, {**self.values, **extra}
        )
        self.warnings += answer.warnings
        for result in answer.quantities:
            self.notices += result.warnings
        return answer.quantities

    def mm(self, values: AgentWorldValues | None) -> AgentWorldValues | None:
        if values is None or self.root_x is None:
            return None
        return world_values({k: (x - self.root_x) * 1000.0 for k, x in values.worlds.items()})


async def _cg_point(context: _Context, label: str, x_m: float) -> AgentCgPoint:
    (result,) = await context.compute([MARGIN], {CG_INPUT: x_m})
    return AgentCgPoint(
        label=label,
        x_m=x_m,
        behind_root_le_mm=behind_root_mm(x_m, context.root_x),
        static_margin=world_values(worlds_of(result)),
        error=result.error,
    )


async def _measure(
    context: _Context,
    target: tuple[str, float, list[str]],
    points: list[AgentCgPoint],
    origin: str,
    balance_inputs: tuple[Sequence[float] | None, float | None],
) -> AgentMeasure:
    state, margin, origins = target
    (result,) = await context.compute([DESIGN_CG], {TARGET_INPUT: margin})
    cg = world_values(worlds_of(result))
    x_target = None if cg is None else cg.conservative
    delivery, note = _balance_delivery(origin, context.document, x_target, *balance_inputs)
    return AgentMeasure(
        state=state,  # type: ignore[arg-type]
        static_margin=margin,
        origins=origins,
        origin=origins[0],
        cg_m=cg,
        behind_root_le_mm=context.mm(cg),
        shifts=[]
        if x_target is None
        else [
            AgentCgShift(from_label=p.label, shift_mm=(x_target - p.x_m) * 1000.0) for p in points
        ],
        balance=delivery,
        balance_note=note,
        error=result.error,
    )


def _distinct(messages: list[AgentMessage]) -> list[AgentMessage]:
    seen: dict[tuple[str, str], AgentMessage] = {}
    for message in messages:
        seen.setdefault((message.code, message.message), message)
    return list(seen.values())


def _power_notice() -> AgentMessage:
    return AgentMessage(
        code="notice:power_effects_not_in_worlds",
        message="No neutral-point world contains the effect of the propeller: power on moves the "
        f"neutral point a few % MAC forward of power off ({sources.POWER_EFFECTS_SOURCE}).",
    )


def _single_margin(points: list[AgentCgPoint]) -> float | None:
    if len(points) == 1 and points[0].static_margin is not None:
        return points[0].static_margin.conservative
    return None


DYNAMIC_SOURCE = "supplied by the caller; not computed by da3Dalus"


def check_dynamic_state(figures: DynamicFigures, state_sha256: str) -> None:
    """Refuse dynamic figures that do not belong to the aircraft's current state.

    Raises:
        AgentInterfaceError: When the set's hash is missing or differs from the aircraft's.
    """
    if figures.geometry_sha256 != state_sha256:
        raise AgentInterfaceError(
            f"The dynamic figures were computed for geometry_sha256 `{figures.geometry_sha256}`, "
            f"but the aircraft's current state is `{state_sha256}`. They are refused, not shown "
            "as stale: recompute them on the document from get_geometry and pass its "
            "`state.geometry_sha256` (an opaque value, copy it unchanged)."
        )


def dynamic_block(
    figures: DynamicFigures,
    state_sha256: str,
    mission: MissionClass | None = None,
    geometry: dynamic_fleet_comparison.DesignGeometry | None = None,
) -> AgentDynamic:
    """The caller's dynamic figures with labels, refused unless they belong to this state.

    Three damping ratios also get a position against a published bound (gh-1594); the figures of
    the comparison table also get their place among the flown plan models (gh-1597).

    Args:
        figures: The caller's figures.
        state_sha256: The aircraft's current ``geometry_sha256``.
        mission: The chosen mission, if any.
        geometry: The design's span, chord and area from the kernel; without it no fleet
            comparison is made and the reason says so.

    Raises:
        AgentInterfaceError: When the set's hash is missing or differs from the aircraft's.
    """
    check_dynamic_state(figures, state_sha256)
    data = dynamic_fleet_comparison.reference()
    design = geometry or dynamic_fleet_comparison.DesignGeometry(None, None, None)
    return AgentDynamic(
        source=DYNAMIC_SOURCE,
        geometry_sha256=state_sha256,
        figures=[_labelled(f, figures.figures, mission, data, design) for f in figures.figures],
        fleet_source=dynamic_fleet_comparison.source_of(data),
    )


def _labelled(
    figure: DynamicFigure,
    figures: Sequence[DynamicFigure],
    mission: MissionClass | None,
    data: dict[str, Any],
    design: dynamic_fleet_comparison.DesignGeometry,
) -> LabelledDynamicFigure:
    comparisons, reason = dynamic_fleet_comparison.compare(data, figure, design)
    return LabelledDynamicFigure(
        **figure.model_dump(),
        label=_label(figure),
        position=_position(figure, mission),
        frequency_position=frequency_position(figure, figures, mission, design),
        fleet=comparisons,
        fleet_reason=reason,
    )


def _position(figure: DynamicFigure, mission: MissionClass | None) -> DampingPosition | None:
    """The figure against its published bound, or ``None`` when it has none (gh-1594)."""
    bound = DAMPING_BOUNDS.get(figure.name)
    if bound is None:
        return None
    category = None if mission is None else ASSUMED_CATEGORY.get(mission)
    shown = [category] if category else list(CATEGORIES)
    if mission is None:
        statement = "no position: no mission given"
    elif category is None:
        statement = (
            f"no position: no flight-phase category is assumed for mission `{mission.value}`"
        )
    elif figure.confidence == "not_confirmed":
        statement = "no position: not confirmed"
    else:
        statement = _relative(figure.value, bound.limits[category])
    return DampingPosition(
        bounds=[
            DampingBoundShown(category=c, lower=bound.limits[c][0], upper=bound.limits[c][1])
            for c in shown
        ],
        source=bound.source,
        assumed_category=category,
        category_basis=CATEGORY_BASIS,
        statement=statement,
    )


SHORT_PERIOD_FREQUENCY = "short_period_frequency"
STATIC_N_PER_ALPHA_UNIT = "g/rad"
# Two figures belong to the same state when speed and mass agree within this relative tolerance;
# the simulation writes both from one scenario, so only float round-off is allowed (no other
# comparison of conditions exists in the code, gh-1613).
STATE_RELATIVE_TOLERANCE = 1e-6


def _no_frequency_position(reason: str) -> FrequencyPosition:
    return FrequencyPosition(
        value=None,
        n_per_alpha_g_per_rad=None,
        scale_n=None,
        bounds=[],
        inputs=None,
        source=FOSTER_SOURCE,
        assumed_category=None,
        category_basis=CATEGORY_BASIS,
        assumptions=list(FREQUENCY_ASSUMPTIONS),
        caveat=FREQUENCY_CAVEAT,
        statement=f"no position: {reason}",
    )


def _frequency_refusal(
    figure: DynamicFigure,
    mission: MissionClass | None,
    design: dynamic_fleet_comparison.DesignGeometry,
) -> str | None:
    """Why the frequency has no position, or ``None``."""
    if mission is None:
        return "no mission given"
    if ASSUMED_CATEGORY.get(mission) != FREQUENCY_CATEGORY:
        return (
            f"mission `{mission.value}` is not taken as Category {FREQUENCY_CATEGORY}; Foster "
            f"(2004) examined Category {FREQUENCY_CATEGORY} only"
        )
    if figure.confidence == "not_confirmed":
        return "not confirmed"
    if figure.unit != "rad/s":
        return f"unit `{figure.unit}` instead of `rad/s`"
    for name in ("speed_m_s", "mass_kg"):
        if getattr(figure.conditions, name) is None:
            return f"the figure has no {name} in its conditions"
    if design.span_m is None:
        return design.reasons.get(dynamic_fleet_comparison.SPAN, "wing-span unavailable")
    return None


def _same_state(a: DynamicFigure, b: DynamicFigure) -> bool:
    """Whether two figures' speed and mass agree within ``STATE_RELATIVE_TOLERANCE``."""
    for name in ("speed_m_s", "mass_kg"):
        x, y = getattr(a.conditions, name), getattr(b.conditions, name)
        if x is None or y is None or not math.isclose(x, y, rel_tol=STATE_RELATIVE_TOLERANCE):
            return False
    return True


def _static_n_per_alpha(
    frequency: DynamicFigure, figures: Sequence[DynamicFigure]
) -> tuple[float | None, str | None]:
    """n/alpha of the frequency's own figure set, or the reason there is none."""
    found = next((f for f in figures if f.name == STATIC_N_PER_ALPHA), None)
    if found is None:
        return None, "the figure set carries no static n/alpha"
    name = f"`{STATIC_N_PER_ALPHA}`"
    if found.confidence == "not_confirmed":
        return None, f"{name} is not confirmed"
    if found.unit != STATIC_N_PER_ALPHA_UNIT:
        return None, f"{name} has unit `{found.unit}` instead of `{STATIC_N_PER_ALPHA_UNIT}`"
    if not _same_state(frequency, found):
        return None, f"{name} and the frequency belong to different states (speed or mass differ)"
    if found.value <= 0 or not math.isfinite(found.value):
        return None, f"{name} is not a positive number"
    return found.value, None


def frequency_position(
    figure: DynamicFigure,
    figures: Sequence[DynamicFigure],
    mission: MissionClass | None,
    design: dynamic_fleet_comparison.DesignGeometry,
) -> FrequencyPosition | None:
    """omega^2 / (n/alpha) against the span-scaled lower bounds, or ``None`` for another figure.

    n/alpha is the simulation's static value from the same figure set (``STATIC_N_PER_ALPHA``), at
    the frequency's own speed and mass; no lift-curve slope is taken from the kernel (gh-1613).
    The kernel supplies the span only.
    """
    if figure.name != SHORT_PERIOD_FREQUENCY:
        return None
    refusal = _frequency_refusal(figure, mission, design)
    if refusal is not None:
        return _no_frequency_position(refusal)
    n_per_alpha, refusal = _static_n_per_alpha(figure, figures)
    if refusal is not None or n_per_alpha is None:
        return _no_frequency_position(refusal or "no static n/alpha")
    speed, mass, span = figure.conditions.speed_m_s, figure.conditions.mass_kg, design.span_m
    assert speed is not None and mass is not None and span is not None  # refused above
    scale = REFERENCE_SPAN_M / span
    value = figure.value**2 / n_per_alpha
    level_1, level_2 = LEVEL_1_LOWER * scale, LEVEL_2_LOWER * scale
    if value >= level_1:
        verdict = "meets the span-scaled Level 1 minimum"
    elif value >= level_2:
        verdict = "below the span-scaled Level 1 minimum"
    else:
        verdict = "below the span-scaled Level 2 minimum"
    return FrequencyPosition(
        value=value,
        n_per_alpha_g_per_rad=n_per_alpha,
        scale_n=scale,
        bounds=[
            FrequencyBoundShown(level=1, unscaled_lower=LEVEL_1_LOWER, lower=level_1),
            FrequencyBoundShown(level=2, unscaled_lower=LEVEL_2_LOWER, lower=level_2),
        ],
        inputs=FrequencyInputs(
            speed_m_s=speed,
            mass_kg=mass,
            span_m=span,
            n_per_alpha_figure=STATIC_N_PER_ALPHA,
        ),
        source=FOSTER_SOURCE,
        assumed_category=FREQUENCY_CATEGORY,  # type: ignore[arg-type]
        category_basis=CATEGORY_BASIS,
        assumptions=list(FREQUENCY_ASSUMPTIONS),
        caveat=FREQUENCY_CAVEAT,
        statement=f"{verdict} (Foster 2004, phase B, N = 60 m / b)",
    )


def _label(figure: DynamicFigure) -> str:
    """What a figure rests on: estimated inputs, an unconfirmed method, or neither."""
    parts: list[str] = []
    if figure.estimated_inputs:
        parts.append("based on estimated inputs: " + ", ".join(figure.estimated_inputs))
    if figure.confidence == "not_confirmed":
        parts.append("not confirmed")
    return "; ".join(parts) or "value only"


def _relative(value: float, limits: tuple[float | None, float | None]) -> str:
    """Where a value stands against a bound: a minimum is met or not, a band has three sides."""
    lower, upper = limits
    if upper is None:
        met = lower is None or value >= lower
        return f"{'meets' if met else 'below'} {MINIMUM_NAME}"
    if lower is not None and value < lower:
        return f"below {BAND_NAME}"
    return f"{'above' if value > upper else 'within'} {BAND_NAME}"


async def _design_geometry(
    context: _Context, mac: AgentQuantityResult
) -> dynamic_fleet_comparison.DesignGeometry:
    """Span and reference area from the kernel; the chord is the one already computed."""
    slugs = [dynamic_fleet_comparison.SPAN, dynamic_fleet_comparison.AREA]
    found = await context.compute(slugs, {})
    return dynamic_fleet_comparison.design_geometry({r.slug: r for r in (*found, mac)})


async def _class_values(
    context: _Context, entry: MissionClassEntry, given: dict[str, float]
) -> tuple[dict[str, class_rules.QuantityValue], dict[str, str], dict[str, str]]:
    """The quantities a class's limits name: values in canon units, why one is missing, where the mass came from.

    Only the quantities of the canon-checkable limits are requested. The mass is an input of the
    canon, not a computed quantity: the request's `aircraft-mass`, else the aircraft's stored mass.
    """
    slugs = list(
        dict.fromkeys(
            limit.quantity
            for limit in entry.limits
            if limit.checkable is Checkable.CANON and limit.stated and limit.quantity is not None
        )
    )
    values: dict[str, class_rules.QuantityValue] = {}
    missing: dict[str, str] = {}
    origin: dict[str, str] = {}
    computed = [slug for slug in slugs if slug != canon_aeroplane_input.MASS_SLUG]
    for result in await context.compute(computed, {}) if computed else []:
        worlds = worlds_of(result)
        if worlds and result.unit is not None:
            values[result.slug] = class_rules.QuantityValue(
                low=min(worlds.values()), high=max(worlds.values()), unit=result.unit
            )
            origin[result.slug] = "computed from the stored geometry by the calculation core"
        else:
            missing[result.slug] = (
                result.error.message if result.error is not None else "the quantity has no value"
            )
    if canon_aeroplane_input.MASS_SLUG in slugs:
        _add_mass(context, given, values, missing, origin)
    return values, missing, origin


def _add_mass(
    context: _Context,
    given: dict[str, float],
    values: dict[str, class_rules.QuantityValue],
    missing: dict[str, str],
    origin: dict[str, str],
) -> None:
    """The mass for a class limit: the request's value, else the stored mass, else a reason."""
    slug = canon_aeroplane_input.MASS_SLUG
    if slug in given:
        mass, said = given[slug], "the value passed in this request's `values` (aircraft-mass)"
    else:
        mass = agent_interface_service.stored_mass_kg(context.db, context.aircraft_id)
        said = (
            "the aircraft's stored mass (the `mass` design assumption, which put_geometry sets "
            "from the document's `total_mass_kg`)"
        )
    if mass is None:
        missing[slug] = (
            "no aircraft-mass: the request gave none and the aircraft has no stored mass; pass "
            "it in `values` or set total_mass_kg"
        )
        return
    values[slug] = class_rules.QuantityValue(low=mass, high=mass, unit="kg")
    origin[slug] = said


async def _class_rules_block(
    context: _Context, entry: MissionClassEntry, given: dict[str, float]
) -> AgentClassRules:
    """The limits of a competition class compared with the design, as published."""
    table: MissionClassTable = shipped_mission_classes()
    document = table.documents[entry.document] if entry.document is not None else None
    if document is None or entry.status is ClassStatus.NONE:
        raise AgentInterfaceError(f"`{entry.id}` is not a competition class with a rule book.")
    values, missing, origin = await _class_values(context, entry, given)
    return AgentClassRules(
        class_id=entry.id,
        name=entry.name,
        kind=entry.kind.value,
        status=entry.status.value,  # type: ignore[arg-type]
        document=AgentClassDocument(
            title=document.title, edition=document.edition, effective=document.effective.isoformat()
        ),
        rules=list(class_rules.check_class(entry, document, values, missing)),
        value_origin=origin,
        statement=NO_JUDGEMENT,
    )


def _position_statement(
    chosen: MissionClass | None, mission_class: MissionClassEntry | None
) -> str:
    """The position statement of a call without a family: a class without one, or no mission."""
    if chosen is None and mission_class is not None:
        return (
            f"Class `{mission_class.id}` has no mission family, so no start value, published "
            f"static margins or fleet examples apply; the class limits are compared below. "
            f"{NO_JUDGEMENT}"
        )
    return _NO_MISSION


async def evaluate(
    db: Session,
    aircraft_id: str,
    mission: str | None = None,
    static_margin_target: float | None = None,
    values: dict[str, float] | None = None,
    battery_stroke_m: Sequence[float] | None = None,
    ballast_x_m: float | None = None,
    dynamic_figures: DynamicFigures | None = None,
) -> AgentEvaluation:
    """The static margin of a stored aircraft per neutral-point world, for a mission (read-only).

    Raises:
        AgentInterfaceError: For an unknown aircraft or mission, a non-finite target, a target in
            ``values``, or an invalid battery stroke or ballast position, or
            dynamic figures whose geometry_sha256 is not the aircraft's current one.
    """
    chosen_mission = checked_mission(mission)
    chosen = chosen_mission.family
    target = checked_target(static_margin_target)
    given = checked_values(values)
    document, state = agent_interface_service.geometry_state(db, aircraft_id)
    if dynamic_figures is not None:
        check_dynamic_state(dynamic_figures, state.geometry_sha256)
    balance = await balance_service.balance(db, aircraft_id, battery_stroke_m, ballast_x_m)
    context = _Context(db, aircraft_id, given, document)
    neutral_point, mac, weathercock = await context.compute(
        [NEUTRAL_POINT, MAC, directional_stability.QUANTITY], {}
    )
    dynamic = (
        None
        if dynamic_figures is None
        else dynamic_block(
            dynamic_figures,
            state.geometry_sha256,
            chosen,
            await _design_geometry(context, mac),
        )
    )
    np_values = world_values(worlds_of(neutral_point))
    origin, located, statement = current_cg_points(given, balance, document)
    points = [await _cg_point(context, label, x) for label, x in located]
    start = start_value(db, chosen, target)
    if chosen is not None and start is not None and start.origin == "none":
        context.notices.append(
            AgentMessage(code="notice:no_mission_preset", message=start.authority)
        )
    measures = [
        await _measure(context, t, points, origin, (battery_stroke_m, ballast_x_m))
        for t in measure_targets(chosen, start)
    ]
    mission_class = chosen_mission.mission_class
    no_family = mission_class is not None and chosen is None
    if mission_class is not None and no_family:
        context.notices.append(
            AgentMessage(
                code="notice:class_without_family",
                message=f"class {mission_class.id} has no mission family; statistical bands and "
                "mission-specific sources are not applied.",
            )
        )
    class_block = (
        None
        if chosen_mission.mission_class is None
        else await _class_rules_block(context, chosen_mission.mission_class, given)
    )
    return AgentEvaluation(
        aircraft_id=aircraft_id,
        state=state,
        mission=None if chosen is None else chosen.value,
        mission_class_id=None
        if chosen_mission.mission_class is None
        else chosen_mission.mission_class.id,
        class_rules=class_block,
        position_statement=_position_statement(chosen, mission_class)
        if chosen is None
        else f"Static margin for the mission `{chosen.value}`: its start value, the published "
        "values and the fleet examples of this mission are shown next to the computed values. "
        f"{NO_JUDGEMENT}",
        neutral_point=neutral_point,
        mean_aerodynamic_chord=mac,
        conservative_world=None if np_values is None else np_values.conservative_world,
        root_leading_edge_x_m=context.root_x,
        current_cg=AgentCurrentCg(origin=origin, statement=statement, points=points),  # type: ignore[arg-type]
        mission_position=None
        if chosen is None or start is None
        else mission_position(chosen, start, _single_margin(points)),
        measures=measures,
        flight_testing=AgentFlightTesting(
            text=sources.FLIGHT_TESTING_TEXT,
            source=sources.FLIGHT_TESTING_SOURCE,
            url=sources.FLIGHT_TESTING_URL,
        ),
        notices=_distinct(context.notices + cg_notices(origin, balance) + [_power_notice()]),
        warnings=_distinct(context.warnings),
        dynamic=dynamic,
        directional=directional_stability.directional_block(
            weathercock, world_values(worlds_of(weathercock)), reference()
        ),
    )

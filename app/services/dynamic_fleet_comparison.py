"""Where a design's dynamic figure stands among the flown plan models (gh-1597).

The fleet is the Simulations-Agent's key figures of 36 flown plan models, frozen in
``app/data/dynamic_fleet_reference.json`` (built by ``scripts/build_dynamic_fleet_reference.py``).
Each figure of the table below is normalised with the model's own speed, span or chord so that
models of different size are comparable. The normalisation per motion was **chosen empirically
on these 36 records**; it is not a theory. A figure outside the table has no comparison: the
spread across the fleet is too wide for any normalisation tried.

This module computes no aerodynamic number of its own (ADR 0022): the figures are the caller's,
the geometry of the design comes from the kernel, the fleet values are data. It states a position
among models; it contains no bound and no verdict.
"""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.schemas.agent_evaluation import (
    DynamicFigure,
    FleetComparison,
    FleetNeighbour,
    FleetSource,
)
from app.schemas.agent_interface import AgentQuantityResult

REFERENCE_FILE = Path(__file__).resolve().parents[1] / "data" / "dynamic_fleet_reference.json"

# Standard gravity (ISO 80000-3) in m/s^2.
G = 9.80665
# Air density of the simulation's scenarios, as stated by the Simulations-Agent (kg/m^3).
RHO = 1.225
# Lift coefficient of every fleet record, C_L = 2 m g / (rho S V^2): the simulation flies each model
# at 1.5 V_S with V_S set from C_L,max = 1.1, so C_L = 1.1 / 1.5^2 (szymansk/da3Dalus_simulation#2).
FLEET_CL = 0.49
# A design figure whose C_L differs from the fleet's by more than this fraction is flagged
# (the agreed tolerance on szymansk/da3Dalus_simulation#2).
CL_TOLERANCE = 0.05
# How many nearest models are named.
NEAREST = 3

SPEED, SPAN, MAC = "speed", "wing-span", "mean-aerodynamic-chord"
AREA = "wing-reference-area"
NORMALISATION_CAVEAT = (
    "The normalisation of each figure was chosen empirically on these records; it is not a theory."
)
SPEED_RULE = (
    "Every fleet record is computed at 1.5 V_S, where the simulation sets V_S from C_L,max = 1.1 for "
    "every model instead of computing it; all records are therefore at C_L 0.49."
)
FLARE_NOTE = "computed by the simulation at 1.1 V_S, not at C_L 0.49; compared as supplied"


@dataclass(frozen=True)
class Rule:
    """One normalisation of a figure: its label, unit, the inputs it needs and the formula."""

    shown_as: str
    unit: str
    needs: tuple[str, ...]
    formula: Callable[[float, float, float, float], float]

    def missing(self, speed: float | None, span: float | None, mac: float | None) -> list[str]:
        """The inputs this rule needs that are not available."""
        given = {SPEED: speed, SPAN: span, MAC: mac}
        return [name for name in self.needs if given[name] is None]

    def apply(
        self, value: float, speed: float | None, span: float | None, mac: float | None
    ) -> float | None:
        """The normalised value, or ``None`` when an input it needs is missing."""
        if self.missing(speed, span, mac):
            return None
        return self.formula(value, speed or 0.0, span or 0.0, mac or 0.0)


def _plain(unit: str, label: str = "as supplied") -> Rule:
    return Rule(label, unit, (), lambda v, speed, span, mac: v)


FIGURE_RULES: dict[str, tuple[Rule, ...]] = {
    "phugoid_damping_ratio": (_plain("1"),),
    "short_period_damping_ratio": (_plain("1"),),
    "dutch_roll_damping_ratio": (_plain("1"),),
    "flare_elevator_reserve": (_plain("1"),),
    "dutch_roll_period": (
        Rule("T / sqrt(b/g)", "s", (SPAN,), lambda v, speed, span, mac: v / math.sqrt(span / G)),
    ),
    "phugoid_period": (
        Rule("T / (V/g)", "s", (SPEED,), lambda v, speed, span, mac: v * G / speed),
    ),
    "roll_time_constant": (
        Rule("tau / (V/g)", "s", (SPEED,), lambda v, speed, span, mac: v * G / speed),
    ),
    "short_period_frequency": (
        Rule(
            "omega * sqrt(MAC/g)",
            "rad/s",
            (MAC,),
            lambda v, speed, span, mac: v * math.sqrt(mac / G),
        ),
    ),
    "dive_recovery_height_loss": (
        Rule("dh / (V^2/g)", "m", (SPEED,), lambda v, speed, span, mac: v * G / speed**2),
    ),
    "time_to_60_deg_bank": (_plain("s", "raw"),),
    "gust_yaw_rate_scatter": (_plain("deg/s", "raw"),),
    "steady_roll_rate": (
        _plain("deg/s", "raw"),
        Rule(
            "p*b/(2V)",
            "deg/s",
            (SPEED, SPAN),
            lambda v, speed, span, mac: math.radians(v) * span / (2.0 * speed),
        ),
    ),
}

NO_COMPARISON = "no fleet comparison: "


def rules_of(figure_name: str) -> tuple[Rule, ...]:
    """The normalisations of a figure; empty for a figure outside the table."""
    return FIGURE_RULES.get(figure_name, ())


def lift_coefficient(mass_kg: float, area_m2: float, speed_m_s: float) -> float:
    """C_L = 2 m g / (rho S V^2) of a figure's conditions."""
    return 2.0 * mass_kg * G / (RHO * area_m2 * speed_m_s**2)


@dataclass(frozen=True)
class DesignGeometry:
    """Span, chord and area of the design from the kernel; ``reasons`` says why one is missing."""

    span_m: float | None
    mac_m: float | None
    area_m2: float | None
    reasons: dict[str, str] = field(default_factory=dict)


def design_geometry(results: dict[str, AgentQuantityResult]) -> DesignGeometry:
    """The design's geometry from kernel answers keyed by slug; a failure keeps its reason."""
    values: dict[str, float | None] = {}
    reasons: dict[str, str] = {}
    for slug in (SPAN, MAC, AREA):
        result = results.get(slug)
        if result is not None and result.status == "ok" and result.value is not None:
            values[slug] = result.value
            continue
        values[slug] = None
        detail = "not computed" if result is None else result.status
        if result is not None and result.error is not None:
            detail = f"{result.status} ({result.error.message})"
        reasons[slug] = f"{slug}: {detail}"
    return DesignGeometry(values[SPAN], values[MAC], values[AREA], reasons)


@lru_cache(maxsize=1)
def reference() -> dict[str, Any]:
    """The generated fleet data (scripts/build_dynamic_fleet_reference.py)."""
    return json.loads(REFERENCE_FILE.read_text(encoding="utf-8"))


def source_of(data: dict[str, Any]) -> FleetSource:
    """The source and the two caveats; the inertia count is read from the data."""
    models = data["models"]
    estimated = sum("inertia" in m["estimated_inputs"] for m in models)
    return FleetSource(
        repository=data["source"]["repository"],
        commit=data["source"]["commit"],
        core_version=data["source"]["core_version"],
        model_count=len(models),
        normalisation_caveat=NORMALISATION_CAVEAT,
        speed_rule=SPEED_RULE,
        inertia_caveat=(
            f"{estimated} of {len(models)} inertias come from one estimating rule, so the narrow "
            "spread of roll time, short period and dutch roll may come from the rule."
        ),
    )


def _fleet_values(data: dict[str, Any], name: str, rule: Rule) -> list[tuple[str, float, Any]]:
    """(model, normalised value, mission class) of the confirmed models the rule can handle."""
    found = []
    for model in data["models"]:
        entry = model["figures"].get(name)
        if entry is None or entry["confidence"] != "ok":
            continue
        value = rule.apply(
            entry["value"], entry["speed_m_s"], model["span_m"], model["mean_chord_m"]
        )
        if value is not None:
            found.append((model["name"], value, model["mission_class"]))
    return found


def _comparison(rule: Rule, value: float, fleet: list[tuple[str, float, Any]]) -> FleetComparison:
    values = [v for _, v, _ in fleet]
    nearest = sorted(fleet, key=lambda item: (abs(item[1] - value), item[0]))[:NEAREST]
    return FleetComparison(
        shown_as=rule.shown_as,
        value=value,
        median=statistics.median(values),
        minimum=min(values),
        maximum=max(values),
        count=len(values),
        nearest=[FleetNeighbour(name=n, value=v, mission_class=c) for n, v, c in nearest],
    )


def _notes(figure: DynamicFigure, design: DesignGeometry) -> list[str]:
    """Comparability notes: the flare reserve's condition, or a C_L off the fleet's."""
    if figure.name == "flare_elevator_reserve":
        return [FLARE_NOTE]
    conditions = figure.conditions
    if design.area_m2 is None:
        return [f"C_L not checked: {design.reasons.get(AREA, AREA + ' unavailable')}"]
    if conditions.speed_m_s is None or conditions.mass_kg is None:
        return ["C_L not checked: the figure has no speed or mass in its conditions"]
    cl = lift_coefficient(conditions.mass_kg, design.area_m2, conditions.speed_m_s)
    if abs(cl - FLEET_CL) > CL_TOLERANCE * FLEET_CL:
        return [f"not directly comparable: C_L {cl:.2f} instead of {FLEET_CL}"]
    return []


def _refusal(figure: DynamicFigure, rules: tuple[Rule, ...], design: DesignGeometry) -> str | None:
    """Why the figure cannot be compared, or ``None``."""
    if figure.confidence == "not_confirmed":
        return "the figure is not confirmed"
    wrong = next((r.unit for r in rules if r.unit != figure.unit), None)
    if wrong is not None:
        return f"unit `{figure.unit}` instead of `{wrong}`"
    speed = figure.conditions.speed_m_s
    missing = [m for r in rules for m in r.missing(speed, design.span_m, design.mac_m)]
    if SPEED in missing:
        return "the figure has no speed (conditions.speed_m_s)"
    if missing:
        return design.reasons.get(missing[0], f"{missing[0]} unavailable")
    return None


def compare(
    data: dict[str, Any], figure: DynamicFigure, design: DesignGeometry
) -> tuple[list[FleetComparison], str | None]:
    """The comparisons of one figure with the fleet, or the reason there is none.

    A figure outside the table gives ``([], None)``; a figure of the table that cannot be compared
    gives ``([], "no fleet comparison: ...")``. Nothing is substituted for a missing input.

    Args:
        data: The fleet reference (``reference()`` or a synthetic one).
        figure: The design's figure.
        design: The design's span, chord and area from the kernel.

    Returns:
        The comparisons (one per normalisation) and the reason when there are none.
    """
    rules = rules_of(figure.name)
    if not rules:
        return [], None
    refusal = _refusal(figure, rules, design)
    if refusal is not None:
        return [], NO_COMPARISON + refusal
    speed = figure.conditions.speed_m_s
    notes = _notes(figure, design)
    comparisons = []
    for rule in rules:
        fleet = _fleet_values(data, figure.name, rule)
        value = rule.apply(figure.value, speed, design.span_m, design.mac_m)
        if not fleet or value is None:
            return [], NO_COMPARISON + "no fleet record of this figure is confirmed"
        comparisons.append(_comparison(rule, value, fleet).model_copy(update={"notes": notes}))
    return comparisons, None

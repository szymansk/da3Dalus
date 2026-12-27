"""Response schemas of the ``evaluate`` tool of the agent interface (gh-1565): static margin / CG.

Static margins are fractions of the main wing's mean aerodynamic chord (0.10 = 10 % MAC), lengths
are metres in the aeroplane frame (x aft) unless the field name says mm. No field is a verdict.
"""

from __future__ import annotations

from typing import Literal

from aero_kernel.evaluation.class_rules import ClassRuleResult
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agent_interface import (
    AgentBatteryShift,
    AgentMessage,
    AgentQuantityResult,
    AgentState,
)


class AgentWorldValues(BaseModel):
    """One quantity per neutral-point world, its interval and its value in the conservative world."""

    worlds: dict[str, float] = Field(
        description="Value per neutral-point world, keyed as compute keys an interval "
        "(neutral-point=<world>); the key `single` when the quantity has one value only."
    )
    min: float
    max: float
    conservative_world: str = Field(
        description="The world with the most forward neutral point (smallest x)."
    )
    conservative: float = Field(description="The value in the conservative world.")


class AgentCgPoint(BaseModel):
    """A centre of gravity the static margin is given for."""

    label: str = Field(description="Which CG this is, e.g. `balance` or `cg_target forward bound`.")
    x_m: float
    behind_root_le_mm: float | None = Field(
        description="mm behind the main wing's root leading edge (first section, y = 0); null "
        "without a main wing."
    )
    static_margin: AgentWorldValues | None = Field(
        description="Canon quantity static-margin-measured at this CG; null with `error`."
    )
    error: AgentMessage | None = None


class AgentCurrentCg(BaseModel):
    """The centre of gravity of the aircraft as far as it is known, and where it comes from."""

    origin: Literal["caller", "balance", "cg_target", "none"] = Field(
        description="caller: values['centre-of-gravity-measured']; balance: the complete balance "
        "of the placed masses; cg_target: design_requirements.cg_target (a target, not a measured "
        "CG); none: no CG is known."
    )
    statement: str
    points: list[AgentCgPoint]


class AgentSourceValue(BaseModel):
    label: str = Field(description="The source's name for the value, e.g. minimum, start, floor.")
    static_margin: float
    conservative_margin_minus_value: float | None = Field(
        description="Conservative static margin at the current CG minus this value (positive: "
        "the margin is larger); null without a single current CG."
    )


class AgentSource(BaseModel):
    """One published statement about the static margin, with its source."""

    id: str
    state: Literal["first_flight", "trimmed", "general"]
    missions: list[str] | None = Field(description="Missions it names; null: every model.")
    values: list[AgentSourceValue]
    text: str = Field(description="The source and what it says.")
    url: str | None
    kind: str = Field(description="primary note, book, magazine, hobby site or wiki.")


class AgentSourcesByState(BaseModel):
    first_flight: list[AgentSource]
    trimmed: list[AgentSource]
    general: list[AgentSource]


class AgentStartValue(BaseModel):
    """The target static margin the measures aim at, and who sets it."""

    static_margin: float | None = Field(description="Null when no authority gives one.")
    origin: Literal["mission_preset", "caller", "none"]
    authority: str
    preset_static_margin: float | None = Field(
        default=None, description="The mission preset's value, also when the caller overrides it."
    )


class AgentFleetMark(BaseModel):
    name: str = Field(description="The plan's label of the mark, or `plan mark`.")
    x_m: float = Field(description="x in the member's own geometry document.")
    condition: str | None
    source: str
    static_margin: AgentWorldValues


class AgentFleetExample(BaseModel):
    """A flown plan model of the same mission, with the designer's CG marks."""

    member: str
    class_basis: str | None = Field(
        description=(
            "plan: the plan's words; published: outside words; assessed: a reasoned assessment "
            "after research (wording is the reasoning, where names the sources)."
        )
    )
    wording: str | None
    where: str | None
    mean_aerodynamic_chord_m: float
    neutral_point_m: dict[str, float]
    marks: list[AgentFleetMark]


class AgentMissionPosition(BaseModel):
    """What is known for the mission: the start value, the sources and the fleet examples."""

    mission: str
    start_value: AgentStartValue
    sources: AgentSourcesByState = Field(description="The sources that name this mission.")
    general_sources: AgentSourcesByState = Field(description="Sources about every model.")
    no_source_statement: str | None = Field(
        description="Set when no source names this mission: there is no band for it."
    )
    fleet_examples: list[AgentFleetExample]
    fleet_statement: str = Field(description="How many examples there are and what they are.")
    data_sources: dict[str, str] = Field(description="Where the fleet numbers come from.")


class AgentCgShift(BaseModel):
    from_label: str = Field(description="The current CG the shift starts from.")
    shift_mm: float = Field(description="Conservative world; positive aft, negative forward.")


class AgentMeasure(BaseModel):
    """The CG that gives a target static margin, and the shift to it."""

    state: Literal["target", "first_flight"]
    static_margin: float
    origins: list[str] = Field(
        description="caller, mission_preset, or the ids of the sources giving this value."
    )
    origin: str = Field(description="The first of `origins`.")
    cg_m: AgentWorldValues | None = Field(
        description="Canon quantity centre-of-gravity-design per world; null with `error`."
    )
    behind_root_le_mm: AgentWorldValues | None
    shifts: list[AgentCgShift] = Field(description="From each current CG; empty without one.")
    balance: AgentBatteryShift | None = Field(
        description="What the battery (and ballast) can deliver of the conservative shift, from "
        "balance; null with `balance_note`."
    )
    balance_note: str | None = None
    error: AgentMessage | None = None


class AgentFlightTesting(BaseModel):
    text: str
    source: str
    url: str


class DynamicConditions(BaseModel):
    """The conditions a dynamic figure was computed at."""

    model_config = ConfigDict(extra="forbid")

    speed_m_s: float | None = Field(
        default=None, description="Airspeed in m/s; null if not applicable."
    )
    mass_kg: float | None = Field(
        default=None, description="Aircraft mass in kg; null if not stated."
    )
    cg_x_m: float | None = Field(
        default=None, description="x of the centre of gravity in metres (aeroplane frame, x aft)."
    )
    elevator_deflection_deg: float | None = Field(
        default=None,
        description=(
            "Elevator deflection in degrees the figure was computed at (the largest one used for "
            "the full-travel pitch accelerations; trailing edge down positive); null if not "
            "applicable."
        ),
    )


class DynamicSensitivity(BaseModel):
    """The figure's value with the inertia changed by -30 % and +30 %."""

    model_config = ConfigDict(extra="forbid")

    inertia_minus_30_percent: float = Field(description="Value with the inertia reduced by 30 %.")
    inertia_plus_30_percent: float = Field(description="Value with the inertia raised by 30 %.")


class DynamicFigure(BaseModel):
    """One dynamic flight-quality key figure, as supplied by the simulation."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="The figure, e.g. `dutch_roll_period`.")
    value: float
    unit: str
    scenario: str = Field(description="`S1` to `S13`, or `linear` for an eigenmotion.")
    conditions: DynamicConditions
    method: Literal["linear", "flown"]
    estimated_inputs: list[str] = Field(
        default_factory=list,
        description="Inputs that were estimated, not known (e.g. inertia, ixz, missing_mass).",
    )
    sensitivity: DynamicSensitivity | None = None
    confidence: Literal["ok", "not_confirmed"]
    core_version: str = Field(description="Version of the code that computed the figure.")


class DynamicFigures(BaseModel):
    """A set of dynamic figures for exactly one geometry state."""

    model_config = ConfigDict(extra="forbid")

    geometry_sha256: str | None = Field(
        default=None,
        description="The opaque `state.geometry_sha256` of get_geometry / put_geometry that the "
        "figures were computed on; a different or missing hash is refused.",
    )
    aircraft: str | None = Field(default=None, description="Optional name, for the reader only.")
    figures: list[DynamicFigure]


class DampingBoundShown(BaseModel):
    """The published Level 1 bound of a damping ratio for one flight-phase category."""

    category: Literal["A", "B", "C"]
    lower: float | None = Field(description="Lower bound, or null when it is open.")
    upper: float | None = Field(description="Upper bound, or null when it is open.")


class DampingPosition(BaseModel):
    """Where a damping ratio stands relative to a published bound; a statement, not a verdict."""

    bounds: list[DampingBoundShown] = Field(
        description="The bound of the assumed category, or of all categories when none is assumed."
    )
    source: str
    assumed_category: Literal["A", "B", "C"] | None = Field(
        description="The flight-phase category da3Dalus assumes for the mission; an assumption."
    )
    category_basis: str = Field(description="Why that category: stated as an assumption.")
    statement: str = Field(
        description="`within` / `above` / `below the Level 1 band for manned aircraft "
        "(MIL-F-8785C)`; for a bound that is only a minimum `meets` / `below the Level 1 minimum "
        "...`; or `no position: ...` with the reason."
    )


class FrequencyBoundShown(BaseModel):
    """One lower bound of omega^2 / (n/alpha): as published and scaled with the span."""

    level: Literal[1, 2]
    unscaled_lower: float = Field(description="The MIL-F-8785C Category B bound.")
    lower: float = Field(description="The bound times N = 60 m / b of the design.")


class FrequencyInputs(BaseModel):
    """The numbers n/alpha was computed from; each has one producer."""

    speed_m_s: float
    mass_kg: float
    span_m: float
    n_per_alpha_figure: str = Field(
        description="The name of the figure in the same set that n/alpha was taken from."
    )


class FrequencyPosition(BaseModel):
    """Where the short-period frequency stands against span-scaled lower bounds; no verdict."""

    value: float | None = Field(description="omega^2 / (n/alpha), or null with no position.")
    n_per_alpha_g_per_rad: float | None = Field(
        description="The simulation's static n/alpha at the frequency's speed, from the same figure set."
    )
    scale_n: float | None = Field(description="N = 60 m / b of the design.")
    bounds: list[FrequencyBoundShown]
    inputs: FrequencyInputs | None
    source: str
    assumed_category: Literal["B"] | None = Field(
        description="Foster examined Category B only; null where the mission is not Category B."
    )
    category_basis: str
    assumptions: list[str]
    caveat: str
    statement: str = Field(
        description="`meets` / `below the span-scaled Level 1 minimum` / `below the span-scaled "
        "Level 2 minimum (Foster 2004, phase B, N = 60 m / b)`, or `no position: ...`."
    )


class FleetNeighbour(BaseModel):
    """One of the flown plan models nearest to the design in a normalised figure."""

    name: str
    value: float = Field(description="The model's value in the same normalisation.")
    mission_class: str | None = Field(
        description="The model's mission class where one is on record (PLAN_MISSIONS), else null."
    )


class FleetComparison(BaseModel):
    """A figure of the design among the figures of the flown plan models; no verdict."""

    shown_as: str = Field(
        description="The normalisation, e.g. `T / sqrt(b/g)`; `as supplied` or `raw` for none."
    )
    value: float = Field(description="The design's figure in this normalisation.")
    median: float
    minimum: float
    maximum: float
    count: int = Field(
        description="Fleet models in the statistics: those whose figure is confirmed, or, for the "
        "four lateral figures no fleet record confirms, the unconfirmed ones (see `notes`)."
    )
    nearest: list[FleetNeighbour] = Field(
        description="Up to three models nearest by absolute difference of the normalised value; "
        "empty or restricted for an unconfirmed comparison (see `notes`)."
    )
    notes: list[str] = Field(
        default_factory=list,
        description="Comparability notes: a lift coefficient off the fleet's 0.49, the flare "
        "reserve's condition, `unconfirmed against unconfirmed ...`, a differing core version.",
    )


class LabelledDynamicFigure(DynamicFigure):
    """A passed-through figure with its trust label and, for three damping ratios, a position."""

    label: str = Field(
        description="`value only`, `based on estimated inputs: ...` and/or `not confirmed`. "
        "It says how far the figure can be trusted; it is not a classification."
    )
    position: DampingPosition | None = Field(
        default=None,
        description="Only for `phugoid_damping_ratio`, `short_period_damping_ratio` and "
        "`dutch_roll_damping_ratio`: the published bound and where the value stands against it. "
        "Null for every other figure.",
    )
    frequency_position: FrequencyPosition | None = Field(
        default=None,
        description="Only for `short_period_frequency` (gh-1610): omega^2 / (n/alpha) against the "
        "span-scaled MIL-F-8785C Category B lower bounds (Foster 2004). Null for every other "
        "figure.",
    )
    fleet: list[FleetComparison] = Field(
        default_factory=list,
        description="Where the figure stands among the flown plan models (gh-1597): one entry per "
        "normalisation (two for `steady_roll_rate`: raw and p*b/(2V)). Empty for a figure outside "
        "the comparison table and where `fleet_reason` says why there is none.",
    )
    fleet_reason: str | None = Field(
        default=None,
        description="`no fleet comparison: ...` with the reason, for a figure of the table that "
        "could not be compared; null otherwise.",
    )


class FleetSource(BaseModel):
    """Where the fleet figures come from and what limits them; stated once per block."""

    repository: str
    commit: str
    core_version: str
    model_count: int
    normalisation_caveat: str
    inertia_caveat: str
    speed_rule: str = Field(description="The flight condition every fleet record was computed at.")


class AgentDynamic(BaseModel):
    """The dynamic figures of the caller, passed through unchanged; neither computed nor judged.

    Three damping ratios additionally carry a position relative to a published bound
    (a statement, not a verdict).
    """

    source: str
    geometry_sha256: str
    figures: list[LabelledDynamicFigure]
    fleet_source: FleetSource | None = Field(
        default=None, description="The source and caveats of every `fleet` entry (gh-1597)."
    )


class AgentDirectionalFleet(BaseModel):
    """The flown plan models' value of the quantity in one world; statistics, no bound."""

    median: float
    minimum: float
    minimum_model: str = Field(description="The plan model with the smallest value in this world.")
    maximum: float
    maximum_model: str = Field(description="The plan model with the largest value in this world.")
    count: int = Field(description="Plan models with a value in this world.")
    nearest: list[FleetNeighbour] = Field(
        description="Up to three models nearest to the design's value in this world by absolute "
        "difference; empty when the design has no value in this world."
    )


class AgentDirectional(BaseModel):
    """The weathercock stability of the design among the flown plan models (gh-1605).

    A value and a comparison, no bound and no verdict: no sourced threshold for model size exists.
    The block is the same with and without a mission.
    """

    quantity: str = Field(description="The canon quantity, `weathercock-stability-md`.")
    unit: str
    speed: str = Field(description="The flight condition the value is computed at.")
    axes: str = Field(description="The axis system of the derivative; compare only like with like.")
    status: str = Field(description="The kernel's status: ok, not_applicable, skipped or error.")
    design: AgentWorldValues | None = Field(
        description="The design's value per world; null when the kernel did not compute it."
    )
    message: AgentMessage | None = Field(
        default=None, description="The kernel's reason or error when `design` is null."
    )
    fleet: dict[str, AgentDirectionalFleet] = Field(
        description="Per world (keyed as compute keys an interval): the plan models' statistics."
    )
    source: str
    caveat: str


class AgentClassDocument(BaseModel):
    """The rule book edition a class is taken from."""

    title: str
    edition: str
    effective: str = Field(description="The date the edition takes effect, ISO 8601.")


class AgentClassRules(BaseModel):
    """The limits of a competition class compared with the design, as published (gh-1620).

    No judgement of the design is made: each limit is compared as the rule book states it, and what
    the geometry cannot show is given as information.
    """

    class_id: str = Field(description="The class identifier, e.g. `F3K`.")
    name: str
    kind: str
    status: Literal["official", "provisional"]
    document: AgentClassDocument
    rules: list[ClassRuleResult] = Field(
        description="One result per limit: value and limit in the rule book's unit, the status "
        "(met, not_met, partly, not_checkable, information) and the source with paragraph and page."
    )
    value_origin: dict[str, str] = Field(
        description="Where each compared value came from, by canon slug."
    )
    statement: str


class AgentEvaluation(BaseModel):
    """The static margin of a stored aircraft, per neutral-point world, for a mission."""

    aircraft_id: str
    state: AgentState
    mission: str | None = Field(
        description="The mission family the answer is computed for (the vocabulary of the bands); "
        "for a competition class given as `mission`, the class's family."
    )
    mission_class_id: str | None = Field(
        default=None,
        description="The competition class given as `mission` (e.g. `F3K`); null for a family only.",
    )
    position_statement: str
    neutral_point: AgentQuantityResult
    mean_aerodynamic_chord: AgentQuantityResult
    conservative_world: str | None = Field(
        description="The world with the most forward neutral point; first-flight statements use it."
    )
    root_leading_edge_x_m: float | None
    current_cg: AgentCurrentCg
    mission_position: AgentMissionPosition | None = Field(
        description="Null without a mission: no position is given then."
    )
    measures: list[AgentMeasure]
    flight_testing: AgentFlightTesting
    notices: list[AgentMessage] = Field(
        default_factory=list, description="Declared limits of this answer; code is severity:code."
    )
    warnings: list[AgentMessage] = Field(
        default_factory=list, description="Caveats about the aircraft's input, from compute."
    )
    class_rules: AgentClassRules | None = Field(
        default=None,
        description="The limits of the competition class given as `mission`, compared as "
        "published; null for a family only.",
    )
    dynamic: AgentDynamic | None = Field(
        default=None,
        description="The caller's dynamic figures with labels; null when none were supplied.",
    )
    directional: AgentDirectional | None = Field(
        default=None,
        description="The weathercock stability per world with the flown plan models' values "
        "(gh-1605); null only when the reference fleet carries no such values.",
    )

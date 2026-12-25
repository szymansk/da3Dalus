"""Response schemas of the ``evaluate`` tool of the agent interface (gh-1565): static margin / CG.

Static margins are fractions of the main wing's mean aerodynamic chord (0.10 = 10 % MAC), lengths
are metres in the aeroplane frame (x aft) unless the field name says mm. No field is a verdict.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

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
    class_basis: str | None = Field(description="plan: the plan's words; published: outside words.")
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


class AgentEvaluation(BaseModel):
    """The static margin of a stored aircraft, per neutral-point world, for a mission."""

    aircraft_id: str
    state: AgentState
    mission: str | None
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

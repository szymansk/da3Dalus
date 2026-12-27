"""Response schemas of the agent-facing MCP interface at ``/mcp-agent`` (gh-1536)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_serializer


class AgentState(BaseModel):
    """The state a value was computed against."""

    geometry_sha256: str = Field(
        description="SHA-256 of the canonical JSON of the geometry document (sorted keys, "
        "compact separators)."
    )
    format_version: int = Field(description="Version of the geometry document format.")
    canon_version: str = Field(description="Content hash of the calculation canon.")


class AgentAircraft(BaseModel):
    """A stored aeroplane in its current state."""

    id: str = Field(description="Aircraft id for the other tools.")
    name: str
    mass_kg: float | None = Field(description="Mass in kg; null when none is set.")
    surface_types: list[str] = Field(description="Surface types present, e.g. main_wing.")


class AgentAircraftList(BaseModel):
    aircraft: list[AgentAircraft]


class AgentGeometry(BaseModel):
    """The geometry document of one aeroplane."""

    aircraft_id: str
    name: str
    format_version: int
    state: AgentState
    geometry: dict[str, Any] = Field(
        description="AIRPLANE-GEOMETRY document; lengths in metres, mass in kg "
        "(see the format guide resource)."
    )


class AgentViolation(BaseModel):
    """One rule a submitted geometry document breaks."""

    code: str = Field(description="Machine-readable code, e.g. name_taken or schema:required.")
    message: str
    path: str = Field(
        description='Path of the offending field in the document, e.g. wings["Main"].x_secs[0]'
        ".chord; empty for the document itself."
    )


class AgentCreatedAircraft(BaseModel):
    """The aircraft put_geometry created."""

    aircraft_id: str = Field(description="Id of the new aircraft for the other tools.")
    name: str
    format_version: int
    state: AgentState = Field(description="The state get_geometry reports for the new aircraft.")
    warnings: list[AgentMessage] = Field(
        default_factory=list,
        description="The kernel's caveats about the geometry; code is severity:code.",
    )


class AgentQuantityInput(BaseModel):
    """A caller input a quantity depends on."""

    slug: str
    unit: str
    default: float | None = Field(description="The canon's default in `unit`, if it has one.")


class AgentSurfaceRole(BaseModel):
    """One role a per-control-surface quantity is computed for."""

    application: str = Field(
        description="Key of the role in the result: per_surface[<surface>][<application>]."
    )
    deflection_input: str = Field(
        description="Slug of the deflection (deg) the role is computed at; pass it in `values`."
    )
    requires: str | None = Field(
        description="What the aircraft must have for the role to be computed, e.g. rudder."
    )
    sign: str | None = Field(
        default=None, description="What a positive deflection means for this role."
    )


class AgentSurfaceSelection(BaseModel):
    """How a per-control-surface quantity is requested and keyed."""

    result_key: str = Field(description="How per_surface of the result is keyed.")
    roles: list[AgentSurfaceRole]


class AgentQuantity(BaseModel):
    """A canon quantity: computable, or (with include_inputs) an input or a target."""

    slug: str
    symbol: str
    unit: str = Field(description="Unit of the value; 1 is dimensionless.")
    meaning: str
    kind: Literal["output", "input", "target"] = Field(
        default="output",
        description="output: compute it. input or target: pass it in `values` of compute.",
    )
    default: float | None = Field(
        default=None, description="The canon's default in `unit` for an input or target."
    )
    inputs: list[AgentQuantityInput] = Field(
        description="Caller inputs the quantity reads; pass them in `values`."
    )
    long_run: bool = Field(description="True when computing it takes minutes.")
    surface_selection: AgentSurfaceSelection | None = Field(
        default=None, description="Set for per-control-surface quantities."
    )


class AgentQuantityList(BaseModel):
    quantities: list[AgentQuantity]


class AgentInterval(BaseModel):
    min: float
    max: float
    worlds: dict[str, float] = Field(description="Value per method world, in `unit`.")


class AgentMessage(BaseModel):
    code: str
    message: str
    hint: str | None = None
    locations: list[str] | None = Field(
        default=None,
        description="Where the message applies, when the same message holds for several places; "
        "the message then writes <key> where the place goes.",
    )
    detail: dict[str, float] | None = Field(
        default=None,
        description="The numeric facts of an error, by name (e.g. outside_propeller_table: "
        "`v_last_covered_m_s`, the last speed the propeller table covers, and `thrust_excess_n`, "
        "the thrust minus the drag there). Only numbers; the message stays the full account.",
    )

    @model_serializer(mode="wrap")
    def _omit_absent_optionals(self, handler: Any) -> dict[str, Any]:
        """Leave `locations` and `detail` out of an answer when the message has none."""
        data = handler(self)
        for key in ("locations", "detail"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class AgentInputUsed(BaseModel):
    """An input value a quantity was computed with."""

    slug: str
    value: float
    unit: str
    origin: Literal["caller", "aircraft", "canon_default"] = Field(
        description="caller: passed in `values`; aircraft: the aircraft's own value; "
        "canon_default: the canon's default."
    )
    source: str | None = Field(default=None, description="Source of a canon default.")


class AgentQuantityResult(BaseModel):
    """The outcome for one requested quantity."""

    slug: str
    status: str = Field(description="ok, not_applicable, skipped or error.")
    value: float | None = None
    unit: str | None = None
    interval: AgentInterval | None = None
    per_surface: dict[str, dict[str, float]] | None = None
    curve: dict[str, Any] | None = None
    reason: AgentMessage | None = Field(default=None, description="Why not applicable or skipped.")
    error: AgentMessage | None = None
    warnings: list[AgentMessage] = Field(default_factory=list)
    inputs_used: list[AgentInputUsed] = Field(
        default_factory=list,
        description="The scalar inputs the value was computed with (not the geometry).",
    )


class AgentComputeResult(BaseModel):
    aircraft_id: str
    state: AgentState
    quantities: list[AgentQuantityResult]
    input_errors: list[AgentMessage] = Field(default_factory=list)
    warnings: list[AgentMessage] = Field(
        default_factory=list,
        description="Caveats about the aircraft's own input, once per call; code is "
        "severity:code. E.g. an installed part the calculation core cannot take (twin motors) "
        "is left out, and the quantities that need it answer missing_input.",
    )
    needs_confirmation: list[str] = Field(
        description="Quantities skipped because they take minutes; repeat with "
        "include_long_runs=true to run them."
    )


# --- balance (gh-1535, step 3) -------------------------------------------------------------------


class AgentBalanceMass(BaseModel):
    """One mass that went into the sum."""

    name: str = Field(
        description="Installation name, or the structure entry as <attached_to> or "
        "<attached_to>.<device>."
    )
    kind: Literal["installation", "structure"]
    mass_kg: float = Field(description="Mass in kg; an installation's mass times its quantity.")
    position_m: list[float] = Field(description="[x, y, z] in the aeroplane frame, metres.")


class AgentBalanceMissing(BaseModel):
    """What the sum leaves out."""

    unplaced_installations: list[str] = Field(
        description="Installations without a position (by name); their mass is not in the sum."
    )
    installations_without_mass: list[str] = Field(
        description="Installations without a mass (by name); not in the sum."
    )
    structures_without_mass: list[str] = Field(
        description="Keys of wings and fuselage bodies without their own structure_mass entry "
        "(an entry with a device is that control surface only)."
    )


class AgentMassComparison(BaseModel):
    """The summed mass against the aircraft's total_mass_kg."""

    summed_mass_kg: float
    stated_total_mass_kg: float | None = Field(description="total_mass_kg; null when none is set.")
    difference_kg: float | None = Field(description="summed - stated, kg.")
    difference_percent: float | None = Field(description="(summed - stated) / stated * 100.")
    message: str


class AgentCgJudgement(BaseModel):
    """Where the centre of gravity lies against design_requirements.cg_target; x only."""

    status: Literal["inside", "forward_of_target", "aft_of_target", "no_target", "no_masses"]
    x_forward_m: float | None = None
    x_aft_m: float | None = None
    source: str | None = Field(default=None, description="Who set the target.")
    nearest_bound_m: float | None = Field(
        default=None, description="The bound the centre of gravity is outside of, x in metres."
    )
    shift_to_target_mm: float | None = Field(
        default=None,
        description="How far the centre of gravity must move along x to reach the nearest bound, "
        "mm; positive = aft (x points aft), negative = forward. Null when inside.",
    )
    shift_to_target_percent_mac: float | None = Field(
        default=None,
        description="The same shift in % of the main wing's mean aerodynamic chord; null when "
        "inside or when the MAC is not available (see notices).",
    )
    mac_m: float | None = Field(
        default=None,
        description="The main wing's mean aerodynamic chord, m (canon quantity "
        "mean-aerodynamic-chord), when it was needed and available.",
    )
    message: str


class AgentBallast(BaseModel):
    """Ballast at a given x that brings the centre of gravity, battery at its stop, to the bound."""

    x_m: float = Field(description="ballast_x_m as given, metres.")
    reachable: bool = Field(description="Whether ballast at this x can reach the bound at all.")
    mass_kg: float | None = Field(description="The ballast mass needed, kg; null if unreachable.")
    message: str


class AgentBatteryShift(BaseModel):
    """The battery shift along x that brings the centre of gravity to the nearest bound."""

    proposed: bool = Field(
        description="True when a shift is given: exactly one battery, placed with status proposed."
    )
    message: str
    battery: str | None = Field(default=None, description="Name of the battery installation.")
    battery_mass_kg: float | None = Field(default=None, description="Its mass times quantity, kg.")
    required_shift_m: float | None = Field(
        default=None,
        description="Shift of the battery along x, metres: positive = aft (x points aft), "
        "negative = forward. dx = (x_target - x_cg) * m_total / m_battery.",
    )
    stroke_m: list[float] | None = Field(
        default=None, description="battery_stroke_m as given: [forward, aft], metres."
    )
    stroke_sufficient: bool | None = Field(
        default=None, description="Whether the stroke allows the shift; null without a stroke."
    )
    shift_at_stop_m: float | None = Field(
        default=None,
        description="The shift the stroke allows when it is not sufficient, metres, positive aft.",
    )
    cg_at_stop_m: list[float] | None = Field(
        default=None, description="[x, y, z] of the centre of gravity with the battery at the stop."
    )
    ballast: AgentBallast | None = Field(
        default=None, description="Set when the stroke is not sufficient and ballast_x_m is given."
    )


class AgentBalanceInertia(BaseModel):
    """The total inertia tensor of the summed masses about the total centre of gravity (gh-1587).

    Axes parallel to the aeroplane frame (x aft, y right, z up), kg*m^2. The diagonal values are
    moments of inertia; the products are the tensor entries, I_xy = -sum m x y (signed), the same
    convention as ``structure_mass[].inertia_kg_m2``.
    """

    ixx: float = Field(description="Moment of inertia about x (roll), kg*m^2.")
    iyy: float = Field(description="Moment of inertia about y (pitch), kg*m^2.")
    izz: float = Field(description="Moment of inertia about z (yaw), kg*m^2.")
    ixy: float = Field(description="Tensor entry I_xy = -sum m x y, kg*m^2 (signed).")
    ixz: float = Field(description="Tensor entry I_xz = -sum m x z, kg*m^2 (signed).")
    iyz: float = Field(description="Tensor entry I_yz = -sum m y z, kg*m^2 (signed).")
    reference_cg_m: list[float] = Field(
        description="[x, y, z] the tensor is about: the cg_m of this answer, metres."
    )
    complete: bool = Field(
        description="Same as the answer's `complete`. False: the tensor is that of the listed "
        "masses only, not of the aircraft."
    )
    point_mass_only: list[str] = Field(
        description="Entries that entered as point masses only: every installation and every "
        "structure_mass entry without inertia_kg_m2 (names as in `masses`). Their own inertia "
        "is missing from the total."
    )
    own_tensor_mass_fraction: float = Field(
        description="Share of the summed mass (0 to 1) that carries an own tensor."
    )


class AgentBalanceResult(BaseModel):
    """The balance of a geometry document: the centre of gravity of its placed masses."""

    complete: bool = Field(
        description="True only when every installation is placed and has a mass and every wing "
        "and fuselage body has a structure_mass entry. False: cg_m is NOT the aircraft's centre "
        "of gravity."
    )
    completeness: str = Field(description="What the sum contains, in one plain sentence.")
    missing: AgentBalanceMissing
    total_mass_kg: float = Field(description="Sum of the masses below, kg.")
    cg_m: list[float] | None = Field(
        description="[x, y, z] of the summed masses in the aeroplane frame, metres; null when "
        "there is no mass. y and z are reported, not judged."
    )
    masses: list[AgentBalanceMass]
    mass_comparison: AgentMassComparison
    cg_target: AgentCgJudgement
    battery_shift: AgentBatteryShift | None = Field(
        description="Set when the centre of gravity is outside the target; says why when no "
        "shift is proposed."
    )
    inertia: AgentBalanceInertia | None = Field(
        default=None,
        description="Total inertia tensor of the summed masses about cg_m (format version 8); "
        "null when there is no mass. Computed here, never stored in the document.",
    )
    notices: list[AgentMessage] = Field(
        default_factory=list, description="Declared limits of this answer; code is severity:code."
    )


class AgentBalance(AgentBalanceResult):
    """The centre of gravity of the placed masses of a stored aircraft against its target."""

    aircraft_id: str
    state: AgentState

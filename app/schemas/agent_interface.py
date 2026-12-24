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

    @model_serializer(mode="wrap")
    def _omit_absent_locations(self, handler: Any) -> dict[str, Any]:
        """Leave `locations` out of an answer when the message has no places."""
        data = handler(self)
        if data.get("locations") is None:
            data.pop("locations", None)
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

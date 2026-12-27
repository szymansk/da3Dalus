"""Agent-facing MCP server (gh-1536), mounted at ``/mcp-agent``.

Seven tools and two resources that hand an agent a stored aircraft and its canon values, let it
create one from a geometry document (gh-1540), sum its placed masses into a centre of gravity
against the target (``balance``, gh-1535) and set its static margin beside the published values and
flown models of its mission (``evaluate``, gh-1565). A thin layer: every tool opens a session,
calls :mod:`app.services.agent_interface_service` (or :mod:`app.services.balance_service`,
:mod:`app.services.evaluation_service`) and returns its answer. Failures are raised as ``ToolError`` with a message that says how to recover.
"""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from app.db.session import SessionLocal
from app.schemas.agent_evaluation import DynamicFigures
from app.services import agent_interface_service as service
from app.services import balance_service, evaluation_service
from app.services.agent_interface_service import AgentInterfaceError

mcp = FastMCP(name="da3dalus-agent")


@mcp.tool
def list_aircraft() -> dict[str, Any]:
    """List the stored aircraft with id, name, mass in kg and the surface types present."""
    with SessionLocal() as db:
        return service.list_stored_aircraft(db).model_dump(mode="json")


@mcp.tool
def get_geometry(
    aircraft_id: str, airfoils: Literal["inline", "reference"] = "inline"
) -> dict[str, Any]:
    """Return one aircraft as an AIRPLANE-GEOMETRY document (lengths in m, mass in kg) with its format version and state hash; it includes the aircraft's installations, the spar materials the instance knows, its design requirements and its airframe masses (structure_mass, with an assembly's inertia_kg_m2 when it has one).

    Args:
        aircraft_id: Id from list_aircraft.
        airfoils: "inline" (default) gives each airfoil as its contour {"coordinates": [[x, y], ...]}
            (Selig order, chord 1; a NACA 4-digit designation gets the kernel's own contour), so
            the document is self-contained; "reference" keeps the stored references. The state hash is that of the inline document in both modes.
    """
    try:
        with SessionLocal() as db:
            return service.get_geometry(db, aircraft_id, airfoils).model_dump(mode="json")
    except AgentInterfaceError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool
def put_geometry(document: dict[str, Any]) -> dict[str, Any]:
    """Create a new aircraft from one AIRPLANE-GEOMETRY document (format version 8; lengths in metres, angles in degrees, mass in kg) and return its id, name and state hash.

    Always a new aircraft: a name that exists is refused, nothing is replaced. The whole document
    is checked before anything is written; a refusal lists every violation with code, path and
    message, and nothing is stored. Airfoils may be references or inline contours
    {"coordinates": [[x, y], ...]}; inline contours are stored with the aircraft. Optional since
    version 5: `installations` (installed parts; a part with `position_m` needs `placement`),
    `materials` (spar strengths by material name) and `design_requirements` (loads, cg_target);
    since version 7 `structure_mass` (mass and centre of gravity per airframe assembly), since version 8 with an optional `inertia_kg_m2` per entry (its inertia tensor about its own cg_m, axes parallel to the aeroplane frame, kg*m^2; all six values ixx, iyy, izz, ixy, ixz, iyz, with I_xy = -integral x y dm). The schema and guide are the resources doc://airplane-geometry/schema and
    doc://airplane-geometry/guide.

    Args:
        document: The geometry document, e.g. the geometry of get_geometry with a new name.
    """
    try:
        with SessionLocal() as db:
            return service.put_geometry(db, document).model_dump(mode="json")
    except AgentInterfaceError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool
def list_quantities(filter: str | None = None, include_inputs: bool = False) -> dict[str, Any]:
    """List the canon quantities that can be computed: slug, unit, meaning, caller inputs, long-run flag.

    Per-control-surface quantities (hinge-moment) carry `surface_selection`: how the result is
    keyed and which deflection input each role needs.

    Args:
        filter: Optional text matched against slug and meaning.
        include_inputs: Also list the canon's inputs and targets (kind input or target, with unit
            and default), the names to pass in `values` of compute. Default: results only.
    """
    return service.list_quantities_answer(filter, include_inputs).model_dump(mode="json")


@mcp.tool
async def compute(
    aircraft_id: str,
    quantities: list[str],
    values: dict[str, float] | None = None,
    include_long_runs: bool = False,
) -> dict[str, Any]:
    """Compute canon quantities of a stored aircraft; each comes back with value and unit, an interval over method worlds, or an error with code, message and hint.

    A slug that cannot be computed (unknown, an input, a shape not served) is answered with an
    error of its own; the other quantities of the call are still computed. Every computed
    quantity lists `inputs_used`: the scalar inputs it was computed with, each with value, unit
    and origin (caller, aircraft or canon_default); the geometry itself is not listed.

    An `error` has `code`, `message`, `hint` and, when the failure has numeric facts, `detail`: a
    map of name to number (only numbers). Example: `max-level-speed` with a propeller table that
    ends below the top speed answers `outside_propeller_table` with
    `detail: {"v_last_covered_m_s": 19.5, "thrust_excess_n": 1.25}`, the last speed the table covers
    and the thrust minus the drag there. The quantity still has no value; the bound is
    information only.

    The aircraft's installed motor, battery and propeller (format version 5, `installations`)
    and its spar materials are given to the calculation core (format guide section 10.6). What
    it cannot take, e.g. two motors, is left out and named in `warnings` of the answer; the
    quantities that need it answer missing_input. `design_requirements.loads` are not used as
    defaults: pass `load-factor` and `flight-speed` in `values`; a load computed at another case
    than the aircraft's requirement is named in `warnings` (design_load_case_not_used) with the
    `values` of the design case.

    Per-control-surface quantities (hinge-moment, N*m): the result's `per_surface` is keyed
    <wing>.<device>[_left|_right] and then by role (aileron, elevator_up, elevator_down, rudder,
    flap_takeoff, flap_landing). A role is computed at the deflection (deg) you pass in `values`
    under its input slug (aileron-deflection, elevator-deflection-up, elevator-deflection-down,
    rudder-deflection, flap-deflection-takeoff, flap-deflection-landing), at `flight-speed` (m/s)
    and `load-factor` (default 1). All roles the aircraft has are computed in one call and each
    needs its deflection, signed as deflection_deg of the device: trailing edge DOWN is positive
    for elevator and flap, so pass elevator-deflection-up as a NEGATIVE number; aileron positive
    is right trailing edge up (left down); rudder positive is yaw to the right. A missing one is a missing_input error naming it, while a role the
    aircraft lacks needs none. list_quantities shows the roles under `surface_selection`.
    Example, an aircraft with elevator and rudder, rudder at its full deflection of 25 deg at
    15 m/s: quantities ["hinge-moment"], values {"rudder-deflection": 25,
    "elevator-deflection-up": -20, "elevator-deflection-down": 20, "flight-speed": 15}; read
    per_surface["vertical_tail.rudder"]["rudder"] (N*m, signed in the sense of a positive
    deflection).

    Args:
        aircraft_id: Id from list_aircraft.
        quantities: Slugs from list_quantities.
        values: Optional input values by slug, in the unit list_quantities names; they replace the aircraft's own.
        include_long_runs: Also run quantities that take minutes; otherwise they are listed in needs_confirmation.
    """
    try:
        with SessionLocal() as db:
            result = await service.compute(db, aircraft_id, quantities, values, include_long_runs)
    except AgentInterfaceError as exc:
        raise ToolError(str(exc)) from exc
    return result.model_dump(mode="json")


@mcp.tool
async def balance(
    aircraft_id: str,
    battery_stroke_m: list[float] | None = None,
    ballast_x_m: float | None = None,
) -> dict[str, Any]:
    """Sum a stored aircraft's placed masses into a total mass and centre of gravity and judge it against design_requirements.cg_target; read-only.

    The sum takes every installation with a position_m and a mass_kg (mass times quantity, all at
    that position) and every structure_mass entry (format version 7). Completeness rule:
    installations without a position or a mass (by name) and wings or fuselage bodies without
    their own structure_mass entry (by key) are listed in `missing`; while anything is missing,
    `complete` is false and cg_m is NOT the aircraft's centre of gravity. The sum is compared with
    total_mass_kg (difference in kg and %). Against cg_target only x is judged (y and z are
    reported): inside, or the shift to the nearest bound in mm and in % of the main wing's mean
    aerodynamic chord (mm only, with a notice, when the MAC cannot be computed). Outside the
    target, and only when there is exactly one battery placed with status proposed, the answer
    gives the battery shift along x to the nearest bound, dx = (x_target - x_cg) * m_total /
    m_battery; otherwise it says why no shift is proposed. `inertia` (format version 8) is the
    total inertia tensor about cg_m in kg*m^2, axes parallel to the aeroplane frame: parallel-axis
    terms of every summed mass plus the own `inertia_kg_m2` of each structure_mass entry that has
    one; `point_mass_only` names the entries that entered without an own tensor, and
    `own_tensor_mass_fraction` the share of the mass that has one; it carries the answer's
    `complete`. Products of inertia are tensor entries (I_xy = -sum m x y). All lengths in metres in the aeroplane
    frame (x aft, y right, z up); every shift is positive aft, negative forward.

    Inputs: `battery_stroke_m` [forward, aft], optional, both >= 0, metres from the battery's
    present position: whether the stroke suffices and, if not, the centre of gravity with the
    battery at the stop. `ballast_x_m`, optional, x in metres: when the stroke does not suffice,
    the ballast mass needed there to reach the nearest bound, or why it cannot (wrong side, or at
    the bound itself). An unknown id or an invalid stroke is a tool error saying how to recover.

    Args:
        aircraft_id: Id from list_aircraft.
        battery_stroke_m: Optional [forward, aft], both >= 0, metres: how far the battery can
            travel from its present position. The answer says whether the stroke suffices and,
            if not, gives the centre of gravity with the battery at the stop.
        ballast_x_m: Optional x in metres (aeroplane frame) of a ballast position. Used when the
            stroke does not suffice: the ballast mass needed there to reach the nearest bound, or
            why ballast there cannot reach it (wrong side, or at the bound itself).
    """
    try:
        with SessionLocal() as db:
            result = await balance_service.balance(db, aircraft_id, battery_stroke_m, ballast_x_m)
    except AgentInterfaceError as exc:
        raise ToolError(str(exc)) from exc
    return result.model_dump(mode="json")


@mcp.tool
async def evaluate(
    aircraft_id: str,
    mission: str | None = None,
    static_margin_target: float | None = None,
    values: dict[str, float] | None = None,
    battery_stroke_m: list[float] | None = None,
    ballast_x_m: float | None = None,
    dynamic_figures: DynamicFigures | None = None,
) -> dict[str, Any]:
    """Set a stored aircraft's static margin (fraction of the MAC, 0.10 = 10 %) beside what is known for its mission; read-only, no judgement of the design.

    Evaluation is always per mission: without `mission` the answer gives the values only and says
    that no position can be stated. Returned: the neutral point per neutral-point world and the
    conservative world (most forward neutral point; first flight statements use it, no allowance
    added); the static margin at the current CG per world (the CG: values
    centre-of-gravity-measured, else the complete balance of the placed masses, else
    design_requirements.cg_target, else none, each named in `current_cg.origin`); for the mission
    its start value (the mission preset's, or static_margin_target), the published values that name
    it split into first flight / trimmed / general with their sources (where sources disagree, all
    are shown; a mission no source names says so), the general sources, and the flown plan models
    of that mission with the designer's CG marks and their margins per world; measures: the CG for
    the target and for each first flight value per world and in the conservative world (m and mm
    behind the main wing root leading edge), the shift from the current CG and, when the current
    CG is the complete balance, what the battery and ballast can deliver (balance). Notices name
    what the worlds do not contain (fuselage, propeller). The final CG is found in flight.

    `mission` is a family or a competition class id (today F3K, any case). A class runs as its
    family and adds `mission_class_id` and `class_rules`: each published limit of the class with
    paragraph and page, compared with the design (wing span, mass) as met, not_met, partly,
    not_checkable, or information where the geometry cannot show it. No judgement of the design is
    made; the limits are compared as published.

    Args:
        aircraft_id: Id from list_aircraft.
        mission: A competition class id (case-insensitive; today F3K) or a family: one of
            trainer, aileron_trainer, sport, aerobatic, 3d, speed, electric_glider, scale,
            slow_flyer, glider_trainer, thermal, slope, throw_glider, scale_glider, flying_wing,
            racer, launch_glider, fpv. A class runs as its family (F3K as throw_glider) and adds
            `mission_class_id` and `class_rules`: each published limit of the class (paragraph and
            page) compared with the design (span, mass), met / not_met / partly / not_checkable, or
            information where the geometry cannot show it; no judgement of the design is made.
            Required for a position.
        static_margin_target: Optional target margin (fraction of the MAC); replaces the mission's
            start value, and the answer says so.
        values: Optional input values by slug as for compute (e.g. centre-of-gravity-measured in
            m, aircraft-mass); not static-margin-target.
        battery_stroke_m: Optional [forward, aft], both >= 0, metres, as for balance.
        ballast_x_m: Optional x in metres of a ballast position, as for balance.
        dynamic_figures: Optional dynamic flight-quality figures computed by the caller (e.g. the
            simulation) as {geometry_sha256, aircraft?, figures: [{name, value, unit, scenario,
            conditions {speed_m_s, mass_kg, cg_x_m}, method linear|flown, estimated_inputs,
            sensitivity?, confidence ok|not_confirmed, core_version}]}. `geometry_sha256` must be
            the opaque `state.geometry_sha256` that get_geometry / put_geometry returned for this
            aircraft's current state; any other value, or none, is refused (no stale figures).
            They come back unchanged in `dynamic`, each with a label (`value only`, `based on
            estimated inputs: ...`, `not confirmed`), with and without a mission. da3Dalus does not
            compute or classify them.
    """
    try:
        with SessionLocal() as db:
            result = await evaluation_service.evaluate(
                db,
                aircraft_id,
                mission,
                static_margin_target,
                values,
                battery_stroke_m,
                ballast_x_m,
                dynamic_figures,
            )
    except AgentInterfaceError as exc:
        raise ToolError(str(exc)) from exc
    return result.model_dump(mode="json")


@mcp.resource("doc://airplane-geometry/guide", mime_type="text/markdown")
def format_guide() -> str:
    """The AIRPLANE-GEOMETRY format guide."""
    return service.FORMAT_GUIDE.read_text(encoding="utf-8")


@mcp.resource("doc://airplane-geometry/schema", mime_type="application/json")
def format_schema() -> str:
    """The JSON schema of the AIRPLANE-GEOMETRY document."""
    return service.FORMAT_SCHEMA.read_text(encoding="utf-8")


def create_agent_mcp_http_app(path: str = "/"):
    """ASGI app of the agent server for mounting into the main application."""
    return mcp.http_app(path=path)

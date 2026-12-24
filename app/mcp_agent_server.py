"""Agent-facing MCP server (gh-1536), mounted at ``/mcp-agent``.

Five tools and two resources that hand an agent a stored aircraft and its canon values and let it
create one from a geometry document (gh-1540). A thin
layer: every tool opens a session, calls :mod:`app.services.agent_interface_service` and returns
its answer. Failures are raised as ``ToolError`` with a message that says how to recover.
"""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from app.db.session import SessionLocal
from app.services import agent_interface_service as service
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
    """Return one aircraft as an AIRPLANE-GEOMETRY document (lengths in m, mass in kg) with its format version and state hash; it includes the aircraft's installations, the spar materials the instance knows and its design requirements.

    Args:
        aircraft_id: Id from list_aircraft.
        airfoils: "inline" (default) gives each airfoil as its contour {"coordinates": [[x, y], ...]}
            (Selig order, chord 1), so the document is self-contained; "reference" keeps the stored
            file references. The state hash is that of the inline document in both modes.
    """
    try:
        with SessionLocal() as db:
            return service.get_geometry(db, aircraft_id, airfoils).model_dump(mode="json")
    except AgentInterfaceError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool
def put_geometry(document: dict[str, Any]) -> dict[str, Any]:
    """Create a new aircraft from one AIRPLANE-GEOMETRY document (format version 5; lengths in metres, angles in degrees, mass in kg) and return its id, name and state hash.

    Always a new aircraft: a name that exists is refused, nothing is replaced. The whole document
    is checked before anything is written; a refusal lists every violation with code, path and
    message, and nothing is stored. Airfoils may be references or inline contours
    {"coordinates": [[x, y], ...]}; inline contours are stored with the aircraft. Optional since
    version 5: `installations` (installed parts; a part with `position_m` needs `placement`),
    `materials` (spar strengths by material name) and `design_requirements` (loads, cg_target).
    The schema and guide are the resources doc://airplane-geometry/schema and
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

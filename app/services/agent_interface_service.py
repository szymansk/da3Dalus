"""Service behind the agent-facing MCP interface (gh-1536).

Shapes the answers of existing services for an agent; it computes nothing itself (ADR 0022).
Failures raise :class:`AgentInterfaceError`, whose message says how to recover.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

from aero_kernel.canon.load import load_canon_model
from aero_kernel.canon.model import CanonModel
from aero_kernel.graph import CanonGraph
from aero_kernel.schema import KernelWarning, Provenance, QuantityResult, QuantityStatus
from pydantic import JsonValue
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import InternalError, ServiceException
from app.schemas.agent_interface import (
    AgentAircraft,
    AgentAircraftList,
    AgentCreatedAircraft,
    AgentComputeResult,
    AgentGeometry,
    AgentInputUsed,
    AgentInterval,
    AgentMessage,
    AgentQuantity,
    AgentQuantityInput,
    AgentQuantityList,
    AgentQuantityResult,
    AgentState,
    AgentSurfaceRole,
    AgentSurfaceSelection,
)
from app.schemas.canon import CanonAeroplaneRef, CanonComputeRequest
from app.services import (
    aeroplane_service,
    canon_aeroplane_input,
    canon_design_load_check,
    canon_service,
    geometry_import_service,
    installation_document_service,
)

FORMAT_DIR = Path(__file__).resolve().parents[2] / "docs" / "geometry-format"
FORMAT_GUIDE = FORMAT_DIR / "AIRPLANE-GEOMETRY.md"
FORMAT_SCHEMA = FORMAT_DIR / "airplane-geometry.schema.json"

LIST_AIRCRAFT_HINT = "Call list_aircraft for the valid ids."
LIST_QUANTITIES_HINT = "Call list_quantities for the valid slugs."
AIRFOIL_MODES = ("inline", "reference")
_NAMESPACE = "calc"

logger = logging.getLogger(__name__)


class AgentInterfaceError(Exception):
    """A failure the agent can act on; the message names the way out."""


@lru_cache(maxsize=1)
def _model() -> CanonModel:
    return load_canon_model()


@lru_cache(maxsize=1)
def _graph() -> CanonGraph:
    return CanonGraph(_model())


@lru_cache(maxsize=1)
def format_version() -> int:
    """The geometry format version the schema file declares."""
    return int(json.loads(FORMAT_SCHEMA.read_text(encoding="utf-8"))["x-format-version"])


def _canon_version() -> str:
    return _model().content_hash


def _parse_id(aircraft_id: str) -> UUID:
    try:
        return UUID(aircraft_id)
    except ValueError as exc:
        raise AgentInterfaceError(
            f"`{aircraft_id}` is not an aircraft id. {LIST_AIRCRAFT_HINT}"
        ) from exc


def _aeroplane(db: Session, aircraft_id: str):
    uuid = _parse_id(aircraft_id)
    try:
        return aeroplane_service.get_aeroplane_by_uuid(db, uuid)
    except ServiceException as exc:
        raise AgentInterfaceError(
            f"No aircraft with id `{aircraft_id}`. {LIST_AIRCRAFT_HINT}"
        ) from exc


# Storage paths of imported bodies: internal, never part of an agent-facing document (ADR 0019).
_HIDDEN_BODY_FIELDS = ("step_path", "solid_step_path")


def _document(db: Session, aeroplane, *, inline_airfoils: bool = True) -> dict[str, Any]:
    try:
        document = canon_aeroplane_input.geometry_document(
            aeroplane, db, inline_airfoils=inline_airfoils, inline_designations=inline_airfoils
        )
        # format version 5 (gh-1535, gh-1543): installations, materials, design requirements
        document.update(installation_document_service.document_parts(db, aeroplane, document))
    except ServiceException as exc:
        raise AgentInterfaceError(
            f"The aircraft's geometry cannot be built: {exc.message}"
        ) from exc
    for body in (document.get("fuselages") or {}).values():
        for name in _HIDDEN_BODY_FIELDS:
            body.pop(name, None)
    return document


def _state(document: dict[str, Any]) -> AgentState:
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return AgentState(
        geometry_sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        format_version=format_version(),
        canon_version=_canon_version(),
    )


def geometry_state(db: Session, aircraft_id: str) -> tuple[dict[str, Any], AgentState]:
    """The geometry document of a stored aeroplane and the state it hashes to.

    The one place the hash is made, so every tool reports the same one for the same state. It is
    the hash of the document with inline airfoils, so a changed contour changes the state.
    """
    document = _document(db, _aeroplane(db, aircraft_id))
    return document, _state(document)


def list_stored_aircraft(db: Session) -> AgentAircraftList:
    """The stored aeroplanes: id, name, mass and the surface types present."""
    entries = []
    for entry in canon_service.list_aircraft(db).aeroplanes:
        aeroplane = aeroplane_service.get_aeroplane_by_uuid(db, entry.id)
        types = sorted({wing.surface_type for wing in aeroplane.wings or []})
        entries.append(
            AgentAircraft(
                id=str(entry.id), name=entry.name, mass_kg=entry.mass_kg, surface_types=types
            )
        )
    return AgentAircraftList(aircraft=entries)


def get_geometry(db: Session, aircraft_id: str, airfoils: str = "inline") -> AgentGeometry:
    """The geometry document of a stored aeroplane with its state.

    Args:
        db: The session.
        aircraft_id: The aeroplane's id.
        airfoils: ``inline`` gives each airfoil its contour (a file's, or the kernel's own for
            a NACA designation, gh-1555), so the document is self-contained; ``reference`` keeps
            the stored references.
    """
    if airfoils not in AIRFOIL_MODES:
        raise AgentInterfaceError(
            f"`{airfoils}` is no airfoil mode; use one of {', '.join(AIRFOIL_MODES)}."
        )
    aeroplane = _aeroplane(db, aircraft_id)
    inline = _document(db, aeroplane)
    document = inline if airfoils == "inline" else _document(db, aeroplane, inline_airfoils=False)
    return AgentGeometry(
        aircraft_id=str(aeroplane.uuid),
        name=aeroplane.name,
        format_version=format_version(),
        state=_state(inline),
        geometry=document,
    )


def _refusal(violations: Iterable[Any]) -> str:
    lines = [f"- [{v.code}] {v.path or '(document)'}: {v.message}" for v in violations]
    return (
        "The document was refused and nothing was written. Fix every violation below and call "
        "put_geometry again:\n" + "\n".join(lines)
    )


def put_geometry(db: Session, document: dict[str, Any]) -> AgentCreatedAircraft:
    """Create a new aircraft from a geometry document (never replaces one)."""
    try:
        created = geometry_import_service.create_aircraft(db, document)
    except geometry_import_service.GeometryRefused as exc:
        raise AgentInterfaceError(_refusal(exc.violations)) from exc
    except (InternalError, SQLAlchemyError) as exc:
        # The database's own text names tables and statements (ADR 0019): log it, answer short.
        logger.exception("put_geometry: database failure")
        raise AgentInterfaceError(
            "The database could not store the aircraft (it may be busy with a background "
            "computation); nothing was written. Call put_geometry again in a moment."
        ) from exc
    except ServiceException as exc:
        raise AgentInterfaceError(
            f"The aircraft could not be written and nothing was written: {exc.message}"
        ) from exc
    except Exception as exc:
        logger.exception("put_geometry: unexpected failure")
        raise AgentInterfaceError(
            "The aircraft could not be written because of an internal error; nothing was written."
        ) from exc
    aeroplane = _aeroplane(db, str(created.uuid))
    return AgentCreatedAircraft(
        aircraft_id=str(aeroplane.uuid),
        name=aeroplane.name,
        format_version=format_version(),
        state=_state(_document(db, aeroplane)),
        warnings=group_warnings(created.warnings),
    )


def _meaning(model: CanonModel, slug: str) -> str:
    namespace = model.namespaces[_NAMESPACE]
    quantity = namespace.quantities[slug]
    taxonomy = namespace.taxonomy
    for family, key in (
        (taxonomy.points, quantity.point),
        (taxonomy.groups, quantity.group),
        (taxonomy.stages, quantity.stage),
        (taxonomy.disciplines, quantity.discipline),
    ):
        for entry in family:
            if entry.id == key and key is not None:
                return f"{quantity.symbol}: {entry.explanation}"
    return quantity.symbol


_SURFACE_RESULT_KEY = (
    "per_surface[<surface>][<application>] in the unit of the quantity: <surface> is "
    "<wing>.<device>, with _left or _right appended for a device on a symmetric wing's half; "
    "<application> is the role below. All roles the aircraft has are computed in one call and each "
    "needs its deflection in `values` (a missing one is a missing_input error naming it); a role "
    "the aircraft lacks needs none."
)


# What a positive deflection means per role, as the kernel applies it (aero_kernel/solvers/
# devices.py, avl_hinge.py COMMAND_SIGNS): the canon states the sign of an elevator or flap
# deflection as that of `deflection_deg` in the geometry format.
_ROLE_SIGNS = {
    "aileron": "positive: right trailing edge up, left trailing edge down (roll to the right)",
    "elevator_up": "positive: trailing edge down, so an elevator-up deflection is NEGATIVE",
    "elevator_down": "positive: trailing edge down",
    "rudder": "positive: yaw to the right (trailing edge towards +y on a fin; "
    "right half down, left half up on a V-tail)",
    "flap_takeoff": "positive: trailing edge down",
    "flap_landing": "positive: trailing edge down",
}


def _surface_selection(slug: str) -> AgentSurfaceSelection | None:
    """How a per-control-surface quantity is keyed, read from the canon's formula applications."""
    namespace = _model().namespaces[_NAMESPACE]
    if namespace.quantities[slug].type != "per_control_surface":
        return None
    roles = []
    for formula in namespace.formulas.values():
        if f"{_NAMESPACE}:{slug}" not in formula.outputs.values():
            continue
        for application in formula.applications:
            delta = application.bind.get("delta")
            if not isinstance(delta, str):
                continue
            deflection = delta.split(":", 1)[1]
            needs = None if application.when is None else str(application.when)
            roles.append(
                AgentSurfaceRole(
                    application=application.id,
                    deflection_input=deflection,
                    requires=None if needs is None else needs.removeprefix("has_"),
                    sign=_ROLE_SIGNS.get(application.id),
                )
            )
    return AgentSurfaceSelection(result_key=_SURFACE_RESULT_KEY, roles=roles)


def _quantity(slug: str) -> AgentQuantity:
    model = _model()
    namespace = model.namespaces[_NAMESPACE]
    quantity = namespace.quantities[slug]
    subtree = _graph().subtree([slug])
    inputs = []
    for leaf in subtree.leaf_inputs:
        bare = leaf.split(":", 1)[1]
        leaf_quantity = namespace.quantities[bare]
        default = namespace.defaults.get(bare)
        inputs.append(
            AgentQuantityInput(
                slug=bare,
                unit=leaf_quantity.unit,
                default=None if default is None else default.value,
            )
        )
    return AgentQuantity(
        slug=slug,
        symbol=quantity.symbol,
        unit=quantity.unit,
        meaning=_meaning(model, slug),
        inputs=inputs,
        long_run=bool(subtree.long_run_nodes()),
        surface_selection=_surface_selection(slug),
    )


def _input_quantity(slug: str) -> AgentQuantity:
    """An input or target of the canon, listed so a caller can find its name."""
    namespace = _model().namespaces[_NAMESPACE]
    quantity = namespace.quantities[slug]
    default = namespace.defaults.get(slug)
    return AgentQuantity(
        slug=slug,
        symbol=quantity.symbol,
        unit=quantity.unit,
        meaning=_meaning(_model(), slug),
        kind="target" if quantity.role == "target" else "input",
        default=None if default is None else default.value,
        inputs=[],
        long_run=False,
    )


def _computable_slugs() -> list[str]:
    quantities = _model().namespaces[_NAMESPACE].quantities
    return sorted(
        slug
        for slug, q in quantities.items()
        if q.role in ("derived", "output") and q.type in ("scalar", "per_control_surface", "curve")
    )


def _input_slugs() -> list[str]:
    quantities = _model().namespaces[_NAMESPACE].quantities
    return sorted(
        slug
        for slug, q in quantities.items()
        if q.role in ("input", "target") and q.type == "scalar"
    )


def list_quantities(text: str | None = None, include_inputs: bool = False) -> list[AgentQuantity]:
    """The computable canon quantities, optionally with the inputs, filtered by a text."""
    needle = (text or "").strip().lower()
    found = [_quantity(slug) for slug in _computable_slugs()]
    if include_inputs:
        found += [_input_quantity(slug) for slug in _input_slugs()]
    if not needle:
        return found
    return [q for q in found if needle in q.slug.lower() or needle in q.meaning.lower()]


def list_quantities_answer(
    text: str | None = None, include_inputs: bool = False
) -> AgentQuantityList:
    return AgentQuantityList(quantities=list_quantities(text, include_inputs))


def _article(word: str) -> str:
    return "an" if word[0] in "aeiou" else "a"


def _not_served(slug: str) -> AgentMessage:
    """Why a requested slug is not computed: not in the canon, an input, or a shape not served."""
    quantity = _model().namespaces[_NAMESPACE].quantities.get(slug)
    if quantity is None:
        return AgentMessage(
            code="unknown_quantity",
            message=f"`{slug}` is not a quantity of the canon.",
            hint=LIST_QUANTITIES_HINT,
        )
    if quantity.role in ("input", "target") and quantity.type == "scalar":
        return AgentMessage(
            code="input_not_output",
            message=f"`{slug}` is {_article(quantity.role)} {quantity.role} "
            f"({quantity.unit}), not a result: pass it in `values`, it is not computed.",
            hint="Call list_quantities with include_inputs=true for its unit and default.",
        )
    return AgentMessage(
        code="not_served",
        message=f"`{slug}` is {_article(quantity.role)} {quantity.role} of type "
        f"{quantity.type}, which this interface "
        "does not serve: only scalars, curves and per-control-surface quantities are computed.",
        hint=LIST_QUANTITIES_HINT,
    )


def _standalone(number: float, message: str) -> re.Pattern[str] | None:
    """A pattern for the number as a token of the message, or None if it does not occur as one."""
    pattern = re.compile(rf"(?<![\w.]){re.escape(str(number))}(?![\w]|\.\d)")
    return pattern if pattern.search(message) else None


def _location_split(warning: KernelWarning) -> tuple[str, str | None]:
    """The warning's message with its places and values replaced by <key>, and them as one text.

    A place is a string of the warning's ``detail`` that the message quotes; a value is a number
    of the ``detail`` that the message writes. Two warnings with the same masked message differ
    only in these.
    """
    message = warning.message
    found: dict[str, str] = {}
    strings = {
        key: value
        for key, value in warning.detail.items()
        if isinstance(value, str) and len(value) >= 3 and value in message
    }
    for key, value in sorted(strings.items(), key=lambda item: -len(item[1])):
        message = message.replace(value, f"<{key}>")
        found[key] = value
    for key, value in warning.detail.items():
        if isinstance(value, bool) or not isinstance(value, int | float):
            continue
        pattern = _standalone(value, message)
        if pattern is not None:
            message = pattern.sub(f"<{key}>", message)
            found[key] = str(value)
    if not found:
        return warning.message, None
    if len(found) == 1 and next(iter(found)) in strings:
        return message, next(iter(found.values()))
    return message, ", ".join(f"{key}={value}" for key, value in found.items())


def group_warnings(warnings: Iterable[KernelWarning]) -> list[AgentMessage]:
    """The warnings with identical ones that differ only by place merged into one entry.

    The entry keeps code and severity and lists the places; the message of a merged entry writes
    ``<key>`` where the place goes. A warning without a place is merged only with an equal one.
    """
    groups: dict[tuple[str, str, str], tuple[KernelWarning, list[str]]] = {}
    for warning in warnings:
        message, place = _location_split(warning)
        key = (str(warning.severity), warning.code, message)
        first, places = groups.setdefault(key, (warning, []))
        if place is not None and place not in places:
            places.append(place)
    out = []
    for (severity, code, message), (first, places) in groups.items():  # first: its own message
        merged = len(places) > 1
        out.append(
            AgentMessage(
                code=f"{severity}:{code}",
                message=message if merged else first.message,
                locations=places if merged else None,
            )
        )
    return out


def _inputs_used(
    slug: str,
    values: dict[str, float],
    mass_kg: float | None,
    provenance: Provenance,
) -> list[AgentInputUsed]:
    """The scalar inputs a quantity read, with value, unit and where each value came from.

    The kernel result does not name the inputs of one quantity: its provenance lists the canon
    defaults of the whole call, and the aircraft's own scalar is its mass. This reads the
    quantity's inputs from the canon graph and takes each value from the caller, the aircraft
    or the canon default, in that order.
    """
    namespace = _model().namespaces[_NAMESPACE]
    defaults = {d.slug: d for d in provenance.defaults_used}
    used = []
    for leaf in _graph().subtree([slug]).leaf_inputs:
        bare = leaf.split(":", 1)[1]
        quantity = namespace.quantities[bare]
        if quantity.type != "scalar":
            continue
        default = defaults.get(bare)
        canon_default = namespace.defaults.get(bare)
        if bare in values:
            used.append(
                AgentInputUsed(slug=bare, value=values[bare], unit=quantity.unit, origin="caller")
            )
        elif bare == canon_aeroplane_input.MASS_SLUG and mass_kg is not None:
            used.append(
                AgentInputUsed(slug=bare, value=mass_kg, unit=quantity.unit, origin="aircraft")
            )
        elif default is not None:
            used.append(
                AgentInputUsed(
                    slug=bare,
                    value=default.value,
                    unit=default.unit,
                    origin="canon_default",
                    source=default.source,
                )
            )
        elif canon_default is not None:
            used.append(
                AgentInputUsed(
                    slug=bare,
                    value=canon_default.value,
                    unit=canon_default.unit,
                    origin="canon_default",
                    source=canon_default.source,
                )
            )
    return used


def numeric_detail(detail: dict[str, JsonValue]) -> dict[str, float] | None:
    """The numeric facts of a kernel error detail (gh-1593), or ``None`` if it has none.

    ADR 0019: the agent interface passes plain numbers by name and nothing else, so no internal
    path, object name or structure leaves through ``detail``; the message carries the rest.
    """
    numbers = {
        key: float(value)
        for key, value in detail.items()
        if isinstance(value, int | float) and not isinstance(value, bool)
    }
    return numbers or None


def _shape(result: QuantityResult) -> AgentQuantityResult:
    interval = result.interval
    return AgentQuantityResult(
        slug=result.slug,
        status=result.status.value,
        value=result.value,
        unit=result.unit,
        interval=None
        if interval is None
        else AgentInterval(min=interval.min, max=interval.max, worlds=dict(interval.worlds)),
        per_surface=result.surfaces,
        curve=None if result.curve is None else result.curve.model_dump(mode="json"),
        reason=None
        if result.reason is None
        else AgentMessage(code=result.reason.code.value, message=result.reason.message),
        error=None
        if result.error is None
        else AgentMessage(
            code=result.error.code,
            message=result.error.message,
            hint=result.error.hint,
            detail=numeric_detail(result.error.detail),
        ),
        warnings=group_warnings(result.warnings),
    )


def _add_design_speed_hint(
    shaped: AgentQuantityResult, result: QuantityResult, loads: dict[str, Any] | None
) -> None:
    """Name the design case in the hint of a load quantity that misses ``flight-speed`` (gh-1543).

    The kernel's message stays as it is; only the hint is extended.
    """
    error = result.error
    if (
        shaped.error is None
        or error is None
        or error.code != "missing_input"
        or result.slug not in canon_design_load_check.load_quantities()
        or "flight-speed" not in (error.detail.get("inputs") or [])
    ):
        return
    extra = canon_design_load_check.missing_speed_hint(loads)
    if extra is not None:
        shaped.error.hint = f"{shaped.error.hint} {extra}" if shaped.error.hint else extra


def stored_mass_kg(db: Session, aircraft_id: str) -> float | None:
    """The aircraft's stored mass: the ``mass`` design assumption (``put_geometry`` sets it from the
    document's ``total_mass_kg``), or ``None`` without one."""
    return canon_aeroplane_input.effective_mass_kg(db, _aeroplane(db, aircraft_id))


def _distinct(messages: Iterable[AgentMessage]) -> list[AgentMessage]:
    """The messages without repeats: one per code and text, in first-seen order."""
    seen: dict[tuple[str, str], AgentMessage] = {}
    for message in messages:
        seen.setdefault((message.code, message.message), message)
    return list(seen.values())


async def compute(
    db: Session,
    aircraft_id: str,
    quantities: list[str],
    values: dict[str, float] | None = None,
    include_long_runs: bool = False,
) -> AgentComputeResult:
    """Compute canon quantities of a stored aeroplane through the canon service."""
    aeroplane = _aeroplane(db, aircraft_id)
    state = _state(_document(db, aeroplane))
    requested = list(dict.fromkeys(quantities))
    valid = set(_computable_slugs())
    served = [slug for slug in requested if slug in valid]
    refused = {slug: _not_served(slug) for slug in requested if slug not in valid}
    caller_values = values or {}
    response = None
    if served or not refused:
        request = CanonComputeRequest(
            aircraft=CanonAeroplaneRef(aeroplane=aeroplane.uuid),
            quantities=served,
            values=caller_values,
            include_long_runs=include_long_runs,
        )
        try:
            response = await canon_service.compute_canon(request, db)
        except ServiceException as exc:
            raise AgentInterfaceError(f"The computation was refused: {exc.message}") from exc
    mass_kg = canon_aeroplane_input.effective_mass_kg(db, aeroplane)
    design_loads = (aeroplane.design_requirements or {}).get("loads")
    by_slug: dict[str, AgentQuantityResult] = {}
    if response is not None:
        for kernel_result in response.quantities:
            shaped = _shape(kernel_result)
            _add_design_speed_hint(shaped, kernel_result, design_loads)
            if kernel_result.status is QuantityStatus.OK:
                shaped.inputs_used = _inputs_used(
                    kernel_result.slug, caller_values, mass_kg, response.provenance
                )
            by_slug[kernel_result.slug] = shaped
    for slug, message in refused.items():
        by_slug[slug] = AgentQuantityResult(slug=slug, status="error", error=message)
    ordered = [by_slug[slug] for slug in requested if slug in by_slug]
    return AgentComputeResult(
        aircraft_id=str(aeroplane.uuid),
        state=state,
        quantities=ordered,
        input_errors=[]
        if response is None
        else _distinct(
            AgentMessage(code=e.code, message=e.message, hint=e.hint) for e in response.input_errors
        ),
        warnings=[]
        if response is None
        else [
            AgentMessage(code=f"{w.severity}:{w.code}", message=w.message)
            for w in response.input_warnings
        ],
        needs_confirmation=[] if response is None else response.needs_confirmation,
    )

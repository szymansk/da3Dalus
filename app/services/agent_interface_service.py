"""Service behind the agent-facing MCP interface (gh-1536).

Shapes the answers of existing services for an agent; it computes nothing itself (ADR 0022).
Failures raise :class:`AgentInterfaceError`, whose message says how to recover.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

from aero_kernel.canon.load import load_canon_model
from aero_kernel.canon.model import CanonModel
from aero_kernel.graph import CanonGraph
from aero_kernel.schema import QuantityResult
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import InternalError, ServiceException
from app.schemas.agent_interface import (
    AgentAircraft,
    AgentAircraftList,
    AgentCreatedAircraft,
    AgentComputeResult,
    AgentGeometry,
    AgentInterval,
    AgentMessage,
    AgentQuantity,
    AgentQuantityInput,
    AgentQuantityList,
    AgentQuantityResult,
    AgentState,
)
from app.schemas.canon import CanonAeroplaneRef, CanonComputeRequest
from app.services import (
    aeroplane_service,
    canon_aeroplane_input,
    canon_service,
    geometry_import_service,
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
            aeroplane, db, inline_airfoils=inline_airfoils
        )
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
        airfoils: ``inline`` gives each airfoil the application resolves as its contour, so the
            document is self-contained; ``reference`` keeps the stored references.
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
        warnings=[
            AgentMessage(code=f"{w.severity}:{w.code}", message=w.message) for w in created.warnings
        ],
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
    )


def _computable_slugs() -> list[str]:
    quantities = _model().namespaces[_NAMESPACE].quantities
    return sorted(
        slug
        for slug, q in quantities.items()
        if q.role in ("derived", "output") and q.type in ("scalar", "per_control_surface", "curve")
    )


def list_quantities(text: str | None = None) -> list[AgentQuantity]:
    """The computable canon quantities, optionally filtered by a text in slug or meaning."""
    needle = (text or "").strip().lower()
    found = [_quantity(slug) for slug in _computable_slugs()]
    if not needle:
        return found
    return [q for q in found if needle in q.slug.lower() or needle in q.meaning.lower()]


def list_quantities_answer(text: str | None = None) -> AgentQuantityList:
    return AgentQuantityList(quantities=list_quantities(text))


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
            code=result.error.code, message=result.error.message, hint=result.error.hint
        ),
        warnings=[
            AgentMessage(code=f"{w.severity}:{w.code}", message=w.message) for w in result.warnings
        ],
    )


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
    valid = set(_computable_slugs())
    unknown = [slug for slug in quantities if slug not in valid]
    if unknown:
        raise AgentInterfaceError(
            f"Unknown quantity: {', '.join(f'`{s}`' for s in unknown)}. {LIST_QUANTITIES_HINT}"
        )
    aeroplane = _aeroplane(db, aircraft_id)
    state = _state(_document(db, aeroplane))
    request = CanonComputeRequest(
        aircraft=CanonAeroplaneRef(aeroplane=aeroplane.uuid),
        quantities=quantities,
        values=values or {},
        include_long_runs=include_long_runs,
    )
    try:
        response = await canon_service.compute_canon(request, db)
    except ServiceException as exc:
        raise AgentInterfaceError(f"The computation was refused: {exc.message}") from exc
    return AgentComputeResult(
        aircraft_id=str(aeroplane.uuid),
        state=state,
        quantities=[_shape(q) for q in response.quantities],
        input_errors=_distinct(
            AgentMessage(code=e.code, message=e.message, hint=e.hint) for e in response.input_errors
        ),
        needs_confirmation=response.needs_confirmation,
    )

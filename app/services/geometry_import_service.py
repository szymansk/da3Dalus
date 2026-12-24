"""Create a new aircraft from one AIRPLANE-GEOMETRY document (gh-1540; format version 5, gh-1535).

The document is checked in full before anything is written, by the checks that already exist and
in this order, each stage reporting every violation it finds:

1. the published JSON schema (``docs/geometry-format``), the name (no aircraft may carry it yet),
   the keys of ``wings`` and ``fuselages`` against the ``name`` inside, fields this way of
   writing does not take (``step_path``, ``solid_step_path``: storage paths, ADR 0019), and the
   rules of the version 5 and 7 members the schema cannot express (``installation_document_service``);
2. the application's own schema (``AeroplaneSchema``), as the REST writes check it;
3. the aero kernel's input model and its geometry rules (``validate_aircraft``), so the new
   aircraft is one the kernel computes with.

Then everything is written in one transaction through the services the REST handlers call, with
their side effects (surface-type check, spar vectors, component-tree groups, change hook), then
the installations, materials and design requirements (``installation_document_service``). An
inline airfoil is stored as a ``.dat`` file named by its contour, so equal contours share one file
and none is overwritten; the files are written first, because the spar vectors read them, and
the ones this call created are removed again if anything after them fails.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema
from aero_kernel.reference_fleet import read_selig_coordinates
from aero_kernel.schema import KernelWarning
from aero_kernel.validate import validate_aircraft
from jsonschema.exceptions import best_match
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

from app import schemas
from app.core.config import AIRFOILS_DIR
from app.core.exceptions import ConflictError, ValidationError
from app.models.aeroplanemodel import AeroplaneModel
from app.schemas.agent_interface import AgentViolation
from app.services import (
    aeroplane_service,
    airfoil_service,
    canon_aeroplane_input,
    fuselage_service,
    installation_document_service,
    tessellation_hooks,
    wing_service,
)

logger = logging.getLogger(__name__)

FORMAT_SCHEMA = (
    Path(__file__).resolve().parents[2] / "docs/geometry-format/airplane-geometry.schema.json"
)
AIRFOIL_REFERENCE_PREFIX = "./components/airfoils/"
INLINE_AIRFOIL_STEM = "airfoil"
_HASH_DIGITS = 12
_KERNEL_ROOT = canon_aeroplane_input.AIRPLANE_PATH
_MAX_MESSAGE = 300
_NOT_ACCEPTED_FIELDS = ("step_path", "solid_step_path")


class GeometryRefused(Exception):
    """The document was refused before anything was written; every violation is listed."""

    def __init__(self, violations: list[AgentViolation]) -> None:
        super().__init__("; ".join(f"{v.path}: {v.message}" for v in violations))
        self.violations = violations


@dataclass(frozen=True)
class CreatedAircraft:
    """The aircraft a document created and the kernel's caveats about its geometry."""

    uuid: Any
    warnings: tuple[KernelWarning, ...]


@dataclass
class _AirfoilFile:
    """An inline airfoil and the file it is stored in."""

    file_name: str
    coordinates: list[list[float]]


@lru_cache(maxsize=1)
def _format_validator() -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(json.loads(FORMAT_SCHEMA.read_text(encoding="utf-8")))


def _violation(code: str, path: str, message: str) -> AgentViolation:
    if len(message) > _MAX_MESSAGE:
        message = message[: _MAX_MESSAGE - 3] + "..."
    return AgentViolation(code=code, path=path, message=message)


def _path(location: Sequence[int | str]) -> str:
    """A location in the document in the input path notation: ``wings["Main"].x_secs[0].chord``."""
    return canon_aeroplane_input.input_path(list(location))


def _float_coordinates(coordinates: Sequence[Sequence[float]]) -> list[list[float]]:
    return [[float(x), float(y)] for x, y in coordinates]


def inline_airfoil_file_name(coordinates: Sequence[Sequence[float]]) -> str:
    """The file an inline contour is stored in: ``airfoil-<12 hex of the contour's SHA-256>.dat``.

    The hash is taken over the compact JSON of the points as floats, so ``1`` and ``1.0`` name the
    same file. The inline form carries no name, so the stem is always ``airfoil``.
    """
    canonical = json.dumps(_float_coordinates(coordinates), separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:_HASH_DIGITS]
    return f"{INLINE_AIRFOIL_STEM}-{digest}.dat"


def _dat_content(file_name: str, coordinates: list[list[float]]) -> bytes:
    """A Selig file whose points read back exactly (``repr`` of each float)."""
    lines = [Path(file_name).stem] + [f"{x!r} {y!r}" for x, y in coordinates]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _x_secs(document: dict[str, Any]) -> Iterator[tuple[str, int, dict[str, Any]]]:
    wings = document.get("wings") or {}
    for key, wing in wings.items():
        for index, x_sec in enumerate(wing.get("x_secs") or []):
            yield key, index, x_sec


# --- stage 1: format, name, keys, refused fields -------------------------------------------------


def _schema_violations(document: dict[str, Any]) -> list[AgentViolation]:
    violations = []
    for error in _format_validator().iter_errors(document):
        detail = best_match(error.context) if error.context else error
        violations.append(
            _violation(f"schema:{detail.validator}", _path(detail.absolute_path), detail.message)
        )
    return violations


def _name_violations(db: Session, document: dict[str, Any]) -> list[AgentViolation]:
    name = document.get("name")
    if not isinstance(name, str):
        return []  # the schema reports it
    if db.query(AeroplaneModel.id).filter(AeroplaneModel.name == name).first() is not None:
        return [
            _violation(
                "name_taken",
                "name",
                f"An aircraft named {name!r} exists already; choose another name. put_geometry "
                "always creates a new aircraft and never replaces one.",
            )
        ]
    return []


def _key_violations(document: dict[str, Any]) -> list[AgentViolation]:
    violations = []
    for group in ("wings", "fuselages"):
        for key, body in (document.get(group) or {}).items():
            if isinstance(body, dict) and "name" in body and body["name"] != key:
                violations.append(
                    _violation(
                        "name_mismatch",
                        _path((group, key, "name")),
                        f"The name {body['name']!r} differs from its key {key!r}; the key is "
                        "the name, give both the same value.",
                    )
                )
    return violations


def _refused_field_violations(document: dict[str, Any]) -> list[AgentViolation]:
    violations = []
    for key, body in (document.get("fuselages") or {}).items():
        for name in _NOT_ACCEPTED_FIELDS:
            if isinstance(body, dict) and body.get(name) is not None:
                violations.append(
                    _violation(
                        "not_accepted",
                        _path(("fuselages", key, name)),
                        f"{name} is a storage path of an imported body and is not accepted "
                        "here; remove the field or set it to null.",
                    )
                )
    return violations


# --- stage 2: the application's schema -----------------------------------------------------------


def _planned_airfoils(document: dict[str, Any]) -> dict[tuple[str, int], _AirfoilFile]:
    """The file each inline airfoil will be stored in, by (wing key, section index)."""
    planned = {}
    for key, index, x_sec in _x_secs(document):
        airfoil = x_sec.get("airfoil")
        if isinstance(airfoil, dict):
            coordinates = _float_coordinates(airfoil["coordinates"])
            planned[(key, index)] = _AirfoilFile(inline_airfoil_file_name(coordinates), coordinates)
    return planned


def _stored_form(
    document: dict[str, Any], planned: dict[tuple[str, int], _AirfoilFile]
) -> dict[str, Any]:
    """The document as it will be stored: each inline airfoil replaced by its file reference."""
    stored = copy.deepcopy(document)
    for key, index, x_sec in _x_secs(stored):
        if (key, index) in planned:
            x_sec["airfoil"] = AIRFOIL_REFERENCE_PREFIX + planned[(key, index)].file_name
    return stored


def _application_schema(stored: dict[str, Any]) -> schemas.AeroplaneSchema:
    try:
        return schemas.AeroplaneSchema.model_validate(stored)
    except PydanticValidationError as exc:
        raise GeometryRefused(
            [
                _violation(d["type"], _path(d["loc"]), d["msg"])
                for d in exc.errors(include_url=False, include_context=False)
            ]
        ) from exc


# --- stage 3: the kernel -------------------------------------------------------------------------


def _document_path(kernel_path: str) -> str:
    """A kernel input path (``airplane.wings[...]``) as a path in the document."""
    if kernel_path == _KERNEL_ROOT:
        return ""
    return kernel_path.removeprefix(f"{_KERNEL_ROOT}.")


def _kernel_check(document: dict[str, Any]) -> tuple[KernelWarning, ...]:
    """Run the kernel's input model and geometry rules; return their warnings or refuse."""
    for_kernel = copy.deepcopy(document)
    for _key, _index, x_sec in _x_secs(for_kernel):
        if isinstance(x_sec.get("airfoil"), str):
            x_sec["airfoil"] = canon_aeroplane_input.inline_airfoil(x_sec["airfoil"])
    try:
        aircraft = canon_aeroplane_input.kernel_input(for_kernel, {})
    except ValidationError as exc:
        raise GeometryRefused(
            [
                _violation(e["code"], _document_path(e["input_path"]), e["message"])
                for e in exc.details["input_errors"]
            ]
        ) from exc
    validation = validate_aircraft(aircraft)
    if validation.errors:
        raise GeometryRefused(
            [
                _violation(
                    e.code,
                    _document_path(e.input_path or _KERNEL_ROOT),
                    _with_airfoil_advice(e.code, e.message, e.hint),
                )
                for e in validation.errors
            ]
        )
    return validation.warnings


def _with_airfoil_advice(code: str, message: str, hint: str | None) -> str:
    text = f"{message} {hint}" if hint else message
    if code == "unresolved_airfoil":
        text += ' This instance has no such airfoil file: give the contour inline as {"coordinates": [[x, y], ...]}.'
    return text


# --- writing -------------------------------------------------------------------------------------


def _write_airfoils(planned: dict[tuple[str, int], _AirfoilFile], created: list[Path]) -> None:
    """Store each distinct inline contour; add each file this call creates to ``created``."""
    for entry in {p.file_name: p for p in planned.values()}.values():
        target = AIRFOILS_DIR / entry.file_name
        if target.is_file():
            if read_selig_coordinates(target) != entry.coordinates:
                raise ConflictError(
                    message=f"The airfoil file {entry.file_name} exists with another contour.",
                    details={"file_name": entry.file_name},
                )
            continue
        airfoil_service.save_airfoil_dat(
            AIRFOILS_DIR, entry.file_name, _dat_content(entry.file_name, entry.coordinates), False
        )
        created.append(target)


def _parents_first(fuselages: dict[str, schemas.FuselageSchema]) -> list[str]:
    """The body names with every body after the body it is attached to (no cycles: checked)."""
    order: list[str] = []
    while len(order) < len(fuselages):
        for name, body in fuselages.items():
            if name in order:
                continue
            if body.attached_to is None or body.attached_to in order:
                order.append(name)
    return order


def _write(db: Session, plane: schemas.AeroplaneSchema) -> AeroplaneModel:
    aeroplane = aeroplane_service.create_aeroplane(db, plane.name)
    aeroplane.xyz_ref = list(plane.xyz_ref) if plane.xyz_ref is not None else None
    if plane.total_mass_kg is not None:
        aeroplane_service.set_aeroplane_mass(db, aeroplane.uuid, plane.total_mass_kg)
    for name, wing in (plane.wings or {}).items():
        wing_service.create_wing_from_document(db, aeroplane.uuid, name, wing)
        tessellation_hooks.on_wing_changed(db, aeroplane.uuid, name)
    fuselages = dict(plane.fuselages or {})
    for name in _parents_first(fuselages):
        fuselage_service.create_fuselage(db, aeroplane.uuid, name, fuselages[name])
    db.flush()
    return aeroplane


def create_aircraft(db: Session, document: dict[str, Any]) -> CreatedAircraft:
    """Create a new aircraft from a geometry document and commit it.

    Args:
        db: The session; committed on success, rolled back on any failure.
        document: The AIRPLANE-GEOMETRY document (format version 5), lengths in metres.

    Returns:
        The new aircraft's id and the kernel's warnings about its geometry.

    Raises:
        GeometryRefused: If the document breaks a rule; nothing was written.
        Exception: Whatever failed while writing; the transaction is rolled back and the airfoil
            files this call created are removed.
    """
    stage_one = (
        _schema_violations(document)
        + _name_violations(db, document)
        + _key_violations(document)
        + _refused_field_violations(document)
        + installation_document_service.violations(db, document)
    )
    if stage_one:
        raise GeometryRefused(stage_one)
    geometry = installation_document_service.geometry_only(document)
    planned = _planned_airfoils(geometry)
    plane = _application_schema(_stored_form(geometry, planned))
    warnings = _kernel_check(geometry)

    created: list[Path] = []
    try:
        _write_airfoils(planned, created)
        aeroplane = _write(db, plane)
        installation_document_service.write(db, aeroplane, document)
        uuid = aeroplane.uuid
        db.commit()
    except Exception:
        db.rollback()
        for path in created:
            path.unlink(missing_ok=True)
        logger.warning("put_geometry rolled back; removed %d new airfoil files", len(created))
        raise
    logger.info("Created aircraft %s from a geometry document", uuid)
    return CreatedAircraft(uuid=uuid, warnings=warnings)

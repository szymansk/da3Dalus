"""Installations, materials and design requirements of the geometry document (format version 5).

gh-1535 and gh-1543, step 1: the format, the storage and the round trip. Nothing here computes.
The airframe masses of format version 7 (``structure_mass``) live in
``structure_mass_document_service``; this module is the one entry point for checking, writing and
reading every non-geometry member.

Where each part of the document is stored:

- **installations**: one ``cots`` node of the component tree per entry, the single store of
  positions (ADR 0022). The node's ``name`` is the installation's name; ``selection_source`` marks
  it as an installation; ``pos_*`` (mm) and ``rot_*`` (deg) are the pose in the aeroplane frame,
  absolute; the node is placed exactly when ``placement_status`` is set; ``attached_to`` is the
  parent, the synced group of that wing or fuselage; ``drives`` is ``drives_wing`` / ``drives_role``.
  ``kind``, ``part``, ``mass_kg``, ``size_m`` and ``specs`` are a library component (``components``
  row), reused when one with the same type, name, mass, bounding box and specs exists, otherwise
  created; an existing row is never changed. Without ``part`` the component is named after the
  installation, and that name is then reported as ``part``.
- **materials**: library components of type ``material`` with ``bending_strength_mpa`` and
  ``bending_strength_source``; the strength is shifted Pa <-> MPa on its decimal form, exactly.
  A material the instance has under the same name is reused when it reads back equal, else the
  document is refused.
- **design_requirements**: the ``aeroplanes.design_requirements`` JSON column, as given.

The component-tree nodes that are not installations (structure groups, CAD shapes, nodes made in
the UI, and the servo nodes synced from a trailing-edge device, whose servo the document already
carries in the device) are not part of the document.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from typing import Any

from sqlalchemy.orm import Session

from app.converters.exact_units import scale_exact
from app.core.exceptions import ValidationError
from app.models.aeroplanemodel import AeroplaneModel
from app.models.component import ComponentModel
from app.models.component_tree import ComponentTreeNodeModel
from app.schemas.agent_interface import AgentViolation
from app.services import canon_aeroplane_input, structure_mass_document_service

# The top-level members that are not geometry (format versions 5 and 7): the kernel's geometry
# model does not take them, so they are taken off before the geometry checks.
NON_GEOMETRY_KEYS = (
    "installations",
    "materials",
    "design_requirements",
    structure_mass_document_service.KEY,
)

# Installation kind -> component type of the library, and back.
TYPE_OF_KIND = {
    "battery": "battery",
    "motor": "brushless_motor",
    "propeller": "propeller",
    "esc": "esc",
    "receiver": "receiver",
    "flight_controller": "flight_controller",
    "servo": "servo",
    "landing_gear": "landing_gear",
    "ballast": "ballast",
    "other": "generic",
}
KIND_OF_TYPE = {component_type: kind for kind, component_type in TYPE_OF_KIND.items()}

_GROUP_PREFIXES = ("wing:", "fuselage:")
_MM = 3  # m -> mm, kg -> g
_MPA = -6  # Pa -> MPa


def geometry_only(document: dict[str, Any]) -> dict[str, Any]:
    """The document without its non-geometry members, for the geometry checks."""
    return {key: value for key, value in document.items() if key not in NON_GEOMETRY_KEYS}


# --- checks beyond the schema -------------------------------------------------------------------


def _violation(code: str, path: str, message: str) -> AgentViolation:
    return AgentViolation(code=code, path=path, message=message)


def _path(*location: int | str) -> str:
    return canon_aeroplane_input.input_path(list(location))


def _material_path(name: str) -> str:
    return f"materials[{json.dumps(name, ensure_ascii=False)}]"


def _keys(document: dict[str, Any], group: str) -> set[str]:
    bodies = document.get(group)
    return set(bodies) if isinstance(bodies, dict) else set()


def _entries(document: dict[str, Any]) -> Iterator[tuple[int, dict[str, Any]]]:
    installations = document.get("installations")
    if isinstance(installations, list):
        for index, entry in enumerate(installations):
            if isinstance(entry, dict):
                yield index, entry


def _attachment_violations(
    index: int, entry: dict[str, Any], wings: set[str], fuselages: set[str]
) -> list[AgentViolation]:
    found = []
    attached = entry.get("attached_to")
    if isinstance(attached, str):
        if attached in wings and attached in fuselages:
            found.append(
                _violation(
                    "ambiguous_attachment",
                    _path("installations", index, "attached_to"),
                    f"{attached!r} is the key of a wing and of a fuselage; rename one of them.",
                )
            )
        elif attached not in wings and attached not in fuselages:
            found.append(
                _violation(
                    "unknown_attachment",
                    _path("installations", index, "attached_to"),
                    f"{attached!r} is no key of a wing or fuselage of this document.",
                )
            )
    drives = entry.get("drives")
    if isinstance(drives, dict) and isinstance(drives.get("wing"), str):
        if drives["wing"] not in wings:
            found.append(
                _violation(
                    "unknown_wing",
                    _path("installations", index, "drives", "wing"),
                    f"{drives['wing']!r} is no key of a wing of this document.",
                )
            )
    return found


def _table_violations(index: int, entry: dict[str, Any]) -> list[AgentViolation]:
    specs = entry.get("specs")
    table = specs.get("table") if isinstance(specs, dict) else None
    blocks = table.get("blocks") if isinstance(table, dict) else None
    found = []
    for number, block in enumerate(blocks if isinstance(blocks, list) else []):
        if not isinstance(block, dict):
            continue
        lengths = [len(block[k]) for k in ("j", "ct", "cp") if isinstance(block.get(k), list)]
        if len(lengths) == 3 and len(set(lengths)) > 1:
            found.append(
                _violation(
                    "table_length_mismatch",
                    _path("installations", index, "specs", "table", "blocks", number),
                    f"j, ct and cp have {lengths[0]}, {lengths[1]} and {lengths[2]} values; "
                    "they must have the same number.",
                )
            )
    return found


def _installation_violations(document: dict[str, Any]) -> list[AgentViolation]:
    wings, fuselages = _keys(document, "wings"), _keys(document, "fuselages")
    found: list[AgentViolation] = []
    first_use: dict[str, int] = {}
    for index, entry in _entries(document):
        name = entry.get("name")
        if isinstance(name, str):
            if name in first_use:
                found.append(
                    _violation(
                        "duplicate_name",
                        _path("installations", index, "name"),
                        f"The name {name!r} is used by installations[{first_use[name]}] already; "
                        "names are unique within the list.",
                    )
                )
            else:
                first_use[name] = index
        found += _attachment_violations(index, entry, wings, fuselages)
        found += _table_violations(index, entry)
    return found


def _requirement_violations(document: dict[str, Any]) -> list[AgentViolation]:
    requirements = document.get("design_requirements")
    target = requirements.get("cg_target") if isinstance(requirements, dict) else None
    if not isinstance(target, dict):
        return []
    forward, aft = target.get("x_forward_m"), target.get("x_aft_m")
    numbers = all(isinstance(v, int | float) and not isinstance(v, bool) for v in (forward, aft))
    if numbers and forward > aft:
        return [
            _violation(
                "cg_target_order",
                _path("design_requirements", "cg_target"),
                f"x_forward_m {forward} lies aft of x_aft_m {aft}; x_forward_m <= x_aft_m "
                "(x grows aft).",
            )
        ]
    return []


def _spar_materials(document: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    wings = document.get("wings")
    for wing in wings.values() if isinstance(wings, dict) else ():
        x_secs = wing.get("x_secs") if isinstance(wing, dict) else None
        for x_sec in x_secs if isinstance(x_secs, list) else ():
            spars = x_sec.get("spare_list") if isinstance(x_sec, dict) else None
            for spar in spars if isinstance(spars, list) else ():
                if isinstance(spar, dict) and isinstance(spar.get("material"), str):
                    names.add(spar["material"])
    return names


def _instance_material(db: Session, name: str) -> dict[str, Any] | None:
    """The instance's material of that name as the document writes it, or ``None`` if unknown.

    Raises:
        ValidationError: If several material components carry the name.
    """
    table = canon_aeroplane_input.materials_table(db, [name])
    if name not in table:
        return None
    return {k: v for k, v in table[name].items() if k in ("bending_strength_pa", "source")}


def _material_violations(db: Session, document: dict[str, Any]) -> list[AgentViolation]:
    materials = document.get("materials")
    if not isinstance(materials, dict):
        return []
    used = _spar_materials(document)
    found = []
    for name, entry in materials.items():
        path = _material_path(name)
        if name not in used:
            found.append(
                _violation(
                    "material_unused",
                    path,
                    f"No spar of this document names the material {name!r}; a key of materials "
                    "is the name a spar gives in `material`.",
                )
            )
            continue
        try:
            known = _instance_material(db, name)
        except ValidationError as exc:
            found.append(_violation("material_ambiguous", path, exc.message))
            continue
        if known is not None and known != entry:
            found.append(
                _violation(
                    "material_conflict",
                    path,
                    f"This instance has a material {name!r} with {known}; it is never changed. "
                    "Give the material another name in the spars and here, or take the instance's "
                    "values.",
                )
            )
    return found


def violations(db: Session, document: dict[str, Any]) -> list[AgentViolation]:
    """Every rule of the non-geometry members the JSON schema cannot express, with code and path.

    Defensive about types: it runs next to the schema check and must not fail on what the schema
    reports.
    """
    return (
        _installation_violations(document)
        + _requirement_violations(document)
        + _material_violations(db, document)
        + structure_mass_document_service.violations(document)
    )


# --- writing -------------------------------------------------------------------------------------


def _scaled(values: list[float] | None, power: int) -> list[float | None]:
    return [None, None, None] if values is None else [scale_exact(v, power) for v in values]


def library_component(db: Session, entry: dict[str, Any]) -> ComponentModel:
    """The library component of an installation: an equal one if the library has it, else a new one.

    Equal means the same component type, name, mass, bounding box and specs. A component of the
    same name that differs in any of them is left as it is, and a new one is created beside it.
    """
    component_type = TYPE_OF_KIND[entry["kind"]]
    name = entry.get("part") or entry["name"]
    mass_g = None if entry.get("mass_kg") is None else scale_exact(entry["mass_kg"], _MM)
    bbox = _scaled(entry.get("size_m"), _MM)
    specs = copy.deepcopy(entry.get("specs") or {})
    candidates = (
        db.query(ComponentModel)
        .filter(ComponentModel.component_type == component_type, ComponentModel.name == name)
        .order_by(ComponentModel.id)
        .all()
    )
    for row in candidates:
        if (
            row.mass_g == mass_g
            and [row.bbox_x_mm, row.bbox_y_mm, row.bbox_z_mm] == bbox
            and (row.specs or {}) == specs
        ):
            return row
    row = ComponentModel(
        name=name,
        component_type=component_type,
        mass_g=mass_g,
        bbox_x_mm=bbox[0],
        bbox_y_mm=bbox[1],
        bbox_z_mm=bbox[2],
        specs=specs,
    )
    db.add(row)
    db.flush()
    return row


def _group_ids(db: Session, aircraft_id: str) -> dict[str, int]:
    """The synced wing and fuselage groups of an aircraft by their ``synced_from``."""
    rows = (
        db.query(ComponentTreeNodeModel.id, ComponentTreeNodeModel.synced_from)
        .filter(
            ComponentTreeNodeModel.aeroplane_id == aircraft_id,
            ComponentTreeNodeModel.node_type == "group",
            ComponentTreeNodeModel.synced_from.isnot(None),
        )
        .all()
    )
    return {synced_from: node_id for node_id, synced_from in rows}


def _parent_id(
    groups: dict[str, int], document: dict[str, Any], attached: str | None
) -> int | None:
    if attached is None:
        return None
    group = "wing" if attached in _keys(document, "wings") else "fuselage"
    return groups[f"{group}:{attached}"]


def _write_installations(db: Session, aeroplane: AeroplaneModel, document: dict[str, Any]) -> None:
    aircraft_id = str(aeroplane.uuid)
    groups = _group_ids(db, aircraft_id)
    for index, entry in _entries(document):
        component = library_component(db, entry)
        position = entry.get("position_m")
        rotation = entry.get("rotation_deg") or [0.0, 0.0, 0.0]
        placement = entry.get("placement") if position is not None else None
        pos_mm = [0.0, 0.0, 0.0] if position is None else _scaled(position, _MM)
        drives = entry.get("drives") or {}
        db.add(
            ComponentTreeNodeModel(
                aeroplane_id=aircraft_id,
                parent_id=_parent_id(groups, document, entry.get("attached_to")),
                sort_index=index,
                node_type="cots",
                name=entry["name"],
                component_id=component.id,
                quantity=entry.get("quantity", 1),
                pos_x=pos_mm[0],
                pos_y=pos_mm[1],
                pos_z=pos_mm[2],
                rot_x=float(rotation[0]),
                rot_y=float(rotation[1]),
                rot_z=float(rotation[2]),
                selection_source=entry["source"],
                placement_status=None if placement is None else placement["status"],
                placement_source=None if placement is None else placement["source"],
                drives_wing=drives.get("wing"),
                drives_role=drives.get("role"),
            )
        )
    db.flush()


def _write_materials(db: Session, document: dict[str, Any]) -> None:
    for name, entry in (document.get("materials") or {}).items():
        if _instance_material(db, name) is not None:
            continue  # equal: checked before writing
        specs: dict[str, Any] = {
            "bending_strength_mpa": scale_exact(entry["bending_strength_pa"], _MPA)
        }
        if entry.get("source"):
            specs["bending_strength_source"] = entry["source"]
        db.add(ComponentModel(name=name, component_type="material", specs=specs))
        db.flush()


def write(db: Session, aeroplane: AeroplaneModel, document: dict[str, Any]) -> None:
    """Store the non-geometry members of a checked document for a new aeroplane (no commit).

    The wings and fuselages must be written first: an installation's parent is their synced group.
    """
    _write_materials(db, document)
    _write_installations(db, aeroplane, document)
    if document.get("design_requirements") is not None:
        aeroplane.design_requirements = copy.deepcopy(document["design_requirements"])
    structure_mass_document_service.write(aeroplane, document)
    db.flush()


# --- reading -------------------------------------------------------------------------------------


def _installation(
    node: ComponentTreeNodeModel, component: ComponentModel, groups: dict[int, str]
) -> dict[str, Any]:
    kind = KIND_OF_TYPE.get(component.component_type)
    if kind is None:
        raise ValidationError(
            message=f"The installation {node.name!r} refers to a component of type "
            f"{component.component_type!r}, which is no installation kind.",
            details={"installation": node.name, "component_type": component.component_type},
        )
    entry: dict[str, Any] = {
        "name": node.name,
        "kind": kind,
        "part": component.name,
        "quantity": node.quantity or 1,
    }
    if component.mass_g is not None:
        entry["mass_kg"] = scale_exact(component.mass_g, -_MM)
    bbox = [component.bbox_x_mm, component.bbox_y_mm, component.bbox_z_mm]
    if all(v is not None for v in bbox):
        entry["size_m"] = _scaled(bbox, -_MM)
    entry["source"] = node.selection_source
    rotation = [float(node.rot_x or 0.0), float(node.rot_y or 0.0), float(node.rot_z or 0.0)]
    if node.placement_status is not None:
        entry["position_m"] = _scaled([node.pos_x, node.pos_y, node.pos_z], -_MM)
        entry["rotation_deg"] = rotation
        entry["placement"] = {"status": node.placement_status, "source": node.placement_source}
    elif any(rotation):
        entry["rotation_deg"] = rotation
    parent = groups.get(node.parent_id) if node.parent_id is not None else None
    if parent is not None:
        entry["attached_to"] = parent.split(":", 1)[1]
    if node.drives_wing is not None:
        entry["drives"] = {"wing": node.drives_wing, "role": node.drives_role}
    if component.specs:
        entry["specs"] = copy.deepcopy(component.specs)
    return entry


def installations(db: Session, aeroplane: AeroplaneModel) -> list[dict[str, Any]]:
    """The installations of a stored aeroplane, in the order they were written.

    Raises:
        ValidationError: If an installation's library component is gone or of no installation kind.
    """
    aircraft_id = str(aeroplane.uuid)
    nodes = (
        db.query(ComponentTreeNodeModel)
        .filter(
            ComponentTreeNodeModel.aeroplane_id == aircraft_id,
            ComponentTreeNodeModel.node_type == "cots",
            ComponentTreeNodeModel.selection_source.isnot(None),
        )
        .order_by(ComponentTreeNodeModel.id)
        .all()
    )
    if not nodes:
        return []
    groups = {
        node_id: synced_from
        for synced_from, node_id in _group_ids(db, aircraft_id).items()
        if synced_from.startswith(_GROUP_PREFIXES)
    }
    entries = []
    for node in nodes:
        component = db.get(ComponentModel, node.component_id) if node.component_id else None
        if component is None:
            raise ValidationError(
                message=f"The installation {node.name!r} has no library component.",
                details={"installation": node.name},
            )
        entries.append(_installation(node, component, groups))
    return entries


def materials(db: Session, geometry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The materials the spars of a document name that the instance knows with a strength."""
    table = canon_aeroplane_input.materials_table(
        db, canon_aeroplane_input.spar_material_names(geometry)
    )
    return {
        name: {k: v for k, v in entry.items() if k in ("bending_strength_pa", "source")}
        for name, entry in table.items()
        if "bending_strength_pa" in entry
    }


def document_parts(
    db: Session, aeroplane: AeroplaneModel, geometry: dict[str, Any]
) -> dict[str, Any]:
    """The non-geometry members of a stored aeroplane's document; a member without content is left out.

    Args:
        db: The session.
        aeroplane: The stored aeroplane.
        geometry: Its geometry document (wings with spars), for the materials the spars name.
    """
    parts: dict[str, Any] = {}
    if found := installations(db, aeroplane):
        parts["installations"] = found
    if known := materials(db, geometry):
        parts["materials"] = known
    if aeroplane.design_requirements is not None:
        parts["design_requirements"] = copy.deepcopy(aeroplane.design_requirements)
    if (structure := structure_mass_document_service.read(aeroplane)) is not None:
        parts[structure_mass_document_service.KEY] = structure
    return parts

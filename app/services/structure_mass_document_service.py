"""The airframe masses of the geometry document, ``structure_mass`` (format version 7, gh-1535).

Each entry is the mass and centre of gravity of one airframe assembly: a whole wing, a fuselage
body, or one control surface of a wing on its own (``device``). The list is stored per aeroplane
exactly as given, in the JSON column ``aeroplanes.structure_mass``, beside ``design_requirements``:

- it is not an installed part, so it is not a ``cots`` node of the component tree (the plugin team
  and da3Dalus agreed on a list of its own, da3Dalus-plugins#23);
- it does not go onto the synced wing/fuselage group nodes either: their ``weight_override_g``
  belongs to the tree's own weight roll-up, and a control-surface entry has no node at all;
- it is written and read as a whole, so it needs no row identity of its own.

Nothing here computes; the agent tool ``balance`` reads the list (``balance_service``).
"""

from __future__ import annotations

import copy
from typing import Any

from app.models.aeroplanemodel import AeroplaneModel
from app.schemas.agent_interface import AgentViolation
from app.services import canon_aeroplane_input

KEY = "structure_mass"

# A trailing-edge device written without a role has the format's default role.
_DEFAULT_ROLE = "other"


def _violation(code: str, index: int, field: str | None, message: str) -> AgentViolation:
    location: list[int | str] = [KEY, index] + ([field] if field else [])
    return AgentViolation(
        code=code, path=canon_aeroplane_input.input_path(location), message=message
    )


def _bodies(document: dict[str, Any], group: str) -> dict[str, Any]:
    bodies = document.get(group)
    return bodies if isinstance(bodies, dict) else {}


def wing_device_roles(wing: Any) -> set[str]:
    """The roles of the trailing-edge devices a wing of the document carries."""
    roles: set[str] = set()
    x_secs = wing.get("x_secs") if isinstance(wing, dict) else None
    for x_sec in x_secs if isinstance(x_secs, list) else ():
        device = x_sec.get("trailing_edge_device") if isinstance(x_sec, dict) else None
        if isinstance(device, dict):
            roles.add(device.get("role") or _DEFAULT_ROLE)
    return roles


def entries(document: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    """The entries of the document's ``structure_mass`` that are objects, with their index."""
    found = document.get(KEY)
    if not isinstance(found, list):
        return []
    return [(index, entry) for index, entry in enumerate(found) if isinstance(entry, dict)]


def _attachment_violation(
    index: int, attached: str, wings: dict[str, Any], fuselages: dict[str, Any]
) -> AgentViolation | None:
    if attached in wings and attached in fuselages:
        return _violation(
            "ambiguous_attachment",
            index,
            "attached_to",
            f"{attached!r} is the key of a wing and of a fuselage; rename one of them.",
        )
    if attached not in wings and attached not in fuselages:
        return _violation(
            "unknown_attachment",
            index,
            "attached_to",
            f"{attached!r} is no key of a wing or fuselage of this document.",
        )
    return None


def _device_violation(
    index: int, attached: str, device: str, wings: dict[str, Any]
) -> AgentViolation | None:
    if attached not in wings:
        return _violation(
            "device_on_fuselage",
            index,
            "device",
            f"{attached!r} is a fuselage; a device entry belongs to a wing's control surface.",
        )
    roles = wing_device_roles(wings[attached])
    if device not in roles:
        present = ", ".join(sorted(roles)) or "none"
        return _violation(
            "unknown_device",
            index,
            "device",
            f"The wing {attached!r} has no trailing-edge device with the role {device!r} "
            f"(roles present: {present}).",
        )
    return None


def violations(document: dict[str, Any]) -> list[AgentViolation]:
    """Every rule of ``structure_mass`` the JSON schema cannot express, each with code and path.

    Defensive about types: it runs next to the schema check and must not fail on what the schema
    reports.
    """
    wings, fuselages = _bodies(document, "wings"), _bodies(document, "fuselages")
    found: list[AgentViolation] = []
    first_use: dict[tuple[str, str | None], int] = {}
    for index, entry in entries(document):
        attached, device = entry.get("attached_to"), entry.get("device")
        if not isinstance(attached, str):
            continue
        key = (attached, device if isinstance(device, str) else None)
        if key in first_use:
            what = attached if key[1] is None else f"{attached} / {key[1]}"
            found.append(
                _violation(
                    "duplicate_structure_mass",
                    index,
                    None,
                    f"structure_mass[{first_use[key]}] is the entry for {what} already; at most "
                    "one entry per (attached_to, device).",
                )
            )
        else:
            first_use[key] = index
        problem = _attachment_violation(index, attached, wings, fuselages)
        if problem is None and key[1] is not None:
            problem = _device_violation(index, attached, key[1], wings)
        if problem is not None:
            found.append(problem)
    return found


def write(aeroplane: AeroplaneModel, document: dict[str, Any]) -> None:
    """Store the checked document's ``structure_mass`` for a new aeroplane (no flush, no commit)."""
    if document.get(KEY) is not None:
        aeroplane.structure_mass = copy.deepcopy(document[KEY])


def read(aeroplane: AeroplaneModel) -> list[dict[str, Any]] | None:
    """The stored ``structure_mass`` of an aeroplane, or ``None`` when none is set."""
    return None if aeroplane.structure_mass is None else copy.deepcopy(aeroplane.structure_mass)

"""The airframe masses of the geometry document, ``structure_mass`` (format versions 7 and 8).

Each entry is the mass and centre of gravity of one airframe assembly: a whole wing, a fuselage
body, or one control surface of a wing on its own (``device``). The list is stored per aeroplane
exactly as given, in the JSON column ``aeroplanes.structure_mass``, beside ``design_requirements``:

- it is not an installed part, so it is not a ``cots`` node of the component tree (the plugin team
  and da3Dalus agreed on a list of its own, da3Dalus-plugins#23);
- it does not go onto the synced wing/fuselage group nodes either: their ``weight_override_g``
  belongs to the tree's own weight roll-up, and a control-surface entry has no node at all;
- it is written and read as a whole, so it needs no row identity of its own.

Format version 8 (gh-1587) adds the optional ``inertia_kg_m2`` of an entry: the inertia tensor of
the assembly about its own ``cg_m``, axes parallel to the aeroplane frame. This module refuses a
tensor that cannot belong to a body; it never repairs one.

Nothing here computes a result; the agent tool ``balance`` reads the list (``balance_service``).
"""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np

from app.models.aeroplanemodel import AeroplaneModel
from app.schemas.agent_interface import AgentViolation
from app.services import canon_aeroplane_input

KEY = "structure_mass"

INERTIA_KEY = "inertia_kg_m2"
INERTIA_DIAGONAL = ("ixx", "iyy", "izz")
INERTIA_PRODUCTS = ("ixy", "ixz", "iyz")
INERTIA_FIELDS = INERTIA_DIAGONAL + INERTIA_PRODUCTS

# The triangle inequalities and the semidefiniteness of ``inertia_kg_m2`` hold up to this fraction
# of the largest diagonal value. Reason: an exporter writes about 6 significant digits, so each
# value is off by up to 5e-7 of itself and a sum or an eigenvalue of such values by about 1e-6 of
# the largest one; a tensor that holds exactly (a point mass or a thin rod has an eigenvalue 0)
# must not be refused for that rounding. Larger misses are refused, never clamped or repaired.
INERTIA_REL_TOLERANCE = 1e-6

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


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _item(index: int, entry: dict[str, Any]) -> str:
    """``structure_mass[1] (main_wing / aileron)``: the item as the error names it."""
    device = entry.get("device")
    target = f"{entry.get('attached_to')}" + ("" if device is None else f" / {device}")
    return f"{KEY}[{index}] ({target})"


def _inertia_violation(code: str, index: int, entry: dict[str, Any], rule: str) -> AgentViolation:
    return _violation(code, index, INERTIA_KEY, f"{_item(index, entry)}: {rule}")


def _tensor_matrix(tensor: dict[str, Any]) -> np.ndarray:
    ixx, iyy, izz = (float(tensor[name]) for name in INERTIA_DIAGONAL)
    ixy, ixz, iyz = (float(tensor[name]) for name in INERTIA_PRODUCTS)
    return np.array([[ixx, ixy, ixz], [ixy, iyy, iyz], [ixz, iyz, izz]])


def _triangle_failure(tensor: dict[str, Any], slack: float) -> str | None:
    """The first violated triangle inequality, e.g. ``ixx + iyy >= izz``, or ``None``."""
    ixx, iyy, izz = (float(tensor[name]) for name in INERTIA_DIAGONAL)
    for rule, margin in (
        ("ixx + iyy >= izz", ixx + iyy - izz),
        ("iyy + izz >= ixx", iyy + izz - ixx),
        ("ixx + izz >= iyy", ixx + izz - iyy),
    ):
        if margin < -slack:
            return rule
    return None


def _inertia_violations(index: int, entry: dict[str, Any]) -> list[AgentViolation]:
    """The rules of one entry's ``inertia_kg_m2``; the schema reports wrong types and extra names.

    The rules, each refused with the item and the rule named: all six values or none; ixx, iyy, izz
    >= 0; the triangle inequalities; positive semidefiniteness (the last two within
    ``INERTIA_REL_TOLERANCE`` of the largest diagonal value). ``mass_kg`` and ``cg_m`` are required
    by the schema for every entry, so the tensor never stands without them.
    """
    tensor = entry.get(INERTIA_KEY)
    if not isinstance(tensor, dict):
        return []
    missing = [name for name in INERTIA_FIELDS if name not in tensor]
    if missing:
        return [
            _inertia_violation(
                "inertia_incomplete",
                index,
                entry,
                f"inertia_kg_m2 needs all six values (ixx, iyy, izz, ixy, ixz, iyz) or none; "
                f"missing: {', '.join(missing)}.",
            )
        ]
    if not all(_is_number(tensor[name]) and math.isfinite(tensor[name]) for name in INERTIA_FIELDS):
        return []  # the schema refuses what is not a number
    negative = [name for name in INERTIA_DIAGONAL if tensor[name] < 0.0]
    if negative:
        return [
            _inertia_violation(
                "inertia_negative_diagonal",
                index,
                entry,
                f"ixx, iyy and izz must be >= 0 (a moment of inertia is an integral of squares); "
                f"negative: {', '.join(negative)}.",
            )
        ]
    slack = INERTIA_REL_TOLERANCE * max(tensor[name] for name in INERTIA_DIAGONAL)
    broken = _triangle_failure(tensor, slack)
    if broken is not None:
        return [
            _inertia_violation(
                "inertia_triangle_inequality",
                index,
                entry,
                f"the triangle inequality {broken} does not hold (relative tolerance "
                f"{INERTIA_REL_TOLERANCE:g}); no body has such principal moments.",
            )
        ]
    if float(np.linalg.eigvalsh(_tensor_matrix(tensor))[0]) < -slack:
        return [
            _inertia_violation(
                "inertia_not_positive_semidefinite",
                index,
                entry,
                "the tensor must be positive semidefinite (every principal moment >= 0, relative "
                f"tolerance {INERTIA_REL_TOLERANCE:g}); a product of inertia is too large for the "
                "diagonal. Products of inertia are the tensor entries, I_xy = -integral x y dm.",
            )
        ]
    return []


def violations(document: dict[str, Any]) -> list[AgentViolation]:
    """Every rule of ``structure_mass`` the JSON schema cannot express, each with code and path.

    Defensive about types: it runs next to the schema check and must not fail on what the schema
    reports.
    """
    wings, fuselages = _bodies(document, "wings"), _bodies(document, "fuselages")
    found: list[AgentViolation] = []
    first_use: dict[tuple[str, str | None], int] = {}
    for index, entry in entries(document):
        found += _inertia_violations(index, entry)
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

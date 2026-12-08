"""Stage 4 of the import: what changed against the committed canon model (ch. 8.9).

Only reports; it never fails the import. It names changed inputs, outputs, application bindings
and units, nothing else: no mapping to implementations or tests, no breaking classification.
"""

import json
from collections.abc import Mapping

from aero_kernel.canon.model import CanonModel
from aero_kernel.errors import DEFAULT_NAMESPACE

__all__ = ["NO_COMMITTED_MODEL", "diff_lines", "unreadable_committed_model"]

NO_COMMITTED_MODEL = "No committed canon model to compare with."
NO_CHANGES = "No changes in formulas, inputs, outputs, applications or units."


def unreadable_committed_model(reason: str) -> str:
    """Return the report line for a committed model that exists but cannot be loaded.

    Args:
        reason: Why it cannot be loaded.
    """
    return f"The committed canon model cannot be compared: {reason}"


def diff_lines(committed: CanonModel, fresh: CanonModel) -> list[str]:
    """Compare two models and list the differences, one line each.

    Args:
        committed: The model committed before this import.
        fresh: The model this import produces.

    Returns:
        The lines, sorted by slug; ``NO_CHANGES`` if nothing differs.
    """
    old = committed.namespaces[DEFAULT_NAMESPACE]
    new = fresh.namespaces[DEFAULT_NAMESPACE]
    lines: list[str] = []
    lines.extend(_membership("formula", old.formulas, new.formulas))
    for slug in sorted(old.formulas.keys() & new.formulas.keys()):
        lines.extend(
            _formula_changes(
                slug,
                old.formulas[slug].model_dump(mode="json"),
                new.formulas[slug].model_dump(mode="json"),
            )
        )
    lines.extend(_membership("quantity", old.quantities, new.quantities))
    for slug in sorted(old.quantities.keys() & new.quantities.keys()):
        before, after = old.quantities[slug].unit, new.quantities[slug].unit
        if before != after:
            lines.append(f"- quantity `{slug}`: unit `{before}` → `{after}`")
    return lines or [NO_CHANGES]


def _membership(kind: str, old: Mapping[str, object], new: Mapping[str, object]) -> list[str]:
    """List the entries added and removed."""
    lines = [f"- {kind} added: `{slug}`" for slug in sorted(new.keys() - old.keys())]
    lines.extend(f"- {kind} removed: `{slug}`" for slug in sorted(old.keys() - new.keys()))
    return lines


def _formula_changes(slug: str, old: dict[str, object], new: dict[str, object]) -> list[str]:
    """List the changed inputs, outputs and application bindings of one formula."""
    prefix = f"- formula `{slug}`: "
    changes = _mapping_changes("input", _mapping(old["inputs"]), _mapping(new["inputs"]))
    changes.extend(_mapping_changes("output", _mapping(old["outputs"]), _mapping(new["outputs"])))
    before = _applications(old["applications"])
    after = _applications(new["applications"])
    for application_id in sorted(before.keys() | after.keys()):
        label = f"application `{application_id}`"
        if application_id not in before:
            changes.append(f"{label} added")
        elif application_id not in after:
            changes.append(f"{label} removed")
        else:
            for field, noun in (("bind", "binding"), ("produce", "production")):
                changes.extend(
                    _mapping_changes(
                        f"{label} {noun}",
                        _mapping(before[application_id][field]),
                        _mapping(after[application_id][field]),
                    )
                )
    return [prefix + change for change in changes]


def _mapping_changes(noun: str, old: Mapping[str, object], new: Mapping[str, object]) -> list[str]:
    """List the parameters added, removed or rebound between two parameter-to-quantity maps."""
    changes: list[str] = []
    for parameter in sorted(old.keys() | new.keys()):
        if parameter not in old:
            changes.append(f"{noun} `{parameter}` added ({_show(new[parameter])})")
        elif parameter not in new:
            changes.append(f"{noun} `{parameter}` removed (was {_show(old[parameter])})")
        elif old[parameter] != new[parameter]:
            changes.append(
                f"{noun} `{parameter}` changed {_show(old[parameter])} → {_show(new[parameter])}"
            )
    return changes


def _mapping(value: object) -> dict[str, object]:
    """Return a dumped mapping, or an empty one where the field is ``None`` (bound per application)."""
    return dict(value) if isinstance(value, dict) else {}  # type: ignore[arg-type]


def _applications(value: object) -> dict[str, dict[str, object]]:
    """Index the dumped applications by id."""
    items: list[dict[str, object]] = list(value) if isinstance(value, list) else []  # type: ignore[arg-type]
    return {str(item["id"]): item for item in items}


def _show(value: object) -> str:
    """Render a slug, ``None`` or a constant binding."""
    return f"`{value}`" if isinstance(value, str) else f"`{json.dumps(value, sort_keys=True)}`"

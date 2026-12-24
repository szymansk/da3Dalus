"""The declared check that a load was computed at the aircraft's design load case (gh-1543).

``design_requirements.loads`` of a stored aeroplane is not given to the kernel as a default: the
canon inputs it would feed (``load-factor``, ``flight-speed``) are also read by level-flight and
cruise quantities. The caller passes them in ``values``. So that a load computed at another case
cannot go unnoticed (ADR 0020), a computed load quantity whose ``load-factor`` or ``flight-speed``
differs from the requirement gets one ``notice`` per call, with the exact ``values`` of the design
case. Nothing is injected and nothing is computed here.

The load quantities are the outputs of the canon's two load formulas, read from the canon model;
the inputs a quantity read are its leaf inputs in the canon graph, as for ``inputs_used``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any

from aero_kernel.canon.load import load_canon_model
from aero_kernel.canon.model import CanonModel
from aero_kernel.graph import CanonGraph
from aero_kernel.schema import Provenance, QuantityResult, QuantityStatus

from app.schemas.design_warning import DesignWarning

_NAMESPACE = "calc"
# The canon formulas that compute loads for a load case (their outputs are the load quantities).
LOAD_FORMULAS = ("spanwise-loads", "control-surface-hinge-moments")
# Canon input -> the field of design_requirements.loads that states it for the design case.
REQUIREMENT_OF_INPUT = {"load-factor": "load_factor_positive", "flight-speed": "design_speed_m_s"}

CODE = "design_load_case_not_used"


@lru_cache(maxsize=1)
def _model() -> CanonModel:
    return load_canon_model()


@lru_cache(maxsize=1)
def _graph() -> CanonGraph:
    return CanonGraph(_model())


@lru_cache(maxsize=1)
def load_quantities() -> frozenset[str]:
    """The slugs the canon's load formulas produce."""
    formulas = _model().namespaces[_NAMESPACE].formulas
    return frozenset(
        output.split(":", 1)[1]
        for formula_id in LOAD_FORMULAS
        for output in formulas[formula_id].outputs.values()
        if output is not None
    )


@lru_cache(maxsize=None)
def _inputs_read(slug: str) -> frozenset[str]:
    """The canon inputs of REQUIREMENT_OF_INPUT the quantity reads (its leaf inputs)."""
    leaves = {leaf.split(":", 1)[1] for leaf in _graph().subtree([slug]).leaf_inputs}
    return frozenset(leaves & set(REQUIREMENT_OF_INPUT))


def design_case_values(loads: Mapping[str, Any] | None) -> dict[str, float]:
    """The ``values`` of the design load case: the requirement fields that are set, by canon slug."""
    if not loads:
        return {}
    return {
        slug: float(loads[field])
        for slug, field in REQUIREMENT_OF_INPUT.items()
        if loads.get(field) is not None
    }


def _values_text(values: Mapping[str, float]) -> str:
    return json.dumps(dict(values))


def missing_speed_hint(loads: Mapping[str, Any] | None) -> str | None:
    """The hint for a load quantity missing ``flight-speed`` when the aircraft states a design speed."""
    values = design_case_values(loads)
    if "flight-speed" not in values:
        return None
    return (
        "The aircraft's design load case (design_requirements.loads) is values "
        f"{_values_text(values)}."
    )


def _used(
    slug: str, caller: Mapping[str, float], provenance: Provenance
) -> tuple[float, str] | None:
    """The value an input was computed with and its origin: caller, else the canon default."""
    if slug in caller:
        return float(caller[slug]), "caller"
    for default in provenance.defaults_used:
        if default.slug == slug:
            return float(default.value), "canon_default"
    default = _model().namespaces[_NAMESPACE].defaults.get(slug)
    return None if default is None else (float(default.value), "canon_default")


def check(
    loads: Mapping[str, Any] | None,
    results: Iterable[QuantityResult],
    caller: Mapping[str, float],
    provenance: Provenance,
) -> list[DesignWarning]:
    """One notice if a computed load quantity read an input that differs from the requirement.

    Args:
        loads: ``design_requirements.loads`` of the aeroplane, or ``None``.
        results: The kernel's results of the call.
        caller: The caller's input values.
        provenance: The call's provenance (the canon defaults it took).

    Returns:
        ``[]`` or one ``notice`` naming the quantities, the values used with their origin, the
        requirement and the ``values`` of the design case.
    """
    required = design_case_values(loads)
    if not required:
        return []
    names: list[str] = []
    differing: dict[str, tuple[float, str]] = {}
    for result in results:
        if result.status is not QuantityStatus.OK or result.slug not in load_quantities():
            continue
        hit = False
        for slug in _inputs_read(result.slug) & set(required):
            used = _used(slug, caller, provenance)
            if used is not None and used[0] != required[slug]:
                differing[slug] = used
                hit = True
        if hit:
            names.append(result.slug)
    if not names:
        return []
    computed_at = ", ".join(
        f"{slug} = {value} ({origin})" for slug, (value, origin) in sorted(differing.items())
    )
    requirement = ", ".join(
        f"{REQUIREMENT_OF_INPUT[slug]} {value}" for slug, value in required.items()
    )
    return [
        DesignWarning(
            code=CODE,
            category="input_missing",
            severity="notice",
            message=f"{', '.join(names)} computed at {computed_at}, not at the aircraft's design "
            f"load case (design_requirements.loads: {requirement}). For the design case pass "
            f"values {_values_text(required)}.",
            context={
                "quantities": names,
                "used": {slug: {"value": v, "origin": o} for slug, (v, o) in differing.items()},
                "design_case_values": required,
            },
        )
    ]

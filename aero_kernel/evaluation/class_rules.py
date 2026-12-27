"""Compare a design with the published limits of a mission class (gh-1620).

A pure function of a class entry and the computed values: no limit lives in code, every limit is
data (``mission_classes.json``). The comparison is made in canon units; the result is shown in the
unit of the rule book. No judgement of the design is made: a limit of a competition class is compared
as published, and a limit the geometry cannot show is reported as information.
"""

import math
from collections.abc import Mapping
from enum import StrEnum

from aero_kernel.canon.model import FiniteNumber
from aero_kernel.evaluation.mission_classes import (
    Checkable,
    ClassStatus,
    Comparator,
    DocumentEntry,
    Limit,
    MissionClassEntry,
    from_canon_unit,
    to_canon_unit,
)
from pydantic import BaseModel, ConfigDict, model_validator

__all__ = [
    "ClassRuleResult",
    "ClassRuleSource",
    "ClassRuleStatus",
    "QuantityValue",
    "check_class",
]

_FROZEN = ConfigDict(extra="forbid", frozen=True)
_REL_TOL = 1.0e-9

_PHRASE = {
    Comparator.LE: "at most",
    Comparator.LT: "less than",
    Comparator.GE: "at least",
    Comparator.GT: "more than",
}


class ClassRuleStatus(StrEnum):
    """The outcome of one limit."""

    MET = "met"
    NOT_MET = "not_met"
    PARTLY = "partly"
    NOT_CHECKABLE = "not_checkable"
    INFORMATION = "information"


class QuantityValue(BaseModel):
    """A computed quantity in its canon unit: one value (``low`` equals ``high``) or an interval over worlds."""

    model_config = _FROZEN

    low: FiniteNumber
    high: FiniteNumber
    unit: str

    @model_validator(mode="after")
    def _ordered(self) -> QuantityValue:
        """Require the lower end not above the upper."""
        if self.low > self.high:
            msg = "low must not exceed high"
            raise ValueError(msg)
        return self


class ClassRuleSource(BaseModel):
    """Where a limit is published."""

    model_config = _FROZEN

    document: str
    edition: str
    paragraph: str | None
    page: str | None


class ClassRuleResult(BaseModel):
    """One limit compared with the design.

    Attributes:
        rule_id: The limit's id.
        text: A self-contained sentence built from the data.
        status: The outcome.
        value: The design's value in the rule book's unit (the lower end for an interval); ``None`` if none.
        interval: ``(low, high)`` in the rule book's unit when the value is an interval over worlds.
        comparator: The limit's comparator.
        limit: The limit for a one-sided comparator, in the rule book's unit.
        limit_min: Lower end of a ``between`` limit.
        limit_max: Upper end of a ``between`` limit.
        unit: The rule book's unit.
        reason: Why a limit is not checkable.
        source: Document, edition, paragraph and page.
    """

    model_config = _FROZEN

    rule_id: str
    text: str
    status: ClassRuleStatus
    value: float | None = None
    interval: tuple[float, float] | None = None
    comparator: Comparator | None = None
    limit: float | None = None
    limit_min: float | None = None
    limit_max: float | None = None
    unit: str | None = None
    reason: str | None = None
    source: ClassRuleSource


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=_REL_TOL, abs_tol=0.0)


def _holds(x: float, comparator: Comparator, limit: float) -> bool:
    """Whether ``x`` satisfies a one-sided comparator; a value on the limit is on it (no float equality)."""
    on_limit = _close(x, limit)
    if comparator is Comparator.LE:
        return x < limit or on_limit
    if comparator is Comparator.LT:
        return x < limit and not on_limit
    if comparator is Comparator.GE:
        return x > limit or on_limit
    return x > limit and not on_limit


def _below(x: float, bound: float) -> bool:
    return x < bound and not _close(x, bound)


def _above(x: float, bound: float) -> bool:
    return x > bound and not _close(x, bound)


def _status(value: QuantityValue, limit: Limit, bounds: tuple[float, float]) -> ClassRuleStatus:
    """Compare in canon units; ``bounds`` are the limit's numbers (value twice, or min and max)."""
    comparator = limit.comparator
    if comparator is None:  # a canon limit has its comparator (validated)
        msg = f"limit {limit.id} has no comparator"
        raise ValueError(msg)
    lower, upper = bounds
    if comparator is Comparator.BETWEEN:
        if _above(value.low, upper) or _below(value.high, lower):
            return ClassRuleStatus.NOT_MET
        inside = not _below(value.low, lower) and not _above(value.high, upper)
        return ClassRuleStatus.MET if inside else ClassRuleStatus.PARTLY
    ends = [_holds(x, comparator, lower) for x in (value.low, value.high)]
    if all(ends):
        return ClassRuleStatus.MET
    return ClassRuleStatus.PARTLY if any(ends) else ClassRuleStatus.NOT_MET


def _number(x: float) -> str:
    return f"{x:.6g}"


def _limit_phrase(limit: Limit) -> str:
    unit = limit.unit or ""
    if limit.comparator is Comparator.BETWEEN:
        return f"between {_number(limit.min or 0.0)} and {_number(limit.max or 0.0)} {unit}"
    if limit.comparator is None or limit.value is None:
        return ""
    return f"{_PHRASE[limit.comparator]} {_number(limit.value)} {unit}"


def _head(entry: MissionClassEntry, limit: Limit) -> str:
    standing = " (provisional class)" if entry.status is ClassStatus.PROVISIONAL else ""
    where = ""
    if limit.paragraph is not None:
        page = f", p. {limit.page}" if limit.page is not None else ""
        where = f" ({limit.paragraph}{page})"
    return f"{entry.id} {entry.name}{standing}, {limit.title}{where}"


def _source(document: DocumentEntry | None, limit: Limit) -> ClassRuleSource:
    return ClassRuleSource(
        document="" if document is None else document.title,
        edition="" if document is None else document.edition,
        paragraph=limit.paragraph,
        page=limit.page,
    )


def _cited(document: DocumentEntry | None) -> str:
    return "" if document is None else f" Source: {document.title}, {document.edition}."


def check_class(
    entry: MissionClassEntry,
    document: DocumentEntry | None,
    values: Mapping[str, QuantityValue],
    missing: Mapping[str, str] | None = None,
) -> tuple[ClassRuleResult, ...]:
    """Compare a design with every limit of a class.

    Args:
        entry: The class.
        document: The class's rule book edition (``None`` for a class without one).
        values: The computed quantities by canon slug, in canon units.
        missing: The reason a quantity is absent, by slug; a default reason names the slug.

    Returns:
        One result per limit, in the class's order.

    Raises:
        ValueError: If a value's unit has no conversion to the limit's unit in the fixed table.
    """
    reasons = missing or {}
    return tuple(_check_limit(entry, document, limit, values, reasons) for limit in entry.limits)


def _check_limit(
    entry: MissionClassEntry,
    document: DocumentEntry | None,
    limit: Limit,
    values: Mapping[str, QuantityValue],
    reasons: Mapping[str, str],
) -> ClassRuleResult:
    head = _head(entry, limit)
    base = ClassRuleResult(
        rule_id=limit.id,
        text="",
        status=ClassRuleStatus.INFORMATION,
        comparator=limit.comparator,
        limit=limit.value,
        limit_min=limit.min,
        limit_max=limit.max,
        unit=limit.unit,
        source=_source(document, limit),
    )
    if not limit.stated:
        text = f"{head}: the rule book does not state a limit.{_cited(document)}"
        return base.model_copy(update={"text": text})
    if limit.checkable is Checkable.INFORMATION or limit.quantity is None:
        stated = _limit_phrase(limit)
        said = f"the rule book states {stated}" if stated else "the rule book states"
        text = (
            f'{head}: {said} ("{limit.quote}"); the geometry format cannot show this, so it is '
            f"given as information only.{_cited(document)}"
        )
        return base.model_copy(update={"text": text})
    value = values.get(limit.quantity)
    if value is None:
        reason = reasons.get(limit.quantity, f"the quantity {limit.quantity} was not computed")
        text = (
            f"{head}: the rule book states {_limit_phrase(limit)}; this cannot be checked: "
            f"{reason}.{_cited(document)}"
        )
        return base.model_copy(
            update={"text": text, "status": ClassRuleStatus.NOT_CHECKABLE, "reason": reason}
        )
    return _compare(head, limit, value, document, base)


def _compare(
    head: str,
    limit: Limit,
    value: QuantityValue,
    document: DocumentEntry | None,
    base: ClassRuleResult,
) -> ClassRuleResult:
    """Compare in canon units and show the value in the rule book's unit."""
    unit = limit.unit
    if unit is None:  # a canon limit has its unit (validated); stay total for a hand-built entry
        msg = f"limit {limit.id} has no unit"
        raise ValueError(msg)
    numbers = (
        (limit.min or 0.0, limit.max or 0.0)
        if limit.comparator is Comparator.BETWEEN
        else (limit.value or 0.0, limit.value or 0.0)
    )
    bounds = (
        to_canon_unit(numbers[0], unit, value.unit),
        to_canon_unit(numbers[1], unit, value.unit),
    )
    status = _status(value, limit, bounds)
    low = from_canon_unit(value.low, unit, value.unit)
    high = from_canon_unit(value.high, unit, value.unit)
    is_interval = not _close(value.low, value.high)
    has = (
        f"{_number(low)} to {_number(high)} {unit} over the method worlds"
        if is_interval
        else f"{_number(low)} {unit}"
    )
    verdict = {
        ClassRuleStatus.MET: "met",
        ClassRuleStatus.NOT_MET: "not met",
        ClassRuleStatus.PARTLY: "met in some worlds only",
    }[status]
    text = (
        f"{head}: the limit is {_limit_phrase(limit)}; the design has {has}: {verdict}."
        f"{_cited(document)}"
    )
    return base.model_copy(
        update={
            "text": text,
            "status": status,
            "value": low,
            "interval": (low, high) if is_interval else None,
        }
    )

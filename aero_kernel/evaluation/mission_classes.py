"""The mission classes: competition, record and plain classes with their published limits as data (gh-1620).

A competition class (F3K) carries the limits of its rule book, each with paragraph and page, so
that a comparison can be cited. The limits are data: no number of a rule book lives in code. The
table is written by hand in ``_reversa_sdd/calculations/evaluation/mission_classes.yaml``, from the
extracts under ``docs/mission-classes/``, and shipped as ``mission_classes.json`` with its JSON
schema (``python -m aero_kernel.importer.mission_classes``); nothing reads the YAML at run time.

A class names its *family*, a value of ``aero_kernel.reference_fleet.MissionClass`` (the vocabulary
of the selection graph's bands). This module does not import that enum, because the reference fleet
sits above the evaluation layer; the family is validated against the enum's values by the caller
of :func:`check_mission_classes` (the importer and the tests).
"""

from collections.abc import Collection
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Self

from aero_kernel.canon.model import CanonModel, FiniteNumber
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

__all__ = [
    "Checkable",
    "ClassKind",
    "ClassLaunch",
    "ClassScoring",
    "ClassStatus",
    "ClassTask",
    "Comparator",
    "DiscardRule",
    "DocumentEntry",
    "LandingBonusStep",
    "Limit",
    "MissionClassEntry",
    "MissionClassTable",
    "Needs",
    "StartHeightDeduction",
    "check_mission_classes",
    "find_class",
    "from_canon_unit",
    "shipped_mission_classes",
    "to_canon_unit",
]

_FROZEN = ConfigDict(extra="forbid", frozen=True)
_NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
_Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
_Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]

# The one fixed table of unit conversions, source unit to canon unit, as factors (canon = source x
# factor). A pair that is not here is refused; there is no inference from the unit text.
_FACTORS: dict[tuple[str, str], float] = {
    ("mm", "m"): 1.0e-3,
    ("cm", "m"): 1.0e-2,
    ("g", "kg"): 1.0e-3,
    ("dm^2", "m^2"): 1.0e-2,
    ("cm^2", "m^2"): 1.0e-4,
    ("mm^2", "m^2"): 1.0e-6,
}


class ClassKind(StrEnum):
    """What a class is."""

    COMPETITION = "competition"
    NON_COMPETITION = "non_competition"
    RECORD = "record"


class ClassStatus(StrEnum):
    """The standing of a class in its rule book."""

    OFFICIAL = "official"
    PROVISIONAL = "provisional"
    NONE = "none"


class Comparator(StrEnum):
    """How a value is compared with a limit."""

    LE = "<="
    LT = "<"
    GE = ">="
    GT = ">"
    BETWEEN = "between"


class Checkable(StrEnum):
    """Whether the geometry format can check a limit."""

    CANON = "canon"
    INFORMATION = "information"


class Needs(StrEnum):
    """What a limit that cannot be checked yet would need that the kernel does not have.

    ``none`` marks a limit no kernel quantity corresponds to (a statement or a rule about
    something other than the design's numbers).
    """

    FAI_SURFACE_AREA = "fai_surface_area"
    FAI_LOADING = "fai_loading"
    MASS_WITHOUT_BATTERY = "mass_without_battery"
    CELL_COUNT = "cell_count"
    NO_LOAD_VOLTAGE = "no_load_voltage"
    LENGTH = "length"
    FUSELAGE_SECTION = "fuselage_section"
    WING_THICKNESS = "wing_thickness"
    NONE = "none"


def _factor(source_unit: str, canon_unit: str) -> float:
    """The factor from a source unit to a canon unit; refuses a pair outside the fixed table."""
    if source_unit == canon_unit:
        return 1.0
    factor = _FACTORS.get((source_unit, canon_unit))
    if factor is None:
        msg = f"no conversion from `{source_unit}` to `{canon_unit}` in the fixed unit table"
        raise ValueError(msg)
    return factor


def to_canon_unit(value: float, source_unit: str, canon_unit: str) -> float:
    """Convert a value from the unit of a rule book to the canon unit.

    Args:
        value: The number in ``source_unit``.
        source_unit: The unit as the source states it.
        canon_unit: The unit of the canon quantity.

    Returns:
        The number in ``canon_unit``.

    Raises:
        ValueError: If the pair is not in the fixed table.
    """
    return value * _factor(source_unit, canon_unit)


def from_canon_unit(value: float, source_unit: str, canon_unit: str) -> float:
    """Convert a value from the canon unit to the unit of a rule book (the inverse of ``to_canon_unit``).

    Raises:
        ValueError: If the pair is not in the fixed table.
    """
    return value / _factor(source_unit, canon_unit)


class DocumentEntry(BaseModel):
    """A rule book edition.

    Attributes:
        title: The document's title.
        edition: The edition as the document states it.
        effective: The date the edition takes effect.
        extract: The extract file under ``docs/mission-classes/`` the entries were made from.
    """

    model_config = _FROZEN

    title: _NonBlank
    edition: _NonBlank
    effective: date
    extract: _NonBlank


class Limit(BaseModel):
    """One limit of a class, as published.

    Attributes:
        id: Short identifier, unique in the class.
        title: What the limit is about.
        quantity: Canon slug the limit is compared on; ``None`` for a limit the geometry cannot show.
        comparator: How the value is compared; ``None`` for a statement without a number.
        value: The limit for ``<=``, ``<``, ``>=``, ``>``, in ``unit``.
        min: Lower end of a ``between`` limit.
        max: Upper end of a ``between`` limit.
        unit: The unit as the source states it.
        stated: ``False`` where the rule book does not state this limit (then nothing else is set).
        paragraph: The rule book paragraph.
        page: The printed page (a range as ``42-43``).
        quote: A short verbatim quote.
        checkable: ``canon``: compared on a canon quantity; ``information``: reported only.
        needs: For an ``information`` limit, what the kernel would need to check it (``Needs``).
    """

    model_config = _FROZEN

    id: _Slug
    title: _NonBlank
    quantity: _Slug | None = None
    comparator: Comparator | None = None
    value: FiniteNumber | None = None
    min: FiniteNumber | None = None
    max: FiniteNumber | None = None
    unit: _NonBlank | None = None
    stated: bool = True
    paragraph: _NonBlank | None = None
    page: _NonBlank | None = None
    quote: _Quote | None = None
    checkable: Checkable
    needs: Needs | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        """Require the source of a stated limit, the numbers its comparator needs, and nothing else."""
        if self.needs is not None and self.checkable is not Checkable.INFORMATION:
            msg = f"limit {self.id}: only an information limit names what it needs"
            raise ValueError(msg)
        if not self.stated:
            self._check_not_stated()
            return self
        for name in ("paragraph", "page", "quote"):
            if getattr(self, name) is None:
                msg = f"limit {self.id}: a stated limit needs its {name}"
                raise ValueError(msg)
        self._check_numbers()
        if self.checkable is Checkable.CANON and (self.quantity is None or self.comparator is None):
            msg = f"limit {self.id}: a canon limit needs a quantity and a comparator"
            raise ValueError(msg)
        return self

    def _check_not_stated(self) -> None:
        """A limit the rule book does not state carries no number and cannot be compared."""
        numbers = (self.value, self.min, self.max, self.comparator, self.unit, self.quantity)
        if any(item is not None for item in numbers) or self.checkable is not Checkable.INFORMATION:
            msg = f"limit {self.id}: a limit that is not stated carries no number, unit or quantity"
            raise ValueError(msg)

    def _check_numbers(self) -> None:
        """A comparator needs its numbers and a unit; numbers need a comparator."""
        has_numbers = any(item is not None for item in (self.value, self.min, self.max))
        if self.comparator is None:
            if has_numbers:
                msg = f"limit {self.id}: a number needs a comparator"
                raise ValueError(msg)
            return
        if self.unit is None:
            msg = f"limit {self.id}: a comparison needs the unit of the source"
            raise ValueError(msg)
        if self.comparator is Comparator.BETWEEN:
            if (
                self.min is None
                or self.max is None
                or self.value is not None
                or self.min >= self.max
            ):
                msg = f"limit {self.id}: a between limit needs min below max and no value"
                raise ValueError(msg)
        elif self.value is None or self.min is not None or self.max is not None:
            msg = f"limit {self.id}: the comparator {self.comparator.value} needs a value only"
            raise ValueError(msg)


class ClassLaunch(BaseModel):
    """How a model is launched in the class.

    Attributes:
        method: How the model is launched.
        motor_run_max_s: The longest motor run, seconds.
        start_height_limit_m: The highest start height the rule book allows, metres.
        energy_limit_wmin: The energy the motor may use, watt-minutes.
        text: The launch, in words, with its paragraphs.
    """

    model_config = _FROZEN

    method: _NonBlank
    motor_run_max_s: FiniteNumber | None = None
    start_height_limit_m: FiniteNumber | None = None
    energy_limit_wmin: FiniteNumber | None = None
    text: _NonBlank


class ClassTask(BaseModel):
    """The task of a class; numbers are typed where the source gives them, the rest is text.

    Attributes:
        working_time_s: The working times the tasks use, seconds.
        target_time_s: The flight time up to which a flight scores, seconds.
        course_length_m: The length of the course (the distance between its bases), metres.
        legs: The legs flown on the course.
        laps: The laps flown.
        landing_window_s: The time after the working time in which a landing still counts, seconds.
        flight_test_time_s: The flight-testing time before a working time, seconds.
        max_wind_m_s: The wind above which a round is stopped, m/s.
        min_wind_m_s: The wind below which a round is stopped, m/s.
        min_rounds: The rounds of different tasks needed, as the source states.
        text: The task, in words, with its paragraphs.
    """

    model_config = _FROZEN

    working_time_s: tuple[FiniteNumber, ...] = ()
    target_time_s: FiniteNumber | None = None
    course_length_m: FiniteNumber | None = None
    legs: int | None = None
    laps: int | None = None
    landing_window_s: FiniteNumber | None = None
    flight_test_time_s: FiniteNumber | None = None
    max_wind_m_s: FiniteNumber | None = None
    min_wind_m_s: FiniteNumber | None = None
    min_rounds: int | None = None
    text: _NonBlank


class LandingBonusStep(BaseModel):
    """One step of a landing bonus table: a landing up to a distance earns the points.

    Attributes:
        up_to_m: The distance of the nose at rest from the spot, up to and including, metres.
        points: The bonus points.
    """

    model_config = _FROZEN

    up_to_m: FiniteNumber
    points: FiniteNumber


class StartHeightDeduction(BaseModel):
    """The points deducted per metre of start height.

    Attributes:
        unit: What the deduction is counted in, as the source states it (points or seconds).
        points_per_m: Points per metre up to ``breakpoint_m`` (or at all, without a breakpoint).
        breakpoint_m: The start height above which ``points_per_m_above`` is used, metres.
        points_per_m_above: Points per metre above the breakpoint.
    """

    model_config = _FROZEN

    unit: _NonBlank
    points_per_m: FiniteNumber
    breakpoint_m: FiniteNumber | None = None
    points_per_m_above: FiniteNumber | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        """The breakpoint and the rate above it come together."""
        if (self.breakpoint_m is None) != (self.points_per_m_above is None):
            msg = "a start height deduction names the breakpoint and the rate above it together"
            raise ValueError(msg)
        return self


class DiscardRule(BaseModel):
    """Rounds dropped from the total once enough rounds are flown.

    Attributes:
        rounds_at_least: The number of rounds flown from which the rule applies.
        dropped: The lowest rounds dropped.
    """

    model_config = _FROZEN

    rounds_at_least: int
    dropped: int


class ClassScoring(BaseModel):
    """How a class scores.

    Attributes:
        normalised_to: The points the best competitor of a group scores.
        points_per_second: The flight points per second, as the source states them.
        landing_bonus_max: The largest landing bonus.
        landing_bonus: The landing bonus table, by increasing distance.
        landing_bonus_beyond_points: The bonus for a landing beyond the last step.
        start_height_deduction: The deduction for the start height.
        discards: The rounds dropped, by the rounds flown.
        text: The scoring, in words, with its paragraphs.
    """

    model_config = _FROZEN

    normalised_to: FiniteNumber | None = None
    points_per_second: FiniteNumber | None = None
    landing_bonus_max: FiniteNumber | None = None
    landing_bonus: tuple[LandingBonusStep, ...] = ()
    landing_bonus_beyond_points: FiniteNumber | None = None
    start_height_deduction: StartHeightDeduction | None = None
    discards: tuple[DiscardRule, ...] = ()
    text: _NonBlank


class MissionClassEntry(BaseModel):
    """One mission class.

    Attributes:
        id: The class identifier (``F3K``), unique case-insensitively.
        name: The class name.
        kind: Competition, non-competition or record.
        status: Official or provisional in its rule book; ``none`` for a non-competition class.
        family: The ``MissionClass`` value whose bands apply, or ``None`` for no family.
        document: Key of the rule book in ``documents``; ``None`` for a non-competition class.
        limits: The published limits.
        launch: The launch.
        task: The task.
        scoring: The scoring.
        ambiguities: What the rule book leaves unclear.
    """

    model_config = _FROZEN

    id: _NonBlank
    name: _NonBlank
    kind: ClassKind
    status: ClassStatus
    family: _NonBlank | None = None
    document: _NonBlank | None = None
    limits: tuple[Limit, ...] = ()
    launch: ClassLaunch | None = None
    task: ClassTask | None = None
    scoring: ClassScoring | None = None
    ambiguities: tuple[_NonBlank, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> Self:
        """A plain class carries no rule book; a competition or record class needs one."""
        plain = self.kind is ClassKind.NON_COMPETITION
        carries = (
            self.document,
            self.launch,
            self.task,
            self.scoring,
            *self.limits,
            *self.ambiguities,
        )
        if plain and (any(item for item in carries) or self.status is not ClassStatus.NONE):
            msg = f"class {self.id}: a non-competition class has status none and no document, limits, launch, task or scoring"
            raise ValueError(msg)
        if not plain and (self.document is None or self.status is ClassStatus.NONE):
            msg = f"class {self.id}: a competition or record class needs a document and a status"
            raise ValueError(msg)
        ids = [limit.id for limit in self.limits]
        if len(set(ids)) != len(ids):
            msg = f"class {self.id}: duplicate limit ids"
            raise ValueError(msg)
        return self


class MissionClassTable(BaseModel):
    """The documents and the classes.

    Attributes:
        documents: The rule book editions by key.
        classes: The classes; ids are unique ignoring case.
    """

    model_config = _FROZEN

    documents: dict[_NonBlank, DocumentEntry]
    classes: Annotated[tuple[MissionClassEntry, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _check(self) -> Self:
        """Unique ids, one edition per document title, and every class on a known document."""
        ids = [entry.id.casefold() for entry in self.classes]
        duplicated = sorted({i for i in ids if ids.count(i) > 1})
        if duplicated:
            msg = f"duplicate class ids (case-insensitive): {duplicated}"
            raise ValueError(msg)
        titles = [d.title for d in self.documents.values()]
        if len(set(titles)) != len(titles):
            msg = "one edition per document: two entries carry the same title"
            raise ValueError(msg)
        for entry in self.classes:
            if entry.document is not None and entry.document not in self.documents:
                msg = f"class {entry.id}: the document `{entry.document}` is not in documents"
                raise ValueError(msg)
        return self


def find_class(table: MissionClassTable, name: str) -> MissionClassEntry | None:
    """The class whose id equals a name, ignoring case; ``None`` if there is none."""
    wanted = name.casefold()
    return next((entry for entry in table.classes if entry.id.casefold() == wanted), None)


def check_mission_classes(
    table: MissionClassTable, model: CanonModel, families: Collection[str]
) -> list[str]:
    """Check a table against the canon model and the family vocabulary.

    A canon limit must name a quantity of the canon whose unit the source's unit converts to through
    the fixed table; a family must be one of ``families``.

    Args:
        table: The mission class table.
        model: The canon model.
        families: The valid family values (the ``MissionClass`` values).

    Returns:
        One sentence per problem; empty if the table is consistent.
    """
    quantities = {slug: q for ns in model.namespaces.values() for slug, q in ns.quantities.items()}
    problems: list[str] = []
    for entry in table.classes:
        if entry.family is not None and entry.family not in families:
            problems.append(f"class {entry.id}: family `{entry.family}` is no mission class value")
        for limit in entry.limits:
            if limit.checkable is not Checkable.CANON or limit.quantity is None:
                continue
            known = quantities.get(limit.quantity)
            if known is None:
                problems.append(
                    f"class {entry.id}, limit {limit.id}: the canon has no quantity {limit.quantity}"
                )
            elif limit.unit is not None:
                try:
                    to_canon_unit(1.0, limit.unit, known.unit)
                except ValueError as exc:
                    problems.append(f"class {entry.id}, limit {limit.id}: {exc}")
    return problems


def shipped_mission_classes() -> MissionClassTable:
    """Load the table shipped with the package (``mission_classes.json``).

    It is generated from ``_reversa_sdd/calculations/evaluation/mission_classes.yaml`` by
    ``python -m aero_kernel.importer.mission_classes`` and never edited by hand.

    Returns:
        The validated table.
    """
    path = Path(__file__).resolve().parent / "mission_classes.json"
    return MissionClassTable.model_validate_json(path.read_text(encoding="utf-8"))

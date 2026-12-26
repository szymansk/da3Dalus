"""Published Level 1 bounds of three damping ratios, with their source (gh-1594, ADR 0028).

The reference the ``evaluate`` tool places a dynamic figure against. The bounds are the Level 1
requirements of MIL-F-8785C as reproduced in Sadraey, Aircraft Design (2013); they are written for
manned aircraft. They are dimensionless ratios, so they need no scaling with size; that the same
values suit a model is not established by a read source, which is why the statement names the
bound as one for manned aircraft. The dimensional bounds of the same tables (roll time constant,
spiral, time to bank) are left out because no read source scales them to model size.

A bound is shown and compared, never used as a limit. Which flight-phase category a mission
corresponds to is an assumption of da3Dalus: no source maps RC missions to categories.
"""

from __future__ import annotations

from dataclasses import dataclass

from aero_kernel.reference_fleet import MissionClass

CATEGORIES = ("A", "B", "C")
# The words of a statement. A bound open above is a minimum: a value on or past it "meets" it,
# because "above Level 1" would read as outside Level 1.
BAND_NAME = "the Level 1 band for manned aircraft (MIL-F-8785C)"
MINIMUM_NAME = "the Level 1 minimum for manned aircraft (MIL-F-8785C)"
CATEGORY_BASIS = (
    "assumption of da3Dalus: no source maps RC missions to flight-phase categories; "
    "aerobatic is taken as Category A, trainer as Category B"
)
_SADRAEY = "MIL-F-8785C as reproduced in Sadraey, Aircraft Design (2013), "

# The assumption: mission -> flight-phase category. Any other mission has none.
ASSUMED_CATEGORY: dict[MissionClass, str] = {
    MissionClass.AEROBATIC: "A",
    MissionClass.TRAINER: "B",
}


@dataclass(frozen=True)
class DampingBound:
    """The Level 1 bound of one damping ratio, per flight-phase category.

    Attributes:
        figure: Name of the dynamic figure.
        source: Where the bound is published.
        limits: Per category, ``(lower, upper)``; ``None`` where the bound is open on that side.
    """

    figure: str
    source: str
    limits: dict[str, tuple[float | None, float | None]]


DAMPING_BOUNDS: dict[str, DampingBound] = {
    b.figure: b
    for b in (
        DampingBound(
            "phugoid_damping_ratio",
            _SADRAEY + "Table 12.10 (Level 1, all flight phases)",
            {c: (0.04, None) for c in CATEGORIES},
        ),
        DampingBound(
            "short_period_damping_ratio",
            _SADRAEY + "Table 12.11 (Level 1)",
            {"A": (0.35, 1.30), "B": (0.30, 2.00), "C": (0.35, 1.30)},
        ),
        DampingBound(
            "dutch_roll_damping_ratio",
            _SADRAEY + "Table 12.16 (Level 1, Class I)",
            {"A": (0.19, None), "B": (0.08, None), "C": (0.08, None)},
        ),
    )
}

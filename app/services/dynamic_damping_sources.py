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


# --- the short-period frequency (gh-1610) -------------------------------------------------------
#
# MIL-F-8785C (5 Nov 1980), 3.2.2.1.1 and Figure 2 (Category B flight phases), p. 15: lines of
# constant omega_nSP^2 / (n/alpha), read from the scan at everyspec.com. The lower bound of Level 1
# is 0.085, the lower bound of Levels 2 and 3 is 0.038 (Figure 2 makes no class distinction). The
# upper bounds (3.6 and 10.0) are not used: they depend strongly on the reference span.
#
# Foster (2004) shifts the lower limits for small aircraft by dynamic scaling, omega_small =
# omega_large * sqrt(N), from the span of a Boeing 747 (60 m) against 0.75 m, Category B only; the
# flight-test transitions of two aircraft lie at the shifted Level 2 limit. Foster calls the span
# as scaling parameter "somewhat arbitrary" (p. 72). N = 60 m / b of each design is a
# generalisation of da3Dalus: Foster used the fixed N = 80.
LEVEL_1_LOWER = 0.085
LEVEL_2_LOWER = 0.038
REFERENCE_SPAN_M = 60.0
FREQUENCY_CATEGORY = "B"
FOSTER_SOURCE = (
    "MIL-F-8785C (1980), 3.2.2.1.1 and Figure 2 (Category B), lower limits of "
    "omega^2 / (n/alpha) 0.085 (Level 1) and 0.038 (Level 2), scaled with N = 60 m / b after "
    "Foster, T. M. (2004), Dynamic Stability and Handling Qualities of Small Unmanned-Aerial-"
    "Vehicles, MSc thesis, Brigham Young University, ch. 5.4-5.5 (N = 80 there, from b = 0.75 m); "
    "N per design is da3Dalus's generalisation"
)
# The simulation's static n/alpha at the frequency's state; the name may still change
# (szymansk/da3Dalus_simulation#2, gh-1613).
STATIC_N_PER_ALPHA = "static_load_factor_per_alpha"
FREQUENCY_ASSUMPTIONS = (
    "the span is the scale (Foster calls this choice somewhat arbitrary)",
    "a similar mass distribution (Froude similarity)",
    "Foster's flight tests rest on two aircraft",
    "the inertia is mostly estimated on the simulation side",
    f"n/alpha is the simulation's static value (`{STATIC_N_PER_ALPHA}`) at the figure's "
    "speed and mass, taken from the same figure set as the frequency; the kernel supplies the "
    "span only",
)
FREQUENCY_CAVEAT = (
    "The position replaces neither the static margin nor trimmability: a design can meet the "
    "minimum and still not be flyable."
)

"""Published static-margin values by mission, each with its source (gh-1565, ADR 0028).

The reference table the ``evaluate`` tool shows next to a design: what the literature says about
the static margin of a model of a given mission, split by the state it refers to (first flight,
trimmed, general). Values are fractions of the mean aerodynamic chord. They are shown, never used
as a pass/fail limit; where sources disagree, both are shown.

The collection was assembled for gh-1565 (issue comment of 2026-12-25, expert consultation and web
research); the sources are named per entry. Regime (ADR 0028): every entry is stated for model
aircraft except Drela's, which is MIT's design-rule note used for RC-scale student aircraft.

Left out on purpose: Lennon ch. 22 (canard, 25 % design / 10 % usable). It is a configuration, not
a mission of the selection graph, so no mission would ever show it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from aero_kernel.reference_fleet import MissionClass

State = Literal["first_flight", "trimmed", "general"]
SourceKind = Literal["primary note", "book", "magazine", "hobby site", "wiki"]
FIRST_FLIGHT: State = "first_flight"
TRIMMED: State = "trimmed"
GENERAL: State = "general"
_PRIMARY: SourceKind = "primary note"
_BOOK: SourceKind = "book"
_MAGAZINE: SourceKind = "magazine"
_HOBBY: SourceKind = "hobby site"
_WIKI: SourceKind = "wiki"
SOURCE_KINDS: tuple[SourceKind, ...] = (_PRIMARY, _BOOK, _MAGAZINE, _HOBBY, _WIKI)

_RCPD = "rcplanedesigner.com, first-flight CG / static margin page"
_LENNON = 'A. Lennon, "Basics of R/C Model Aircraft Design" (1996)'
_MIN, _TYPICAL, _MAX = "minimum", "typical", "maximum"
_LOWER, _UPPER = "lower end", "upper end"


@dataclass(frozen=True)
class StaticMarginSource:
    """One published statement about the static margin.

    Attributes:
        id: Stable key of the entry.
        missions: The missions it applies to; ``None`` for a general statement about every model.
        state: What it refers to: the first flight, the trimmed model, or the design in general.
        values: Named values as fractions of the MAC, in the source's order.
        text: The source and what it says, short.
        url: Where it can be read, when the source gives one.
        kind: What kind of source it is.
    """

    id: str
    missions: tuple[MissionClass, ...] | None
    state: State
    values: tuple[tuple[str, float], ...]
    text: str
    url: str | None
    kind: SourceKind


_GLIDERS = (
    MissionClass.GLIDER_TRAINER,
    MissionClass.THERMAL,
    MissionClass.SLOPE,
    MissionClass.THROW_GLIDER,
    MissionClass.SCALE_GLIDER,
    MissionClass.ELECTRIC_GLIDER,
    MissionClass.LAUNCH_GLIDER,
)

STATIC_MARGIN_SOURCES: tuple[StaticMarginSource, ...] = (
    StaticMarginSource(
        id="drela_2009",
        missions=None,
        state=GENERAL,
        values=((_LOWER, 0.05), (_UPPER, 0.15), ("practical aft CG limit", 0.0)),
        text='M. Drela, MIT 16.unified Lab 11 "Basic Aircraft Design Rules" (2009), eq. 2: '
        "S.M. = +0.05 ... +0.15 for a well-behaved aircraft; S.M. = 0 is the practical aft CG "
        "limit.",
        url="https://web.mit.edu/16.unified/www/SPRING/systems/Lab_Notes/desrules.pdf",
        kind=_PRIMARY,
    ),
    StaticMarginSource(
        id="model_aviation_2004_range",
        missions=None,
        state=GENERAL,
        values=((_LOWER, 0.05), (_UPPER, 0.25)),
        text='Model Aviation, "Fundamentals of Stability" (Aug 2004): 5-25 % MAC; trainers and '
        "sport/scale models favour the forward end, aerobatic airplanes and gliders the aft end.",
        url="https://library.modelaviation.com/article/fundamentals-stability-200408",
        kind=_MAGAZINE,
    ),
    StaticMarginSource(
        id="model_aviation_2004_start",
        missions=None,
        state=FIRST_FLIGHT,
        values=(("start", 0.15),),
        text='Model Aviation, "Fundamentals of Stability" (Aug 2004): start with the CG 15 % MAC '
        "ahead of the neutral point.",
        url="https://library.modelaviation.com/article/fundamentals-stability-200408",
        kind=_MAGAZINE,
    ),
    StaticMarginSource(
        id="rcplanedesigner_trainer",
        missions=(MissionClass.TRAINER,),
        state=TRIMMED,
        values=((_MIN, 0.05), (_TYPICAL, 0.10), (_MAX, 0.15)),
        text=f"{_RCPD}: trainer 5 / 10 / 15 % MAC.",
        url=None,
        kind=_HOBBY,
    ),
    StaticMarginSource(
        id="rcplanedesigner_sport",
        missions=(MissionClass.SPORT,),
        state=TRIMMED,
        values=((_MIN, 0.03), (_TYPICAL, 0.04), (_MAX, 0.05)),
        text=f"{_RCPD}: sport 3 / 4 / 5 % MAC.",
        url=None,
        kind=_HOBBY,
    ),
    StaticMarginSource(
        id="rcplanedesigner_aerobatic",
        missions=(MissionClass.AEROBATIC,),
        state=TRIMMED,
        values=((_MIN, 0.0), (_TYPICAL, 0.015), (_MAX, 0.03)),
        text=f"{_RCPD}: aerobatic 0 / 1.5 / 3 % MAC.",
        url=None,
        kind=_HOBBY,
    ),
    StaticMarginSource(
        id="rcplanedesigner_first_flight",
        missions=(MissionClass.TRAINER, MissionClass.SPORT, MissionClass.AEROBATIC),
        state=FIRST_FLIGHT,
        values=(("floor", 0.05),),
        text=f"{_RCPD}: at least 5 % MAC for the first flight, for each of its missions "
        "(trainer, sport, aerobatic).",
        url=None,
        kind=_HOBBY,
    ),
    StaticMarginSource(
        id="lennon_ch6_sport",
        missions=(MissionClass.SPORT,),
        state=GENERAL,
        values=((_TYPICAL, 0.10), (_MIN, 0.05)),
        text=f"{_LENNON}, ch. 6: sport models 10 % MAC, minimum 5 %.",
        url=None,
        kind=_BOOK,
    ),
    StaticMarginSource(
        id="lennon_ch23_tailless",
        missions=(MissionClass.FLYING_WING,),
        state=GENERAL,
        values=((_LOWER, 0.05), (_UPPER, 0.10)),
        text=f"{_LENNON}, ch. 23: tailless models including planks 5-10 % MAC.",
        url=None,
        kind=_BOOK,
    ),
    StaticMarginSource(
        id="hepperle_flywing1",
        missions=(MissionClass.FLYING_WING,),
        state=GENERAL,
        values=((_LOWER, 0.02), (_UPPER, 0.05)),
        text="M. Hepperle, mh-aerotools, flying wings part 1: static margin 0.02-0.05.",
        url="https://www.mh-aerotools.de/airfoils/flywing1.htm",
        kind=_HOBBY,
    ),
    StaticMarginSource(
        id="rc_network_glider_first_flight",
        missions=_GLIDERS,
        state=FIRST_FLIGHT,
        values=(("about", 0.15),),
        text="RC-Network wiki, Schwerpunktlage erfliegen: a glider's first flight with the CG "
        "about 15 % MAC ahead of the neutral point.",
        url=None,
        kind=_WIKI,
    ),
)

FLIGHT_TESTING_TEXT = (
    "The final CG is found in flight: find the aftmost CG that is neutrally stable by the dive "
    "test, then move it forward in steps."
)
FLIGHT_TESTING_SOURCE = 'M. Drela, "Center of Gravity Location" (2001)'
FLIGHT_TESTING_URL = (
    "https://charlesriverrc.org/articles/field-and-flying/center-of-gravity-location/"
)

POWER_EFFECTS_SOURCE = f"{_LENNON}, ch. 6"


def specific_sources(mission: MissionClass) -> list[StaticMarginSource]:
    """The entries that name this mission."""
    return [s for s in STATIC_MARGIN_SOURCES if s.missions is not None and mission in s.missions]


def general_sources() -> list[StaticMarginSource]:
    """The entries that apply to every model."""
    return [s for s in STATIC_MARGIN_SOURCES if s.missions is None]

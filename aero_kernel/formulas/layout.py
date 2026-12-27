"""The layout check the neutral point and the trim share (ARCHITECTURE ch. 8.5, #1203, #1206)."""

from collections import Counter

from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import AirplaneGeometry

__all__ = ["pitch_layout"]

# The surface types allowed beside the one main wing and the pitch surface, if any (any number).
_BESIDE = frozenset({"vertical_tail", "winglet"})
# The pitch surfaces: a V-tail counts as the horizontal tail (maintainer 2026-10-27, #1208).
_PITCH = ("horizontal_tail", "v_tail")


def pitch_layout(airplane: AirplaneGeometry, subject: str) -> tuple[str, str | None]:
    """The keys of the main wing and of the pitch surface, ``None`` for a tailless aircraft.

    Decided from ``surface_type`` only (#1187), never from the planform.

    Args:
        airplane: The geometry.
        subject: What is refused, for the message (``the neutral point``).

    Raises:
        FormulaError: ``unsupported_configuration`` (``unsupported_layout``) unless there is exactly
            one ``main_wing`` and at most one ``horizontal_tail`` or ``v_tail`` (any ``vertical_tail``
            and ``winglet``): a canard, a tandem wing or two pitch surfaces (#1207).
    """
    wings = list((airplane.wings or {}).items())
    types = Counter(wing.surface_type for _, wing in wings)
    others = set(types) - {"main_wing", *_PITCH} - _BESIDE
    if types["main_wing"] != 1 or sum(types[kind] for kind in _PITCH) > 1 or others:
        found = sorted(str(wing.surface_type) for _, wing in wings)
        raise FormulaError(
            ErrorCategory.UNSUPPORTED_CONFIGURATION,
            "unsupported_layout",
            f"{subject} is defined here for one main wing with one horizontal tail or V-tail, "
            f"or with none (tailless); this airplane has the surfaces {', '.join(found)}",
            "a canard and a tandem wing are not covered yet (#1207)",
            detail={"surface_types": list(found)},
            parameter="airplane",
        )
    main = next(key for key, wing in wings if wing.surface_type == "main_wing")
    tail = next((key for key, wing in wings if wing.surface_type in _PITCH), None)
    return main, tail

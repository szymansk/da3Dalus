"""Pure helpers of the stall problem (canon ``stall-speed``, K32)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

__all__ = [
    "StallTemplate",
    "dip_before",
    "dip_before_from_zero",
    "first_crossing_below",
    "local_extrema",
    "local_extrema_from_zero",
    "main_extremum",
    "main_extremum_from_zero",
    "template_score",
]


def local_extrema(values: Sequence[float], *, maximum: bool) -> list[int]:
    """Return the indices of the local extrema of a series, in scan order.

    A local maximum is a sample not lower than its predecessor and higher than its successor (a
    plateau counts at its last sample); a minimum is the mirror. The first or last sample is never
    an extremum, because a boundary sample is no turning point (ADR 0020).

    Args:
        values: The series in scan order, e.g. ``C_L`` over rising angle of attack.
        maximum: ``True`` for the maxima, ``False`` for the minima.

    Returns:
        The indices, empty if the series does not turn inside its range.
    """
    sign = 1.0 if maximum else -1.0
    found: list[int] = []
    for index in range(1, len(values) - 1):
        before, here, after = (sign * values[i] for i in (index - 1, index, index + 1))
        if here >= before and here > after:
            found.append(index)
    return found


@dataclass(frozen=True)
class StallTemplate:
    """The shape a stall has on a sampled lift curve: a rise, the maximum, a sharp fall (gh-1423).

    Over the offset ``x`` from the maximum, in samples: ``rise_weight * x / rise`` before it (so
    ``-rise_weight`` at the first sample of the window) and ``-x / fall`` behind it (``-1`` at the
    last sample). The fall weighs more than the rise: a stall is told by what follows it.

    The template also carries the candidate condition its matches are asked at
    (:func:`main_extremum`), so that the solver's bracket and the postcondition read one object
    (ADR 0022).

    Attributes:
        rise: The samples of the window before the maximum, >= 1.
        fall: The samples of the window behind the maximum, >= 1.
        rise_weight: The depth of the rise relative to the fall, > 0.
        recovery: The fraction of the dip behind a higher earlier maximum that a lower maximum must
            climb back to be a candidate, in [0, 1].
    """

    rise: int
    fall: int
    rise_weight: float
    recovery: float

    @classmethod
    def on_grid(
        cls,
        step_deg: float,
        *,
        rise_deg: float,
        fall_deg: float,
        rise_weight: float,
        recovery: float,
    ) -> Self:
        """The template on a sweep of spacing ``step_deg``, from its widths in degrees.

        Args:
            step_deg: The spacing of the sweep in degrees.
            rise_deg: The width of the window before the maximum in degrees.
            fall_deg: The width of the window behind the maximum in degrees.
            rise_weight: The depth of the rise relative to the fall.
            recovery: The candidate recovery fraction (:attr:`recovery`).

        Returns:
            The template with the widths in samples, each at least one.
        """
        return cls(
            rise=max(1, round(rise_deg / step_deg)),
            fall=max(1, round(fall_deg / step_deg)),
            rise_weight=rise_weight,
            recovery=recovery,
        )

    def weights(self) -> tuple[float, ...]:
        """The template's values over the window, with the mean removed and scaled to unit norm."""
        raw = [
            self.rise_weight * offset / self.rise if offset < 0 else -offset / self.fall
            for offset in range(-self.rise, self.fall + 1)
        ]
        mean = math.fsum(raw) / len(raw)
        centred = [value - mean for value in raw]
        norm = math.sqrt(math.fsum(value * value for value in centred))
        return tuple(value / norm for value in centred)


def template_score(values: Sequence[float], index: int, template: StallTemplate) -> float:
    """How strongly the series around ``index`` follows the stall template: a projection.

    The samples of the window (``template.rise`` before ``index`` to ``template.fall`` behind it),
    with their mean removed, are multiplied with the template and summed. The score has the unit of
    the series: it grows with the size of the rise and the fall, not only with their shape (a
    normalised correlation would rate a tiny bump of the right shape as high as a stall).

    A window that reaches past either end of the series is cut there, and the template with it: the
    score is that of the samples the series has, with their own mean removed. What the series does
    not show is not credited.

    Args:
        values: The series, e.g. ``C_L`` over rising angle of attack.
        index: The sample to score, normally a local maximum.
        template: The template.

    Returns:
        The score.
    """
    low, high = max(0, index - template.rise), min(len(values) - 1, index + template.fall)
    window = values[low : high + 1]
    mean = math.fsum(window) / len(window)
    weights = template.weights()[low - (index - template.rise) :]
    return math.fsum(
        weight * (value - mean) for weight, value in zip(weights, window, strict=False)
    )


def main_extremum(
    values: Sequence[float], *, maximum: bool, template: StallTemplate, start: int = 0
) -> int | None:
    """Return the index of the main extremum of a series: the stall of a lift curve.

    The rule (maintainer, gh-1423), for a maximum:

    1. The candidates are the local maxima (:func:`local_extrema`) from ``start`` on that are
       higher than every local maximum before them in scan order, and those that are not but climb
       back at least ``template.recovery`` of the dip between the highest earlier maximum and
       themselves: ``(c - valley) >= recovery * (record - valley)``, ``valley`` the lowest sample
       between the two (2026-12-07, replacing the strict record condition of 2026-12-02: a lower
       maximum the curve climbs back to is a stall that a hump before it only precedes; a bump
       inside the descent is not).
    2. Of the candidates the one whose neighbourhood matches the stall template best
       (:func:`template_score`; 2026-11-27: the maximum "wo es danach richtig abstuerzt",
       2026-12-01: a template "rise, maximum, sharp fall" matched at each maximum); of two with
       the same score the first in scan order.

    A minimum is the mirror. A shoulder before the real maximum is a candidate and scores low
    because the curve goes on rising behind it; a flat post-stall plateau higher than the stall is a
    candidate and scores low; a lower maximum before the crash that the curve climbs back to from
    the dip behind a higher hump is a candidate and wins by its fall; a ledge or bump inside the
    descent climbs back too little and is no candidate. The main maximum is therefore not always the
    highest one. The end of the series is no extremum.

    Args:
        values: The series in scan order, e.g. ``C_L`` over rising angle of attack.
        maximum: ``True`` for the main peak, ``False`` for the main trough.
        template: The stall template, its widths in samples of this series, and the recovery
            fraction of the candidate condition.
        start: The first sample of the scan. Extrema are sought from it on, and only they set the
            record; the window of an extremum also reads the samples before it.

    Returns:
        The index of the extremum, or ``None`` if the series does not turn inside its range.
    """
    sign = 1.0 if maximum else -1.0
    series = [sign * value for value in values]
    best: int | None = None
    best_score = 0.0
    record_at: int | None = None
    for found in local_extrema(series[start:], maximum=True):
        index = start + found
        higher = record_at is None or series[index] > series[record_at]
        candidate = higher or _climbs_back(series, record_at, index, template.recovery)
        if higher:
            record_at = index
        if not candidate:
            continue
        score = template_score(series, index, template)
        if best is None or score > best_score:
            best, best_score = index, score
    return best


def _climbs_back(
    series: Sequence[float], record_at: int | None, index: int, fraction: float
) -> bool:
    """Whether the maximum at ``index`` climbs back ``fraction`` of the dip behind ``record_at``."""
    if record_at is None:
        return True
    valley = min(series[record_at : index + 1])
    return series[index] - valley >= fraction * (series[record_at] - valley)


def dip_before(values: Sequence[float], index: int, *, maximum: bool, start: int = 0) -> int | None:
    """Return the lowest sample between ``index`` and a strictly higher maximum before it.

    The highest local maximum from ``start`` before ``index`` is compared with the extremum at
    ``index``; if it is higher, the lowest sample between the two (the first of equal ones) is the
    dip the curve climbs back from. The stall problem starts its window of alpha there, so IPOPT
    cannot run onto the higher hump (gh-1423, 2026-12-07). A minimum is the mirror.

    Args:
        values: The series in scan order.
        index: The extremum, normally the one :func:`main_extremum` picks.
        maximum: ``True`` for a peak, ``False`` for a trough.
        start: The first sample of the scan.

    Returns:
        The index of the dip, or ``None`` if nothing higher lies before ``index``.
    """
    sign = 1.0 if maximum else -1.0
    series = [sign * value for value in values]
    record_at: int | None = None
    for found in local_extrema(series[start:index], maximum=True):
        at = start + found
        if record_at is None or series[at] > series[record_at]:
            record_at = at
    if record_at is None or series[record_at] <= series[index]:
        return None
    return min(range(record_at, index + 1), key=lambda k: series[k])


def _scan_from_zero(alphas_deg: Sequence[float], *, upright: bool) -> list[int]:
    """The sample indices from the sample nearest alpha = 0 towards rising (falling) alpha."""
    if not alphas_deg:
        return []
    start = min(range(len(alphas_deg)), key=lambda k: abs(alphas_deg[k]))
    return list(range(start, len(alphas_deg))) if upright else list(range(start, -1, -1))


def local_extrema_from_zero(
    alphas_deg: Sequence[float], cl: Sequence[float], *, upright: bool
) -> list[int]:
    """Return the sample indices of the C_L peaks (upright) or troughs (inverted) from alpha = 0.

    Args:
        alphas_deg: Angles of attack in degrees, rising.
        cl: Lift coefficient per sample.
        upright: ``True`` for the peaks above alpha = 0, ``False`` for the troughs below it.

    Returns:
        The indices into the series in scan order, empty if the curve does not turn on that side.
    """
    scan = _scan_from_zero(alphas_deg, upright=upright)
    return [scan[k] for k in local_extrema([cl[k] for k in scan], maximum=upright)]


def main_extremum_from_zero(
    alphas_deg: Sequence[float], cl: Sequence[float], *, upright: bool, template: StallTemplate
) -> int | None:
    """Return the sample index of the main C_L peak (upright) or trough (inverted) from alpha = 0.

    The scan starts at the sample nearest alpha = 0 and runs towards rising alpha for a peak and
    falling alpha for a trough (canon K32); the main extremum is, of the local maxima (minima) of
    that side that are higher (lower) than every one before them in scan order, the one that
    matches the stall template best (:func:`main_extremum`). The window of an
    extremum near alpha = 0 reads the samples on the other side of it.

    Args:
        alphas_deg: Angles of attack in degrees, rising and equally spaced.
        cl: Lift coefficient per sample.
        upright: ``True`` for the C_L,max branch (n > 0), ``False`` for the C_L,min branch.
        template: The stall template, its widths in samples of this sweep
            (:meth:`StallTemplate.on_grid`).

    Returns:
        The index into the series, or ``None`` if the curve does not turn inside the range.
    """
    if not alphas_deg:
        return None
    start = min(range(len(alphas_deg)), key=lambda k: abs(alphas_deg[k]))
    if upright:
        return main_extremum(cl, maximum=True, template=template, start=start)
    last = len(cl) - 1
    found = main_extremum(cl[::-1], maximum=False, template=template, start=last - start)
    return None if found is None else last - found


def dip_before_from_zero(
    alphas_deg: Sequence[float], cl: Sequence[float], index: int, *, upright: bool
) -> int | None:
    """Return the dip before the C_L extremum at ``index`` in the scan from alpha = 0.

    :func:`dip_before` on the scan of :func:`main_extremum_from_zero`: towards rising alpha for a
    peak, towards falling alpha for a trough.

    Args:
        alphas_deg: Angles of attack in degrees, rising.
        cl: Lift coefficient per sample.
        index: The extremum's sample index into the series.
        upright: ``True`` for a peak above alpha = 0, ``False`` for a trough below it.

    Returns:
        The sample index of the dip, or ``None`` if nothing higher (lower) lies before it.
    """
    if not alphas_deg:
        return None
    start = min(range(len(alphas_deg)), key=lambda k: abs(alphas_deg[k]))
    if upright:
        return dip_before(cl, index, maximum=True, start=start)
    last = len(cl) - 1
    found = dip_before(cl[::-1], last - index, maximum=False, start=last - start)
    return None if found is None else last - found


def first_crossing_below(
    alphas_deg: Sequence[float], cl: Sequence[float], alpha_start_deg: float, level: float
) -> float | None:
    """Return the angle where ``C_L`` first falls to ``level`` past a start sample (canon ``stall-break``).

    The scan runs forward from the sample at ``alpha_start_deg`` (the stall angle); the first sample
    with ``C_L <= level`` and its predecessor bracket the crossing, which is interpolated linearly
    between them. A sample on the level is the crossing itself.

    Args:
        alphas_deg: Angles of attack in degrees, rising.
        cl: Lift coefficient per sample.
        alpha_start_deg: The angle to start from; must be one of ``alphas_deg``.
        level: The lift coefficient to fall to.

    Returns:
        The interpolated angle in degrees, or ``None`` if the start is no sample or the series never
        falls to the level (the event is not bracketed; no sample is substituted, ADR 0020).
    """
    if alpha_start_deg not in alphas_deg:
        return None
    start = list(alphas_deg).index(alpha_start_deg)
    for k in range(start + 1, len(alphas_deg)):
        if cl[k] <= level:
            before, after = cl[k - 1], cl[k]
            share = (before - level) / (before - after) if before > after else 1.0
            return alphas_deg[k - 1] + share * (alphas_deg[k] - alphas_deg[k - 1])
    return None

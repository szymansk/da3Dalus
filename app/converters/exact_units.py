"""Exact decimal unit shifts (m <-> mm, kg <-> g, Pa <-> MPa).

A float multiplied by 1000 can miss the decimal value by one ulp (``0.0062 * 1000`` is
``6.200000000000001``), and such a miss breaks a stored round trip. Shifting the shortest decimal
form of the float instead gives the float nearest to the decimal value, so a shift and its inverse
return the value unchanged for every value with up to 15 significant digits.
"""

from __future__ import annotations

from decimal import Decimal


def scale_exact(value: float, power: int) -> float:
    """``value * 10**power``, computed on the decimal form of ``value``.

    Args:
        value: The number in the source unit.
        power: The power of ten to shift by: 3 for m -> mm and kg -> g, -6 for Pa -> MPa.

    Returns:
        The float nearest to the shifted decimal value.
    """
    return float(Decimal(repr(float(value))).scaleb(power))

"""Canon formula ``elevator-reserve``: r = 1 - delta_trim / delta_up, with ``deflection_up_not_zero`` (gh-1619)."""

from aero_kernel.context import Context, Inputs
from aero_kernel.formulas.values import number
from aero_kernel.registry import CheckResult, formula, precondition

__all__ = ["deflection_up_not_zero", "elevator_reserve"]


@precondition("elevator-reserve", "deflection_up_not_zero")
def deflection_up_not_zero(x: Inputs) -> CheckResult:
    """The given nose-up deflection must not be zero: the relation divides by it.

    A deflection of zero is no available deflection, so no share of it exists; the canon declares
    the violation an error and nothing is substituted (ADR 0020).
    """
    given = number(x, "delta_e_up")
    if given:  # exactly zero is the one refused value; any other number divides
        return CheckResult(state="held", message=f"the given deflection {given} deg is not zero")
    return CheckResult(
        state="violated",
        message=(
            "the given elevator deflection is 0 deg, so no share of it exists; give the nose-up "
            "deflection in degrees (trailing edge up is negative)"
        ),
    )


@formula("elevator-reserve")
async def elevator_reserve(x: Inputs, ctx: Context) -> dict[str, float]:
    """The part of the given nose-up deflection that the trim leaves.

    Both angles carry the canon sign (trailing edge up negative), so their ratio is the share
    used: 1 nothing used, 0 all of it, below 0 more than was given, above 1 a nose-down trim. A
    number, not a verdict (A10). Under worlds it runs once per assignment of ``neutral-point``.

    Args:
        x: ``delta_e_trim`` the trimmed deflection and ``delta_e_up`` the given nose-up
            deflection, both in degrees (``delta_e_up`` not zero by the precondition).
        ctx: The formula context (unused: no solver, no caveat of its own).

    Returns:
        ``r_e`` dimensionless.
    """
    return {"r_e": 1.0 - number(x, "delta_e_trim") / number(x, "delta_e_up")}

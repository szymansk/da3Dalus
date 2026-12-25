"""minimum-drag-speed of two STING_RAY exports that differ far below plan accuracy (gh-1570).

Aero tier, real AeroSandbox and IPOPT through the public compute(). The two documents differ only in
the root section (leading edge 0.016 mm, chord 0.2 mm). With the best-glide problem started off the
lift balance (1.4 times the bracketing speed at half the peak angle: the lift there is 1.7 times the
weight), IPOPT's first step left the pre-stall branch for the negative-lift half-plane and ended in
'Infeasible_Problem_Detected' on ``d65931a``, while ``d657dba`` converged. Both have one interior
optimum (a grid over alpha with V from L = W: (L/D) 14.39 near 5 deg, smooth on both sides), so a
change of this size must not decide whether there is a value.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from aero_kernel import compute
from aero_kernel.schema import AircraftInput, QuantityStatus
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.formula_builders import close
from aero_kernel.tests.reference_fleet import read_selig_coordinates

pytestmark = [pytest.mark.aero, pytest.mark.asyncio]

FIXTURES = Path(__file__).parent / "fixtures" / "sting_ray_gh1570"
DOCUMENTS = ("d65931a", "d657dba")
# The conditions of the plan batch for STING_RAY (test_plan_batch_fleet.py): the plan's mass,
# sea level, SM_target 0.10.
VALUES = {"aircraft-mass": 2.948, "altitude": 0.0, "static-margin-target": 0.10}
SLUGS = ("minimum-drag-speed", "max-lift-to-drag-ratio")
# Regression (not validation): what this build computes for both documents (gh-1570, recorded from
# four start points on the lift balance, which all reach it in 4 to 8 iterations).
V_MD = 15.0464


def document(name: str) -> dict[str, Any]:
    """The export with its airfoil paths resolved by file name into inline coordinates."""
    loaded: dict[str, Any] = json.loads((FIXTURES / f"{name}.flugzeug.json").read_text())
    for wing in loaded["wings"].values():
        for section in wing["x_secs"]:
            path = FIXTURES / Path(section["airfoil"]).name
            section["airfoil"] = {"coordinates": read_selig_coordinates(path)}
    return loaded


async def best_glide(name: str) -> dict[str, float | None]:
    given = AircraftInput.model_validate({"airplane": document(name), "values": VALUES})
    result = await compute(given, request(*SLUGS))
    for quantity in result.quantities:
        assert quantity.status is QuantityStatus.OK, (name, quantity.slug, quantity.error)
    return {quantity.slug: quantity.value for quantity in result.quantities}


@pytest.mark.parametrize("name", DOCUMENTS)
async def test_the_best_glide_of_both_exports_converges_to_one_optimum(name: str) -> None:
    values = await best_glide(name)
    assert close(values["minimum-drag-speed"], V_MD, 1e-4), values

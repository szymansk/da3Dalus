"""roll-rate-approach of a BRYAN export whose aileron hinge jumps at shared ribs (gh-1582).

Aero tier, real AeroSandbox and AVL through the public compute(). The document gives the two
segments meeting at y = 0.12699 m the hinges 0.7628 and 0.7623 of the 0.136997 m chord: a jump in
hinge x of 68.5 µm, above the join tolerance of the canon rule ``hinge-line-continuity``. The AVL
world refuses it (``hinge_line_discontinuous``), and the refusal states where, by how much and
against which tolerance, so the exporting side can see the cause.
"""

import json
import math
from pathlib import Path
from typing import Any

import pytest
from aero_kernel import compute
from aero_kernel.build import shipped_build
from aero_kernel.rules import Rules
from aero_kernel.schema import AircraftInput, QuantityStatus
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.reference_fleet import read_selig_coordinates

pytestmark = [pytest.mark.aero, pytest.mark.asyncio]

FIXTURES = Path(__file__).parent / "fixtures" / "bryan_gh1582"
# Fields of the app's import, not of the kernel's AirplaneGeometry (fixture README).
APP_FIELDS = ("design_requirements", "structure_mass", "installations")
# The plan's mass (total_mass_kg of the document), sea level, the roll-rate fleet test's command.
VALUES = {"aircraft-mass": 0.151, "altitude": 0.0, "aileron-deflection": 20.0}
Y_JUMP = 0.12699
CHORD_AT_JUMP = 0.136997
HINGES_AT_JUMP = (0.7628, 0.7623)


def document() -> dict[str, Any]:
    """The export with its airfoil paths resolved by file name and the app's fields left out."""
    loaded: dict[str, Any] = json.loads((FIXTURES / "8b1a173.flugzeug.json").read_text())
    for key in APP_FIELDS:
        loaded.pop(key, None)
    for wing in loaded["wings"].values():
        for section in wing["x_secs"]:
            path = FIXTURES / Path(section["airfoil"]).name
            section["airfoil"] = {"coordinates": read_selig_coordinates(path)}
    return loaded


async def test_the_refusal_of_the_bryan_export_states_the_jump_and_the_tolerance() -> None:
    given = AircraftInput.model_validate({"airplane": document(), "values": VALUES})
    result = await compute(given, request("roll-rate-approach"))
    (quantity,) = result.quantities
    assert quantity.status is QuantityStatus.ERROR
    error = quantity.error
    assert error is not None
    assert error.code == "hinge_line_discontinuous"
    assert error.world == "roll-rate=avl"
    tolerance = Rules(shipped_build().model).value("hinge-line-continuity", "join_tolerance")
    jump = abs(HINGES_AT_JUMP[0] - HINGES_AT_JUMP[1]) * CHORD_AT_JUMP
    detail = {k: v for k, v in error.detail.items() if isinstance(v, float)}
    assert math.isclose(detail["y_m"], Y_JUMP, abs_tol=1e-9)
    assert math.isclose(detail["jump_m"], jump, rel_tol=1e-6)
    assert math.isclose(detail["join_tolerance_m"], tolerance, rel_tol=1e-12)
    assert f"jump of {jump:.3g} m at y = {Y_JUMP:.6g} m" in error.message
    assert f"join tolerance {tolerance:g} m" in error.message

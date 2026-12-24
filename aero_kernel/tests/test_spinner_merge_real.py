"""A spinner merged into its parent for the solvers, against real AVL and AeroSandbox (#1375).

Aero tier. The Bf 109 E of the reference fleet has a separate spinner since the fleet follows the
digitising team's current exports (gh-1448): its nose up to the joint section is a body of role
``spinner`` attached to the fuselage, which starts at that same section. The aircraft without the split
is rebuilt from it (spinner and fuselage as one body, the joint section once), so the merge must give
the solvers that original fuselage back: AVL's body starts at the spinner tip and AeroBuildup's
fuselage has the wetted area of the whole body, spinner included. (Until gh-1448 the fleet's Bf 109
had no spinner, and the test cut the spinner out of its whole nose.)
"""

import copy
import math
from typing import Any

import pytest
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.runtime import SolverRuntime
from aero_kernel.schema import AircraftInput
from aero_kernel.solvers.asb_airplane import to_asb_airplane
from aero_kernel.solvers.avl import AvlAdapter
from aero_kernel.solvers.avl_body import mesh_bodies
from aero_kernel.tests.reference_fleet import FleetMember, reference_document
from aero_kernel.validate import validate_aircraft

pytestmark = pytest.mark.aero

CL = 0.5  # any lift coefficient: the split and the whole aircraft run at the same one


def with_spinner() -> dict[str, Any]:
    """The Bf 109 as the fleet has it: the nose is a tractor spinner on the fuselage."""
    return reference_document(FleetMember.BF109_E)


# The spinner's stations without its joint section, which the fuselage starts with: what the merge adds.
SPLIT = len(with_spinner()["fuselages"]["spinner"]["x_secs"]) - 1


def whole() -> dict[str, Any]:
    """The Bf 109 without the split: spinner and fuselage as one body, the joint section once."""
    document = with_spinner()
    spinner = document["fuselages"].pop("spinner")
    fuselage = document["fuselages"]["fuselage"]
    assert spinner["x_secs"][-1] == fuselage["x_secs"][0]  # the section the two share
    fuselage["x_secs"] = copy.deepcopy(spinner["x_secs"][:-1]) + fuselage["x_secs"]
    return document


def test_the_split_aircraft_is_admissible_and_declares_the_merge() -> None:
    aircraft = AircraftInput.model_validate(
        {"airplane": with_spinner(), "values": {"aircraft-mass": 2.0, "gravity": 9.80665}}
    )
    result = validate_aircraft(aircraft)
    assert result.errors == ()
    (notice,) = [w for w in result.warnings if w.code == "spinner_merged_into_body"]
    assert (notice.detail["spinner"], notice.detail["parent"]) == ("spinner", "fuselage")
    assert notice.detail["end"] == "front"
    assert notice.detail["merged_stations"] == SPLIT


def test_the_avl_body_starts_at_the_spinner_tip() -> None:
    plane = AirplaneGeometry.model_validate(with_spinner())
    tip = whole()["fuselages"]["fuselage"]["x_secs"][0]["xyz"][0]
    bodies = mesh_bodies(plane)
    assert [b.name for b in bodies] == ["fuselage"]  # the canopy is merged into the fuselage too
    assert bodies[0].origin[0] == tip
    assert bodies == mesh_bodies(AirplaneGeometry.model_validate(whole()))


@pytest.mark.asyncio
async def test_avl_sees_the_same_aircraft_as_without_the_split() -> None:
    async with SolverRuntime() as runtime:
        adapter = AvlAdapter(runtime)
        want = await adapter.neutral_point(AirplaneGeometry.model_validate(whole()), CL)
        got = await adapter.neutral_point(AirplaneGeometry.model_validate(with_spinner()), CL)
    assert math.isfinite(got.x_np)
    assert got.x_np == want.x_np


def test_the_aerobuildup_wetted_area_includes_the_spinner() -> None:
    merged = to_asb_airplane(AirplaneGeometry.model_validate(with_spinner())).fuselages
    original = to_asb_airplane(AirplaneGeometry.model_validate(whole())).fuselages
    cut = copy.deepcopy(with_spinner())
    del cut["fuselages"]["spinner"]
    without = to_asb_airplane(AirplaneGeometry.model_validate(cut)).fuselages
    assert [f.name for f in merged] == ["fuselage"]  # the canopy is merged into the fuselage too
    assert math.isclose(merged[0].area_wetted(), original[0].area_wetted(), rel_tol=1e-12)
    assert merged[0].area_wetted() > without[0].area_wetted()
    assert merged[0].xsecs[0].xyz_c[0] == original[0].xsecs[0].xyz_c[0]

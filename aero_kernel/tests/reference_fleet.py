"""The reference fleet moved to :mod:`aero_kernel.reference_fleet` (public, ADR 0030).

This module re-exports it so the tests keep one import path.
"""

from typing import Any

import pytest
from aero_kernel.body_axis import AeroBuildupBodies
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.reference_fleet import (
    FLAP_DEFLECTIONS_DEG,
    PLAN_CG_MARKS,
    REFERENCE_DIR,
    FleetMember,
    PlanCgMark,
    aircraft_input,
    flap_values,
    fleet_values,
    read_selig_coordinates,
    reference_document,
)

__all__ = [
    "COMPARISON_TAILLESS",
    "FLAP_DEFLECTIONS_DEG",
    "MVP_FLEET",
    "PLAN_BATCH",
    "PLAN_CG_MARKS",
    "PLAN_COMPARISON",
    "PLAN_GOLDEN",
    "REFERENCE_DIR",
    "TAILLESS",
    "VALIDATION",
    "WITH_PITCH_TAIL",
    "FleetMember",
    "PlanCgMark",
    "aircraft_input",
    "bryan_as_the_prototype",
    "convert_with_the_true_body_axes",
    "flap_values",
    "fleet_values",
    "read_selig_coordinates",
    "reference_document",
]

# The six aircraft whose goldens the per-quantity fleet tests pin (test_*_fleet.py) and whose AVL
# files are snapshots; the 28 plan models of #1372 have their goldens in test_plan_batch_fleet.py,
# one compute each.
MVP_FLEET = (
    FleetMember.BRYAN,
    FleetMember.JAGUAR,
    FleetMember.CHEKKER,
    FleetMember.BELEMNITOS,
    FleetMember.WIESEL,
    FleetMember.RV7,
)
# Aircraft with published measurements (#1388, #1392): geometry from published sources, not from
# the app.
VALIDATION = (FleetMember.AVISTAR_ELITE, FleetMember.ULTRA_STICK_120)
# Seven more plan-derived models (gh-1448, szymansk/da3Dalus-plugins#15): the neutral point is
# compared with the designer's CG mark (test_plan_comparison_fleet.py). They are their own group, not
# in PLAN_BATCH (the 28 models of #1372), but since 2026-12-25 they are computed through the same MVP
# chain and have golden cells like the batch (PLAN_GOLDEN).
PLAN_COMPARISON = (
    FleetMember.LITTLE_PLANK_III,
    FleetMember.SPECTRE,
    FleetMember.STING_RAY,
    FleetMember.RCM_FLYING_WING,
    FleetMember.ME_163B,
    FleetMember.MAGNUM_60,
    FleetMember.CLOUD_NINER,
)
PLAN_BATCH = tuple(
    member
    for member in FleetMember
    if member not in MVP_FLEET and member not in VALIDATION and member not in PLAN_COMPARISON
)
# Every member with a golden row in test_plan_batch_fleet.py.
PLAN_GOLDEN = PLAN_BATCH + PLAN_COMPARISON
# The flying wings of the batch: a main wing and a fin, no surface that trims the pitch.
TAILLESS = (FleetMember.VOODOO, FleetMember.WINDFREAK)
# The comparison models without a pitch surface: LITTLE_PLANK_III (a plank with a fin), SPECTRE (a
# swept flying wing, since the re-export of 2026-12-25 with tip fins) and RCM_FLYING_WING (a rectangular
# flying wing with twin fins and a ventral fin) and ME_163B (a swept flying wing with one fin).
COMPARISON_TAILLESS = (
    FleetMember.LITTLE_PLANK_III,
    FleetMember.SPECTRE,
    FleetMember.RCM_FLYING_WING,
    FleetMember.ME_163B,
)
WITH_PITCH_TAIL = tuple(
    member for member in FleetMember if member not in TAILLESS and member not in COMPARISON_TAILLESS
)


def bryan_as_the_prototype() -> dict[str, Any]:
    """BRYAN as the CRRCSim prototype computed it: the canopy ``Haube`` a body of its own.

    The prototype (ERGEBNISSE_STABILITAET.md) had no canopy merge, so the tests that reproduce its
    numbers drop the copy's ``role`` / ``attached_to`` additions (#1355 slice 2, reference README);
    every other test uses the copy as it is, the canopy merged into ``Rumpf``.
    """
    document = reference_document(FleetMember.BRYAN)
    for body in document["fuselages"].values():
        body.pop("role", None)
        body.pop("attached_to", None)
    return document


def convert_with_the_true_body_axes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hand AeroBuildup the bodies with their true section centres, as the prototype did.

    The prototype (ERGEBNISSE_STABILITAET.md) converted every body with its stepped centres; the
    kernel straightens each body's axis for AeroBuildup (#1358). The tests that reproduce the
    prototype's numbers run the worker in this process with the straightening switched off;
    every other test sees the straight axes.
    """
    from aero_kernel.solver_bodies import solver_bodies
    from aero_kernel.solvers import asb_airplane

    def true_axes(airplane: AirplaneGeometry) -> AeroBuildupBodies:
        return AeroBuildupBodies(solver_bodies(airplane), ())

    monkeypatch.setattr(asb_airplane, "aerobuildup_bodies", true_axes)

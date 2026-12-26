"""The neutral point of the seven plan comparison models against the designer's CG mark (gh-1448).

Aero tier, real AVL and real AeroSandbox. LITTLE_PLANK_III, SPECTRE, STING_RAY, RCM_FLYING_WING, ME_163B, MAGNUM_60 and CLOUD_NINER are plan-derived
documents (README) whose ``xyz_ref`` is the CG mark of the plan. Through the public ``compute()``
this computes the neutral point per world, the static margin at the mark and the design CG
(``static-margin-target`` 0.10), and asserts the one relation that matters: the kernel must not call
a flying model unstable, i.e. the neutral point of a world lies behind the designer's mark. There are
no regression goldens here; the relation is the test. Regression, not validation (aero_kernel/CLAUDE.md):
a mark is the designer's choice of a flying model, not an optimum.

The relation holds for every member and every world, without exception. Until 2026-12-25 it was left out
for LITTLE_PLANK_III's AeroBuildup world, whose neutral point lay 3.3 % MAC ahead of the plan's mark; that
world is no neutral-point world any more (ADR 0032, #1559): a tailless aircraft has the worlds textbook and
AVL, a tailed one textbook, Pappas and AVL.
"""

import pytest
from aero_kernel import compute
from aero_kernel.schema import AircraftInput, ComputeResult, QuantityStatus
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.reference_fleet import (
    COMPARISON_TAILLESS,
    PLAN_CG_MARKS,
    PLAN_COMPARISON,
    FleetMember,
    reference_document,
)

pytestmark = [pytest.mark.aero]

SM_TARGET = 0.10
TAILED_WORLDS = frozenset({"neutral-point=textbook", "neutral-point=pappas", "neutral-point=avl"})
TAILLESS_WORLDS = frozenset({"neutral-point=textbook", "neutral-point=avl"})


async def run(member: FleetMember) -> ComputeResult:
    """neutral-point, static-margin-measured and centre-of-gravity-design at the plan's mark."""
    aircraft = AircraftInput.model_validate(
        {
            "airplane": reference_document(member),
            "values": {
                "aircraft-mass": member.mass_kg,
                "altitude": 0.0,
                "centre-of-gravity-measured": PLAN_CG_MARKS[member].x_m,
                "static-margin-target": SM_TARGET,
            },
        }
    )
    return await compute(
        aircraft, request("neutral-point", "static-margin-measured", "centre-of-gravity-design")
    )


@pytest.mark.parametrize("member", PLAN_COMPARISON, ids=lambda m: m.name)
@pytest.mark.asyncio
async def test_the_neutral_point_of_every_world_lies_behind_the_designers_mark(
    member: FleetMember,
) -> None:
    result = await run(member)
    assert all(q.status is QuantityStatus.OK for q in result.quantities), result
    neutral, margin, design = result.quantities
    assert neutral.interval is not None
    assert margin.interval is not None
    assert design.interval is not None
    mark = PLAN_CG_MARKS[member].x_m
    c_mac = member.asb_reference[2]
    expected = TAILLESS_WORLDS if member in COMPARISON_TAILLESS else TAILED_WORLDS
    assert set(neutral.interval.worlds) == expected
    assert (
        set(margin.interval.worlds) == set(design.interval.worlds) == set(neutral.interval.worlds)
    )
    for world, x_np in neutral.interval.worlds.items():
        # the margin the kernel reports is the one at the mark, and the design CG is SM_target behind
        # the neutral point less c_MAC: both follow from the neutral point of the same world
        assert abs(margin.interval.worlds[world] - (x_np - mark) / c_mac) < 1e-9, world
        assert abs(design.interval.worlds[world] - (x_np - SM_TARGET * c_mac)) < 1e-9, world
        assert x_np > mark, (member.name, world)
        assert margin.interval.worlds[world] > 0.0, (member.name, world)

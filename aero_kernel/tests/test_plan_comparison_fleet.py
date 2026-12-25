"""The neutral point of the seven plan comparison models against the designer's CG mark (gh-1448).

Aero tier, real AVL and real AeroSandbox. LITTLE_PLANK_III, SPECTRE, STING_RAY, RCM_FLYING_WING, ME_163B, MAGNUM_60 and CLOUD_NINER are plan-derived
documents (README) whose ``xyz_ref`` is the CG mark of the plan. Through the public ``compute()``
this computes the neutral point per world, the static margin at the mark and the design CG
(``static-margin-target`` 0.10), and asserts the one relation that matters: the kernel must not call
a flying model unstable, i.e. the neutral point of a world lies behind the designer's mark. There are
no regression goldens here; the relation is the test. Regression, not validation (aero_kernel/CLAUDE.md):
a mark is the designer's choice of a flying model, not an optimum.

Finding, recorded not bent: for LITTLE_PLANK_III the AeroBuildup world's neutral point lies 3.3 % MAC
**ahead of** the plan's mark (the textbook and AVL worlds lie behind it, by 2.6 and 1.1 % MAC). The
plan gives 3 in behind the wing's leading edge only as the position to start flight tests from, but
the relation is not asserted for that world; see ``UNSTABLE_AT_THE_MARK``.
"""

import pytest
from aero_kernel import compute
from aero_kernel.schema import AircraftInput, ComputeResult, QuantityStatus
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.reference_fleet import (
    PLAN_CG_MARKS,
    PLAN_COMPARISON,
    FleetMember,
    reference_document,
)

pytestmark = [pytest.mark.aero]

SM_TARGET = 0.10
# The worlds in which the kernel's neutral point is ahead of the plan's mark (the finding of this
# test file, reported to the maintainer): the relation is left out for them, never bent.
UNSTABLE_AT_THE_MARK: dict[FleetMember, frozenset[str]] = {
    FleetMember.LITTLE_PLANK_III: frozenset({"neutral-point=aerobuildup"}),
}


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
    assert len(neutral.interval.worlds) == 3
    assert (
        set(margin.interval.worlds) == set(design.interval.worlds) == set(neutral.interval.worlds)
    )
    for world, x_np in neutral.interval.worlds.items():
        # the margin the kernel reports is the one at the mark, and the design CG is SM_target behind
        # the neutral point less c_MAC: both follow from the neutral point of the same world
        assert abs(margin.interval.worlds[world] - (x_np - mark) / c_mac) < 1e-9, world
        assert abs(design.interval.worlds[world] - (x_np - SM_TARGET * c_mac)) < 1e-9, world
        if world in UNSTABLE_AT_THE_MARK.get(member, frozenset()):
            continue
        assert x_np > mark, (member.name, world)
        assert margin.interval.worlds[world] > 0.0, (member.name, world)


@pytest.mark.asyncio
async def test_little_plank_iii_is_the_finding_the_aerobuildup_world_is_ahead_of_the_mark() -> None:
    """Pins the finding so that it is noticed when it goes away: the AeroBuildup world of the plank
    puts the neutral point ahead of the plan's starting CG, the other two worlds behind it."""
    result = await run(FleetMember.LITTLE_PLANK_III)
    neutral = result.quantities[0]
    assert neutral.interval is not None
    mark = PLAN_CG_MARKS[FleetMember.LITTLE_PLANK_III].x_m
    ahead = {w for w, x in neutral.interval.worlds.items() if x < mark}
    assert ahead == set(UNSTABLE_AT_THE_MARK[FleetMember.LITTLE_PLANK_III])

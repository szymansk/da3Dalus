"""The masses that had no stall speed have one at the main C_L maximum (gh-1423, aero tier).

Real AeroSandbox and IPOPT through the public compute(), sea level. With the stall at the *first* C_L
peak a band of masses had no stall speed on AVISTAR_ELITE (8.50 to 9.44 kg), AERONCA_CHAMP (about
0.365 to 0.384 kg, and its nominal 0.39 kg did not converge) and CHEKKER (about 0.295 to 0.336 kg):
an early shoulder of the lift curve exists only in a range of Reynolds numbers, so the first peak
jumped with the speed. The stall is at the main maximum (maintainer 2026-11-27, 2026-12-01 and
2026-12-07): of the candidate local maxima above alpha = 0 (higher than every one before them, or
climbing back at least 20 % of the dip behind a higher one), the one that matches the template
"rise, maximum, sharp fall" best.

Each value is checked twice. Against an independent brute force made in this file (its own
AeroBuildup call and its own search for that maximum, no kernel function): the lift
balance closes at that maximum. And against pinned numbers, which are **regression, not validation**
(aero_kernel/CLAUDE.md): what this build computes through compute() (NeuralFoil xlarge, 0.25 deg
sweep).
"""

import math
from itertools import pairwise
from typing import Any

import pytest
from aero_kernel import compute
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.schema import QuantityResult, QuantityStatus
from aero_kernel.solvers.asb_airplane import load_aerosandbox, to_asb_airplane
from aero_kernel.tests.engine_builders import request
from aero_kernel.tests.formula_builders import close
from aero_kernel.tests.reference_fleet import FleetMember, aircraft_input, reference_document

pytestmark = [pytest.mark.aero, pytest.mark.asyncio]

REL = 2e-3  # the regression tolerance of the fleet tests
SLUGS = ("stall-speed", "max-lift-coefficient", "angle-of-attack-stall", "approach-speed")
GRAVITY = 9.80665  # the kernel's default
RHO_SEA_LEVEL = 1.2249991558877122  # the kernel's ISA density at 0 m
SWEEP_DEG = [-15.0 + 0.25 * k for k in range(161)]

# (member, mass in kg, V_S in m/s, C_L,max, alpha_S in deg). Under the first-peak rule: the Avistar
# masses 8.75 to 9.4 kg had no value and 8.5 kg stalled on the shoulder (17.28 m/s, C_L 1.211 at
# 8 deg); AERONCA_CHAMP 0.37 kg had no value, 0.39 kg (nominal) was `not_converged`; CHEKKER 0.30 and
# 0.32 kg had no value.
FORMER_BAND = [
    (FleetMember.AVISTAR_ELITE, 8.5, 16.397315782753946, 1.344490145567799, 16.435016303718765),
    (FleetMember.AVISTAR_ELITE, 9.0, 16.880231126083796, 1.3432905224604674, 16.472746983177135),
    (FleetMember.AVISTAR_ELITE, 9.4, 17.256936432053788, 1.342408438753667, 16.498043421025738),
    (FleetMember.AVISTAR_ELITE, 9.6, 17.44225716715156, 1.3419924758751638, 16.509206047860665),
    (FleetMember.AERONCA_CHAMP, 0.37, 5.872019386717167, 1.3269178906452117, 18.32568582519362),
    (FleetMember.AERONCA_CHAMP, 0.39, 6.026195759639523, 1.3279918908558153, 18.252740695814207),
    (FleetMember.CHEKKER, 0.30, 5.2108804707013086, 1.3012849604340453, 14.692997392484294),
    (FleetMember.CHEKKER, 0.32, 5.37373355413637, 1.3051820686692501, 14.657260515414952),
    (FleetMember.CHEKKER, 0.345, 5.570319641368244, 1.3095806196219253, 14.61629436837216),
]


async def stall(member: FleetMember, mass_kg: float) -> dict[str, QuantityResult]:
    """The stall quantities and the approach speed (which reads the landing stall speed) at a mass."""
    values = {"altitude": 0.0, "aircraft-mass": mass_kg}
    result = await compute(aircraft_input(member, values), request(*SLUGS))
    return {q.slug: q for q in result.quantities}


def number(quantity: QuantityResult) -> float:
    assert quantity.status is QuantityStatus.OK, (quantity.slug, quantity.error)
    assert quantity.value is not None
    return quantity.value


def main_maximum(member: FleetMember, speed: float) -> tuple[float, float, float]:
    """Brute force, independent of the kernel's search: ``(alpha, C_L, S_ref)`` at ``speed``.

    One AeroBuildup run over the 0.25 deg sweep at sea level (AeroSandbox's own ISA atmosphere, not
    the kernel's air state). Above alpha = 0 (index 60) every sample not lower than its predecessor
    and higher than its successor is a local maximum. Its score is the dot product of the 33 samples
    from 2 deg before it to 6 deg behind it (cut at the end of the sweep), their mean removed, with
    the template: 0.3 x / 2 before the maximum and -x / 6 behind it (x the offset in deg), its mean
    removed and scaled to unit norm. A local maximum is asked if it is higher than every local
    maximum before it, or if the curve climbs back to it by at least 20 % of the dip behind the
    highest one before it (maintainer 2026-12-07); of those the one with the highest score is the main
    maximum.
    """
    asb: Any = load_aerosandbox()
    airplane = to_asb_airplane(AirplaneGeometry.model_validate(reference_document(member)))
    point = asb.OperatingPoint(
        atmosphere=asb.Atmosphere(altitude=0.0), velocity=speed, alpha=asb.numpy.array(SWEEP_DEG)
    )
    cl = [float(v) for v in asb.AeroBuildup(airplane, point, model_size="xlarge").run()["CL"]]
    offsets = [0.25 * j for j in range(-8, 25)]
    raw = [0.3 * x / 2.0 if x < 0.0 else -x / 6.0 for x in offsets]
    centred = [t - sum(raw) / 33 for t in raw]
    template = [t / math.sqrt(sum(c * c for c in centred)) for t in centred]
    scores: dict[int, float] = {}
    record: int | None = None
    for k in range(61, 160):
        if not (cl[k] >= cl[k - 1] and cl[k] > cl[k + 1]):
            continue
        asked = record is None or cl[k] > cl[record]
        if not asked and record is not None:
            valley = min(cl[record : k + 1])
            asked = cl[k] - valley >= 0.2 * (cl[record] - valley)
        if record is None or cl[k] > cl[record]:
            record = k
        if not asked:
            continue
        window = cl[k - 8 : min(k + 24, 160) + 1]
        mean = sum(window) / len(window)
        scores[k] = sum(t * (c - mean) for t, c in zip(template, window, strict=False))
    assert scores
    best = max(scores, key=lambda k: (scores[k], -k))
    return SWEEP_DEG[best], cl[best], float(airplane.s_ref)


@pytest.mark.parametrize(
    ("member", "mass_kg", "v_s", "cl_max", "alpha_s"),
    FORMER_BAND,
    ids=lambda v: getattr(v, "name", str(v)),
)
async def test_a_mass_of_the_former_band_stalls_at_the_main_maximum(
    member: FleetMember, mass_kg: float, v_s: float, cl_max: float, alpha_s: float
) -> None:
    """The kernel's C_L,max is the main maximum of the brute-force sweep at the kernel's V_S
    (the optimum is refined between the 0.25 deg samples, so it may exceed the highest sample by a
    little, never fall short of it), its angle lies within one sweep step of that sample, and the
    lift balance closes there: 0.5 rho V_S^2 S_ref C_L,max = m g."""
    got = await stall(member, mass_kg)
    speed, lift_coefficient = number(got["stall-speed"]), number(got["max-lift-coefficient"])
    angle = number(got["angle-of-attack-stall"])
    assert got["approach-speed"].status is QuantityStatus.OK
    peak_alpha, peak_cl, area = main_maximum(member, speed)
    assert -1e-6 <= lift_coefficient - peak_cl <= 1e-3
    assert abs(angle - peak_alpha) <= 0.25
    lift = 0.5 * RHO_SEA_LEVEL * speed * speed * area * lift_coefficient
    assert close(lift, mass_kg * GRAVITY, 1e-6)
    assert close(speed, v_s, REL)
    assert close(lift_coefficient, cl_max, REL)
    assert close(angle, alpha_s, REL)


async def test_the_stall_speed_rises_with_the_mass_across_the_former_band_of_the_avistar() -> None:
    """One stall speed per mass, rising with it, and no jump of C_L,max: 16.397, 16.880, 17.257 and
    17.442 m/s at 8.5, 9.0, 9.4 and 9.6 kg, C_L,max between 1.3420 and 1.3445. (Under the first-peak
    rule 8.7 kg gave 17.48 m/s and 9.5 kg gave 17.35 m/s: a higher mass, a lower stall speed.)"""
    masses = (8.5, 9.0, 9.4, 9.6)
    results = [await stall(FleetMember.AVISTAR_ELITE, mass) for mass in masses]
    speeds = [number(r["stall-speed"]) for r in results]
    coefficients = [number(r["max-lift-coefficient"]) for r in results]
    assert speeds == sorted(speeds)
    assert len(set(speeds)) == len(speeds)
    assert max(coefficients) - min(coefficients) < 5e-3


# (member, mass in kg, V_S in m/s, C_L,max, alpha_S in deg) on both sides of the mass above which a
# front hump is higher than the maximum before the crash. The curve climbs back to that maximum by
# more than 20 % of the dip (SNOOPY 30-93 %, SUPER_TRIDENT 21-50 %), so it stays the stall
# (maintainer 2026-12-07, #1423): SNOOPY at 1.2 to 2.0 times its fleet mass stalls at 13 deg,
# SUPER_TRIDENT at 1.5 to 2.0 times at 14 deg. Re-recorded 2026-12-07 for that decision; under the
# record condition of 2026-12-02 the heavier masses stalled on the front hump: SNOOPY 2.211 kg
# 6.412352983878528 m/s, C_L 1.4414432510401811 at 7.175341673886342 deg, and 2.948 kg
# 7.251441516504122 m/s, 1.5028735137110822 at 7.035693570179882 deg; SUPER_TRIDENT 1.89 kg
# 6.8536879940044 m/s, 1.5277154740959709 at 9.307003779271287 deg, and 2.1 kg 7.167075643378539 m/s,
# 1.5522606615001653 at 9.046437993156257 deg; the masses between the two sides had no value.
ACROSS_THE_FORMER_SWITCH = [
    (FleetMember.SNOOPY, 1.7688, 5.788612974186658, 1.4150551004091145, 12.969626911295519),
    (FleetMember.SNOOPY, 1.9899, 6.131641810114823, 1.4188005463675168, 13.000548399047224),
    (FleetMember.SNOOPY, 2.211, 6.4598793697918895, 1.420311407193356, 13.01784054148165),
    (FleetMember.SNOOPY, 2.948, 7.458129062139721, 1.4207293061497805, 13.089524090139927),
    (FleetMember.SUPER_TRIDENT, 1.575, 6.325638150898885, 1.4945181751421592, 14.082740728958155),
    (FleetMember.SUPER_TRIDENT, 1.68, 6.529526319262677, 1.4961504278670588, 14.164072519112144),
    (FleetMember.SUPER_TRIDENT, 1.89, 6.922187954619803, 1.4976294187962924, 14.300519231885632),
    (FleetMember.SUPER_TRIDENT, 2.1, 7.295842245691085, 1.4979515198144855, 14.409113076603397),
]


async def clean_stall(member: FleetMember, mass_kg: float) -> tuple[float, float, float]:
    """``(V_S, C_L,max, alpha_S)`` of the clean configuration at a mass, through compute()."""
    values = {"altitude": 0.0, "aircraft-mass": mass_kg}
    result = await compute(aircraft_input(member, values), request(*SLUGS[:3]))
    got = {q.slug: number(q) for q in result.quantities}
    return got["stall-speed"], got["max-lift-coefficient"], got["angle-of-attack-stall"]


@pytest.mark.parametrize(
    ("member", "mass_kg", "v_s", "cl_max", "alpha_s"),
    ACROSS_THE_FORMER_SWITCH,
    ids=lambda v: getattr(v, "name", str(v)),
)
async def test_a_mass_on_either_side_of_the_former_switch_stalls_at_the_main_maximum(
    member: FleetMember, mass_kg: float, v_s: float, cl_max: float, alpha_s: float
) -> None:
    """As for the former band: the kernel's stall is the main maximum of the brute-force sweep at
    the kernel's V_S, the lift balance closes there, and the values are the pinned ones."""
    speed, lift_coefficient, angle = await clean_stall(member, mass_kg)
    peak_alpha, peak_cl, area = main_maximum(member, speed)
    assert -1e-6 <= lift_coefficient - peak_cl <= 1e-3
    assert abs(angle - peak_alpha) <= 0.25
    lift = 0.5 * RHO_SEA_LEVEL * speed * speed * area * lift_coefficient
    assert close(lift, mass_kg * GRAVITY, 1e-6)
    assert close(speed, v_s, REL)
    assert close(lift_coefficient, cl_max, REL)
    assert close(angle, alpha_s, REL)


@pytest.mark.parametrize("member", [FleetMember.SNOOPY, FleetMember.SUPER_TRIDENT])
async def test_the_stall_stays_at_the_maximum_before_the_crash_behind_a_higher_hump(
    member: FleetMember,
) -> None:
    """All four masses stall at the maximum before the crash: the stall angle moves by less than
    0.5 deg from one mass to the next and never steps to the front hump (which was at least 4 deg
    earlier under the record condition of 2026-12-02), C_L,max moves by less than 0.01, and the stall
    speed rises with the mass."""
    masses = [mass for found, mass, *_ in ACROSS_THE_FORMER_SWITCH if found is member]
    stalls = [await clean_stall(member, mass) for mass in masses]
    speeds = [speed for speed, _, _ in stalls]
    coefficients = [cl for _, cl, _ in stalls]
    angles = [angle for _, _, angle in stalls]
    assert all(abs(after - before) < 0.5 for before, after in pairwise(angles))
    assert max(angles) - min(angles) < 0.5
    assert max(coefficients) - min(coefficients) < 0.01
    assert speeds == sorted(speeds)
    assert len(set(speeds)) == len(speeds)

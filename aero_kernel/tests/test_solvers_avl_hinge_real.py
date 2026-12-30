"""The AVL hinge moments against the real AVL binary (aero tier).

The checks are internal and independent of the implementation's own bookkeeping: the sign, the
linearity in the deflection, the scaling with the dynamic pressure, the antisymmetry of an aileron
pair, the vanishing of the moment at zero deflection and zero lift, a hand-written AVL file with
one duplicated flap control against the explicit halves, and thin-airfoil theory for a flap on a
wing of high aspect ratio. No published hinge moment of an RC aircraft exists to compare with.
"""

import math
import re

import numpy as np
import pytest
from aero_kernel.devices import with_flaps_at
from aero_kernel.geometry import Airfoil, AirplaneGeometry
from aero_kernel.runtime import SolverRuntime
from aero_kernel.solvers.air import AirState
from aero_kernel.solvers.asb_airplane import main_wing_properties
from aero_kernel.solvers.avl import (
    CORE_RATIO,
    N_CHORD,
    N_SPAN,
    SPLIT_N_CHORD,
    AvlAdapter,
    AvlHinge,
)
from aero_kernel.solvers.avl_hinge import ROLE_DEVICE_ROLES, hinge_mesh
from aero_kernel.solvers.avl_mesh import FLAP_CONTROL, split_at_hinge
from aero_kernel.solvers.avl_writer import (
    avl_hinge_commands,
    control_order,
    parse_hinge_output,
)
from aero_kernel.tests.hinge_builders import conventional, device, v_tail_plane, wing_document
from aero_kernel.tests.mesh_helpers import mesh_surfaces
from aero_kernel.tests.reference_fleet import FleetMember, reference_document

pytestmark = [pytest.mark.aero, pytest.mark.asyncio]

AIR = AirState(density=1.225, dynamic_viscosity=1.81e-5, speed_of_sound=340.0)


async def hinge(
    airplane: AirplaneGeometry,
    role: str,
    delta: float,
    *,
    cl: float = 0.0,
    speed: float = 20.0,
) -> AvlHinge:
    async with SolverRuntime(max_workers=1) as runtime:
        return await AvlAdapter(runtime).hinge_moments(
            airplane, cl=cl, role=role, delta_deg=delta, speed_ms=speed, air=AIR
        )


async def test_an_elevator_deflected_trailing_edge_down_has_a_restoring_negative_moment() -> None:
    """The aerodynamic moment on a trailing-edge-down surface pushes it back up: negative in the
    sense of the positive deflection (avl-advisor: C_hinge < 0 for a restoring load)."""
    found = await hinge(conventional(), "elevator", 5.0)
    assert found.moments["Tail.elevator_right"] < 0.0
    assert found.moments["Tail.elevator_left"] < 0.0


async def test_the_moment_vanishes_at_zero_deflection_and_zero_lift_for_a_symmetric_section() -> (
    None
):
    """AVL prints ``Chinge`` with four significant digits and solves alpha iteratively, so zero means
    three orders of magnitude below the moment of a 5 degree deflection."""
    found = await hinge(conventional(), "elevator", 0.0, cl=0.0)
    reference = await hinge(conventional(), "elevator", 5.0, cl=0.0)
    for key, value in found.moments.items():
        assert abs(value) < 1e-3 * abs(reference.moments[key])


async def test_the_two_halves_of_an_elevator_carry_the_same_moment() -> None:
    found = await hinge(conventional(), "elevator", 5.0)
    assert math.isclose(
        found.moments["Tail.elevator_right"], found.moments["Tail.elevator_left"], rel_tol=3e-3
    )


async def test_an_aileron_pair_is_antisymmetric_at_zero_lift() -> None:
    """Right trailing edge up, left down: the moments in the trailing-edge-down sense are equal
    and opposite on the two halves of a symmetric wing at zero lift."""
    found = await hinge(conventional(), "aileron", 5.0)
    right, left = found.moments["Main wing.aileron_right"], found.moments["Main wing.aileron_left"]
    assert left < 0.0 < right
    assert math.isclose(right, -left, rel_tol=3e-3)


async def test_the_moment_is_linear_in_the_deflection() -> None:
    half, full = (
        await hinge(conventional(), "elevator", 5.0),
        await hinge(conventional(), "elevator", 10.0),
    )
    for key, value in full.moments.items():
        assert math.isclose(value, 2.0 * half.moments[key], rel_tol=3e-3)


async def test_a_deflected_surface_changes_the_hinge_moment_at_the_same_lift() -> None:
    """The deflection reaches AVL (issue 585 concerns the app, not the kernel): the elevator at 0
    and at 8 degrees differ, at a lift coefficient that gives both a non-zero moment."""
    plane = conventional()
    rest, deflected = (
        await hinge(plane, "elevator", 0.0, cl=0.5),
        await hinge(plane, "elevator", 8.0, cl=0.5),
    )
    key = "Tail.elevator_right"
    assert abs(deflected.moments[key] - rest.moments[key]) > 0.05 * abs(deflected.moments[key])


async def test_the_moment_scales_with_the_dynamic_pressure() -> None:
    slow, fast = (
        await hinge(conventional(), "elevator", 5.0, speed=10.0),
        await hinge(conventional(), "elevator", 5.0, speed=30.0),
    )
    for key, value in fast.moments.items():
        assert math.isclose(value, 9.0 * slow.moments[key], rel_tol=1e-6)


async def test_a_rudder_on_an_unmirrored_fin_has_its_own_key_and_a_value() -> None:
    found = await hinge(conventional(), "rudder", 5.0)
    assert set(found.moments) == {"Fin.rudder"}
    assert found.moments["Fin.rudder"] < 0.0  # restoring, in the sense of the positive deflection


async def side_force(plane: AirplaneGeometry, role: str, delta: float) -> float:
    """``CYtot`` of AVL's own output for the role's command, on the hinge-moment mesh and dialogue."""
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    async with SolverRuntime(max_workers=1) as runtime:
        adapter = AvlAdapter(runtime)
        mesh = hinge_mesh(
            plane,
            role,
            N_SPAN,
            number,
            join_tolerance_m=adapter.join_tolerance_m(),
            joint_gap_per_chord=adapter.joint_gap_per_chord(),
            axis_tolerance=adapter.axis_tolerance(),
            split_n_chord=SPLIT_N_CHORD,
        )
        values = {c.name: c.sign * delta for c in mesh.controls}
        contours = await adapter._contours(tuple(numbers))  # pyright: ignore[reportPrivateUsage]
        stdout = await adapter._execute(  # pyright: ignore[reportPrivateUsage]
            mesh.surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_hinge_commands(0.0, CORE_RATIO, values, order=control_order(mesh.surfaces)),
            main_wing_properties(plane),
            plane.xyz_ref,
        )
    found = re.search(r"CYtot\s*=\s*(-?\d+\.\d+)", stdout)
    assert found is not None
    return float(found.group(1))


def twin_fins() -> AirplaneGeometry:
    """A wing and a mirrored pair of fins at y = +-0.2, each with a rudder."""
    wings = {
        "Main": wing_document(
            "Main wing", "main_wing", [(0.0, 0.0, 0.0, 0.2), (0.0, 0.4, 0.0, 0.2)]
        ),
        "Fins": wing_document(
            "Fins",
            "vertical_tail",
            [(0.6, 0.2, 0.0, 0.12), (0.6, 0.2, 0.12, 0.1)],
            {0: device("rudder", "rudder", 0.6)},
        ),
    }
    return AirplaneGeometry.model_validate({"name": "twin", "wings": wings})


@pytest.mark.parametrize(
    "plane", [conventional(), v_tail_plane(), twin_fins()], ids=["fin", "v-tail", "twin-fin"]
)
async def test_a_positive_rudder_command_pushes_the_tail_to_the_left_which_yaws_the_nose_right(
    plane: AirplaneGeometry,
) -> None:
    """The entry's remark: positive = rudder to the right = yaw to the right. A rudder to the right
    puts a side force towards -y (AVL's y is to the right) on a tail behind the reference point, which
    turns the nose to the right. Checked on AVL's own total side force for an unmirrored fin, a
    V-tail (right panel down, left up) and a mirrored pair of fins; the negative command mirrors it."""
    right, left = await side_force(plane, "rudder", 5.0), await side_force(plane, "rudder", -5.0)
    assert right < -1e-4
    assert left > 1e-4
    assert math.isclose(right, -left, rel_tol=5e-3)


async def test_the_explicit_halves_sum_to_the_duplicated_control_of_a_hand_written_file() -> None:
    """One flap control on a YDUPLICATE wing sums both sides (``HM`` of the roll's mesh, written by
    the existing writer): the two explicit halves of the hinge-moment mesh add up to it."""
    delta, cl = 6.0, 0.4
    plane = conventional(main={0: device("flap", "flap", 0.7)})
    explicit = await hinge(plane, "flap", delta, cl=cl)
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    main, *others = mesh_surfaces(with_flaps_at(plane, delta), N_SPAN, number, drive_flaps=True)
    surfaces = (*split_at_hinge(main, SPLIT_N_CHORD), *others)
    reference = main_wing_properties(plane)
    async with SolverRuntime(max_workers=1) as runtime:
        adapter = AvlAdapter(runtime)
        contours = await adapter._contours(tuple(numbers))  # pyright: ignore[reportPrivateUsage]
        order = control_order(surfaces)
        stdout = await adapter._execute(  # pyright: ignore[reportPrivateUsage]
            surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_hinge_commands(cl, CORE_RATIO, {FLAP_CONTROL: delta}, order=order),
            reference,
            plane.xyz_ref,
        )
    output = parse_hinge_output(stdout, order)
    assert output is not None
    scale = 0.5 * AIR.density * 20.0**2 * reference.s_ref * reference.c_mac
    assert math.isclose(
        sum(explicit.moments.values()), scale * output.moments[FLAP_CONTROL], rel_tol=0.02
    )


def thin_airfoil_flap_coefficient(flap_chord_ratio: float) -> float:
    """``C_h`` per radian of a plain flap at zero total lift, from thin-airfoil theory, over ``q c^2``.

    Glauert's loading of a flat plate with a flap of ``E = c_f / c``: with ``x = c/2 (1 - cos(theta))``
    the pressure difference is ``4 q [A_0 (1 + cos theta) / sin theta + sum A_n sin(n theta)]``,
    ``A_0 = alpha + delta (pi - theta_h) / pi`` and ``A_n = -(2 delta / (n pi)) (sin(n pi) - sin(n
    theta_h))``. The moment of the pressure on the flap about the hinge, positive trailing edge down,
    is ``-q int_{x_h}^{c} Delta C_p (x - x_h) dx``. The run holds ``C_L = 0``, so the angle of attack
    is ``alpha = -(cl_delta / cl_alpha) delta`` with ``cl_delta = 2 (pi - theta_h + sin theta_h)``
    and ``cl_alpha = 2 pi``: ``C_h = C_h,delta + alpha/delta * C_h,alpha``.
    """
    theta_h = math.acos(1.0 - 2.0 * (1.0 - flap_chord_ratio))
    theta = np.linspace(theta_h, math.pi, 20001)[1:-1]
    x = 0.5 * (1.0 - np.cos(theta))
    x_hinge = 0.5 * (1.0 - math.cos(theta_h))

    def hinge(loading: np.ndarray) -> float:
        return -float(np.trapezoid(4.0 * loading * (x - x_hinge) * 0.5 * np.sin(theta), theta))

    alpha_loading = (1.0 + np.cos(theta)) / np.sin(theta)
    flap_loading = (math.pi - theta_h) / math.pi * alpha_loading
    for n in range(1, 60):
        a_n = -2.0 / (n * math.pi) * (math.sin(n * math.pi) - math.sin(n * theta_h))
        flap_loading = flap_loading + a_n * np.sin(n * theta)
    cl_delta = 2.0 * (math.pi - theta_h + math.sin(theta_h))
    return hinge(flap_loading) - cl_delta / (2.0 * math.pi) * hinge(alpha_loading)


async def test_a_flap_on_a_wing_of_high_aspect_ratio_agrees_with_thin_airfoil_theory() -> None:
    """A full-span flap (E = 0.3) on a thin wing of aspect ratio 40 at zero lift is nearly
    two-dimensional: AVL's C_hinge per radian must be thin-airfoil theory's within 6 %. Measured
    without AeroSandbox (NACA 0002 formula contour): 1.8 %; with a 12 % thick section AVL's CLAF
    thickness factor moves it by 13 %, which is why the test wing is thin."""
    chord, half_span, hinge_at = 0.1, 2.0, 0.7
    wing = wing_document(
        "Main wing",
        "main_wing",
        [(0.0, 0.0, 0.0, chord), (0.0, half_span / 2, 0.0, chord), (0.0, half_span, 0.0, chord)],
        {0: device("flap", "flap", hinge_at), 1: device("flap", "flap", hinge_at)},
        airfoil="naca0002",
    )
    plane = AirplaneGeometry.model_validate({"name": "plank", "wings": {"Main": wing}})
    speed, delta = 20.0, 2.0
    found = await hinge(plane, "flap", delta, cl=0.0, speed=speed)
    q = 0.5 * AIR.density * speed**2
    span = 2.0 * half_span
    measured = sum(found.moments.values()) / (q * chord**2 * span) / math.radians(delta)
    expected = thin_airfoil_flap_coefficient(1.0 - hinge_at)
    assert expected < 0.0
    assert math.isclose(measured, expected, rel_tol=0.06), (measured, expected)


# The fleet aircraft whose devices all have a hinge inside the chord, with the roles they carry: the
# hinge moments of real plan-derived geometries run, and their signs are those of the physics. Values
# are not pinned: no published hinge moment of an RC aircraft exists to validate them, and a
# regression golden would pin the section's AeroSandbox version as much as the code.
FLEET_ROLES = {
    FleetMember.BRYAN: ("aileron", "elevator"),
    FleetMember.JAGUAR: ("aileron", "elevator"),
    FleetMember.RV7: ("aileron", "elevator", "rudder", "flap"),
}
COMMANDS = {"aileron": 10.0, "elevator": 5.0, "rudder": 10.0, "flap": 20.0}


@pytest.mark.parametrize("member", list(FLEET_ROLES))
async def test_the_fleet_aircraft_have_hinge_moments_with_the_sign_of_the_physics(
    member: FleetMember,
) -> None:
    """A trailing-edge-down command (+5 deg elevator, +10 deg rudder, +20 deg flap) meets a restoring
    (negative) moment at the lift of level flight; an aileron pair differs by the moment of its
    deflection: the right half (trailing edge up) carries more than the left."""
    plane = AirplaneGeometry.model_validate(reference_document(member))
    reference = main_wing_properties(plane)
    speed = 15.0
    cl = member.mass_kg * 9.80665 / (0.5 * AIR.density * speed**2 * reference.s_ref)
    for role in FLEET_ROLES[member]:
        found = await hinge(plane, role, COMMANDS[role], cl=cl, speed=speed)
        assert all(math.isfinite(v) and v != 0.0 for v in found.moments.values()), (member, role)
        if role == "aileron":
            right = next(v for k, v in found.moments.items() if k.endswith("_right"))
            left = next(v for k, v in found.moments.items() if k.endswith("_left"))
            assert right > left, (member, role)
        else:
            assert all(v < 0.0 for v in found.moments.values()), (member, role, found.moments)


# gh-1541: a hinge at the leading edge of a section (the section turns as a whole) has a hinge moment.
# The plan models below carry a rudder or an elevator with at least one full-chord section; before
# gh-1541 every one of them was refused (``hinge_outside_chord``).
# Since gh-1448 (commit dc83662 of the plugin) the export writes the hinge unclipped: F3A_COMPETICION,
# BF109_E, WRISTOCRAT and ULTRA_MINI_STICK no longer carry an exact 0 (their rudder / elevator hinge is a
# few thousandths of the chord or ahead of the leading edge, ``UNCLIPPED_PLANS`` below), so the layout
# fact of this list moved to the plan models that still have a full-chord rib.
FULL_CHORD_PLANS = (
    (FleetMember.EXTRA_300_EP, "rudder"),
    (FleetMember.FORCE_5, "rudder"),
    (FleetMember.GEE_BEE_R3, "rudder"),
)
# gh-1544: the four former full-chord plans on the unclipped export: a hinge within 0.05 of the chord
# (BF109_E rudder 0.0016) or ahead of the leading edge (F3A_COMPETICION rudder -0.0004, WRISTOCRAT
# elevator -0.299, ULTRA_MINI_STICK elevator -0.752), the same checks.
UNCLIPPED_PLANS = (
    (FleetMember.F3A_COMPETICION, "rudder"),
    (FleetMember.BF109_E, "rudder"),
    (FleetMember.WRISTOCRAT, "elevator"),
    (FleetMember.ULTRA_MINI_STICK, "elevator"),
)


def has_full_chord_section(plane: AirplaneGeometry, role: str) -> bool:
    """Whether a device of the role has a hinge at the leading edge on some rib."""
    return any(
        x.trailing_edge_device is not None
        and x.trailing_edge_device.role in ROLE_DEVICE_ROLES[role]
        and 0.0 in (x.trailing_edge_device.rel_chord_root, x.trailing_edge_device.rel_chord_tip)
        for wing in (plane.wings or {}).values()
        for x in wing.x_secs
    )


async def assert_a_linear_restoring_hinge_moment(member: FleetMember, role: str) -> None:
    """Finite, restoring (negative, as for every trailing-edge-down command) and linear in the
    deflection, on the real plan model."""
    plane = AirplaneGeometry.model_validate(reference_document(member))
    reference = main_wing_properties(plane)
    speed = 15.0
    cl = member.mass_kg * 9.80665 / (0.5 * AIR.density * speed**2 * reference.s_ref)
    half = await hinge(plane, role, 5.0, cl=cl, speed=speed)
    full = await hinge(plane, role, 10.0, cl=cl, speed=speed)
    assert half.moments
    for key, value in half.moments.items():
        assert math.isfinite(value), (member, role, key)
        assert value < 0.0, (member, role, key, value)
    # at a fixed lift the angle of attack is solved, so the moment is affine in the deflection with
    # the moment at zero deflection as the intercept: the three values lie on a line
    rest = await hinge(plane, role, 0.0, cl=cl, speed=speed)
    for key, value in full.moments.items():
        slope = half.moments[key] - rest.moments[key]
        assert math.isclose(value - rest.moments[key], 2.0 * slope, rel_tol=2e-2), (member, key)


@pytest.mark.parametrize(("member", "role"), FULL_CHORD_PLANS)
async def test_a_plan_model_with_a_full_chord_section_has_a_linear_restoring_hinge_moment(
    member: FleetMember, role: str
) -> None:
    """On the surface that has a hinge at 0 on some rib."""
    assert has_full_chord_section(
        AirplaneGeometry.model_validate(reference_document(member)), role
    ), (member, role)
    await assert_a_linear_restoring_hinge_moment(member, role)


@pytest.mark.parametrize(("member", "role"), UNCLIPPED_PLANS)
async def test_a_plan_model_with_an_unclipped_leading_edge_hinge_has_a_linear_restoring_moment(
    member: FleetMember, role: str
) -> None:
    """On the surface whose hinge is within 0.05 of the chord or ahead of the leading edge on some rib."""
    assert has_unclipped_leading_edge_hinge(
        AirplaneGeometry.model_validate(reference_document(member)), role
    ), (member, role)
    await assert_a_linear_restoring_hinge_moment(member, role)


def has_unclipped_leading_edge_hinge(plane: AirplaneGeometry, role: str) -> bool:
    """Whether a device of the role has a hinge within 0.05 of the chord or ahead of the leading edge
    (other than exactly 0) on some rib."""
    values = [
        v
        for wing in (plane.wings or {}).values()
        for x in wing.x_secs
        if x.trailing_edge_device is not None
        and x.trailing_edge_device.role in ROLE_DEVICE_ROLES[role]
        for v in (x.trailing_edge_device.rel_chord_root, x.trailing_edge_device.rel_chord_tip)
    ]
    return any(v is not None and v <= 0.05 and v != 0.0 for v in values)


def full_chord_panel_tail(panel: bool) -> AirplaneGeometry:
    """A tail with an elevator over its whole half span: hinge at 0.7 of the chord, and (``panel``) a
    full-chord outer panel (the hinge slopes to 0 over the middle panel and stays there)."""
    devices = (
        {
            0: device("elevator", "elevator", 0.7, 0.7),
            1: device("elevator", "elevator", 0.7, 0.0),
            2: device("elevator", "elevator", 0.0, 0.0),
        }
        if panel
        else {k: device("elevator", "elevator", 0.7, 0.7) for k in (0, 1, 2)}
    )
    wings = {
        "Main": wing_document(
            "Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.2, 0.4)]
        ),
        "Tail": wing_document(
            "Tail",
            "horizontal_tail",
            [(0.6, y, 0.0, 0.1) for y in (0.0, 0.05, 0.10, 0.15)],
            devices,
        ),
        "Fin": wing_document(
            "Fin", "vertical_tail", [(0.6, 0.0, 0.0, 0.12), (0.6, 0.0, 0.12, 0.1)], symmetric=False
        ),
    }
    return AirplaneGeometry.model_validate({"name": "panel", "wings": wings})


async def test_a_full_chord_outer_panel_turns_about_its_leading_edge_and_carries_more_moment() -> (
    None
):
    """The outer panel turns as a whole about its leading edge, so the lift it gains acts at about a
    quarter chord from the axis, not at a fraction of the 30 % aft of a hinge at 0.7: the moment of
    the surface with the full-chord panel is larger in magnitude than of the one without. (A horn
    balance, which this is not, in the physical sense, area ahead of a hinge that stays where it is, is not a hinge at 0
    and is not expressible by the hinge position of a segment; gh-1541 measured this, the issue's
    expectation of a smaller moment does not hold for this representation.)"""
    plain = await hinge(full_chord_panel_tail(False), "elevator", 5.0, cl=0.3)
    panelled = await hinge(full_chord_panel_tail(True), "elevator", 5.0, cl=0.3)
    for key in plain.moments:
        assert plain.moments[key] < 0.0
        assert panelled.moments[key] < 0.0
        assert abs(panelled.moments[key]) > abs(plain.moments[key])


def all_moving_main(hinge_fraction: float) -> AirplaneGeometry:
    """A rectangular wing, the whole of it one elevator (hinge at ``hinge_fraction``)."""
    wing = wing_document(
        "Main wing",
        "main_wing",
        [(0.0, y, 0.0, 0.2) for y in (0.0, 0.5, 1.0)],
        {k: device("elev", "elevator", hinge_fraction, hinge_fraction) for k in (0, 1)},
    )
    return AirplaneGeometry.model_validate({"name": "plate", "wings": {"Main": wing}})


async def test_the_hinge_moment_of_a_section_that_turns_as_a_whole_is_the_pitching_moment_about_it() -> (
    None
):
    """Independent of the hinge-moment table: on a wing that is all elevator with the hinge at the
    leading edge and the moment reference on it, the two halves' ``Chinge`` add up to AVL's ``Cmtot``
    (avl-advisor: ``HM`` is the moment of the strip forces about the declared hinge point, here the
    whole surface about the reference point)."""
    plane = all_moving_main(0.0)
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    async with SolverRuntime(max_workers=1) as runtime:
        adapter = AvlAdapter(runtime)
        mesh = hinge_mesh(
            plane,
            "elevator",
            N_SPAN,
            number,
            join_tolerance_m=adapter.join_tolerance_m(),
            joint_gap_per_chord=adapter.joint_gap_per_chord(),
            axis_tolerance=adapter.axis_tolerance(),
            split_n_chord=SPLIT_N_CHORD,
        )
        assert not any("front" in s.name for s in mesh.surfaces)
        order = control_order(mesh.surfaces)
        values = {c.name: c.sign * 5.0 for c in mesh.controls}
        contours = await adapter._contours(tuple(numbers))  # pyright: ignore[reportPrivateUsage]
        stdout = await adapter._execute(  # pyright: ignore[reportPrivateUsage]
            mesh.surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_hinge_commands(0.3, CORE_RATIO, values, order=order),
            main_wing_properties(plane),
            plane.xyz_ref,
        )
    output = parse_hinge_output(stdout, order)
    cm = re.search(r"Cmtot\s*=\s*(-?\d+\.\d+)", stdout)
    assert output is not None
    assert cm is not None
    assert math.isclose(sum(output.moments.values()), float(cm.group(1)), rel_tol=2e-3)


# gh-1544: an all-moving section whose axis lies ahead of its leading edge (a negative hinge,
# format version 6). AVL is run with Xhinge = 0 and the hinge vector of the real axis; the adapter
# moves the moment to the axis with the strip forces. The independent truth is AVL's own total
# moment about a reference point on the axis: on a surface that is all control surface, the
# moment of the whole surface about the axis is the hinge moment.


async def avl_totals(
    plane: AirplaneGeometry, role: str, delta: float, cl: float
) -> dict[str, float]:
    """``Cmtot`` and ``Cntot`` of AVL's own output on the hinge-moment mesh and dialogue."""
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    async with SolverRuntime(max_workers=1) as runtime:
        adapter = AvlAdapter(runtime)
        mesh = hinge_mesh(
            plane,
            role,
            N_SPAN,
            number,
            join_tolerance_m=adapter.join_tolerance_m(),
            joint_gap_per_chord=adapter.joint_gap_per_chord(),
            axis_tolerance=adapter.axis_tolerance(),
            split_n_chord=SPLIT_N_CHORD,
        )
        values = {c.name: c.sign * delta for c in mesh.controls}
        contours = await adapter._contours(tuple(numbers))  # pyright: ignore[reportPrivateUsage]
        stdout = await adapter._execute(  # pyright: ignore[reportPrivateUsage]
            mesh.surfaces,
            contours,
            (N_CHORD, N_SPAN),
            avl_hinge_commands(cl, CORE_RATIO, values, order=control_order(mesh.surfaces)),
            main_wing_properties(plane),
            plane.xyz_ref,
        )
    totals: dict[str, float] = {}
    for key in ("Cmtot", "Cntot"):
        found = re.search(rf"{key}\s*=\s*(-?\d+\.\d+)", stdout)
        assert found is not None
        totals[key] = float(found.group(1))
    return totals


def all_moving_wing(
    ribs: list[tuple[float, float, float, float]], hinge_fraction: float, axis_x: float
) -> AirplaneGeometry:
    """A main wing that is all elevator, hinge ``hinge_fraction``, the moment reference at x = axis_x."""
    wing = wing_document(
        "Main wing",
        "main_wing",
        ribs,
        {
            k: device("elev", "elevator", hinge_fraction, hinge_fraction)
            for k in range(len(ribs) - 1)
        },
    )
    return AirplaneGeometry.model_validate(
        {"name": "plate", "wings": {"Main": wing}, "xyz_ref": [axis_x, 0.0, 0.0]}
    )


RECTANGLE = [(0.0, y, 0.0, 0.2) for y in (0.0, 0.5, 1.0)]


@pytest.mark.parametrize("hinge_fraction", [-0.5, -1.0])
@pytest.mark.parametrize("delta", [5.0, 10.0])
async def test_the_moment_about_an_axis_ahead_is_avls_own_total_moment_about_it(
    hinge_fraction: float, delta: float
) -> None:
    """The method check of gh-1544 as a permanent test: a rectangular wing of chord 0.2 m that is all
    elevator turns about the y axis through x = hinge * 0.2 (0.1 and 0.2 m ahead); the two halves'
    moments about that axis add up to AVL's ``Cmtot`` about the same point (``Cmtot`` has five
    decimals; measured agreement 1e-5 relative). Rectangular, so the axis is parallel to the
    leading edge."""
    plane = all_moving_wing(RECTANGLE, hinge_fraction, hinge_fraction * 0.2)
    found = await hinge(plane, "elevator", delta, cl=0.3)
    reference = main_wing_properties(plane)
    q = 0.5 * AIR.density * 20.0**2
    coefficient = sum(found.moments.values()) / (q * reference.s_ref * reference.c_mac)
    totals = await avl_totals(plane, "elevator", delta, 0.3)
    assert math.isclose(coefficient, totals["Cmtot"], rel_tol=1e-3)
    # the axis ahead adds a large share: the moment about the leading edge alone is far smaller
    at_edge = await hinge(all_moving_wing(RECTANGLE, 0.0, 0.0), "elevator", delta, cl=0.3)
    assert abs(sum(found.moments.values())) > 2.0 * abs(sum(at_edge.moments.values()))


async def test_the_axis_of_a_swept_tapered_all_moving_wing_need_not_be_parallel_to_its_edge() -> (
    None
):
    """A swept tapered wing whose axis is the y axis through x = -0.05 (hinge -0.2 at the root,
    -(0.16 + 0.05) / 0.1 at the tip): the axis is not parallel to the leading edge, the moment is
    still AVL's ``Cmtot`` about the axis (measured 1e-5 relative)."""
    ribs = [(0.0, 0.0, 0.0, 0.25), (0.08, 0.5, 0.0, 0.18), (0.16, 1.0, 0.0, 0.1)]
    hinges = [-0.05 / 0.25, -0.13 / 0.18, -0.21 / 0.1]
    wing = wing_document(
        "Main wing",
        "main_wing",
        ribs,
        {k: device("elev", "elevator", hinges[k], hinges[k + 1]) for k in (0, 1)},
    )
    plane = AirplaneGeometry.model_validate(
        {"name": "swept", "wings": {"Main": wing}, "xyz_ref": [-0.05, 0.0, 0.0]}
    )
    found = await hinge(plane, "elevator", 5.0, cl=0.3)
    reference = main_wing_properties(plane)
    q = 0.5 * AIR.density * 20.0**2
    coefficient = sum(found.moments.values()) / (q * reference.s_ref * reference.c_mac)
    totals = await avl_totals(plane, "elevator", 5.0, 0.3)
    assert math.isclose(coefficient, totals["Cmtot"], rel_tol=1e-3)


async def test_the_axis_of_an_all_moving_fin_is_checked_against_the_yawing_moment() -> None:
    """A swept tapered fin, all rudder, its axis the z axis through x = 0.5 (hinge -(0.6 - 0.5) /
    0.15 at the root, -(0.72 - 0.5) / 0.08 at the tip). The main wing is symmetric and undeflected,
    so the yawing moment about the axis is the rudder's: M_z = -Cntot q S_ref b_ref (AVL prints Cn
    in its standard axes, z down). Measured 1e-3 relative (Cntot has five decimals); with the
    trailing-leg forces left on it was 2.5 % off, which is why the run switches them off."""
    fin = wing_document(
        "Fin",
        "vertical_tail",
        [(0.6, 0.0, 0.0, 0.15), (0.66, 0.0, 0.08, 0.12), (0.72, 0.0, 0.16, 0.08)],
        {
            0: device("rudder", "rudder", -0.1 / 0.15, -0.16 / 0.12),
            1: device("rudder", "rudder", -0.16 / 0.12, -0.22 / 0.08),
        },
        symmetric=False,
    )
    main = wing_document("Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.4)])
    plane = AirplaneGeometry.model_validate(
        {"name": "fin", "wings": {"Main": main, "Fin": fin}, "xyz_ref": [0.5, 0.0, 0.0]}
    )
    reference = main_wing_properties(plane)
    q = 0.5 * AIR.density * 20.0**2
    for delta in (5.0, 10.0):
        found = await hinge(plane, "rudder", delta, cl=0.5)
        totals = await avl_totals(plane, "rudder", delta, 0.5)
        truth = -totals["Cntot"] * q * reference.s_ref * reference.b_ref
        assert math.isclose(found.moments["Fin.rudder"], truth, rel_tol=5e-3), delta


def pendulum_rudder(hinge_fraction: float) -> AirplaneGeometry:
    """A fixed fin up to z = 0.08 and above it a rudder that is all control surface, hinge
    ``hinge_fraction`` on both of its ribs (a pendulum rudder above the fin)."""
    tail = wing_document("Tail", "horizontal_tail", [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)])
    fin = wing_document(
        "Fin",
        "vertical_tail",
        [(0.6, 0.0, 0.0, 0.12), (0.6, 0.0, 0.08, 0.12), (0.63, 0.0, 0.16, 0.09)],
        {1: device("rudder", "rudder", hinge_fraction, hinge_fraction)},
        symmetric=False,
    )
    main = wing_document("Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.2, 0.4)])
    return AirplaneGeometry.model_validate(
        {"name": "pendulum", "wings": {"Main": main, "Tail": tail, "Fin": fin}}
    )


async def test_a_pendulum_rudder_turning_ahead_of_its_edge_carries_more_moment_and_stays_linear() -> (
    None
):
    """The axis 0.5 chord ahead adds the moment of the rudder's side force about the shifted axis:
    larger in magnitude than about the leading edge, restoring in both, and affine in the deflection
    (at a fixed lift the three values lie on a line)."""
    moments: dict[float, list[float]] = {}
    for hinge_fraction in (-0.5, 0.0):
        plane = pendulum_rudder(hinge_fraction)
        moments[hinge_fraction] = [
            (await hinge(plane, "rudder", delta, cl=0.3)).moments["Fin.rudder"]
            for delta in (0.0, 5.0, 10.0)
        ]
    for values in moments.values():
        rest, half, full = values
        assert half < 0.0
        assert full < 0.0
        assert math.isclose(full - rest, 2.0 * (half - rest), rel_tol=2e-2)
    assert abs(moments[-0.5][2]) > abs(moments[0.0][2])


# gh-1561: a control surface that tapers to zero chord at its first or last rib (hinge 1 there: the
# hinge line meets the trailing edge, the wing chord is normal). AVL interpolates the strip's hinge
# between the two sections' absolute hinge positions (``amake.f:418-419``) and deflects the vortices
# that straddle it by their fraction (``amake.f:542-548``); nothing in ``HM`` divides by the control
# chord (``aero.f:408-416``).


def tapering_fin(cut: float | None) -> AirplaneGeometry:
    """A rectangular fin (chord 0.1 m, height 0.15 m) whose rudder hinge runs from 0.6 at the root to
    1 at the tip; with ``cut`` the rudder ends at that fraction of the height (hinge 0.6 + 0.4 cut
    there) and the fin above it is fixed."""
    chord, height = 0.1, 0.15
    if cut is None:
        ribs = [(0.6, 0.0, 0.0, chord), (0.6, 0.0, height, chord)]
        devices = {0: device("rudder", "rudder", 0.6, 1.0)}
    else:
        ribs = [(0.6, 0.0, 0.0, chord), (0.6, 0.0, cut * height, chord), (0.6, 0.0, height, chord)]
        devices = {0: device("rudder", "rudder", 0.6, 0.6 + 0.4 * cut)}
    fin = wing_document("Fin", "vertical_tail", ribs, devices, symmetric=False)
    main = wing_document("Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.4)])
    return AirplaneGeometry.model_validate({"name": "fin", "wings": {"Main": main, "Fin": fin}})


async def test_the_moment_of_a_rudder_tapering_to_a_point_is_the_limit_of_the_cut_off_rudder() -> (
    None
):
    """The method check of gh-1561 as a permanent test: the rudder cut off at 0.9, 0.99 and 0.999 of
    the height converges to the one that runs out to the point at the tip (measured: -1.3861e-3,
    -1.3955e-3, -1.3955e-3 against -1.3955e-3 N m at 10 deg; AVL prints four significant digits),
    so the value at exactly 1 is the limit and the tapering strip is a part of the control."""
    full = (await hinge(tapering_fin(None), "rudder", 10.0, cl=0.3)).moments["Fin.rudder"]
    cuts = {
        cut: (await hinge(tapering_fin(cut), "rudder", 10.0, cl=0.3)).moments["Fin.rudder"]
        for cut in (0.9, 0.99, 0.999)
    }
    assert full < 0.0
    assert math.isclose(cuts[0.99], full, rel_tol=1e-3)
    assert math.isclose(cuts[0.999], full, rel_tol=1e-3)
    assert abs(cuts[0.999] - full) <= abs(cuts[0.9] - full)


async def test_the_moment_of_a_rudder_tapering_to_a_point_is_linear_in_the_deflection() -> None:
    plane = tapering_fin(None)
    rest, half, full = [
        (await hinge(plane, "rudder", delta, cl=0.3)).moments["Fin.rudder"]
        for delta in (0.0, 5.0, 10.0)
    ]
    assert math.isfinite(full)
    assert math.isclose(full - rest, 2.0 * (half - rest), rel_tol=2e-2)


# The plan models with a device that runs out to a point: before gh-1561 each was refused
# (``hinge_outside_chord``). P36_HAWK's rudder ends at 1 on its last rib, SPRITE's elevator too.
TAPERING_PLANS = (
    (FleetMember.P36_HAWK, "rudder"),
    (FleetMember.SPRITE, "elevator"),
)


def tapers_at_an_end(plane: AirplaneGeometry, role: str) -> bool:
    """Whether a device of the role has its hinge at the trailing edge (1) on some rib."""
    return any(
        x.trailing_edge_device is not None
        and x.trailing_edge_device.role in ROLE_DEVICE_ROLES[role]
        and any(
            v is not None and v >= 1.0
            for v in (x.trailing_edge_device.rel_chord_root, x.trailing_edge_device.rel_chord_tip)
        )
        for wing in (plane.wings or {}).values()
        for x in wing.x_secs
    )


@pytest.mark.parametrize(("member", "role"), TAPERING_PLANS)
async def test_a_plan_model_with_a_device_tapering_to_a_point_has_a_linear_restoring_moment(
    member: FleetMember, role: str
) -> None:
    assert tapers_at_an_end(AirplaneGeometry.model_validate(reference_document(member)), role)
    await assert_a_linear_restoring_hinge_moment(member, role)


# gh-1561: a stabilator acts as an elevator for the hinge moment (decision da3Dalus agent 2026-12-24,
# scope delegated by the maintainer). SNOOPY's all-moving tail turns about an axis ahead of the
# leading edge on seven of its ribs (format version 6): the moment is about that axis (gh-1544).


def snoopy_with_the_axis_at_the_leading_edge() -> AirplaneGeometry:
    """SNOOPY with every negative hinge of its stabilator set to 0 (the axis forced to the edges)."""
    document = reference_document(FleetMember.SNOOPY)
    for wing in document["wings"].values():
        for x_sec in wing["x_secs"]:
            found = x_sec.get("trailing_edge_device")
            if found is None or found.get("role") != "stabilator":
                continue
            for field in ("rel_chord_root", "rel_chord_tip"):
                if found.get(field) is not None and found[field] < 0.0:
                    found[field] = 0.0
    return AirplaneGeometry.model_validate(document)


async def snoopy_moments(plane: AirplaneGeometry) -> dict[float, dict[str, float]]:
    """The stabilator's moments at 0, 5 and 10 deg at the lift of level flight at 15 m/s."""
    reference = main_wing_properties(plane)
    speed = 15.0
    cl = FleetMember.SNOOPY.mass_kg * 9.80665 / (0.5 * AIR.density * speed**2 * reference.s_ref)
    return {
        delta: (await hinge(plane, "elevator", delta, cl=cl, speed=speed)).moments
        for delta in (0.0, 5.0, 10.0)
    }


SNOOPY_KEYS = {"horizontal_tail.elv_right", "horizontal_tail.elv_left"}


async def test_snoopys_stabilator_has_a_finite_restoring_linear_moment_about_its_real_axis() -> (
    None
):
    """Keyed like any device; in the elevator's sense (trailing edge down positive) the moment of
    the deflection is restoring (negative), and the three values lie on a line. The moment at rest
    is not restoring: the untrimmed tail carries a download at the lift of level flight (measured
    +0.121 N m at rest, +0.032 at 5 deg, -0.058 at 10 deg; the canon declares the pitch untrimmed)."""
    found = await snoopy_moments(
        AirplaneGeometry.model_validate(reference_document(FleetMember.SNOOPY))
    )
    assert set(found[5.0]) == SNOOPY_KEYS
    for key in SNOOPY_KEYS:
        rest, half, full = (found[delta][key] for delta in (0.0, 5.0, 10.0))
        assert all(math.isfinite(v) for v in (rest, half, full)), key
        assert half - rest < 0.0, key
        assert math.isclose(full - rest, 2.0 * (half - rest), rel_tol=2e-2), key


async def test_snoopys_stabilator_carries_more_moment_about_its_axis_than_about_its_edges() -> None:
    """The axis ahead of the leading edge adds the moment of the tail's lift about the shifted line:
    the moment and its part due to the deflection are larger in magnitude than with every negative
    hinge set to 0 (measured at 10 deg: -0.058 against -0.044 N m)."""
    real = await snoopy_moments(
        AirplaneGeometry.model_validate(reference_document(FleetMember.SNOOPY))
    )
    edges = await snoopy_moments(snoopy_with_the_axis_at_the_leading_edge())
    for key in SNOOPY_KEYS:
        assert abs(real[10.0][key]) > abs(edges[10.0][key]), key
        assert abs(real[10.0][key] - real[0.0][key]) > abs(edges[10.0][key] - edges[0.0][key]), key

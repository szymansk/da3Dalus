"""The hinge moment about an axis ahead of the leading edge (gh-1544, format version 6), fast tier.

A negative ``rel_chord_root`` / ``rel_chord_tip`` is a section that is all control surface and
turns about an axis ``|value|`` chords ahead of its leading edge. AVL gets ``Xhinge = 0`` and the
hinge vector of the real axis; the moment is moved to the axis with the strip forces.
"""

import math
from collections.abc import Sequence
from typing import Any

import pytest
from aero_kernel.build import shipped_build
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import Airfoil, AirplaneGeometry
from aero_kernel.rules import Rules, node_rule_reads
from aero_kernel.schema import AircraftInput, WarningSeverity
from aero_kernel.solvers.asb_airplane import (
    _flap_state,  # pyright: ignore[reportPrivateUsage]
)
from aero_kernel.solvers.avl import (
    _axis_warnings,  # pyright: ignore[reportPrivateUsage]
)
from aero_kernel.solvers.avl_hinge import (
    AxisAtLeadingEdge,
    HingeMesh,
    axis_transfer,
    hinge_class,
    hinge_mesh,
)
from aero_kernel.solvers.avl_mesh import MeshSurface, mesh_surfaces
from aero_kernel.solvers.devices import roll_segments
from aero_kernel.surface_chain import on_chord, oriented_chain
from aero_kernel.tests.hinge_builders import conventional, device, wing_document
from aero_kernel.tests.mesh_helpers import JOINT_GAP_PER_CHORD
from aero_kernel.validate import validate_aircraft

SPLIT = (12, 8)
RULES = Rules(shipped_build().model)


def mesh_of(airplane: AirplaneGeometry, role: str, n_wing: int = 12) -> HingeMesh:
    """The hinge mesh with the canon's tolerances."""
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    return hinge_mesh(
        airplane,
        role,
        n_wing,
        number,
        join_tolerance_m=RULES.value("hinge-line-continuity", "join_tolerance"),
        joint_gap_per_chord=JOINT_GAP_PER_CHORD,
        axis_tolerance=RULES.value("hinge-moment-axis-straight", "axis_tolerance"),
        split_n_chord=SPLIT,
    )


def fin_plane(
    ribs: list[tuple[float, float, float, float]], hinges: list[float]
) -> AirplaneGeometry:
    """A main wing and an unmirrored fin with one rudder; ``hinges`` per fin rib."""
    devices = {
        k: device("rudder", "rudder", hinges[k], hinges[k + 1]) for k in range(len(ribs) - 1)
    }
    wings = {
        "Main": wing_document("Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.4)]),
        "Fin": wing_document("Fin", "vertical_tail", ribs, devices, symmetric=False),
    }
    return AirplaneGeometry.model_validate({"name": "fin", "wings": wings})


def aft(mesh: HingeMesh, name: str) -> tuple[int, MeshSurface]:
    """The index and the surface of a written piece by name."""
    return next((k, s) for k, s in enumerate(mesh.surfaces) if s.name == name)


def close(actual: float, expected: float, rel: float = 1e-9) -> bool:
    """Whether two numbers agree to the relative tolerance ``rel`` (absolute 1e-15 near zero)."""
    return math.isclose(actual, expected, rel_tol=rel, abs_tol=1e-15)


def all_close(actual: Sequence[float], expected: Sequence[float], rel: float = 1e-9) -> bool:
    """Whether two sequences agree element by element (see :func:`close`)."""
    return len(actual) == len(expected) and all(
        close(a, e, rel) for a, e in zip(actual, expected, strict=True)
    )


# --- the transfer itself ------------------------------------------------------------------------


def test_the_transfer_is_minus_the_arm_times_the_normal_force() -> None:
    assert close(axis_transfer((0.05,), (0.02,)), -0.001, 1e-15)
    assert axis_transfer((), ()) == 0.0


def test_the_transfer_gives_the_moment_about_an_axis_ahead_by_hand() -> None:
    """A strip of chord 0.2 m whose normal force N = 0.02 m^2 (per q) acts at its quarter chord: about
    its leading edge (trailing edge down positive) the moment is -N c/4 = -0.001 m^3; about an axis
    0.1 m ahead it is -N (c/4 + 0.1) = -0.003 m^3. The transfer adds exactly the difference."""
    chord, normal, ahead = 0.2, 0.02, 0.1
    about_leading_edge = -normal * chord / 4.0
    about_axis = -normal * (chord / 4.0 + ahead)
    assert close(about_leading_edge + axis_transfer((ahead,), (normal,)), about_axis)


def test_arms_and_forces_of_different_length_are_a_defect() -> None:
    with pytest.raises(ValueError, match="strip arms"):
        axis_transfer((0.1, 0.2), (0.01,))


# --- the mesh of an all-moving surface with the axis ahead --------------------------------------

# Fin ribs at z = 0 (x 0.6, chord 0.12) and z = 0.12 (x 0.62, chord 0.1), hinge -0.5 at both: the
# axis runs from x = 0.54 at z = 0 to x = 0.57 at z = 0.12, 0.06 m and 0.05 m ahead of the leading
# edge, the distance falling linearly with z.
ALL_MOVING = fin_plane([(0.6, 0.0, 0.0, 0.12), (0.62, 0.0, 0.12, 0.1)], [-0.5, -0.5])


def test_an_all_moving_surface_with_the_axis_ahead_is_hinged_at_its_leading_edge_in_avl() -> None:
    mesh = mesh_of(ALL_MOVING, "rudder")
    assert not any("front" in s.name for s in mesh.surfaces)
    _, piece = aft(mesh, "Fin aft")
    hinges = {c.x_hinge for s in piece.sections for c in s.others}
    assert hinges == {0.0}


def test_its_control_carries_the_hinge_vector_of_the_real_axis() -> None:
    mesh = mesh_of(ALL_MOVING, "rudder")
    _, piece = aft(mesh, "Fin aft")
    (vector,) = {c.hinge_vector for s in piece.sections for c in s.others}
    length = math.hypot(0.03, 0.12)
    assert all_close(vector, (0.03 / length, 0.0, 0.12 / length), 1e-12)


def test_its_strip_arms_are_the_mean_distance_ahead_times_h_dot_s() -> None:
    mesh = mesh_of(ALL_MOVING, "rudder")
    index, piece = aft(mesh, "Fin aft")
    (transfer,) = mesh.transfers
    assert transfer.surface == index
    assert transfer.control == mesh.controls[0].name
    h_dot_s = 0.12 / math.hypot(0.03, 0.12)

    def ahead(z: float) -> float:
        return 0.06 - 0.01 * z / 0.12

    expected = [
        0.5 * (ahead(a.z) + ahead(b.z)) * h_dot_s
        for a, b in zip(piece.sections, piece.sections[1:], strict=False)
    ]
    assert all_close(transfer.arms_m, expected)
    assert len(transfer.arms_m) == len(piece.sections) - 1


def test_a_hinge_inside_the_chord_needs_no_transfer_and_keeps_the_default_vector() -> None:
    mesh = mesh_of(fin_plane([(0.6, 0.0, 0.0, 0.12), (0.62, 0.0, 0.12, 0.1)], [0.6, 0.6]), "rudder")
    assert mesh.transfers == ()
    _, piece = aft(mesh, "Fin aft")
    assert {c.hinge_vector for s in piece.sections for c in s.others} == {(0.0, 0.0, 0.0)}


# --- a mixed device: hinged inside the chord below, all-moving above ------------------------------

# One straight vertical axis at x = 0.66: rib z = 0 (x 0.6, c 0.12) hinge 0.5; z = 0.06 (x 0.63,
# c 0.1) hinge 0.3; z = 0.12 (x 0.7, c 0.06) hinge (0.66 - 0.7) / 0.06 = -2/3. The leading edge
# crosses the axis at z = 0.06 + 0.06 * 3/7.
MIXED_RIBS = [(0.6, 0.0, 0.0, 0.12), (0.63, 0.0, 0.06, 0.1), (0.7, 0.0, 0.12, 0.06)]


def test_a_mixed_device_on_one_straight_axis_gives_one_moment_about_it() -> None:
    mesh = mesh_of(fin_plane(MIXED_RIBS, [0.5, 0.3, -2.0 / 3.0]), "rudder")
    assert [c.key for c in mesh.controls] == ["Fin.rudder"]
    (transfer,) = mesh.transfers
    _, piece = aft(mesh, "Fin aft")
    crossing = 0.06 + 0.06 * 3.0 / 7.0
    for (a, b), arm in zip(
        zip(piece.sections, piece.sections[1:], strict=False), transfer.arms_m, strict=True
    ):
        if b.z <= crossing:
            assert (
                arm == 0.0
            )  # the hinge is on the chord at both stations: the aft piece starts on it
        if a.z >= crossing:
            assert arm > 0.0
    # the axis is vertical, so the vector is +z on every station
    assert {c.hinge_vector for s in piece.sections for c in s.others} == {(0.0, 0.0, 1.0)}
    # the top station: 0.04 m ahead, arm of the last strip at most that
    assert 0.0 < transfer.arms_m[-1] <= 0.04 + 1e-12


def test_a_kinked_axis_is_refused_instead_of_adding_moments_about_different_lines() -> None:
    """The top rib's hinge -1/6 puts its axis point at x = 0.69, z = 0.12. The straight line from the
    first axis point (0.66, z = 0) to it passes z = 0.06 at x = 0.675, so the middle rib's point
    (0.66) is 0.015 m off it in x, 0.015 / hypot(1, 0.25) m perpendicular to it: far beyond 0.1 %
    of the largest chord (0.12 mm)."""
    plane = fin_plane(MIXED_RIBS, [0.5, 0.3, -1.0 / 6.0])
    with pytest.raises(FormulaError) as raised:
        mesh_of(plane, "rudder")
    error = raised.value
    assert error.code == "hinge_axis_kinked"
    assert error.category is ErrorCategory.UNSUPPORTED_CONFIGURATION
    assert error.detail["wing"] == "Fin"
    assert error.detail["device"] == "rudder"
    assert error.detail["rib"] == 1
    deviation, tolerance = error.detail["deviation_m"], error.detail["tolerance_m"]
    assert isinstance(deviation, float)
    assert isinstance(tolerance, float)
    assert close(deviation, 0.015 / math.hypot(1.0, 0.25))
    assert close(tolerance, 1e-3 * 0.12, 1e-12)


def test_a_kinked_hinge_line_on_the_chord_stays_as_it_was() -> None:
    """The straightness rule is the rule of an axis ahead of a leading edge only (gh-1544)."""
    mesh = mesh_of(fin_plane(MIXED_RIBS, [0.5, 0.3, 0.2]), "rudder")
    assert mesh.transfers == ()


# --- the halves of mirrored surfaces ------------------------------------------------------------


def all_moving_tail(hinge: float) -> AirplaneGeometry:
    """A swept tapered all-moving horizontal tail."""
    wings = {
        "Main": wing_document("Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.4)]),
        "Tail": wing_document(
            "Tail",
            "horizontal_tail",
            [(0.6, 0.0, 0.0, 0.12), (0.64, 0.15, 0.0, 0.08)],
            {0: device("elevator", "elevator", hinge, hinge)},
        ),
    }
    return AirplaneGeometry.model_validate({"name": "tail", "wings": wings})


def test_the_two_halves_of_a_mirrored_all_moving_tail_have_mirrored_arms_and_vectors() -> None:
    mesh = mesh_of(all_moving_tail(-0.4), "elevator")
    by_surface = {mesh.surfaces[t.surface].name: t for t in mesh.transfers}
    right, left = by_surface["Tail right aft"], by_surface["Tail left aft"]
    assert all_close(left.arms_m, right.arms_m[::-1])
    assert all(arm > 0.0 for arm in right.arms_m)
    vectors = {
        s.name: {c.hinge_vector for st in s.sections for c in st.others}
        for s in mesh.surfaces
        if s.name.endswith("aft")
    }
    ((rx, ry, rz),) = vectors["Tail right aft"]
    ((lx, ly, lz),) = vectors["Tail left aft"]
    assert ry > 0.0  # both halves run in +y as written: the same sense
    assert ly > 0.0
    assert close(lx, -rx)
    assert rz == lz == 0.0


def test_the_image_of_a_mirrored_all_moving_fin_has_the_reversed_axis() -> None:
    wings = {
        "Main": wing_document("Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.4)]),
        "Fins": wing_document(
            "Fins",
            "vertical_tail",
            [(0.6, 0.2, 0.0, 0.12), (0.62, 0.2, 0.12, 0.1)],
            {0: device("rudder", "rudder", -0.5, -0.5)},
        ),
    }
    mesh = mesh_of(AirplaneGeometry.model_validate({"name": "t", "wings": wings}), "rudder")
    by_surface = {mesh.surfaces[t.surface].name: t for t in mesh.transfers}
    right, left = by_surface["Fins right aft"], by_surface["Fins left aft"]
    assert all_close(left.arms_m, [-a for a in right.arms_m])
    image = next(s for s in mesh.surfaces if s.name == "Fins left aft")
    ((_, _, z),) = {c.hinge_vector for st in image.sections for c in st.others}
    assert z < 0.0  # as the image's -z vector of a hinge on the chord


# --- the declared caveat of a hinge at exactly 0 ------------------------------------------------


def test_a_hinge_at_exactly_0_is_declared_once_per_device_not_per_half() -> None:
    mesh = mesh_of(all_moving_tail(0.0), "elevator")
    assert mesh.axis_at_leading_edge == (AxisAtLeadingEdge(wing="Tail", device="elevator"),)
    (warning,) = _axis_warnings(mesh.axis_at_leading_edge)
    assert warning.code == "hinge_axis_at_leading_edge_assumed"
    assert warning.severity is WarningSeverity.NOTICE
    assert "underestimate" in warning.message
    assert warning.detail == {"wing": "Tail", "device": "elevator"}


@pytest.mark.parametrize("hinge", [-0.4, 0.3])
def test_an_axis_that_is_stated_is_not_declared(hinge: float) -> None:
    assert mesh_of(all_moving_tail(hinge), "elevator").axis_at_leading_edge == ()


def test_a_0_on_a_device_that_states_its_axis_elsewhere_is_not_declared() -> None:
    """A rib at exactly 0 on a device with a negative value elsewhere is the straight axis crossing
    the leading edge, stated by a version 6 document: no caveat."""
    ribs = [(0.6, 0.0, 0.0, 0.12), (0.66, 0.0, 0.06, 0.1), (0.7, 0.0, 0.12, 0.06)]
    mesh = mesh_of(fin_plane(ribs, [0.5, 0.0, -2.0 / 3.0]), "rudder")
    assert mesh.axis_at_leading_edge == ()


# --- every other consumer takes a negative value as the full-chord case of 0 ----------------------


def test_on_chord_takes_a_negative_hinge_as_0_and_keeps_the_rest() -> None:
    assert on_chord(-0.75) == 0.0
    assert on_chord(0.0) == 0.0
    assert on_chord(0.7) == 0.7


def test_the_roll_segments_take_a_negative_hinge_as_0() -> None:
    plane = conventional(main={1: device("aileron", "aileron", -0.3, 0.2)})
    (segment,) = roll_segments(plane)
    assert (segment.hinge_root, segment.hinge_tip, segment.hinge) == (0.0, 0.2, 0.1)


def _roll_mesh(hinge: float) -> tuple[MeshSurface, ...]:
    return mesh_surfaces(
        conventional(main={1: device("aileron", "aileron", hinge)}),
        12,
        lambda _airfoil: 0,
        join_tolerance_m=RULES.value("hinge-line-continuity", "join_tolerance"),
        joint_gap_per_chord=JOINT_GAP_PER_CHORD,
        drive_roll=True,
    )


def test_the_roll_and_flap_mesh_of_a_negative_hinge_is_the_mesh_of_0() -> None:
    assert _roll_mesh(-0.4) == _roll_mesh(0.0)


def test_the_aerobuildup_flap_takes_a_negative_hinge_as_0() -> None:
    plane = conventional(main={1: device("flap", "flap", -0.2, 0.4, deflection_deg=10.0)})
    chain = oriented_chain((plane.wings or {})["Main"], 1)
    assert _flap_state(chain[1], drive_flaps=True) == (10.0, 0.2)


# --- validation: the plausible bound -------------------------------------------------------------


def aircraft(root: float | None, tip: float | None) -> AircraftInput:
    ted: dict[str, Any] = {"role": "aileron", "rel_chord_root": root, "rel_chord_tip": tip}
    wing = {
        "name": "Main",
        "surface_type": "main_wing",
        "symmetric": True,
        "x_secs": [
            {"xyz_le": [0.0, 0.0, 0.0], "chord": 0.2, "twist": 0.0, "airfoil": "naca2412"},
            {
                "xyz_le": [0.0, 0.3, 0.0],
                "chord": 0.2,
                "twist": 0.0,
                "airfoil": "naca2412",
                "trailing_edge_device": ted,
            },
            {"xyz_le": [0.0, 0.5, 0.0], "chord": 0.2, "twist": 0.0, "airfoil": "naca2412"},
        ],
    }
    return AircraftInput.model_validate(
        {"airplane": {"name": "t", "wings": {"Main": wing}}, "values": {}}
    )


def findings(found: AircraftInput) -> list[tuple[str, str | None]]:
    return [(e.code, e.input_path) for e in validate_aircraft(found).errors]


@pytest.mark.parametrize(("root", "tip"), [(-5.0, -0.74), (-0.75, None), (0.0, 0.7), (0.7, 0.7)])
def test_a_hinge_down_to_five_chords_ahead_is_accepted(root: float, tip: float | None) -> None:
    assert findings(aircraft(root, tip)) == []


def test_a_hinge_further_ahead_is_refused_at_its_field() -> None:
    path = 'airplane.wings["Main"].x_secs[1].trailing_edge_device'
    assert findings(aircraft(-5.01, -500.0)) == [
        ("implausible_hinge_position", f"{path}.rel_chord_root"),
        ("implausible_hinge_position", f"{path}.rel_chord_tip"),
    ]
    (error,) = validate_aircraft(aircraft(-5.01, 0.2)).errors
    assert error.category is ErrorCategory.INVALID_INPUT
    assert error.detail == {"value": -5.01}


def test_a_document_without_a_negative_hinge_does_not_read_the_rule() -> None:
    """The rule is read only for a negative value, so it never enters the provenance otherwise."""
    with node_rule_reads() as plain:
        validate_aircraft(aircraft(0.7, 0.7))
    with node_rule_reads() as ahead:
        validate_aircraft(aircraft(-0.7, -0.7))
    assert ("hinge-position-plausible", "min_hinge_fraction") not in plain
    assert ("hinge-position-plausible", "min_hinge_fraction") in ahead


# --- the three classes of a hinge position (ordered comparison, no float equality) --------------


@pytest.mark.parametrize(
    ("hinge", "expected"),
    [
        (-0.75, "ahead"),
        (-1e-12, "ahead"),
        (0.0, "leading_edge"),
        (-0.0, "leading_edge"),
        (1e-12, "chord"),
        (0.7, "chord"),
    ],
)
def test_a_hinge_position_is_ahead_at_the_leading_edge_or_on_the_chord(
    hinge: float, expected: str
) -> None:
    """Below 0 ahead, above 0 on the chord however close (1e-12 is a front piece of 1e-12 chords),
    neither: the 0 the document wrote, the leading edge."""
    assert hinge_class(hinge) == expected


def test_a_hinge_a_trillionth_behind_the_leading_edge_is_on_the_chord_and_not_declared() -> None:
    mesh = mesh_of(all_moving_tail(1e-12), "elevator")
    assert mesh.axis_at_leading_edge == ()
    assert mesh.transfers == ()


def test_a_hinge_a_trillionth_ahead_is_an_axis_ahead_and_not_declared() -> None:
    mesh = mesh_of(all_moving_tail(-1e-12), "elevator")
    assert mesh.axis_at_leading_edge == ()
    assert len(mesh.transfers) == 2  # one per half, with arms of about 1e-13 m
    assert all(0.0 < arm < 1e-12 for t in mesh.transfers for arm in t.arms_m)


# --- the straightness check is per device -------------------------------------------------------


def two_devices(first: list[float], second: list[float]) -> AirplaneGeometry:
    """A fin with ribs at z = 0 .. 0.24 and two all-moving devices of their own names: the lower over
    ribs 0-2, the upper over ribs 2-4; hinges per rib of each device."""
    ribs = [(0.6, 0.0, 0.06 * k, 0.12) for k in range(5)]
    devices = {
        0: device("lower", "rudder", first[0], first[1]),
        1: device("lower", "rudder", first[1], first[2]),
        2: device("upper", "rudder", second[0], second[1]),
        3: device("upper", "rudder", second[1], second[2]),
    }
    wings = {
        "Main": wing_document("Main wing", "main_wing", [(0.0, y, 0.0, 0.2) for y in (0.0, 0.4)]),
        "Fin": wing_document("Fin", "vertical_tail", ribs, devices, symmetric=False),
    }
    return AirplaneGeometry.model_validate({"name": "two", "wings": wings})


STRAIGHT = [-0.5, -0.5, -0.5]
KINKED = [-0.5, -0.2, -0.5]  # the middle axis point 0.036 m off the line


@pytest.mark.parametrize(
    ("first", "second", "kinked"), [(STRAIGHT, KINKED, "upper"), (KINKED, STRAIGHT, "lower")]
)
def test_each_device_is_judged_on_its_own_deviations(
    first: list[float], second: list[float], kinked: str
) -> None:
    """The worst rib is found among the device's own axis points: the kinked device is named with its
    middle rib, whichever of the two it is (a deviation list leaking from one device to the next
    would name the wrong one or miss the kink)."""
    plane = two_devices(first, second)
    with pytest.raises(FormulaError) as raised:
        mesh_of(plane, "rudder")
    assert raised.value.detail["device"] == kinked
    assert raised.value.detail["rib"] == 1

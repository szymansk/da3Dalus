"""gh-1561: a control surface that tapers to zero chord at a rib, and the stabilator role (fast tier).

A hinge position of exactly 1 at the first or last rib of a device says that the control chord is
zero there: the hinge line meets the trailing edge and the wing chord is normal (a rudder or an
elevator that ends in a rounded tip). AVL carries such a station cleanly: the strip's hinge is the
linear interpolation of the two sections' absolute hinge positions (``amake.f:418-419``), the
vortices that straddle it are deflected by their fraction (``amake.f:542-548``) and ``HM`` divides
by nothing that vanishes (``aero.f:408-416``).
"""

import math

import pytest
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.graph import ELEVATOR_ROLES, facts_from_geometry
from aero_kernel.solvers.avl_hinge import COMMAND_SIGNS, ROLE_DEVICE_ROLES, HingeMesh
from aero_kernel.solvers.avl_mesh import MeshSection, MeshSurface, split_at_hinge
from aero_kernel.solvers.avl_writer import avl_geometry
from aero_kernel.tests.formula_builders import near
from aero_kernel.tests.hinge_builders import conventional, device, wing_document
from aero_kernel.tests.mesh_helpers import mesh_surfaces
from aero_kernel.tests.test_avl_hinge_mesh import mesh_of, plane_with_tail_and_fin
from aero_kernel.tests.test_solvers_roll_devices import aileron, wing_geometry

# Fin ribs z = 0, 0.04, 0.08, 0.12 with chords 0.12, 0.11, 0.10, 0.09, leading edge at x = 0.6.
FIN_RIBS = [
    (0.6, 0.0, 0.0, 0.12),
    (0.6, 0.0, 0.04, 0.11),
    (0.6, 0.0, 0.08, 0.1),
    (0.6, 0.0, 0.12, 0.09),
]


def fin_plane(hinges: dict[int, tuple[float, float]]) -> AirplaneGeometry:
    """The plane of the mesh tests with a rudder on the given fin segments, (root, tip) each."""
    tail = wing_document("Tail", "horizontal_tail", [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)])
    fin = wing_document(
        "Fin",
        "vertical_tail",
        FIN_RIBS,
        {k: device("rudder", "rudder", *h) for k, h in hinges.items()},
        symmetric=False,
    )
    return plane_with_tail_and_fin(tail, fin)


TAPERING_TIP = {0: (0.6, 0.6), 1: (0.6, 0.8), 2: (0.8, 1.0)}


def aft_of(mesh: HingeMesh, name: str = "Fin aft") -> MeshSurface:
    return next(s for s in mesh.surfaces if s.name == name)


def at_z(surface: MeshSurface, z: float) -> MeshSection:
    return next(s for s in surface.sections if near(s.z, z, 1e-9))


def refusal_of(plane: AirplaneGeometry, role: str = "rudder") -> FormulaError:
    with pytest.raises(FormulaError) as raised:
        mesh_of(plane, role)
    return raised.value


# --- acceptance ------------------------------------------------------------------------------


def test_a_rudder_tapering_to_zero_chord_at_its_last_rib_is_a_control() -> None:
    mesh = mesh_of(fin_plane(TAPERING_TIP), "rudder")
    assert [c.key for c in mesh.controls] == ["Fin.rudder"]


def test_the_tip_station_of_the_aft_piece_has_no_chord_and_sits_on_the_trailing_edge() -> None:
    """The hinge at 1 on the tip rib z = 0.12 (chord 0.09): the aft piece starts at the trailing
    edge, x = 0.6 + 0.09 = 0.69, with no chord, and the control spans it (hinge at its leading
    edge)."""
    tip = at_z(aft_of(mesh_of(fin_plane(TAPERING_TIP), "rudder")), 0.12)
    assert near(tip.x, 0.69)
    assert near(tip.chord, 0.0)
    assert [c.x_hinge for c in tip.controls()] == [0.0]


def test_a_station_of_the_aft_piece_without_chord_takes_the_whole_contour() -> None:
    """``AFIL x x`` would make AVL normalise a camber line of zero length (``sgutil.f:224``,
    ``NRMLIZ``): the station writes the whole contour, whose camber and ``CLAF`` enter the strip
    with the weight ``chord / strip chord`` = 0 (``amake.f:487-528``)."""
    tip = at_z(aft_of(mesh_of(fin_plane(TAPERING_TIP), "rudder")), 0.12)
    assert tip.chord_range is None


def test_the_root_station_of_a_tapering_rudder_is_cut_at_its_hinge() -> None:
    """Root rib z = 0, chord 0.12, hinge 0.6: the aft piece starts at 0.6 + 0.072 = 0.672 with the
    chord 0.048 and the AFIL range 0.6 .. 1."""
    root = at_z(aft_of(mesh_of(fin_plane(TAPERING_TIP), "rudder")), 0.0)
    assert near(root.x, 0.672)
    assert near(root.chord, 0.048)
    assert root.chord_range is not None
    assert near(root.chord_range[0], 0.6)


def test_the_front_piece_has_the_whole_chord_where_the_control_has_none() -> None:
    mesh = mesh_of(fin_plane(TAPERING_TIP), "rudder")
    front = next(s for s in mesh.surfaces if s.name == "Fin front")
    assert near(at_z(front, 0.12).chord, 0.09)


def test_every_rib_of_a_tapering_device_is_a_station() -> None:
    """The control must be declared on a station whose control chord is not zero: with the ribs
    inside the device as stations, the hinge positions 0.6 (z 0.04) and 0.8 (z 0.08) are written
    as they are, x = 0.6 + 0.6 * 0.11 = 0.666 and 0.6 + 0.8 * 0.1 = 0.68."""
    aft = aft_of(mesh_of(fin_plane(TAPERING_TIP), "rudder"))
    assert near(at_z(aft, 0.04).x, 0.666)
    assert near(at_z(aft, 0.08).x, 0.68)


def test_the_ribs_inside_a_device_inside_the_chord_are_no_stations() -> None:
    """The breaks of a device that does not taper stay its two ends (the mesh of gh-1538)."""
    aft = aft_of(mesh_of(fin_plane({0: (0.6, 0.6), 1: (0.6, 0.6), 2: (0.6, 0.6)}), "rudder"))
    assert not any(near(s.z, 0.04, 1e-9) for s in aft.sections)


def test_no_strip_of_the_aft_piece_is_without_chord_at_both_ends() -> None:
    """AVL divides strip forces by the strip chord (``aero.f:180-181``): a strip with no chord at
    either end must not be written."""
    for plane in (fin_plane(TAPERING_TIP), fin_plane({0: (0.6, 0.8), 1: (0.8, 1.0)})):
        aft = aft_of(mesh_of(plane, "rudder"))
        for a, b in zip(aft.sections, aft.sections[1:], strict=False):
            assert a.chord + b.chord > 0.0, (a.z, b.z)


def test_off_the_device_the_cut_is_that_of_the_nearest_station_with_a_control_chord() -> None:
    """The rudder ends at the rib z = 0.08 with the hinge at 1; above it the fin has no device. The
    stations above take the cut of the nearest controlled station whose cut is not the trailing
    edge, so the aft piece has a chord there and carries no control."""
    aft = aft_of(mesh_of(fin_plane({0: (0.6, 0.8), 1: (0.8, 1.0)}), "rudder"))
    above = [s for s in aft.sections if s.z > 0.08 + 1e-9]
    assert above
    for section in above:
        assert section.chord > 0.0
        assert section.controls() == ()


def test_a_rudder_tapering_from_zero_chord_at_its_first_rib_is_a_control() -> None:
    """The hinge at 1 on the root rib: the root station of the aft piece has no chord."""
    mesh = mesh_of(fin_plane({0: (1.0, 0.6), 1: (0.6, 0.6), 2: (0.6, 0.6)}), "rudder")
    assert [c.key for c in mesh.controls] == ["Fin.rudder"]
    assert near(at_z(aft_of(mesh), 0.0).chord, 0.0)


def test_a_tapering_elevator_on_a_mirrored_tail_tapers_on_both_halves() -> None:
    tail = wing_document(
        "Tail",
        "horizontal_tail",
        [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)],
        {0: device("elevator", "elevator", 0.7, 1.0)},
    )
    fin = wing_document("Fin", "vertical_tail", FIN_RIBS[::3], symmetric=False)
    mesh = mesh_of(plane_with_tail_and_fin(tail, fin), "elevator")
    assert [c.key for c in mesh.controls] == ["Tail.elevator_right", "Tail.elevator_left"]
    for side in ("right", "left"):
        aft = aft_of(mesh, f"Tail {side} aft")
        tip = max(aft.sections, key=lambda s: abs(s.y))
        assert near(tip.chord, 0.0)
        assert near(tip.x, 0.7)


# --- refusals --------------------------------------------------------------------------------


@pytest.mark.parametrize("hinges", [(1.2, 1.2), (0.6, 1.2), (1.0001, 0.6)])
def test_a_hinge_beyond_the_trailing_edge_is_refused(hinges: tuple[float, float]) -> None:
    refused = refusal_of(conventional(fin={0: device("rudder", "rudder", *hinges)}))
    assert refused.code == "hinge_outside_chord"
    assert "beyond the trailing edge" in refused.message


def test_a_hinge_beyond_the_trailing_edge_is_unsupported() -> None:
    refused = refusal_of(conventional(fin={0: device("rudder", "rudder", 1.2)}))
    assert refused.category is ErrorCategory.UNSUPPORTED_CONFIGURATION


def test_a_device_with_zero_chord_at_every_rib_is_refused() -> None:
    refused = refusal_of(conventional(fin={0: device("rudder", "rudder", 1.0, 1.0)}))
    assert refused.code == "hinge_outside_chord"
    assert "every rib" in refused.message


def test_a_multi_segment_device_with_zero_chord_at_every_rib_is_refused() -> None:
    refused = refusal_of(fin_plane({0: (1.0, 1.0), 1: (1.0, 1.0)}))
    assert "every rib" in refused.message


def test_zero_chord_at_an_interior_rib_of_a_device_is_refused() -> None:
    """A device that pinches to zero chord between two parts with a chord is two control surfaces."""
    refused = refusal_of(fin_plane({0: (0.6, 1.0), 1: (1.0, 0.6), 2: (0.6, 0.6)}))
    assert refused.code == "hinge_outside_chord"
    assert "interior rib" in refused.message


def test_the_interior_refusal_names_the_rib() -> None:
    refused = refusal_of(fin_plane({0: (0.6, 1.0), 1: (1.0, 0.6), 2: (0.6, 0.6)}))
    assert refused.detail == {"wing": "Fin", "device": "rudder", "at_m": 0.04}


def test_a_zero_chord_segment_at_the_end_of_a_device_is_an_interior_zero() -> None:
    """0.6 -> 1 then 1 -> 1: the rib z = 0.04 inside the device has no control chord."""
    refused = refusal_of(fin_plane({0: (0.6, 1.0), 1: (1.0, 1.0)}))
    assert "interior rib" in refused.message


# --- the roll and flap runs share the split ----------------------------------------------------


def test_the_split_of_a_roll_device_ending_at_the_trailing_edge_does_not_divide_by_zero() -> None:
    """The roll and flap runs cut the main wing at the hinge with the same split; before gh-1561 an
    aileron ending with its hinge at 1 raised ``ZeroDivisionError`` there."""
    plane = wing_geometry((0.0, 0.2, 0.4), 1, aileron(0.7, 1.0))
    (main,) = mesh_surfaces(plane, 8, lambda _a: 0, drive_roll=True)
    _, aft = split_at_hinge(main, (12, 8))
    tip = aft.sections[-1]
    assert near(tip.chord, 0.0)
    assert tip.control is not None
    assert tip.control.x_hinge == 0.0


def test_the_split_writes_the_whole_contour_for_an_aft_station_without_chord() -> None:
    plane = wing_geometry((0.0, 0.2, 0.4), 1, aileron(0.7, 1.0))
    (main,) = mesh_surfaces(plane, 8, lambda _a: 0, drive_roll=True)
    _, aft = split_at_hinge(main, (12, 8))
    text = avl_geometry([aft], [1.0], n_chord=10, s_ref=0.16, c_ref=0.2, b_ref=0.8)
    assert "AFIL 1.0 1.0" not in text


# --- stabilator --------------------------------------------------------------------------------


def test_a_stabilator_acts_in_the_elevator_role_of_the_hinge_moment() -> None:
    """decision: da3Dalus agent 2026-12-24, gh-1561 (scope delegated by the maintainer)."""
    assert "stabilator" in ROLE_DEVICE_ROLES["elevator"]


def test_a_stabilator_counts_for_has_elevator() -> None:
    assert "stabilator" in ELEVATOR_ROLES


def stabilator_plane() -> AirplaneGeometry:
    return conventional(main={}, tail={0: device("stab", "stabilator", -0.2, -0.2)}, fin={})


def test_the_halves_of_a_stabilator_are_keyed_like_any_device() -> None:
    mesh = mesh_of(stabilator_plane(), "elevator")
    assert [c.key for c in mesh.controls] == ["Tail.stab_right", "Tail.stab_left"]


def test_a_stabilator_takes_the_elevator_sign_convention() -> None:
    mesh = mesh_of(stabilator_plane(), "elevator")
    assert tuple(c.sign for c in mesh.controls) == COMMAND_SIGNS["elevator"]


def test_a_stabilator_turning_ahead_of_its_edge_is_moved_to_its_real_axis() -> None:
    """The axis 0.2 chord ahead: one transfer per half."""
    mesh = mesh_of(stabilator_plane(), "elevator")
    assert len(mesh.transfers) == 2


def test_the_geometry_with_only_a_stabilator_has_an_elevator_for_the_conditions() -> None:
    assert facts_from_geometry(stabilator_plane()).has_elevator is True


def test_a_stabilator_is_no_rudder_aileron_or_flap() -> None:
    held = facts_from_geometry(stabilator_plane())
    assert (held.has_rudder, held.has_aileron, held.has_flap) == (False, False, False)


def test_the_tapering_hinge_moment_mesh_keeps_its_strip_widths_finite() -> None:
    """Every strip of every piece spans a positive length (no station twice)."""
    mesh = mesh_of(fin_plane(TAPERING_TIP), "rudder")
    for surface in mesh.surfaces:
        for a, b in zip(surface.sections, surface.sections[1:], strict=False):
            assert math.hypot(b.y - a.y, b.z - a.z) > 0.0, surface.name

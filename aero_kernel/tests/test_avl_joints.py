"""Joints of AVL surfaces: where they are found, bridged and made stations (gh-1637).

Surfaces of one ``COMPONENT`` have no finite vortex core between them (``aic.f:96-99``), so a
trailing leg of one must not pass a control point of the other closely: a joint has to be a station
of the surface stood on. Measured on the reference fleet: a tail root inside a strip of the fin puts
the tail's centre leg next to the fin's control points (WIESEL: ``C_n,beta`` 0.080 became -0.570).
"""

import math

from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.solvers.avl_hinge import hinge_mesh, trim_mesh
from aero_kernel.solvers.avl_mesh import MeshSurface, components_like, join_components
from aero_kernel.tests.hinge_builders import device, wing_document
from aero_kernel.tests.mesh_helpers import JOINT_GAP_PER_CHORD, mesh_surfaces
from aero_kernel.tests.test_avl_components import JOIN, with_winglet
from aero_kernel.tests.test_avl_mesh import same, wing

MAIN = [(0.0, 0.0, 0.0, 0.2), (0.04, 0.6, 0.0, 0.1)]
TAIL = [(0.5, 0.0, 0.0, 0.1), (0.53, 0.2, 0.0, 0.05)]


def airplane(*surfaces: dict[str, object]) -> AirplaneGeometry:
    wings = {str(s["name"]): s for s in (wing("Main", "main_wing", MAIN), *surfaces)}
    return AirplaneGeometry.model_validate({"name": "t", "wings": wings})


def cruciform(fin_x: float = 0.5, tail_z: float = 0.005) -> AirplaneGeometry:
    """A fin from z = -0.03 to 0.15 m that the tail crosses at ``tail_z``, inside a fin strip."""
    return airplane(
        wing("Tail", "horizontal_tail", [(x, y, tail_z, c) for x, y, _, c in TAIL]),
        wing(
            "Fin",
            "vertical_tail",
            [(fin_x, 0.0, -0.03, 0.12), (fin_x + 0.05, 0.0, 0.15, 0.06)],
            symmetric=False,
        ),
    )


def mesh(plane: AirplaneGeometry, n_wing: int = 12) -> dict[str, MeshSurface]:
    return {s.name: s for s in mesh_surfaces(plane, n_wing, lambda _airfoil: 0)}


def components(plane: AirplaneGeometry, n_wing: int = 12) -> dict[str, int | None]:
    surfaces, _ = join_components(
        plane, mesh_surfaces(plane, n_wing, lambda _airfoil: 0), JOIN, JOINT_GAP_PER_CHORD
    )
    return {s.name: s.component for s in surfaces}


def zs(surface: MeshSurface) -> list[float]:
    return [s.z for s in surface.sections]


def test_a_tail_crossing_the_fin_is_a_station_of_the_fin() -> None:
    """Wing step 0.05 m: the fin's uniform stations are -0.03, 0.015, 0.06, 0.105, 0.15; the tail is at 0.005."""
    fin = mesh(cruciform())["Fin"]
    # the uniform station 0.015 m lies within a sliver (0.3 strips) of the joint and is dropped
    assert same(zs(fin), [-0.03, 0.005, 0.06, 0.105, 0.15])


def test_the_station_carries_the_fins_own_geometry_at_the_joint() -> None:
    fin = mesh(cruciform())["Fin"]
    at = fin.sections[zs(fin).index(0.005)]
    assert math.isclose(at.x, 0.5 + 0.05 * 0.035 / 0.18)
    assert math.isclose(at.chord, 0.12 - 0.06 * 0.035 / 0.18)


def test_a_tail_crossing_the_fin_shares_its_component_on_every_mesh() -> None:
    """The joint is found on the geometry, so the declared and the refined mesh agree."""
    for n_wing in (12, 24, 48):
        found = components(cruciform(), n_wing)
        assert found["Fin"] == found["Tail"] != found["Main"]


def test_a_surface_that_crosses_the_fin_without_overlapping_it_in_x_makes_no_station() -> None:
    """The main wing's root lies in the fin's plane at z = 0, but 0.3 m ahead of it."""
    plane = airplane(
        wing(
            "Fin",
            "vertical_tail",
            [(0.5, 0.0, -0.03, 0.12), (0.55, 0.0, 0.15, 0.06)],
            symmetric=False,
        )
    )
    fin = mesh(plane)["Fin"]
    assert same(zs(fin), [-0.03, 0.015, 0.06, 0.105, 0.15])  # round(0.18 / 0.05) = 4 uniform strips
    found = components(plane)
    assert found["Fin"] != found["Main"]


def test_a_tail_ahead_of_the_fin_at_its_own_height_is_not_joined() -> None:
    """WIESEL: at the tail's height the fin starts behind the tail's trailing edge."""
    plane = cruciform(fin_x=0.62)
    assert same(zs(mesh(plane)["Fin"]), [-0.03, 0.015, 0.06, 0.105, 0.15])
    found = components(plane)
    assert found["Fin"] != found["Tail"]


def fin_on_the_wing(y: float) -> AirplaneGeometry:
    """A fin standing on the main wing at ``y`` (wing stations every 0.05 m)."""
    x = 0.04 * y / 0.6
    return airplane(
        wing("Fin", "vertical_tail", [(x, y, 0.0, 0.1), (x + 0.02, y, 0.1, 0.06)], symmetric=True)
    )


def joints(plane: AirplaneGeometry):
    return join_components(
        plane, mesh_surfaces(plane, 12, lambda _airfoil: 0), JOIN, JOINT_GAP_PER_CHORD
    )


def test_a_fin_standing_on_a_station_of_the_wing_shares_the_wings_component() -> None:
    surfaces, (joint,) = joints(fin_on_the_wing(0.3))
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] == found["Main"]
    assert joint.on_station
    assert joint.gap_m == 0.0


def test_a_fin_standing_inside_a_strip_of_the_wing_is_reported_and_keeps_its_own_component() -> (
    None
):
    """The wing's stations follow its span and the tail follows them: no station is added there."""
    surfaces, (joint,) = joints(fin_on_the_wing(0.32))
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] != found["Main"]
    assert (joint.first, joint.second) == ("Fin", "Main")
    assert not joint.on_station


def test_a_gap_smaller_than_the_vortex_core_is_bridged_and_its_size_reported() -> None:
    """Chord 0.1 m at the tip: AVL's core between two components is 0.25 * 0.1 = 0.025 m."""
    surfaces, (joint,) = joints(with_winglet(gap=0.005))
    found = {s.name: s.component for s in surfaces}
    assert found["Winglet"] == found["Main"]
    assert joint.on_station
    assert math.isclose(joint.gap_m, 0.005)
    assert math.isclose(joint.tolerance_m, 0.025)


def test_a_gap_larger_than_the_vortex_core_is_no_joint() -> None:
    surfaces, found_joints = joints(with_winglet(gap=0.026))
    found = {s.name: s.component for s in surfaces}
    assert found["Winglet"] != found["Main"]
    assert found_joints == ()


def test_without_a_gap_tolerance_only_touching_surfaces_join() -> None:
    plane = with_winglet(gap=0.005)
    surfaces, found_joints = join_components(
        plane, mesh_surfaces(plane, 12, lambda _airfoil: 0), JOIN, 0.0
    )
    assert len({s.component for s in surfaces}) == 2
    assert found_joints == ()


def test_the_nearest_point_decides_not_a_station_that_is_merely_within_the_tolerance() -> None:
    """A fin 2 mm above the wing inside a strip: the next station is 0.02 m away, inside the
    tolerance of 0.025 m, but the fin stands between the stations."""
    y = 0.32
    x = 0.04 * y / 0.6
    plane = airplane(
        wing("Fin", "vertical_tail", [(x, y, 0.002, 0.1), (x + 0.02, y, 0.1, 0.06)], symmetric=True)
    )
    surfaces, (joint,) = joints(plane)
    assert not joint.on_station
    assert math.isclose(joint.gap_m, 0.002)
    assert len({s.component for s in surfaces}) == 2


def with_devices(tail_z: float = 0.0) -> AirplaneGeometry:
    wings = {
        "Main": wing_document(
            "Main",
            "main_wing",
            [(0.0, 0.0, 0.0, 0.2), (0.0, 0.2, 0.0, 0.2), (0.0, 0.6, 0.0, 0.2)],
            {1: device("aileron", "aileron", 0.75)},
        ),
        "Tail": wing_document(
            "Tail",
            "horizontal_tail",
            [(0.6, 0.0, tail_z, 0.1), (0.6, 0.2, tail_z, 0.1)],
            {0: device("elevator", "elevator", 0.6)},
        ),
        "Fin": wing_document(
            "Fin",
            "vertical_tail",
            [(0.6, 0.0, -0.03, 0.12), (0.6, 0.0, 0.15, 0.1)],
            {0: device("rudder", "rudder", 0.6)},
            symmetric=False,
        ),
    }
    return AirplaneGeometry.model_validate({"name": "plane", "wings": wings})


def test_the_hinge_and_the_trim_mesh_make_the_joint_a_station_of_the_fin_too() -> None:
    """Tail at z = 0.004 m: no uniform station of the fin (16 strips of 0.01125 m from -0.03) is there."""
    plane = with_devices(tail_z=0.004)
    hinge = hinge_mesh(
        plane,
        "rudder",
        12,
        lambda _airfoil: 0,
        join_tolerance_m=JOIN,
        joint_gap_per_chord=JOINT_GAP_PER_CHORD,
        axis_tolerance=1e-3,
        split_n_chord=(4, 4),
    )
    trim = trim_mesh(
        plane,
        12,
        lambda _airfoil: 0,
        join_tolerance_m=JOIN,
        joint_gap_per_chord=JOINT_GAP_PER_CHORD,
        axis_tolerance=1e-3,
        split_n_chord=(4, 4),
    )
    for surfaces in (hinge.surfaces, trim.surfaces):
        fins = [s for s in surfaces if s.name.startswith("Fin")]
        assert fins
        assert all(0.004 in zs(fin) for fin in fins)
        joined, _ = join_components(plane, surfaces, JOIN, JOINT_GAP_PER_CHORD)
        found = {s.name: s.component for s in joined}
        fin = {c for name, c in found.items() if name.startswith("Fin")}
        assert {c for name, c in found.items() if name.startswith("Tail")} == fin
        assert {c for name, c in found.items() if name.startswith("Main")}.isdisjoint(fin)


# --- review of PR #1647 -------------------------------------------------------------------------


def fin_on_tail_root(fin_y: float = 0.0) -> AirplaneGeometry:
    """A fin (root chord 0.12 m: tolerance 0.03 m) standing on the tail's root, ``fin_y`` beside it."""
    return airplane(
        wing("Tail", "horizontal_tail", TAIL),
        wing(
            "Fin",
            "vertical_tail",
            [(0.5, fin_y, 0.0, 0.12), (0.55, fin_y, 0.15, 0.06)],
            symmetric=False,
        ),
    )


def test_a_fin_a_tenth_of_a_millimetre_beside_the_centreline_is_still_joined() -> None:
    """The fin's root is 0.1 mm inside the tail's first strip (50 mm wide): 0.2 % of the strip,
    so it is joined to the tail's root station, and the offset is reported."""
    surfaces, (joint,) = joints(fin_on_tail_root(1e-4))
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] == found["Tail"] != found["Main"]
    assert (joint.first, joint.second) == ("Fin", "Tail")
    assert joint.on_station
    assert joint.joined
    assert math.isclose(joint.gap_m, 0.0, abs_tol=JOIN)
    assert math.isclose(joint.offset_m, 1e-4)


def test_a_fin_a_tenth_of_a_strip_beside_the_centreline_is_the_last_one_joined() -> None:
    """The tail's strips are 0.05 m wide: 5 mm is a tenth of one (``JOINT_OFFSET_STEPS``)."""
    _, (inside,) = joints(fin_on_tail_root(0.005))
    _, (outside,) = joints(fin_on_tail_root(0.0051))
    assert inside.joined
    assert math.isclose(inside.offset_m, 0.005)
    assert not outside.on_station
    assert not outside.joined
    assert (outside.first, outside.second) == ("Fin", "Tail")
    assert math.isclose(outside.offset_m, 0.0051)


def test_a_fin_beside_the_centreline_farther_than_the_tolerance_is_off_station() -> None:
    surfaces, (joint,) = joints(fin_on_tail_root(0.04))
    assert len({s.component for s in surfaces}) == 3
    assert (joint.first, joint.second) == ("Fin", "Tail")
    assert not joint.on_station
    assert not joint.joined


def test_an_off_station_joint_says_where_it_is_and_between_which_stations() -> None:
    """The tail's stations follow the wing's (every 0.05 m at 12 strips over 0.6 m)."""
    _, (joint,) = joints(fin_on_tail_root(0.04))
    assert joint.axis == 1
    assert math.isclose(joint.at_m, 0.04)
    assert joint.station_below_m is not None
    assert joint.station_above_m is not None
    assert same([joint.station_below_m, joint.station_above_m], [0.0, 0.05])


def test_a_winglet_whose_root_is_slightly_inboard_of_the_wing_tip_is_still_joined() -> None:
    plane = airplane(
        wing("Winglet", "winglet", [(0.04, 0.5995, 0.0, 0.1), (0.07, 0.62, 0.12, 0.05)])
    )
    surfaces, (joint,) = joints(plane)
    found = {s.name: s.component for s in surfaces}
    assert found["Winglet"] == found["Main"]
    assert (joint.first, joint.second) == ("Winglet", "Main")
    assert joint.joined
    assert joint.gap_m == 0.0
    assert math.isclose(joint.offset_m, 5e-4)  # 1 % of the wing's tip strip (0.05 m)


def test_a_winglet_a_third_of_a_strip_inboard_of_the_wing_tip_is_not_joined() -> None:
    """Measured on HANG_150 with the winglet a third of the tip strip inboard and joined:
    ``C_l,beta`` +31 %; the winglet's root leg then runs towards the tip strip's control point."""
    plane = airplane(wing("Winglet", "winglet", [(0.04, 0.583, 0.0, 0.1), (0.07, 0.6, 0.12, 0.05)]))
    surfaces, (joint,) = joints(plane)
    found = {s.name: s.component for s in surfaces}
    assert found["Winglet"] != found["Main"]
    assert not joint.on_station
    assert math.isclose(joint.offset_m, 0.017)


def test_a_gap_exactly_at_the_tolerance_is_still_a_joint() -> None:
    """Tip chord 0.1 m: the tolerance is 0.25 * 0.1 = 0.025 m."""
    surfaces, (joint,) = joints(with_winglet(gap=0.025))
    assert joint.joined
    assert len({s.component for s in surfaces}) == 1


def dorsal_fin() -> AirplaneGeometry:
    """A fin whose root chord reaches forward over the wing's trailing edge and that stands on the tail."""
    return airplane(
        wing("Tail", "horizontal_tail", TAIL),
        wing(
            "Fin",
            "vertical_tail",
            [(0.1, 0.0, 0.0, 0.52), (0.55, 0.0, 0.15, 0.06)],
            symmetric=False,
        ),
    )


def fin_on_the_wing_root_with_a_t_tail() -> AirplaneGeometry:
    return airplane(
        wing("Tail", "horizontal_tail", [(x, y, 0.15, c) for x, y, _, c in TAIL]),
        wing(
            "Fin", "vertical_tail", [(0.1, 0.0, 0.0, 0.1), (0.5, 0.0, 0.15, 0.1)], symmetric=False
        ),
    )


def test_the_wing_never_shares_a_component_with_the_tail_through_a_dorsal_fin() -> None:
    """Measured (HANG_150_CROSS with such a fin, C_n,beta): fin and tail 0.0642, all three 0.0644,
    wing and fin 0.0338, all separate 0.0360: the link to the wing is the one that costs nothing."""
    surfaces, found_joints = joints(dorsal_fin())
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] == found["Tail"] != found["Main"]
    by_pair = {frozenset((j.first, j.second)): j for j in found_joints}
    assert by_pair[frozenset(("Tail", "Fin"))].joined
    cut = by_pair[frozenset(("Main", "Fin"))]
    assert cut.on_station
    assert not cut.joined


def test_the_wing_never_shares_a_component_with_a_t_tail_through_the_fin_on_its_root() -> None:
    surfaces, found_joints = joints(fin_on_the_wing_root_with_a_t_tail())
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] == found["Tail"] != found["Main"]
    by_pair = {frozenset((j.first, j.second)): j for j in found_joints}
    assert by_pair[frozenset(("Tail", "Fin"))].joined
    assert not by_pair[frozenset(("Main", "Fin"))].joined


def test_a_t_tail_on_the_fin_tip_shares_the_fins_component() -> None:
    plane = airplane(
        wing("Tail", "horizontal_tail", [(x, y, 0.15, c) for x, y, _, c in TAIL]),
        wing(
            "Fin", "vertical_tail", [(0.5, 0.0, 0.0, 0.12), (0.5, 0.0, 0.15, 0.1)], symmetric=False
        ),
    )
    surfaces, (joint,) = joints(plane)
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] == found["Tail"] != found["Main"]
    assert joint.joined
    assert joint.gap_m == 0.0


def test_twin_fins_on_the_tail_tips_share_the_tails_component() -> None:
    plane = airplane(
        wing("Tail", "horizontal_tail", TAIL),
        wing("Fin", "vertical_tail", [(0.53, 0.2, -0.04, 0.05), (0.53, 0.2, 0.06, 0.05)]),
    )
    surfaces, (joint,) = joints(plane)
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] == found["Tail"] != found["Main"]
    assert (joint.first, joint.second) == ("Tail", "Fin")
    assert 0.0 in zs(next(s for s in surfaces if s.name == "Fin"))


def test_a_v_tail_makes_no_joint() -> None:
    plane = airplane(wing("V", "v_tail", [(0.5, 0.0, 0.0, 0.1), (0.53, 0.15, 0.1, 0.05)]))
    surfaces, found_joints = joints(plane)
    assert found_joints == ()
    assert len({s.component for s in surfaces}) == 2


def twin_fins_through_the_tail(fin_y: float = 0.12) -> AirplaneGeometry:
    """Fins from z = -0.05 to 0.05 m that run through the tail (z = 0) at mid-span."""
    return airplane(
        wing("Tail", "horizontal_tail", TAIL),
        wing("Fin", "vertical_tail", [(0.52, fin_y, -0.05, 0.05), (0.52, fin_y, 0.05, 0.05)]),
    )


def test_surfaces_that_cross_away_from_their_ends_are_reported_and_not_joined() -> None:
    surfaces, (joint,) = joints(twin_fins_through_the_tail())
    assert len({s.component for s in surfaces}) == 3
    assert joint.crossing
    assert not joint.joined
    assert {joint.first, joint.second} == {"Fin", "Tail"}


def test_an_unmirrored_surface_stored_at_negative_y_is_found_on_its_station() -> None:
    """A single strake on the left (y < 0) with a small fin standing on it at y = -0.2."""
    plane = airplane(
        wing(
            "Strake",
            "winglet",
            [(0.5, -0.1, 0.0, 0.1), (0.5, -0.3, 0.0, 0.1)],
            symmetric=False,
        ),
        wing(
            "Fin",
            "vertical_tail",
            [(0.5, -0.2, 0.0, 0.1), (0.5, -0.2, 0.1, 0.1)],
            symmetric=False,
        ),
    )
    surfaces, (joint,) = joints(plane)
    found = {s.name: s.component for s in surfaces}
    assert joint.on_station
    assert found["Fin"] == found["Strake"] != found["Main"]


def test_a_tail_just_above_the_fins_root_is_joined_to_the_fins_end_station() -> None:
    """The fin starts 0.5 mm below the tail: a station at the tail would leave a 0.5 mm strip.
    The tail is joined to the fin's end station instead, 1 % of the fin's strip away."""
    plane = airplane(
        wing("Tail", "horizontal_tail", TAIL),
        wing(
            "Fin",
            "vertical_tail",
            [(0.5, 0.0, -0.0005, 0.12), (0.55, 0.0, 0.15, 0.06)],
            symmetric=False,
        ),
    )
    surfaces, (joint,) = joints(plane)
    found = {s.name: s.component for s in surfaces}
    assert found["Fin"] == found["Tail"] != found["Main"]
    assert (joint.first, joint.second) == ("Tail", "Fin")
    assert joint.joined
    assert joint.gap_m == 0.0
    assert math.isclose(joint.offset_m, 0.0005)
    stations = zs(next(s for s in surfaces if s.name == "Fin"))
    assert same(stations, [-0.0005 + k * 0.1505 / 3 for k in range(4)])  # uniform, none at z = 0


def test_a_tail_farther_above_the_fins_root_makes_a_station_of_the_fin() -> None:
    """The fin starts 6 mm below the tail, 12 % of its strip (50.2 mm): the joint is a station."""
    plane = airplane(
        wing("Tail", "horizontal_tail", TAIL),
        wing(
            "Fin",
            "vertical_tail",
            [(0.5, 0.0, -0.006, 0.12), (0.55, 0.0, 0.15, 0.06)],
            symmetric=False,
        ),
    )
    surfaces, (joint,) = joints(plane)
    assert joint.joined
    assert joint.offset_m == 0.0
    assert zs(next(s for s in surfaces if s.name == "Fin"))[:2] == [-0.006, 0.0]


def test_the_refined_mesh_takes_the_grouping_of_the_declared_one() -> None:
    """A fin on the wing at y = 0.275 m: between two stations at 12 strips (0.05 m), on one at 24.
    The refinement check must compare one model on two meshes, not two models."""
    plane = fin_on_the_wing(0.275)
    declared, (joint,) = join_components(
        plane, mesh_surfaces(plane, 12, lambda _airfoil: 0), JOIN, JOINT_GAP_PER_CHORD
    )
    assert not joint.on_station
    fine = mesh_surfaces(plane, 24, lambda _airfoil: 0)
    alone, (other,) = join_components(plane, fine, JOIN, JOINT_GAP_PER_CHORD)
    assert other.on_station  # on its own the refined mesh would join them
    assert len({s.component for s in alone}) == 1
    refined = components_like(declared, fine)
    assert {s.name: s.component for s in refined} == {s.name: s.component for s in declared}
    assert [s.sections for s in refined] == [s.sections for s in fine]

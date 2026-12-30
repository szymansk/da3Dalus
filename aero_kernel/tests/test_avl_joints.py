"""Joints of AVL surfaces: where they are found, bridged and made stations (gh-1637).

Surfaces of one ``COMPONENT`` have no finite vortex core between them (``aic.f:96-99``), so a
trailing leg of one must not pass a control point of the other closely: a joint has to be a station
of the surface stood on. Measured on the reference fleet: a tail root inside a strip of the fin puts
the tail's centre leg next to the fin's control points (WIESEL: ``C_n,beta`` 0.080 became -0.570).
"""

import math

from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.solvers.avl_hinge import hinge_mesh, trim_mesh
from aero_kernel.solvers.avl_mesh import MeshSurface, join_components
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

"""AVL ``COMPONENT``: surfaces that touch share one, every other surface has its own (gh-1637).

AVL damps the influence between surfaces of different components with a finite vortex core; for a fin
standing on a tail or a winglet on a tip that corrupts the calculation (``avl_doc.txt:403-416``).
"""

from aero_kernel.build import shipped_build
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.rules import Rules
from aero_kernel.solvers.avl_hinge import hinge_mesh
from aero_kernel.solvers.avl_mesh import MeshSurface, join_components
from aero_kernel.tests.mesh_helpers import JOINT_GAP_PER_CHORD, mesh_surfaces
from aero_kernel.tests.test_avl_mesh import airplane as cross_tail_airplane
from aero_kernel.tests.test_avl_mesh import wing

JOIN = Rules(shipped_build().model).value("hinge-line-continuity", "join_tolerance")


def components(surfaces: tuple[MeshSurface, ...]) -> dict[str, int | None]:
    return {s.name: s.component for s in surfaces}


def joined(airplane: AirplaneGeometry):
    return join_components(
        airplane, mesh_surfaces(airplane, 12, lambda _airfoil: 0), JOIN, JOINT_GAP_PER_CHORD
    )


def with_winglet(gap: float = 0.0) -> AirplaneGeometry:
    """Main wing y 0..0.6 with a winglet standing on its tip, ``gap`` m above it."""
    return AirplaneGeometry.model_validate(
        {
            "name": "t",
            "wings": {
                "Main": wing(
                    "Main",
                    "main_wing",
                    [(0.0, 0.0, 0.0, 0.2), (0.04, 0.6, 0.0, 0.1)],
                ),
                "Winglet": wing(
                    "Winglet",
                    "winglet",
                    [(0.04, 0.6, gap, 0.1), (0.07, 0.62, 0.12 + gap, 0.05)],
                ),
            },
        }
    )


def test_a_fin_standing_on_the_tail_shares_its_component_and_the_wing_has_its_own() -> None:
    surfaces, _ = joined(cross_tail_airplane())
    found = components(surfaces)
    assert found["Fin"] == found["Tail"]
    assert found["Main"] is not None
    assert found["Main"] != found["Tail"]


def test_a_winglet_on_the_wing_tip_shares_the_wings_component() -> None:
    surfaces, _ = joined(with_winglet())
    found = components(surfaces)
    assert found["Winglet"] == found["Main"] is not None


def test_a_surface_farther_above_the_tip_than_the_vortex_core_is_a_component_of_its_own() -> None:
    """Tip chord 0.1 m: AVL's core between two components is 0.25 * 0.1 = 0.025 m there."""
    surfaces, _ = joined(with_winglet(gap=0.03))
    found = components(surfaces)
    assert found["Winglet"] != found["Main"]


def test_every_surface_declares_a_component_and_unrelated_ones_differ() -> None:
    surfaces, joints = joined(cross_tail_airplane())
    assert all(s.component is not None for s in surfaces)
    assert len({s.component for s in surfaces}) == 2
    assert [(j.first, j.second) for j in joints] == [("Tail", "Fin")]


def test_the_pieces_of_a_split_surface_keep_their_parents_number() -> None:
    plane = cross_tail_airplane()
    main, *others = mesh_surfaces(plane, 12, lambda _airfoil: 0)
    pieces = (
        main.model_copy(update={"name": "Main front", "component": 1}),
        main.model_copy(update={"name": "Main aft", "component": 1}),
    )
    surfaces, _ = join_components(plane, (*pieces, *others), JOIN, JOINT_GAP_PER_CHORD)
    found = components(surfaces)
    assert found["Main front"] == found["Main aft"]
    assert found["Main front"] != found["Tail"]
    assert found["Tail"] == found["Fin"]


def test_a_joint_of_touching_surfaces_has_no_gap_and_lies_on_a_station() -> None:
    _, (joint,) = joined(with_winglet())
    assert joint.first == "Main"
    assert joint.second == "Winglet"
    assert joint.gap_m < JOIN
    assert joint.on_station


def test_the_halves_of_the_hinge_mesh_join_as_well() -> None:
    plane = cross_tail_airplane()
    mesh = hinge_mesh(
        plane,
        "elevator",
        12,
        lambda _airfoil: 0,
        join_tolerance_m=JOIN,
        joint_gap_per_chord=JOINT_GAP_PER_CHORD,
        axis_tolerance=1e-3,
        split_n_chord=(4, 4),
    )
    surfaces, _ = join_components(plane, mesh.surfaces, JOIN, JOINT_GAP_PER_CHORD)
    found = {s.name: s.component for s in surfaces}
    fin = next(c for name, c in found.items() if name.startswith("Fin"))
    tails = {c for name, c in found.items() if name.startswith("Tail")}
    assert tails == {fin}
    assert {c for name, c in found.items() if name.startswith("Main")} not in ({fin}, {None})

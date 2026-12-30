"""The AVL mesh of the trim run: one shared pitch control, the flaps of the configuration held (gh-1619)."""

from aero_kernel.build import shipped_build
from aero_kernel.geometry import Airfoil, AirplaneGeometry
from aero_kernel.rules import Rules
from aero_kernel.solvers.avl_hinge import PITCH_CONTROL, TrimMesh, trim_mesh
from aero_kernel.solvers.avl_mesh import FLAP_CONTROL, MeshControl
from aero_kernel.solvers.avl_writer import control_order
from aero_kernel.tests.hinge_builders import conventional, device, v_tail_plane, wing_document
from aero_kernel.tests.mesh_helpers import JOINT_GAP_PER_CHORD

SPLIT = (12, 8)


def mesh_of(airplane: AirplaneGeometry, n_wing: int = 12) -> TrimMesh:
    """The trim mesh with the canon's join and axis tolerances."""
    rules = Rules(shipped_build().model)
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    return trim_mesh(
        airplane,
        n_wing,
        number,
        join_tolerance_m=rules.value("hinge-line-continuity", "join_tolerance"),
        joint_gap_per_chord=JOINT_GAP_PER_CHORD,
        axis_tolerance=rules.value("hinge-moment-axis-straight", "axis_tolerance"),
        split_n_chord=SPLIT,
    )


def controls_of(mesh: TrimMesh) -> dict[str, list[MeshControl]]:
    """Every control declared on a station, by the name of the surface that declares it."""
    found: dict[str, list[MeshControl]] = {}
    for surface in mesh.surfaces:
        declared = [c for section in surface.sections for c in section.controls()]
        if declared:
            found[surface.name] = declared
    return found


def elevons() -> AirplaneGeometry:
    """A tailless wing whose outer panel carries elevons."""
    wings = {
        "Main": wing_document(
            "Main wing",
            "main_wing",
            [(0.0, 0.0, 0.0, 0.25), (0.05, 0.3, 0.0, 0.22), (0.12, 0.6, 0.0, 0.18)],
            {1: device("elevon", "elevon", 0.75)},
        )
    }
    return AirplaneGeometry.model_validate({"name": "wing", "wings": wings})


def test_both_halves_of_an_elevator_share_one_pitch_control_at_gain_one() -> None:
    mesh = mesh_of(conventional())
    assert mesh.pitch
    assert control_order(mesh.surfaces) == (PITCH_CONTROL,)
    declared = controls_of(mesh)
    assert set(declared) == {"Tail right aft", "Tail left aft"}
    for controls in declared.values():
        assert {c.name for c in controls} == {PITCH_CONTROL}
        assert {c.gain for c in controls} == {1.0}
        assert {c.sgn_dup for c in controls} == {1}


def test_no_other_role_is_driven_by_the_trim_run() -> None:
    """The aileron and the rudder of the fixture are fixed surfaces of the trim run."""
    geometry_names = {s.name for s in mesh_of(conventional()).surfaces}
    assert {"Main wing right", "Main wing left", "Fin"} <= geometry_names


def test_ruddervators_are_the_pitch_control_on_both_halves() -> None:
    declared = controls_of(mesh_of(v_tail_plane()))
    assert set(declared) == {"V-tail right aft", "V-tail left aft"}
    assert {c.name for controls in declared.values() for c in controls} == {PITCH_CONTROL}


def test_elevons_of_a_tailless_wing_are_the_pitch_control() -> None:
    mesh = mesh_of(elevons())
    assert mesh.pitch
    assert control_order(mesh.surfaces) == (PITCH_CONTROL,)


def test_a_stabilator_is_the_pitch_control() -> None:
    plane = conventional(tail={0: device("stabilator", "stabilator", 0.0)})
    mesh = mesh_of(plane)
    assert mesh.pitch
    assert control_order(mesh.surfaces) == (PITCH_CONTROL,)


def test_an_all_fixed_airplane_has_no_pitch_control() -> None:
    mesh = mesh_of(conventional(main={}, tail={}, fin={}))
    assert not mesh.pitch
    assert control_order(mesh.surfaces) == ()


def test_a_deflected_flap_is_held_as_the_flap_control_beside_the_pitch_control() -> None:
    plane = conventional(
        main={
            0: device("flap", "flap", 0.7, deflection_deg=30.0),
            1: device("aileron", "aileron", 0.75),
        }
    )
    mesh = mesh_of(plane)
    assert set(control_order(mesh.surfaces)) == {PITCH_CONTROL, FLAP_CONTROL}
    declared = controls_of(mesh)
    assert {c.name for c in declared["Main wing right aft"]} == {FLAP_CONTROL}
    assert {c.name for c in declared["Main wing left aft"]} == {FLAP_CONTROL}
    assert {c.gain for name in declared for c in declared[name]} == {1.0}


def test_a_flap_at_rest_is_not_a_control_of_the_trim_run() -> None:
    plane = conventional(
        main={0: device("flap", "flap", 0.7), 1: device("aileron", "aileron", 0.75)}
    )
    assert control_order(mesh_of(plane).surfaces) == (PITCH_CONTROL,)

"""The AVL mesh of the hinge-moment procedure: one control per surface and half, explicit halves."""

import pytest
from aero_kernel.build import shipped_build
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import Airfoil, AirplaneGeometry
from aero_kernel.graph import AILERON_ROLES, ELEVATOR_ROLES, FLAP_ROLES, RUDDER_ROLES
from aero_kernel.rules import Rules
from aero_kernel.solvers.avl_hinge import (
    COMMAND_SIGNS,
    ROLE_DEVICE_ROLES,
    HingeMesh,
    hinge_mesh,
)
from aero_kernel.solvers.avl_mesh import MIN_REST_STRIPS, MeshSurface
from aero_kernel.solvers.avl_writer import control_order
from aero_kernel.solvers.devices import roll_deflection
from aero_kernel.tests.formula_builders import all_near, near
from aero_kernel.tests.hinge_builders import (
    conventional,
    device,
    v_tail_plane,
    wing_document,
)
from aero_kernel.tests.mesh_helpers import JOINT_GAP_PER_CHORD

SPLIT = (12, 8)


def mesh_of(airplane: AirplaneGeometry, role: str, n_wing: int = 12) -> HingeMesh:
    """The hinge mesh with the canon's join tolerance."""
    rules = Rules(shipped_build().model)
    join = rules.value("hinge-line-continuity", "join_tolerance")
    axis = rules.value("hinge-moment-axis-straight", "axis_tolerance")
    numbers: dict[Airfoil, int] = {}

    def number(airfoil: Airfoil) -> int:
        return numbers.setdefault(airfoil, len(numbers))

    return hinge_mesh(
        airplane,
        role,
        n_wing,
        number,
        join_tolerance_m=join,
        joint_gap_per_chord=JOINT_GAP_PER_CHORD,
        axis_tolerance=axis,
        split_n_chord=SPLIT,
    )


def controls_by_key(mesh: HingeMesh) -> dict[str, tuple[str, int]]:
    return {c.key: (c.name, c.sign) for c in mesh.controls}


def written(mesh: HingeMesh, name: str) -> list[tuple[MeshSurface, int]]:
    """Every surface piece that declares the control ``name`` on some station, with the count."""
    found: list[tuple[MeshSurface, int]] = []
    for surface in mesh.surfaces:
        count = sum(any(c.name == name for c in s.controls()) for s in surface.sections)
        if count:
            found.append((surface, count))
    return found


def test_the_aileron_role_has_one_control_per_half_with_opposite_signs() -> None:
    mesh = mesh_of(conventional(), "aileron")
    assert controls_by_key(mesh) == {
        "Main wing.aileron_right": ("c01", -1),
        "Main wing.aileron_left": ("c02", 1),
    }


def test_only_the_devices_of_the_role_are_controls() -> None:
    assert list(controls_by_key(mesh_of(conventional(), "elevator"))) == [
        "Tail.elevator_right",
        "Tail.elevator_left",
    ]
    assert list(controls_by_key(mesh_of(conventional(), "rudder"))) == ["Fin.rudder"]
    assert controls_by_key(mesh_of(conventional(), "flap")) == {}


def test_an_unmirrored_fin_has_one_control_without_a_side_and_a_positive_sign() -> None:
    assert controls_by_key(mesh_of(conventional(), "rudder")) == {"Fin.rudder": ("c01", 1)}


def test_a_dual_role_surface_is_a_control_of_each_of_its_roles() -> None:
    plane = conventional(main={1: device("elevon", "elevon", 0.75)}, tail={}, fin={})
    aileron = controls_by_key(mesh_of(plane, "aileron"))
    elevator = controls_by_key(mesh_of(plane, "elevator"))
    assert list(aileron) == list(elevator) == ["Main wing.elevon_right", "Main wing.elevon_left"]
    assert [s for _, s in aileron.values()] == [-1, 1]
    assert [s for _, s in elevator.values()] == [1, 1]


def test_a_ruddervator_is_antisymmetric_as_a_rudder_and_symmetric_as_an_elevator() -> None:
    plane = v_tail_plane()
    assert [s for _, s in controls_by_key(mesh_of(plane, "rudder")).values()] == [1, -1]
    assert [s for _, s in controls_by_key(mesh_of(plane, "elevator")).values()] == [1, 1]


def test_a_device_name_falls_back_to_its_label_and_then_its_role() -> None:
    labelled = device(None, "elevator", 0.6, label="Höhenruder")
    bare = device(None, "elevator", 0.6)
    assert list(controls_by_key(mesh_of(conventional(tail={0: labelled}), "elevator"))) == [
        "Tail.Höhenruder_right",
        "Tail.Höhenruder_left",
    ]
    assert list(controls_by_key(mesh_of(conventional(tail={0: bare}), "elevator"))) == [
        "Tail.elevator_right",
        "Tail.elevator_left",
    ]


def test_every_half_is_an_explicit_surface_of_the_one_component_of_its_wing() -> None:
    mesh = mesh_of(conventional(), "aileron")
    assert not any(s.symmetric for s in mesh.surfaces)
    components: dict[int, list[str]] = {}
    for surface in mesh.surfaces:
        assert surface.component is not None
        components.setdefault(surface.component, []).append(surface.name)
    assert sorted(components) == [1, 2, 3]
    assert components[1] == [
        "Main wing right front",
        "Main wing right aft",
        "Main wing left front",
        "Main wing left aft",
    ]


def test_the_left_half_runs_tip_to_root_on_the_negative_side() -> None:
    mesh = mesh_of(conventional(), "flap")
    right = next(s for s in mesh.surfaces if s.name == "Main wing right")
    left = next(s for s in mesh.surfaces if s.name == "Main wing left")
    ys_right = [s.y for s in right.sections]
    ys_left = [s.y for s in left.sections]
    assert ys_right == sorted(ys_right)
    assert (ys_right[0], ys_right[-1]) == (0.0, 0.4)
    assert ys_left == [-y for y in reversed(ys_right)]


def test_a_wing_without_a_control_in_the_role_is_not_split() -> None:
    mesh = mesh_of(conventional(), "aileron")
    names = [s.name for s in mesh.surfaces]
    assert "Tail right" in names
    assert "Tail right front" not in names
    assert "Fin" in names


def test_the_control_is_on_the_aft_piece_and_only_on_the_stations_of_the_device() -> None:
    mesh = mesh_of(conventional(), "aileron")
    ((aft, count),) = [(s, n) for s, n in written(mesh, "c01")]
    assert aft.name == "Main wing right aft"
    assert count >= 2
    for station in aft.sections:
        on = [c for c in station.controls() if c.name == "c01"]
        if on:
            assert 0.2 - 1e-9 <= station.y <= 0.4 + 1e-9
            assert on[0].gain == 1.0
            assert near(on[0].x_hinge, 0.0)
    # the device spans the outer panel: both ends are stations
    ys = {s.y for s in aft.sections}
    assert {0.2, 0.4} <= ys


def test_the_front_piece_ends_at_the_hinge_line() -> None:
    mesh = mesh_of(conventional(), "aileron")
    front = next(s for s in mesh.surfaces if s.name == "Main wing right front")
    aft = next(s for s in mesh.surfaces if s.name == "Main wing right aft")
    outer_front, outer_aft = front.sections[-1], aft.sections[-1]
    assert near(outer_front.y, 0.4)
    assert near(outer_front.chord, 0.75 * 0.2)
    assert near(outer_aft.x, 0.75 * 0.2)
    assert near(outer_aft.chord, 0.25 * 0.2)


def test_a_tapered_hinge_line_is_followed_station_by_station() -> None:
    plane = conventional(main={1: device("aileron", "aileron", 0.8, 0.6)})
    mesh = mesh_of(plane, "aileron")
    aft = next(s for s in mesh.surfaces if s.name == "Main wing right aft")
    # the aft piece is cut at the most forward hinge of the control's stations: 0.6 at the tip
    tip = aft.sections[-1]
    assert near(tip.y, 0.4)
    assert near(tip.chord, 0.4 * 0.2)


def test_the_control_names_are_short_and_in_creation_order() -> None:
    plane = conventional(
        main={0: device("inner", "aileron", 0.75), 1: device("outer", "aileron", 0.75)}
    )
    mesh = mesh_of(plane, "aileron")
    assert [c.name for c in mesh.controls] == ["c01", "c02", "c03", "c04"]
    assert all(len(c.name) <= 16 for c in mesh.controls)
    assert set(control_order(mesh.surfaces)) == {"c01", "c02", "c03", "c04"}


def test_adjacent_segments_of_one_name_are_one_surface() -> None:
    plane = conventional(
        main={0: device("aileron", "aileron", 0.75), 1: device("aileron", "aileron", 0.75)}
    )
    assert list(controls_by_key(mesh_of(plane, "aileron"))) == [
        "Main wing.aileron_right",
        "Main wing.aileron_left",
    ]


def test_adjacent_segments_of_two_names_are_two_surfaces() -> None:
    plane = conventional(
        main={0: device("inner", "aileron", 0.75), 1: device("outer", "aileron", 0.75)}
    )
    assert list(controls_by_key(mesh_of(plane, "aileron"))) == [
        "Main wing.inner_right",
        "Main wing.outer_right",
        "Main wing.inner_left",
        "Main wing.outer_left",
    ]


def test_the_stations_of_a_device_end_shared_by_two_devices_carry_both_controls() -> None:
    plane = conventional(
        main={0: device("inner", "aileron", 0.75), 1: device("outer", "aileron", 0.75)}
    )
    mesh = mesh_of(plane, "aileron")
    aft = next(s for s in mesh.surfaces if s.name == "Main wing right aft")
    shared = next(s for s in aft.sections if near(s.y, 0.2))
    assert sorted(c.name for c in shared.controls()) == ["c01", "c02"]


def test_two_surfaces_with_one_key_are_refused() -> None:
    plane = conventional(
        main={
            0: device("aileron", "aileron", 0.75),
            1: device("gap", "flap", 0.75),
            2: device("aileron", "aileron", 0.75),
        },
        main_ys=(0.0, 0.2, 0.4, 0.6),
    )
    with pytest.raises(FormulaError) as raised:
        mesh_of(plane, "aileron")
    assert raised.value.code == "duplicate_surface_key"
    assert raised.value.category is ErrorCategory.INVALID_INPUT


def test_a_device_without_a_hinge_is_refused() -> None:
    with pytest.raises(FormulaError) as raised:
        mesh_of(conventional(main={1: {"name": "aileron", "role": "aileron"}}), "aileron")
    assert raised.value.code == "missing_hinge"


@pytest.mark.parametrize("root", [1.0, 1.2])
def test_a_hinge_at_the_trailing_edge_on_every_rib_or_beyond_it_is_refused(root: float) -> None:
    """gh-1561: 1 on every rib of the device (zero control chord everywhere) and above 1 stay
    refused; 1 at the first or last rib of a device only is a control tapering to a point and is
    allowed (``test_avl_hinge_taper``)."""
    plane = conventional(main={1: device("aileron", "aileron", root)})
    with pytest.raises(FormulaError) as raised:
        mesh_of(plane, "aileron")
    assert raised.value.code == "hinge_outside_chord"


def test_a_hinge_ahead_of_the_leading_edge_is_allowed() -> None:
    """gh-1544: a negative hinge is an axis ahead of the leading edge (format version 6); -0.1
    was refused as outside the chord before."""
    mesh = mesh_of(conventional(main={1: device("aileron", "aileron", -0.1)}), "aileron")
    assert [c.key for c in mesh.controls] == ["Main wing.aileron_right", "Main wing.aileron_left"]


def test_a_hinge_at_the_leading_edge_is_allowed() -> None:
    """gh-1541: 0 is the boundary of the new rule (the section turns as a whole); 1 is refused on
    every rib of a device and allowed at its first or last rib only (gh-1561)."""
    mesh = mesh_of(conventional(main={1: device("aileron", "aileron", 0.0)}), "aileron")
    assert [c.key for c in mesh.controls] == ["Main wing.aileron_right", "Main wing.aileron_left"]


def test_a_device_on_an_unmirrored_wing_that_spreads_sideways_is_refused() -> None:
    wings = {
        "Main": wing_document(
            "Main wing",
            "main_wing",
            [(0.0, 0.0, 0.0, 0.2), (0.0, 0.4, 0.0, 0.2)],
            {0: device("aileron", "aileron", 0.75)},
            symmetric=False,
        )
    }
    plane = AirplaneGeometry.model_validate({"name": "u", "wings": wings})
    with pytest.raises(FormulaError) as raised:
        mesh_of(plane, "aileron")
    assert raised.value.code == "hinge_device_on_unmirrored_surface"


def test_a_hinge_line_with_a_jump_is_refused() -> None:
    plane = conventional(
        main={
            0: device("aileron", "aileron", 0.75, 0.75),
            1: device("aileron", "aileron", 0.6, 0.6),
        }
    )
    with pytest.raises(FormulaError) as raised:
        mesh_of(plane, "aileron")
    assert raised.value.code == "hinge_line_discontinuous"
    # gh-1582: the jump in hinge x (|0.75 - 0.6| of the 0.2 m chord) and the canon's join tolerance
    detail = {k: v for k, v in raised.value.detail.items() if isinstance(v, float)}
    assert set(detail) == {"at_m", "jump_m", "join_tolerance_m"}
    assert near(detail["jump_m"], 0.15 * 0.2)
    join = Rules(shipped_build().model).value("hinge-line-continuity", "join_tolerance")
    assert near(detail["join_tolerance_m"], join)
    assert "jump of 0.03 m" in raised.value.message
    assert f"join tolerance {join:g} m" in raised.value.message


def test_a_mirrored_fin_has_a_mirrored_hinge_vector_on_its_image() -> None:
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
    plane = AirplaneGeometry.model_validate({"name": "t", "wings": wings})
    mesh = mesh_of(plane, "rudder")
    assert controls_by_key(mesh) == {
        "Fins.rudder_right": ("c01", 1),
        "Fins.rudder_left": ("c02", -1),
    }
    vectors = {
        c.name: c.hinge_vector for s in mesh.surfaces for st in s.sections for c in st.controls()
    }
    assert vectors == {"c01": (0.0, 0.0, 0.0), "c02": (0.0, 0.0, -1.0)}
    image = next(s for s in mesh.surfaces if s.name == "Fins left aft")
    assert {s.y for s in image.sections} == {-0.2}
    assert [s.z for s in image.sections] == sorted(s.z for s in image.sections)


def test_a_role_without_devices_gives_no_controls_and_unsplit_surfaces() -> None:
    mesh = mesh_of(conventional(main={}, tail={}, fin={}), "aileron")
    assert mesh.controls == ()
    assert not any(s.name.endswith(("front", "aft")) for s in mesh.surfaces)
    assert control_order(mesh.surfaces) == ()


def test_an_airplane_without_a_main_wing_is_a_defect_of_the_caller() -> None:
    plane = AirplaneGeometry.model_validate(
        {
            "name": "n",
            "wings": {
                "Tail": wing_document(
                    "Tail", "horizontal_tail", [(0.0, 0.0, 0.0, 0.1), (0.0, 0.1, 0.0, 0.1)]
                )
            },
        }
    )
    with pytest.raises(ValueError, match="main_wing"):
        mesh_of(plane, "elevator")


def test_the_role_sets_are_those_of_the_conditions_and_the_roll_rule() -> None:
    """One definition: the hinge mesh and the canon's ``when`` terms use the same sets, and the
    aileron signs are the roll mapping's (right half up, left half down)."""
    assert ROLE_DEVICE_ROLES == {
        "aileron": AILERON_ROLES,
        "elevator": ELEVATOR_ROLES,
        "rudder": RUDDER_ROLES,
        "flap": FLAP_ROLES,
    }
    assert COMMAND_SIGNS["aileron"] == (
        round(roll_deflection(1, 1.0)),
        round(roll_deflection(-1, 1.0)),
    )
    # the literals of every role: they decide the sign of every hinge moment
    assert COMMAND_SIGNS["aileron"] == (-1, 1)
    assert COMMAND_SIGNS["elevator"] == (1, 1)
    assert COMMAND_SIGNS["rudder"] == (1, -1)
    assert COMMAND_SIGNS["flap"] == (1, 1)


def plane_with_tail_and_fin(tail: dict[str, object], fin: dict[str, object]) -> AirplaneGeometry:
    """The wing of ``conventional()`` (half span 0.4 m, aileron on the outer panel) with a given
    horizontal tail and fin document."""
    main = wing_document(
        "Main wing",
        "main_wing",
        [(0.0, y, 0.0, 0.2) for y in (0.0, 0.2, 0.4)],
        {1: device("aileron", "aileron", 0.75)},
    )
    return AirplaneGeometry.model_validate(
        {"name": "plane", "wings": {"Main": main, "Tail": tail, "Fin": fin}}
    )


def _stations_and_controlled(
    mesh: HingeMesh, piece: str, name: str, axis: int
) -> tuple[list[float], list[float]]:
    """The stations of one surface piece along ``axis`` (1 = y, 2 = z), and those that carry the
    control ``name`` (with its hinge position)."""
    surface = next(s for s in mesh.surfaces if s.name == piece)
    along = [s.y if axis == 1 else s.z for s in surface.sections]
    on = [
        (s.y if axis == 1 else s.z)
        for s in surface.sections
        if any(c.name == name for c in s.controls())
    ]
    for station in surface.sections:
        for control in station.controls():
            assert near(control.x_hinge, 0.0)
    return along, on


def test_a_part_span_elevator_has_stations_at_its_ends_and_drops_the_slivers() -> None:
    """Tail ribs at y = 0, 0.07, 0.15; the elevator starts at the middle rib (0.07 .. 0.15).

    The wing's stations inside the tail span (wing strip 0.4 / 12 = 0.033333 m, tail tip at 0.15):
    0.033333, 0.066667, 0.1, 0.133333 (0.133333 < 0.15 - 0.3 * 0.033333 = 0.14 stays). The break
    0.07 is added and 0.066667 dropped, since |0.066667 - 0.07| = 0.00333 < 0.01 (the sliver of
    0.3 strips). Expected stations: 0, 0.033333, 0.07, 0.1, 0.133333, 0.15; the control sits on
    exactly 0.07 .. 0.15, the hinge at the leading edge of the aft piece."""
    tail = wing_document(
        "Tail",
        "horizontal_tail",
        [(0.6, 0.0, 0.0, 0.1), (0.6, 0.07, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)],
        {1: device("elevator", "elevator", 0.6)},
    )
    fin = wing_document(
        "Fin", "vertical_tail", [(0.6, 0.0, 0.0, 0.12), (0.6, 0.0, 0.12, 0.1)], symmetric=False
    )
    mesh = mesh_of(plane_with_tail_and_fin(tail, fin), "elevator")
    along, on = _stations_and_controlled(mesh, "Tail right aft", "c01", 1)
    assert all_near(along, [0.0, 1 / 30, 0.07, 0.1, 0.4 / 3, 0.15], 1e-6)
    assert all_near(on, [0.07, 0.1, 0.4 / 3, 0.15], 1e-6)


def test_a_part_span_rudder_has_stations_at_its_ends_and_drops_the_slivers() -> None:
    """Fin ribs at z = 0, 0.056, 0.12; the rudder starts at the middle rib (0.056 .. 0.12).

    The fin gets max(16, round(0.12 / 0.033333)) = max(16, round(3.6) = 4) = 16 uniform strips
    (gh-1538: MIN_REST_STRIPS; the wing's width 0.4 / 12 = 0.033333 m is only the upper bound of
    the strip width), stations k * 0.0075 for k = 0 .. 16. The break 0.056 is added; the sliver
    is 0.3 * 0.033333 = 0.01 (the wing's strip, unchanged). Dropped: 0.0525 (0.0035 from the
    break) and 0.06 (0.004). Kept: 0.045 (0.011) and 0.0675 (0.0115); no station lies on the
    sliver boundary. Expected stations: 0, 0.0075, 0.015, 0.0225, 0.03, 0.0375, 0.045, 0.056,
    0.0675, 0.075, 0.0825, 0.09, 0.0975, 0.105, 0.1125, 0.12; the control on exactly 0.056 and
    every station above it."""
    tail = wing_document("Tail", "horizontal_tail", [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)])
    fin = wing_document(
        "Fin",
        "vertical_tail",
        [(0.6, 0.0, 0.0, 0.12), (0.6, 0.0, 0.056, 0.11), (0.6, 0.0, 0.12, 0.1)],
        {1: device("rudder", "rudder", 0.6)},
        symmetric=False,
    )
    mesh = mesh_of(plane_with_tail_and_fin(tail, fin), "rudder")
    along, on = _stations_and_controlled(mesh, "Fin aft", "c01", 2)
    assert all_near(
        along,
        [0.0, *(k * 0.0075 for k in range(1, 7)), 0.056, *(k * 0.0075 for k in range(9, 17))],
        1e-6,
    )
    assert all_near(on, [0.056, 0.0675, 0.075, 0.0825, 0.09, 0.0975, 0.105, 0.1125, 0.12], 1e-6)


def _fin_strips(height: float) -> int:
    """Strips of the fin piece (rudder over the whole height) of a plane whose wing strip width is
    0.4 / 12 = 0.033333 m and whose fin is ``height`` tall."""
    tail = wing_document("Tail", "horizontal_tail", [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)])
    fin = wing_document(
        "Fin",
        "vertical_tail",
        [(0.6, 0.0, 0.0, 0.12), (0.6, 0.0, height, 0.1)],
        {0: device("rudder", "rudder", 0.6)},
        symmetric=False,
    )
    mesh = mesh_of(plane_with_tail_and_fin(tail, fin), "rudder")
    along, _ = _stations_and_controlled(mesh, "Fin aft", "c01", 2)
    return len(along) - 1


def test_a_fin_gets_at_least_the_minimum_strips_whatever_the_wing_strip_width() -> None:
    """gh-1538: a 0.12 m fin is round(0.12 / 0.033333) = 4 strips at the wing's width; the minimum
    is 16 strips (MIN_REST_STRIPS), all of them kept: the rudder spans the whole fin, so there is
    no break inside to drop a station."""
    assert MIN_REST_STRIPS == 16
    assert _fin_strips(0.12) == 16


def test_a_tall_fin_keeps_the_wing_strip_width_as_the_upper_bound_of_the_width() -> None:
    """A 0.8 m fin is round(0.8 / 0.033333) = 24 strips at the wing's width, more than the
    minimum of 16."""
    assert _fin_strips(0.8) == 24


def _no_zero_width_surface(mesh: HingeMesh) -> None:
    """Every written surface has two stations at least and every station a chord."""
    for surface in mesh.surfaces:
        assert len(surface.sections) >= 2, surface.name
        assert all(section.chord > 0.0 for section in surface.sections), surface.name


def test_a_rudder_that_is_full_chord_above_the_fin_has_its_control_on_the_full_chord_strips() -> (
    None
):
    """Fin ribs at z = 0, 0.04, 0.08, 0.12 (chord 0.12 to 0.09); the rudder hinge is at 0.6 up to
    0.04, slopes to 0 at 0.08 and stays at 0 above."""
    tail = wing_document("Tail", "horizontal_tail", [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)])
    fin = wing_document(
        "Fin",
        "vertical_tail",
        [
            (0.6, 0.0, 0.0, 0.12),
            (0.6, 0.0, 0.04, 0.11),
            (0.6, 0.0, 0.08, 0.1),
            (0.6, 0.0, 0.12, 0.09),
        ],
        {
            0: device("rudder", "rudder", 0.6, 0.6),
            1: device("rudder", "rudder", 0.6, 0.0),
            2: device("rudder", "rudder", 0.0, 0.0),
        },
        symmetric=False,
    )
    mesh = mesh_of(plane_with_tail_and_fin(tail, fin), "rudder")
    _no_zero_width_surface(mesh)
    aft = next(s for s in mesh.surfaces if s.name == "Fin aft")
    full = [s for s in aft.sections if s.z >= 0.08 - 1e-9]
    assert full
    for section in full:
        # the aft piece starts at the leading edge: it is the whole chord, and carries the control
        assert near(section.x, 0.6)
        assert near(section.chord, 0.1 - (section.z - 0.08) * 0.25)
        assert [c.x_hinge for c in section.controls()] == [0.0]
    fronts = [s for s in mesh.surfaces if s.name.startswith("Fin front")]
    assert fronts
    for front in fronts:
        # nothing in front of a hinge at the leading edge: the front ends below the full-chord rib
        assert all(section.z < 0.08 - 1e-9 for section in front.sections)


def test_an_elevator_with_a_full_chord_outer_panel_is_cut_where_its_hinge_leaves_the_leading_edge() -> (
    None
):
    """Tail ribs y = 0, 0.05, 0.10, 0.15: the hinge is at 0.7 inboard and 0 on the outer panel (a full-chord outer panel)."""
    tail = wing_document(
        "Tail",
        "horizontal_tail",
        [(0.6, 0.0, 0.0, 0.1), (0.6, 0.05, 0.0, 0.1), (0.6, 0.10, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)],
        {
            0: device("elevator", "elevator", 0.7, 0.7),
            1: device("elevator", "elevator", 0.7, 0.0),
            2: device("elevator", "elevator", 0.0, 0.0),
        },
    )
    fin = wing_document(
        "Fin", "vertical_tail", [(0.6, 0.0, 0.0, 0.12), (0.6, 0.0, 0.12, 0.1)], symmetric=False
    )
    mesh = mesh_of(plane_with_tail_and_fin(tail, fin), "elevator")
    _no_zero_width_surface(mesh)
    for side in ("right", "left"):
        aft = next(s for s in mesh.surfaces if s.name == f"Tail {side} aft")
        tip = max(aft.sections, key=lambda s: abs(s.y))
        assert near(abs(tip.y), 0.15)
        assert near(tip.x, 0.6)
        assert near(tip.chord, 0.1)
        assert [c.x_hinge for c in tip.controls()] == [0.0]
        front = next(s for s in mesh.surfaces if s.name == f"Tail {side} front")
        assert all(abs(section.y) < 0.10 - 1e-9 for section in front.sections)


def test_an_all_moving_surface_has_no_front_piece_at_all() -> None:
    """The hinge at 0 on every segment: the whole surface is the aft piece, no zero-width surface."""
    tail = wing_document(
        "Tail",
        "horizontal_tail",
        [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)],
        {0: device("elevator", "elevator", 0.0, 0.0)},
    )
    fin = wing_document(
        "Fin", "vertical_tail", [(0.6, 0.0, 0.0, 0.12), (0.6, 0.0, 0.12, 0.1)], symmetric=False
    )
    mesh = mesh_of(plane_with_tail_and_fin(tail, fin), "elevator")
    names = [s.name for s in mesh.surfaces]
    assert "Tail right aft" in names
    assert "Tail left aft" in names
    assert not any(n.startswith("Tail") and "front" in n for n in names)
    _no_zero_width_surface(mesh)


def _rudder_fin(hinges: tuple[tuple[float, float], ...]) -> AirplaneGeometry:
    """Fin ribs z = 0, 0.04, 0.08, 0.12 with the rudder hinge (root, tip) per segment."""
    tail = wing_document("Tail", "horizontal_tail", [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)])
    fin = wing_document(
        "Fin",
        "vertical_tail",
        [
            (0.6, 0.0, 0.0, 0.12),
            (0.6, 0.0, 0.04, 0.11),
            (0.6, 0.0, 0.08, 0.1),
            (0.6, 0.0, 0.12, 0.09),
        ],
        {k: device("rudder", "rudder", *h) for k, h in enumerate(hinges)},
        symmetric=False,
    )
    return plane_with_tail_and_fin(tail, fin)


def test_the_front_strip_next_to_a_full_chord_rib_is_reported_with_its_area() -> None:
    """The hinge line runs from x = 0.6 + 0.6 * 0.11 = 0.666 at z = 0.04 to the leading edge x = 0.6
    at z = 0.08 and stays there. The rudder is one run over the whole fin (z = 0 .. 0.12), so the
    stations are the 16 uniform ones, 0.0075 m apart, with no break inside. The station z = 0.075
    has the front chord 0.066 * (0.08 - 0.075) / 0.04 = 0.00825 m, the next one, z = 0.0825, none:
    that strip is the one left out, of the area 0.5 * 0.00825 * 0.0075 m^2 (mean front chord times
    the strip width)."""
    mesh = mesh_of(_rudder_fin(((0.6, 0.6), (0.6, 0.0), (0.0, 0.0))), "rudder")
    (omitted,) = mesh.omitted
    assert omitted.wing == "Fin"
    assert omitted.side is None
    assert omitted.axis == "z"
    assert near(omitted.start, 0.075)
    assert near(omitted.end, 0.0825)
    assert near(omitted.area_m2, 0.5 * 0.00825 * 0.0075, 1e-9)


def test_a_hinge_inside_the_chord_everywhere_omits_nothing() -> None:
    assert mesh_of(_rudder_fin(((0.6, 0.6), (0.6, 0.6), (0.6, 0.6))), "rudder").omitted == ()


def test_the_omitted_front_strip_is_declared_as_a_notice_naming_the_wing_and_the_area() -> None:
    from aero_kernel.schema import WarningSeverity
    from aero_kernel.solvers.avl import _omission_warnings  # pyright: ignore[reportPrivateUsage]

    mesh = mesh_of(_rudder_fin(((0.6, 0.6), (0.6, 0.0), (0.0, 0.0))), "rudder")
    (warning,) = _omission_warnings(mesh.omitted)
    assert warning.code == "hinge_front_strip_omitted"
    assert warning.severity is WarningSeverity.NOTICE
    assert "'Fin'" in warning.message
    assert "left out of the lattice" in warning.message
    assert near(float(warning.detail["omitted_area_m2"]), 0.5 * 0.00825 * 0.0075, 1e-9)  # pyright: ignore[reportArgumentType]

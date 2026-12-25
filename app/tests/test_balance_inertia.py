"""The total inertia of the ``balance`` query (gh-1587), checked against a hand calculation.

Reference aircraft (kg, m; x aft, y right, z up). Two assemblies with an own tensor about their own
centre, two installations as point masses, off the symmetry plane:

    wing   0.4 kg at (0.30,  0.00,  0.02)  ixx .010 iyy .004 izz .012  ixz .0005
    body   0.6 kg at (0.40,  0.00,  0.00)  ixx .002 iyy .030 izz .031  ixy .0001
    motor  0.1 kg at (0.00,  0.05,  0.01)  point mass
    batt   0.2 kg at (0.20, -0.02, -0.01)  point mass

    m = 1.3 kg; CG = (0.4 / 1.3, 0.001 / 1.3, 0.007 / 1.3) = (0.307692, 0.000769, 0.005385).

With r = position - CG, each mass adds Ixx = m (ry^2 + rz^2), Iyy = m (rx^2 + rz^2),
Izz = m (rx^2 + ry^2), Ixy = -m rx ry, Ixz = -m rx rz, Iyz = -m ry rz; the assemblies add their own
six values on top. Summed (done once by hand, see the numbers below):

    Ixx 0.01248154  Iyy 0.05107538  Izz 0.06025231
    Ixy 0.00120769  Ixz 0.00065385  Iyz -0.00008462
"""

from __future__ import annotations

import pytest

from app.services import balance_service as bal
from app.tests.test_balance_service import document, evaluate, installation, structure

WING_TENSOR = {"ixx": 0.010, "iyy": 0.004, "izz": 0.012, "ixy": 0.0, "ixz": 0.0005, "iyz": 0.0}
BODY_TENSOR = {"ixx": 0.002, "iyy": 0.030, "izz": 0.031, "ixy": 0.0001, "ixz": 0.0, "iyz": 0.0}
HAND = {
    "ixx": 0.012481538461538462,
    "iyy": 0.05107538461538462,
    "izz": 0.0602523076923077,
    "ixy": 0.0012076923076923078,
    "ixz": 0.000653846153846154,
    "iyz": -8.461538461538461e-05,
}
SIX = ("ixx", "iyy", "izz", "ixy", "ixz", "iyz")


def _placed(name: str, kind: str, mass: float, position: list[float]) -> dict:
    entry = installation(name, kind, mass, 0.0)
    entry["position_m"] = position
    return entry


def _own(entry: dict, tensor: dict) -> dict:
    return {**entry, "inertia_kg_m2": dict(tensor)}


def reference_document() -> dict:
    wing = structure("main_wing", 0.4, 0.30)
    wing["cg_m"] = [0.30, 0.0, 0.02]
    body = structure("body", 0.6, 0.40)
    return {
        "name": "inertia-ref",
        "wings": {"main_wing": {}},
        "fuselages": {"body": {}},
        "installations": [
            _placed("motor", "motor", 0.1, [0.0, 0.05, 0.01]),
            _placed("battery", "battery", 0.2, [0.2, -0.02, -0.01]),
        ],
        "structure_mass": [_own(wing, WING_TENSOR), _own(body, BODY_TENSOR)],
    }


def values(inertia) -> dict:
    return {name: getattr(inertia, name) for name in SIX}


def test_the_total_inertia_equals_the_hand_calculation():
    result = evaluate(reference_document())
    assert result.total_mass_kg == pytest.approx(1.3)
    assert result.cg_m == pytest.approx([0.4 / 1.3, 0.001 / 1.3, 0.007 / 1.3])
    inertia = result.inertia
    assert inertia is not None
    assert values(inertia) == pytest.approx(HAND, rel=1e-9, abs=1e-12)
    assert inertia.reference_cg_m == pytest.approx(result.cg_m)


def test_the_products_of_inertia_off_the_symmetry_plane_are_not_zero():
    inertia = evaluate(reference_document()).inertia
    assert inertia.ixy == pytest.approx(0.0012076923076923078, rel=1e-9)
    assert inertia.ixz == pytest.approx(0.000653846153846154, rel=1e-9)
    # the sign convention: Ixy = -sum m rx ry (+ own): the motor (rx < 0, ry > 0) adds +, the
    # battery (rx < 0, ry < 0) adds -
    motor = -0.1 * (0.0 - 0.4 / 1.3) * (0.05 - 0.001 / 1.3)
    battery = -0.2 * (0.2 - 0.4 / 1.3) * (-0.02 - 0.001 / 1.3)
    assert motor > 0.0 > battery


def test_the_same_numbers_from_first_principles_in_the_test():
    doc = reference_document()
    masses = [(0.1, (0.0, 0.05, 0.01)), (0.2, (0.2, -0.02, -0.01))]
    masses += [(0.4, (0.30, 0.0, 0.02)), (0.6, (0.40, 0.0, 0.0))]
    total = sum(m for m, _ in masses)
    cg = [sum(m * p[i] for m, p in masses) / total for i in range(3)]
    expected = dict.fromkeys(SIX, 0.0)
    for m, p in masses:
        dx, dy, dz = (p[i] - cg[i] for i in range(3))
        expected["ixx"] += m * (dy**2 + dz**2)
        expected["iyy"] += m * (dx**2 + dz**2)
        expected["izz"] += m * (dx**2 + dy**2)
        expected["ixy"] -= m * dx * dy
        expected["ixz"] -= m * dx * dz
        expected["iyz"] -= m * dy * dz
    for tensor in (WING_TENSOR, BODY_TENSOR):
        for name in SIX:
            expected[name] += tensor[name]
    assert values(evaluate(doc).inertia) == pytest.approx(expected, rel=1e-12, abs=1e-15)


def test_the_entries_without_an_own_tensor_are_listed_as_point_masses():
    inertia = evaluate(reference_document()).inertia
    assert inertia.point_mass_only == ["motor", "battery"]
    # the assemblies carry 1.0 of 1.3 kg
    assert inertia.own_tensor_mass_fraction == pytest.approx(1.0 / 1.3)


def test_an_assembly_without_a_tensor_enters_as_a_point_mass_and_is_listed():
    doc = reference_document()
    del doc["structure_mass"][1]["inertia_kg_m2"]
    inertia = evaluate(doc).inertia
    assert inertia.point_mass_only == ["motor", "battery", "body"]
    assert inertia.own_tensor_mass_fraction == pytest.approx(0.4 / 1.3)
    # the body's own six values (iyy .030, ixy .0001, ...) are no longer in the total
    assert inertia.iyy == pytest.approx(HAND["iyy"] - BODY_TENSOR["iyy"], rel=1e-9)
    assert inertia.ixy == pytest.approx(HAND["ixy"] - BODY_TENSOR["ixy"], rel=1e-9)


def test_a_device_entry_is_named_like_the_balance_names_it():
    doc = reference_document()
    doc["structure_mass"].append(structure("main_wing", 0.05, 0.35, device="aileron"))
    assert evaluate(doc).inertia.point_mass_only == ["motor", "battery", "main_wing.aileron"]


def test_a_symmetric_aircraft_has_no_xy_and_yz_products():
    doc = document()  # every mass on the centre line (y = 0)
    for entry in doc["structure_mass"]:
        entry["inertia_kg_m2"] = {
            "ixx": 0.004,
            "iyy": 0.02,
            "izz": 0.021,
            "ixy": 0.0,
            "ixz": 0.0001,
            "iyz": 0.0,
        }
    inertia = evaluate(doc).inertia
    assert inertia.ixy == pytest.approx(0.0, abs=1e-15)
    assert inertia.iyz == pytest.approx(0.0, abs=1e-15)
    assert inertia.ixz != pytest.approx(0.0, abs=1e-6)
    assert inertia.ixx > 0.0
    assert inertia.reference_cg_m == pytest.approx([0.322, 0.0, 0.001])


def test_a_document_without_tensors_gives_the_same_balance_and_a_point_mass_tensor():
    doc = document()
    result = evaluate(doc)
    assert result.total_mass_kg == pytest.approx(1.0)
    assert result.cg_m == pytest.approx([0.322, 0.0, 0.001])
    inertia = result.inertia
    assert inertia.own_tensor_mass_fraction == pytest.approx(0.0)
    assert inertia.point_mass_only == [m.name for m in result.masses]
    # by hand about the CG (0.322, 0, 0.001); y = 0 for all, so Ixy = Iyz = 0
    points = [
        (0.10, 0.0, 0.01),
        (0.20, 0.2, 0.0),
        (0.02, 0.5, 0.0),
        (0.30, 0.3, 0.0),
        (0.05, 1.0, 0.0),
        (0.33, 0.4, 0.0),
    ]
    ixx = sum(m * (z - 0.001) ** 2 for m, _x, z in points)
    iyy = sum(m * ((x - 0.322) ** 2 + (z - 0.001) ** 2) for m, x, z in points)
    izz = sum(m * (x - 0.322) ** 2 for m, x, _z in points)
    ixz = -sum(m * (x - 0.322) * (z - 0.001) for m, x, z in points)
    assert values(inertia) == pytest.approx(
        {"ixx": ixx, "iyy": iyy, "izz": izz, "ixy": 0.0, "ixz": ixz, "iyz": 0.0}, abs=1e-12
    )
    assert inertia.complete is result.complete is True


def test_no_mass_gives_no_tensor():
    result = evaluate({"name": "empty", "installations": [], "structure_mass": []})
    assert result.cg_m is None
    assert result.inertia is None
    assert result.complete is False


def test_an_incomplete_balance_still_gives_the_tensor_of_the_known_masses():
    doc = reference_document()
    doc["wings"]["tail"] = {}  # a wing with no structure_mass entry
    result = evaluate(doc)
    assert result.complete is False
    assert result.inertia.complete is False
    assert values(result.inertia) == pytest.approx(HAND, rel=1e-9, abs=1e-12)


def test_the_battery_stroke_does_not_change_what_the_tensor_is_about():
    # the reported CG is that of the present positions; the stroke only reports a hypothetical
    # CG at the stop. The tensor uses the positions the reported CG uses.
    doc = document(x_forward=0.33, x_aft=0.36)  # CG 0.322 is forward of the target
    plain = evaluate(doc)
    stroked = evaluate(doc, stroke=[0.0, 0.01], ballast_x=1.0)
    assert stroked.battery_shift.cg_at_stop_m is not None
    assert stroked.cg_m == pytest.approx(plain.cg_m)
    assert stroked.inertia == plain.inertia
    assert stroked.inertia.reference_cg_m == pytest.approx(stroked.cg_m)


def test_the_pure_function_shifts_the_reference_to_the_given_centre():
    point = bal.MassPoint("m", "installation", 2.0, (1.0, 0.0, 0.0))
    other = bal.MassPoint("n", "installation", 2.0, (-1.0, 0.0, 0.0))
    tensor = bal.inertia_about(bal.centre_of_gravity([point, other])[1], [point, other])
    # CG at the origin: Iyy = Izz = 2 * 2 * 1, Ixx = 0, all products 0
    assert (tensor.ixx, tensor.iyy, tensor.izz) == pytest.approx((0.0, 4.0, 4.0))
    assert (tensor.ixy, tensor.ixz, tensor.iyz) == pytest.approx((0.0, 0.0, 0.0))

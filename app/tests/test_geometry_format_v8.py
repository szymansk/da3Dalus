"""Geometry format version 8: the inertia tensor of an airframe assembly (gh-1587).

``structure_mass[].inertia_kg_m2`` is the optional tensor of an assembly about its own ``cg_m``,
axes parallel to the aeroplane frame. A tensor that cannot belong to a body is refused by
``put_geometry`` with the rule and the item named; nothing is repaired.
"""

from __future__ import annotations

import copy
from pathlib import Path

import jsonschema
import pytest
from sqlalchemy.orm import Session

from app import mcp_agent_server
from app.models.aeroplanemodel import AeroplaneModel
from app.services import agent_interface_service as svc
from app.services import create_wing_configuration, geometry_import_service
from app.services import structure_mass_document_service as sms
from app.tests.test_geometry_format_v7 import (
    _schema_errors,
    _with_entry,
    structure_mass,
    v7_document,
)
from app.tests.test_mcp_agent_put_geometry import (
    SCHEMA,
    _counts,
    _refusal,
    call,
    naca00xx,
    put,
    without_name,
    write_dat,
)

TENSOR = {"ixx": 0.010, "iyy": 0.004, "izz": 0.012, "ixy": 0.0, "ixz": 0.0005, "iyz": 0.0}
AILERON_TENSOR = {"ixx": 1e-5, "iyy": 2e-5, "izz": 2.5e-5, "ixy": 0.0, "ixz": 0.0, "iyz": 0.0}


@pytest.fixture
def airfoils_dir(client_and_db, tmp_path, monkeypatch) -> Path:
    """An airfoil directory of its own, as in test_mcp_agent_put_geometry."""
    directory = tmp_path / "components" / "airfoils"
    directory.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(geometry_import_service, "AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_AIRFOILS_DIR", directory)
    monkeypatch.setattr(create_wing_configuration, "_airfoil_map", None)
    write_dat(directory / "testfoil.dat", naca00xx(0.12))
    return directory


@pytest.fixture
def session(client_and_db) -> Session:
    _, factory_ = client_and_db
    with factory_() as db:
        yield db


@pytest.fixture
def factory(client_and_db, monkeypatch):
    _, factory_ = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory_)
    return factory_


def v8_document(session: Session, name: str = "v8") -> dict:
    """The version 7 rich plane with a tensor on the wing and on its aileron."""
    document = v7_document(session, name)
    document["structure_mass"][0]["inertia_kg_m2"] = dict(TENSOR)
    document["structure_mass"][1]["inertia_kg_m2"] = dict(AILERON_TENSOR)
    return document


def with_tensor(session: Session, tensor: dict, index: int = 0) -> dict:
    document = v7_document(session, "bad")
    document["structure_mass"][index]["inertia_kg_m2"] = tensor
    return document


# --- the schema ----------------------------------------------------------------------------------


def test_format_version_is_8():
    assert SCHEMA["x-format-version"] == 8
    svc.format_version.cache_clear()
    assert svc.format_version() == 8


def test_a_version_8_document_validates(airfoils_dir, factory, session):
    jsonschema.validate(v8_document(session), SCHEMA)


def test_every_version_7_document_stays_valid(airfoils_dir, factory, session):
    jsonschema.validate(v7_document(session), SCHEMA)


def test_the_schema_refuses_an_unknown_or_non_numeric_tensor_member():
    assert _schema_errors(_with_entry(inertia_kg_m2={**TENSOR, "iww": 1.0}))
    assert _schema_errors(_with_entry(inertia_kg_m2={**TENSOR, "ixx": "big"}))
    assert _schema_errors(_with_entry(inertia_kg_m2=[0.1] * 6))


def test_a_tensor_without_mass_is_refused_by_the_schema():
    document = _with_entry(inertia_kg_m2=dict(TENSOR))
    del document["structure_mass"][0]["mass_kg"]
    assert any("'mass_kg' is a required property" in e for e in _schema_errors(document))


def test_a_tensor_without_cg_is_refused_by_the_schema():
    document = _with_entry(inertia_kg_m2=dict(TENSOR))
    del document["structure_mass"][0]["cg_m"]
    assert any("'cg_m' is a required property" in e for e in _schema_errors(document))


# --- put_geometry: the rules, each with the item and the rule named -------------------------------


def test_a_tensor_with_a_missing_value_is_refused_naming_the_item(airfoils_dir, factory, session):
    tensor = {k: v for k, v in TENSOR.items() if k != "iyz"}
    document = with_tensor(session, tensor)
    before = _counts(session, airfoils_dir)
    message = _refusal(document)
    assert "[inertia_incomplete] structure_mass[0].inertia_kg_m2" in message
    assert "main_wing" in message
    assert "all six values" in message
    assert "iyz" in message
    assert _counts(session, airfoils_dir) == before


def test_a_negative_diagonal_value_is_refused_naming_the_item(airfoils_dir, factory, session):
    message = _refusal(with_tensor(session, {**TENSOR, "iyy": -0.001}, index=1))
    assert "[inertia_negative_diagonal] structure_mass[1].inertia_kg_m2" in message
    assert "main_wing / aileron" in message
    assert "iyy" in message
    assert message.count("\n- ") == 1


def test_a_violated_triangle_inequality_is_refused_naming_the_rule(airfoils_dir, factory, session):
    tensor = {"ixx": 0.001, "iyy": 0.001, "izz": 0.010, "ixy": 0.0, "ixz": 0.0, "iyz": 0.0}
    message = _refusal(with_tensor(session, tensor, index=2))
    assert "[inertia_triangle_inequality] structure_mass[2].inertia_kg_m2" in message
    assert "horizontal_tail" in message
    assert "ixx + iyy >= izz" in message


def test_every_cyclic_triangle_inequality_is_checked(airfoils_dir, factory, session):
    for tensor, rule in (
        ({"ixx": 0.010, "iyy": 0.001, "izz": 0.001}, "iyy + izz >= ixx"),
        ({"ixx": 0.001, "iyy": 0.010, "izz": 0.001}, "ixx + izz >= iyy"),
    ):
        full = {**tensor, "ixy": 0.0, "ixz": 0.0, "iyz": 0.0}
        assert rule in _refusal(with_tensor(session, full))


def test_a_tensor_that_is_not_positive_semidefinite_is_refused(airfoils_dir, factory, session):
    # the diagonal satisfies the triangle inequalities; the product of inertia is too large:
    # eigenvalues of [[.01, .02], [.02, .01]] are .03 and -.01
    tensor = {"ixx": 0.01, "iyy": 0.01, "izz": 0.01, "ixy": 0.02, "ixz": 0.0, "iyz": 0.0}
    message = _refusal(with_tensor(session, tensor, index=3))
    assert "[inertia_not_positive_semidefinite] structure_mass[3].inertia_kg_m2" in message
    assert "Rumpf" in message
    assert "positive semidefinite" in message
    assert message.count("\n- ") == 1


def test_the_rules_are_listed_together_for_several_items(airfoils_dir, factory, session):
    document = with_tensor(session, {**TENSOR, "ixx": -1.0})
    document["structure_mass"][2]["inertia_kg_m2"] = {"ixx": 0.001}
    message = _refusal(document)
    assert "structure_mass[0]" in message
    assert "structure_mass[2]" in message
    assert message.count("\n- ") == 2


def test_a_tensor_of_a_slender_rod_and_a_point_mass_are_valid(airfoils_dir, factory, session):
    rod = {"ixx": 0.0, "iyy": 0.001, "izz": 0.001, "ixy": 0.0, "ixz": 0.0, "iyz": 0.0}
    assert put(with_tensor(session, rod), "rod")["aircraft_id"]
    zero = dict.fromkeys(TENSOR, 0.0)
    assert put(with_tensor(session, zero), "point")["aircraft_id"]


# --- the tolerance -------------------------------------------------------------------------------


def _violations_of(tensor: dict) -> list[str]:
    document = {"structure_mass": [{"attached_to": "w", "inertia_kg_m2": tensor}]}
    return [v.code for v in sms.violations(document) if v.code.startswith("inertia")]


def test_the_tolerance_is_relative_to_the_largest_diagonal_value():
    assert sms.INERTIA_REL_TOLERANCE == pytest.approx(1e-6)
    scale = 12.0
    # an exporter rounding to about six digits can miss the equality by ~1e-6 of the scale
    rounded = {"ixx": 6.0, "iyy": 6.0 - 0.5e-6 * scale, "izz": scale}
    full = {**rounded, "ixy": 0.0, "ixz": 0.0, "iyz": 0.0}
    assert _violations_of(full) == []
    unrounded = {"ixx": 6.0, "iyy": 6.0 - 1e-4 * scale, "izz": scale, "ixy": 0, "ixz": 0, "iyz": 0}
    assert _violations_of(unrounded) == ["inertia_triangle_inequality"]


def test_a_semidefinite_miss_within_the_tolerance_passes():
    # a rank-1 tensor of a point mass off the centre line: ixx = iyy = 1, ixy = -1 (eigenvalue 0)
    exact = {"ixx": 1.0, "iyy": 1.0, "izz": 2.0, "ixy": -1.0, "ixz": 0.0, "iyz": 0.0}
    assert _violations_of(exact) == []
    rounded = {**exact, "ixy": -1.0 - 0.5e-6}
    assert _violations_of(rounded) == []
    assert _violations_of({**exact, "ixy": -1.0 - 1e-4}) == ["inertia_not_positive_semidefinite"]


def test_non_object_tensors_and_non_numbers_are_left_to_the_schema():
    assert _violations_of(5) == []  # type: ignore[arg-type]
    assert _violations_of({"ixx": "a", "iyy": 1, "izz": 1, "ixy": 0, "ixz": 0, "iyz": 0}) == []
    assert _violations_of({"ixx": True, "iyy": 1, "izz": 1, "ixy": 0, "ixz": 0, "iyz": 0}) == []


# --- storage, get_geometry and the round trip ----------------------------------------------------


def test_the_tensor_is_stored_as_given(airfoils_dir, factory, session):
    call("put_geometry", {"document": v8_document(session)})
    session.expire_all()
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v8").one()
    assert plane.structure_mass[0]["inertia_kg_m2"] == TENSOR
    assert plane.structure_mass[1]["inertia_kg_m2"] == AILERON_TENSOR
    assert "inertia_kg_m2" not in plane.structure_mass[2]


def test_get_geometry_gives_the_tensor_back_unchanged(airfoils_dir, factory, session):
    document = v8_document(session)
    created = call("put_geometry", {"document": document})
    out = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert out["format_version"] == 8
    jsonschema.validate(out["geometry"], SCHEMA)
    assert out["geometry"]["structure_mass"][0]["inertia_kg_m2"] == TENSOR
    assert without_name(out["geometry"]) == without_name(document)


def test_a_document_without_the_member_reads_back_without_it(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v7_document(session)})
    out = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    assert out["format_version"] == 8
    assert out["geometry"]["structure_mass"] == structure_mass()
    assert all("inertia_kg_m2" not in e for e in out["geometry"]["structure_mass"])


def test_round_trip_and_hash_of_a_version_8_aircraft(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v8_document(session)})
    original = call("get_geometry", {"aircraft_id": created["aircraft_id"]})
    copied = put(original["geometry"], "copy")
    again = call("get_geometry", {"aircraft_id": copied["aircraft_id"]})
    assert without_name(again["geometry"]) == without_name(original["geometry"])
    renamed = {**again["geometry"], "name": original["geometry"]["name"]}
    assert svc._state(renamed).geometry_sha256 == original["state"]["geometry_sha256"]


def test_the_state_hash_covers_the_tensor(airfoils_dir, factory, session):
    created = call("put_geometry", {"document": v8_document(session)})
    args = {"aircraft_id": created["aircraft_id"]}
    before = call("get_geometry", args)["state"]["geometry_sha256"]
    plane = session.query(AeroplaneModel).filter(AeroplaneModel.name == "v8").one()
    changed = copy.deepcopy(plane.structure_mass)
    changed[0]["inertia_kg_m2"]["ixx"] = 0.011
    plane.structure_mass = changed
    session.commit()
    assert call("get_geometry", args)["state"]["geometry_sha256"] != before


# --- the guide -----------------------------------------------------------------------------------


def test_the_guide_describes_version_8_and_the_tensor():
    text = svc.FORMAT_GUIDE.read_text(encoding="utf-8")
    assert "**Format version 8**" in text
    assert "every version 7" in text
    assert "inertia_kg_m2" in text
    for code in (
        "inertia_incomplete",
        "inertia_negative_diagonal",
        "inertia_triangle_inequality",
        "inertia_not_positive_semidefinite",
    ):
        assert code in text
    assert "I_xy = −∫ x·y dm" in text
    assert "INERTIA_REL_TOLERANCE" in text
    assert "`structure_mass[].inertia_kg_m2`" in text  # the units table

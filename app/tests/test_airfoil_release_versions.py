"""gh-1583 slice 4: a version holds only closed airfoils; replacing an airfoil in work does not
leave stale data behind."""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest

from app.core.exceptions import ConflictError
from app.models.aeroplanemodel import AeroplaneModel, WingModel, WingXSecModel
from app.models.airfoil import AirfoilModel
from app.models.airfoil_low_re import AirfoilGeometryModel, AirfoilLowRePolarModel
from app.models.analysismodels import OperatingPointModel
from app.models.avl_geometry_file import AvlGeometryFileModel
from app.schemas.spar_insert import SparInsertRequest
from app.schemas.spar_plan import MomentSample
from app.services import aeroplane_service, airfoil_service, spar_insert_service
from app.services import aeroplane_version_service as vs
from app.tests.test_spar_insert_endpoint import (
    _aeroplane,
    _patch_service,
    _run,
    _single_segment_plan,
    _wing,
)

CONTOUR = [[1.0, 0.0], [0.5, 0.06], [0.0, 0.0], [0.5, -0.03], [1.0, 0.0]]
OTHER = [[x, y * 2.0] for x, y in CONTOUR]


def _plane(factory, airfoils, *, closed=(), name="Versioned"):
    """An aeroplane whose wing has one cross-section per name in ``airfoils``.

    Names in ``closed`` get a closed row, other names get a row in work, names starting with
    ``gone`` get no row at all.
    """
    with factory() as db:
        for airfoil in airfoils:
            if airfoil.startswith("gone"):
                continue
            airfoil_service.create_airfoil(
                db, airfoil, CONTOUR, closed=airfoil in closed, overwrite=False
            )
        plane = aeroplane_service.create_aeroplane(db, name)
        db.commit()
        db.refresh(plane)
        wing = WingModel(name="w", symmetric=True, aeroplane_id=plane.id, surface_type="main_wing")
        db.add(wing)
        db.flush()
        for index, airfoil in enumerate(airfoils):
            db.add(
                WingXSecModel(
                    wing_id=wing.id,
                    xyz_le=[0.0, 0.1 * index, 0.0],
                    chord=0.2,
                    twist=0.0,
                    airfoil=airfoil,
                    sort_index=index,
                )
            )
        db.commit()
        return plane.id


def _nodes(factory):
    with factory() as db:
        return db.query(AeroplaneModel).count()


# --- the two lists ---------------------------------------------------------------------------


def test_airfoils_blocking_a_version_lists_in_work_and_missing_separately(client_and_db):
    _client, factory = client_and_db
    plane_id = _plane(factory, ["w1", "c1", "gone1", "w2"], closed=("c1",))
    with factory() as db:
        plane = db.get(AeroplaneModel, plane_id)
        in_work, missing = airfoil_service.airfoils_blocking_a_version(db, plane)
    assert in_work == ["w1", "w2"]
    assert missing == ["gone1"]


# --- snapshot --------------------------------------------------------------------------------


def test_snapshot_is_refused_while_an_airfoil_is_in_work_and_writes_nothing(client_and_db):
    _client, factory = client_and_db
    plane_id = _plane(factory, ["w1", "c1", "w2"], closed=("c1",))
    before = _nodes(factory)
    with factory() as db:
        with pytest.raises(ConflictError) as raised:
            vs.snapshot(db, plane_id, "v1")
    assert raised.value.message == (
        "No version can be created: airfoil(s) w1, w2 of this aircraft are in work. "
        "Close them first."
    )
    assert _nodes(factory) == before


def test_snapshot_is_refused_for_an_airfoil_missing_from_the_table(client_and_db):
    _client, factory = client_and_db
    plane_id = _plane(factory, ["c1", "gone1"], closed=("c1",))
    with factory() as db:
        with pytest.raises(ConflictError) as raised:
            vs.snapshot(db, plane_id, "v1")
    assert raised.value.message == (
        "No version can be created: airfoil(s) gone1 of this aircraft are not in the airfoil table."
    )


def test_snapshot_allowed_when_all_airfoils_are_closed(client_and_db):
    _client, factory = client_and_db
    plane_id = _plane(factory, ["c1", "c2"], closed=("c1", "c2"))
    with factory() as db:
        node = vs.snapshot(db, plane_id, "v1")
        assert node.version_label == "v1"


def test_snapshot_works_after_closing_the_airfoil(client_and_db):
    _client, factory = client_and_db
    plane_id = _plane(factory, ["w1"])
    with factory() as db:
        with pytest.raises(ConflictError):
            vs.snapshot(db, plane_id, "v1")
        airfoil_service.close_airfoil(db, "w1")
        assert vs.snapshot(db, plane_id, "v1").version_label == "v1"


def test_snapshot_endpoint_answers_409_with_the_message(client_and_db):
    client, factory = client_and_db
    plane_id = _plane(factory, ["w1"])
    response = client.post(f"/aeroplanes/{plane_id}/snapshot", json={"label": "x"})
    assert response.status_code == 409
    assert "airfoil(s) w1 of this aircraft are in work. Close them first." in response.text


# --- spar auto-snapshot ----------------------------------------------------------------------


def test_spar_commit_is_refused_like_a_version_and_inserts_nothing(client_and_db):
    _client, factory = client_and_db
    plane_id = _plane(factory, ["w1"])
    aeroplane = _aeroplane([_wing(segment_lengths_mm=(500.0,))], node_id=plane_id)
    request = SparInsertRequest(
        material_id=7,
        moments=[
            MomentSample(y_span=0.0, bending_moment_Nm=100.0),
            MomentSample(y_span=1.0, bending_moment_Nm=0.0),
        ],
        dry_run=False,
    )
    with factory() as db, patch.object(spar_insert_service, "_persist_spares") as persist:
        with pytest.raises(ConflictError, match="airfoil.s. w1 of this aircraft are in work"):
            _run(
                _patch_service(aeroplane, _single_segment_plan()),
                lambda: spar_insert_service.insert_spar_plan(
                    db=db, aeroplane_uuid=uuid.uuid4(), request=request
                ),
            )
    persist.assert_not_called()


# --- replacing an airfoil in work ------------------------------------------------------------


def _derived_rows(db, name):
    db.add(
        AirfoilGeometryModel(
            airfoil_name=name,
            max_thickness_pct=1.0,
            max_camber_pct=1.0,
            camber_at_te=0.0,
            family="symmetric",
        )
    )
    db.add(AirfoilLowRePolarModel(airfoil_name=name, reynolds=1e5, ld_max=10.0))


def test_overwrite_deletes_the_derived_rows_and_marks_the_users_dirty(client_and_db):
    _client, factory = client_and_db
    plane_id = _plane(factory, ["w1"])
    with factory() as db:
        _derived_rows(db, "w1")
        db.add(
            OperatingPointModel(
                name="op",
                description="",
                aircraft_id=plane_id,
                velocity=20.0,
                alpha=0.0,
                beta=0.0,
                p=0.0,
                q=0.0,
                r=0.0,
                xyz_ref=[0, 0, 0],
                altitude=0.0,
                status="TRIMMED",
            )
        )
        db.add(AvlGeometryFileModel(aeroplane_id=plane_id, content="x", is_dirty=False))
        db.commit()
    with factory() as db, patch("app.core.events.event_bus.publish") as publish:
        airfoil_service.create_airfoil(db, "w1", OTHER, closed=False, overwrite=True)
        db.commit()
    with factory() as db:
        assert db.query(AirfoilGeometryModel).count() == 0
        assert db.query(AirfoilLowRePolarModel).count() == 0
        assert db.query(OperatingPointModel).one().status == "DIRTY"
        assert db.query(AvlGeometryFileModel).one().is_dirty is True
        assert db.query(AirfoilModel).one().coordinates == OTHER
    events = [call.args[0] for call in publish.call_args_list]
    assert [(e.aeroplane_id, e.source_model) for e in events] == [(plane_id, "AirfoilModel")]


def test_the_same_contour_again_touches_no_dependent_data(client_and_db):
    _client, factory = client_and_db
    _plane(factory, ["w1"])
    with factory() as db:
        _derived_rows(db, "w1")
        db.commit()
    with factory() as db:
        airfoil_service.create_airfoil(db, "w1", CONTOUR, closed=False, overwrite=True)
        db.commit()
    with factory() as db:
        assert db.query(AirfoilGeometryModel).count() == 1


def test_the_upload_helper_schedules_the_low_re_recompute_after_an_overwrite(client_and_db):
    from app.api.v2.endpoints import airfoils

    _client, factory = client_and_db
    _plane(factory, ["w1"])
    dat = "\n".join(["w1"] + [f"{x!r} {y!r}" for x, y in OTHER]).encode()
    with factory() as db, patch.object(airfoils, "schedule_airfoil_low_re") as schedule:
        airfoils._save_airfoil_dat(db, "w1.dat", dat, overwrite=True, closed=False)
        schedule.assert_called_once_with(["w1"])
    with factory() as db, patch.object(airfoils, "schedule_airfoil_low_re") as schedule:
        airfoils._save_airfoil_dat(db, "w1.dat", dat, overwrite=True, closed=False)
        schedule.assert_not_called()

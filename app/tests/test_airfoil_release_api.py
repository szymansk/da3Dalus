"""gh-1583 slice 4: release states in the airfoil API and MCP tools; no storage details leak.

Airfoils are table rows with a ``release_state`` (in work / closed) and a ``content_hash``. No
airfoil response carries a path, a file name or a file size (ADR 0019).
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import urlparse

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import mcp_server
from app.api.v2.endpoints import airfoils
from app.db.session import get_db
from app.main import create_app
from app.models.airfoil import AirfoilModel
from app.services import airfoil_service

MH32 = [
    [1.0, 0.0],
    [0.75, 0.03],
    [0.5, 0.06],
    [0.25, 0.07],
    [0.0, 0.0],
    [0.25, -0.01],
    [0.5, -0.009],
    [0.75, -0.004],
    [1.0, 0.0],
]
OTHER = [[x, y * 2.0] for x, y in MH32]
FORBIDDEN_KEYS = {"relative_path", "file_name", "source_file", "size_bytes"}
SERVER_PATH = re.compile(r"components/airfoils|(^|[^A-Za-z])tmp/|^/(Users|home|var|private|opt)/")


def _dat(coords, name="x") -> bytes:
    return ("\n".join([name] + [f"{x!r} {y!r}" for x, y in coords]) + "\n").encode()


@pytest.fixture
def client(fresh_airfoil_table):
    app = create_app()

    def _db():
        with fresh_airfoil_table() as session:
            yield session
            session.commit()

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def table(fresh_airfoil_table):
    return fresh_airfoil_table


def _row(factory, name):
    with factory() as db:
        return db.query(AirfoilModel).filter(AirfoilModel.name == name).one_or_none()


def _walk(node, where="body"):
    """Yield (location, key_or_None, value) for every key and scalar of a JSON body."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield where, key, None
            yield from _walk(value, f"{where}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, f"{where}[{index}]")
    else:
        yield where, None, node


def assert_no_server_details(body):
    for where, key, value in _walk(body):
        assert key not in FORBIDDEN_KEYS, f"{where}: forbidden key {key}"
        if key is not None:
            assert SERVER_PATH.search(key) is None, f"{where}: path-like key {key}"
        if isinstance(value, str):
            text = urlparse(value).path if value.startswith("http") else value
            assert SERVER_PATH.search(text) is None, f"{where}: path-like value {value}"


def _fake_neuralfoil(*_args, **_kwargs):
    alpha = np.array([0.0, 4.0])
    return alpha, [
        {
            "reynolds_number": 100000.0,
            "cl": np.array([0.2, 0.8]),
            "cd": np.array([0.02, 0.03]),
            "cm": np.array([-0.05, -0.03]),
            "cl_over_cd": np.array([10.0, 26.0]),
            "analysis_confidence": np.array([0.9, 0.9]),
            "cl_max": 0.8,
            "alpha_at_cl_max_deg": 4.0,
            "cd_min": 0.02,
            "alpha_at_cd_min_deg": 0.0,
        }
    ]


# --- response shapes -----------------------------------------------------------------------


def test_no_airfoil_response_leaks_a_path_a_file_name_or_a_size(client, table, monkeypatch):
    monkeypatch.setattr(airfoils, "_run_neuralfoil_analysis", _fake_neuralfoil)
    with table() as db:
        airfoil_service.create_airfoil(db, "work1", MH32, closed=False)
        airfoil_service.create_airfoil(db, "shut1", OTHER, closed=True)
        db.commit()
    bodies = [
        client.get("/airfoils").json(),
        client.get("/airfoils/db").json(),
        client.get("/airfoils/db/work1").json(),
        client.get("/airfoils/work1/known").json(),
        client.get("/airfoils/nothere/known").json(),
        client.post(
            "/airfoils/datfile", files={"file": ("fresh.dat", _dat(MH32), "text/plain")}
        ).json(),
        client.post("/airfoils/work1/close").json(),
        client.get("/airfoils/shut1/datfile").json(),
        client.get("/airfoils/shut1/coordinates").json(),
        client.get("/airfoils/shut1/geometry-stats").json(),
        client.post("/airfoils/shut1/neuralfoil/analysis", json={"reynolds_numbers": [1e5]}).json(),
        client.post(
            "/airfoils/shut1/neuralfoil/analysis/diagrams", json={"reynolds_numbers": [1e5]}
        ).json(),
    ]
    for body in bodies:
        assert_no_server_details(body)


def test_the_walker_catches_a_leak():
    with pytest.raises(AssertionError):
        assert_no_server_details({"a": {"relative_path": None}})
    with pytest.raises(AssertionError):
        assert_no_server_details({"a": ["./components/airfoils/x.dat"]})
    with pytest.raises(AssertionError):
        assert_no_server_details({"url": "http://h/tmp/x"})


def test_list_has_name_hash_and_release_state_of_every_row(client, table):
    with table() as db:
        airfoil_service.create_airfoil(db, "work1", MH32, closed=False)
        airfoil_service.create_airfoil(db, "shut1", OTHER, closed=True)
        db.commit()
    body = client.get("/airfoils").json()
    assert body["count"] == 2
    entries = {e["airfoil_name"]: e for e in body["airfoils"]}
    assert set(entries["work1"]) == {"airfoil_name", "content_hash", "release_state"}
    assert entries["work1"]["release_state"] == "in_work"
    assert entries["shut1"]["release_state"] == "closed"
    assert entries["shut1"]["content_hash"] == airfoil_service.content_hash(OTHER)


def test_known_reports_hash_and_state_or_nothing(client, table):
    with table() as db:
        airfoil_service.create_airfoil(db, "work1", MH32, closed=False)
        db.commit()
    known = client.get("/airfoils/work1/known").json()
    unknown = client.get("/airfoils/nothere/known").json()
    assert known == {
        "airfoil_name": "work1",
        "known": True,
        "content_hash": airfoil_service.content_hash(MH32),
        "release_state": "in_work",
    }
    assert unknown == {
        "airfoil_name": "nothere",
        "known": False,
        "content_hash": None,
        "release_state": None,
    }


def test_known_accepts_a_name_with_a_dat_suffix_in_any_case(client, table):
    with table() as db:
        airfoil_service.create_airfoil(db, "MH32", MH32, closed=True)
        db.commit()
    body = client.get("/airfoils/mh32.dat/known").json()
    assert (body["known"], body["airfoil_name"]) == (True, "MH32")


def test_db_endpoints_carry_hash_and_state_and_no_source_file(client, table):
    with table() as db:
        airfoil_service.create_airfoil(db, "work1", MH32, closed=False, source="work1.dat")
        db.commit()
    summary = client.get("/airfoils/db").json()[0]
    detail = client.get("/airfoils/db/work1").json()
    assert summary["release_state"] == "in_work"
    assert summary["content_hash"] == airfoil_service.content_hash(MH32)
    assert detail["release_state"] == "in_work"
    assert detail["content_hash"] == summary["content_hash"]
    assert "source_file" not in detail


def test_reads_come_from_the_row_and_keep_their_shapes(client, table):
    with table() as db:
        airfoil_service.create_airfoil(db, "shut1", MH32, closed=True)
        db.commit()
    coordinates = client.get("/airfoils/shut1/coordinates").json()
    stats = client.get("/airfoils/shut1/geometry-stats").json()
    assert set(coordinates) == {
        "x",
        "y",
        "upper_x",
        "upper_y",
        "lower_x",
        "lower_y",
        "camber_x",
        "camber_y",
    }
    assert coordinates["x"][0] == 1.0
    assert set(stats) == {
        "airfoil_name",
        "max_thickness_pct",
        "max_thickness_x",
        "max_camber_pct",
        "max_camber_x",
    }
    assert client.get("/airfoils/nothere/coordinates").status_code == 404


def test_datfile_returns_a_download_url_rendered_from_the_row(client, table):
    with table() as db:
        airfoil_service.create_airfoil(db, "shut1", MH32, closed=True)
        db.commit()
    response = client.get("/airfoils/shut1/datfile")
    body = response.json()
    assert response.status_code == 200
    assert set(body) == {"airfoil_name", "url", "mime_type"}
    assert "/static/airfoils/downloads/" in body["url"]
    assert client.get("/airfoils/nothere/datfile").status_code == 404


def test_neuralfoil_analysis_keeps_its_shape_without_a_file_name(client, table, monkeypatch):
    monkeypatch.setattr(airfoils, "_run_neuralfoil_analysis", _fake_neuralfoil)
    with table() as db:
        airfoil_service.create_airfoil(db, "shut1", MH32, closed=True)
        db.commit()
    body = client.post(
        "/airfoils/shut1/neuralfoil/analysis", json={"reynolds_numbers": [1e5]}
    ).json()
    assert set(body) == {"airfoil_name", "alpha_deg", "reynolds_results"}


def test_neuralfoil_runs_on_the_coordinates_of_the_row(client, table):
    with table() as db:
        airfoil_service.create_airfoil(db, "shut1", MH32, closed=True)
        db.commit()
    response = client.post(
        "/airfoils/shut1/neuralfoil/analysis",
        json={"reynolds_numbers": [100000], "alpha_start_deg": 0, "alpha_end_deg": 2},
    )
    assert response.status_code == 200
    assert len(response.json()["reynolds_results"][0]["cl"]) == 3


# --- upload ----------------------------------------------------------------------------------


def test_upload_creates_in_work_by_default_and_closed_on_request(client, table):
    default = client.post("/airfoils/datfile", files={"file": ("a1.dat", _dat(MH32), "text/plain")})
    closed = client.post(
        "/airfoils/datfile?closed=true", files={"file": ("a2.dat", _dat(OTHER), "text/plain")}
    )
    assert default.status_code == 201
    assert default.json() == {
        "airfoil_name": "a1",
        "content_hash": airfoil_service.content_hash(MH32),
        "release_state": "in_work",
        "overwritten": False,
    }
    assert closed.status_code == 201
    assert closed.json()["release_state"] == "closed"
    assert _row(table, "a2").closed_at is not None


def test_upload_of_the_same_contour_is_idempotent(client, table):
    first = client.post("/airfoils/datfile", files={"file": ("a1.dat", _dat(MH32), "text/plain")})
    again = client.post("/airfoils/datfile", files={"file": ("a1.dat", _dat(MH32), "text/plain")})
    assert again.status_code == 200
    assert again.json()["overwritten"] is False
    assert again.json()["content_hash"] == first.json()["content_hash"]


def test_upload_of_another_contour_for_a_closed_airfoil_is_refused_with_the_message(client, table):
    client.post("/airfoils/datfile?closed=true", files={"file": ("a1.dat", _dat(MH32), "t")})
    for query in ("", "?overwrite=true"):
        response = client.post(
            f"/airfoils/datfile{query}", files={"file": ("a1.dat", _dat(OTHER), "text/plain")}
        )
        assert response.status_code == 409
        assert "Airfoil 'a1' is closed for change and has other coordinates." in response.text
        assert "Store the changed contour under a new name." in response.text


def test_upload_of_another_contour_for_an_airfoil_in_work_needs_overwrite(client, table):
    client.post("/airfoils/datfile", files={"file": ("a1.dat", _dat(MH32), "text/plain")})
    refused = client.post("/airfoils/datfile", files={"file": ("a1.dat", _dat(OTHER), "t")})
    replaced = client.post(
        "/airfoils/datfile?overwrite=true", files={"file": ("a1.dat", _dat(OTHER), "t")}
    )
    assert refused.status_code == 409
    assert "Airfoil 'a1' exists in work with other coordinates." in refused.text
    assert "Pass overwrite to replace it." in refused.text
    assert replaced.status_code == 200
    assert replaced.json()["overwritten"] is True
    assert _row(table, "a1").coordinates == OTHER


# --- close -----------------------------------------------------------------------------------


def test_close_moves_an_airfoil_in_work_to_closed_and_is_idempotent(client, table):
    client.post("/airfoils/datfile", files={"file": ("a1.dat", _dat(MH32), "text/plain")})
    first = client.post("/airfoils/a1/close")
    second = client.post("/airfoils/A1/close")
    assert first.status_code == 200
    assert first.json() == {
        "airfoil_name": "a1",
        "content_hash": airfoil_service.content_hash(MH32),
        "release_state": "closed",
    }
    assert second.json() == first.json()
    assert _row(table, "a1").release_state == "closed"


def test_close_of_an_unknown_airfoil_is_404(client):
    assert client.post("/airfoils/nothere/close").status_code == 404


# --- MCP tools -------------------------------------------------------------------------------


@pytest.fixture
def mcp(table, monkeypatch):
    monkeypatch.setattr(mcp_server, "SessionLocal", table)

    def call(tool, **kwargs):
        return asyncio.run(tool(**kwargs))

    return call


def test_mcp_upload_known_and_close_round_trip(mcp, table):
    created = mcp(
        mcp_server.upload_airfoil_datfile_tool,
        file_name="m1.dat",
        dat_content=_dat(MH32).decode(),
    )
    known = mcp(mcp_server.is_airfoil_known_tool, airfoil_name="m1")
    closed = mcp(mcp_server.close_airfoil_tool, airfoil_name="m1")
    again = mcp(mcp_server.close_airfoil_tool, airfoil_name="m1")
    assert created["release_state"] == "in_work"
    assert set(created) == {"airfoil_name", "content_hash", "release_state", "overwritten"}
    assert known["release_state"] == "in_work"
    assert known["content_hash"] == created["content_hash"]
    assert closed["release_state"] == "closed"
    assert again == closed
    assert _row(table, "m1").release_state == "closed"


def test_mcp_upload_can_create_a_closed_airfoil(mcp):
    created = mcp(
        mcp_server.upload_airfoil_datfile_tool,
        file_name="m2.dat",
        dat_content=_dat(MH32).decode(),
        closed=True,
    )
    assert created["release_state"] == "closed"


def test_mcp_close_of_an_unknown_airfoil_raises_http_404(mcp):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as raised:
        mcp(mcp_server.close_airfoil_tool, airfoil_name="nothere")
    assert raised.value.status_code == 404

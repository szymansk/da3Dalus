import pytest
import numpy as np
from pathlib import Path
from urllib.parse import urlparse
from fastapi.testclient import TestClient

from app.api.v2.endpoints import airfoils
from app.core.exceptions import ConflictError
from app.models.airfoil import AirfoilModel
from app.services import airfoil_service
from app.main import create_app


MH32_CONTOUR = [[0.0, 0.0], [0.5, 0.05], [1.0, 0.0], [0.5, -0.02]]


def _store(factory, name, closed=True):
    with factory() as db:
        airfoil_service.create_airfoil(db, name, MH32_CONTOUR, closed=closed)
        db.commit()


def test_is_airfoil_known_returns_true_when_the_row_exists(fresh_airfoil_table):
    _store(fresh_airfoil_table, "knownfoil")

    with TestClient(create_app()) as client:
        response = client.get("/airfoils/knownfoil/known")

    assert response.status_code == 200
    payload = response.json()
    assert payload["known"] is True
    assert payload["airfoil_name"] == "knownfoil"
    assert payload["release_state"] == "closed"


def test_is_airfoil_known_returns_false_when_the_row_is_missing(fresh_airfoil_table):
    with TestClient(create_app()) as client:
        response = client.get("/airfoils/missingfoil/known")

    assert response.status_code == 200
    payload = response.json()
    assert payload["known"] is False
    assert payload["airfoil_name"] == "missingfoil"
    assert payload["content_hash"] is None


DAT = b"CUSTOMFOIL\n1.0 0.0\n0.5 0.06\n0.0 0.0\n0.5 -0.03\n1.0 0.0\n"
OTHER_DAT = b"CUSTOMFOIL\n1.0 0.0\n0.5 0.09\n0.0 0.0\n0.5 -0.03\n1.0 0.0\n"


def _client_over(factory):
    from app.db.session import get_db

    app = create_app()

    def _db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_upload_airfoil_datfile_inserts_a_row_in_work(fresh_airfoil_table):
    with _client_over(fresh_airfoil_table) as client:
        response = client.post(
            "/airfoils/datfile", files={"file": ("customfoil.dat", DAT, "text/plain")}
        )

    assert response.status_code == 201
    payload = response.json()
    assert payload["airfoil_name"] == "customfoil"
    assert payload["release_state"] == "in_work"
    assert payload["overwritten"] is False
    with fresh_airfoil_table() as db:
        row = db.query(AirfoilModel).filter(AirfoilModel.name == "customfoil").one()
    assert row.release_state == "in_work"


def test_upload_airfoil_datfile_overwrite_rules(fresh_airfoil_table):
    with fresh_airfoil_table() as db:
        airfoils.upload_airfoil_dat_content(db, "dupfoil.dat", DAT.decode())
        with pytest.raises(ConflictError):
            airfoils.upload_airfoil_dat_content(db, "dupfoil.dat", OTHER_DAT.decode())

    with _client_over(fresh_airfoil_table) as client:
        same = client.post("/airfoils/datfile", files={"file": ("dupfoil.dat", DAT, "text/plain")})
        refused = client.post(
            "/airfoils/datfile", files={"file": ("dupfoil.dat", OTHER_DAT, "text/plain")}
        )
        overwrite = client.post(
            "/airfoils/datfile?overwrite=true",
            files={"file": ("dupfoil.dat", OTHER_DAT, "text/plain")},
        )

    assert same.status_code == 200  # the same contour again is idempotent
    assert refused.status_code == 409
    assert overwrite.status_code == 200
    assert overwrite.json()["overwritten"] is True
    with fresh_airfoil_table() as db:
        row = db.query(AirfoilModel).filter(AirfoilModel.name == "dupfoil").one()
    assert row.coordinates[1] == [0.5, 0.09]


def test_list_airfoils_returns_the_table_rows_sorted_by_name(fresh_airfoil_table):
    _store(fresh_airfoil_table, "zfoil")
    _store(fresh_airfoil_table, "afoil")
    _store(fresh_airfoil_table, "mfoil", closed=False)

    with TestClient(create_app()) as client:
        response = client.get("/airfoils")

    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 3
    assert [entry["airfoil_name"] for entry in payload["airfoils"]] == ["afoil", "mfoil", "zfoil"]


def test_download_airfoil_datfile_returns_static_url(fresh_airfoil_table):
    _store(fresh_airfoil_table, "mh32")

    with TestClient(create_app()) as client:
        response = client.get("/airfoils/mh32/datfile")

    assert response.status_code == 200
    payload = response.json()
    assert payload["airfoil_name"] == "mh32"
    assert payload["mime_type"] == "text/plain"
    assert "/static/airfoils/downloads/" in payload["url"]

    static_path = Path(urlparse(payload["url"]).path.removeprefix("/static/"))
    assert (Path("tmp") / static_path).exists()


def test_analyze_airfoil_neuralfoil_returns_json(fresh_airfoil_table, monkeypatch):
    _store(fresh_airfoil_table, "mh32")

    def _mock_run_neuralfoil_analysis(*_, **__):
        alpha = np.array([-4.0, 0.0, 4.0], dtype=float)
        return alpha, [
            {
                "reynolds_number": 100000.0,
                "cl": np.array([-0.4, 0.2, 0.8], dtype=float),
                "cd": np.array([0.04, 0.02, 0.03], dtype=float),
                "cm": np.array([-0.08, -0.05, -0.03], dtype=float),
                "cl_over_cd": np.array([-10.0, 10.0, 26.6667], dtype=float),
                "analysis_confidence": np.array([0.90, 0.95, 0.92], dtype=float),
                "cl_max": 0.8,
                "alpha_at_cl_max_deg": 4.0,
                "cd_min": 0.02,
                "alpha_at_cd_min_deg": 0.0,
            },
            {
                "reynolds_number": 300000.0,
                "cl": np.array([-0.5, 0.25, 0.9], dtype=float),
                "cd": np.array([0.03, 0.015, 0.022], dtype=float),
                "cm": np.array([-0.07, -0.04, -0.02], dtype=float),
                "cl_over_cd": np.array([-16.6667, 16.6667, 40.9091], dtype=float),
                "analysis_confidence": np.array([0.91, 0.96, 0.94], dtype=float),
                "cl_max": 0.9,
                "alpha_at_cl_max_deg": 4.0,
                "cd_min": 0.015,
                "alpha_at_cd_min_deg": 0.0,
            },
        ]

    monkeypatch.setattr(airfoils, "_run_neuralfoil_analysis", _mock_run_neuralfoil_analysis)

    with TestClient(create_app()) as client:
        response = client.post(
            "/airfoils/mh32/neuralfoil/analysis",
            json={"reynolds_numbers": [100000, 300000]},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["airfoil_name"] == "mh32"
    assert payload["alpha_deg"] == [-4.0, 0.0, 4.0]
    assert len(payload["reynolds_results"]) == 2
    assert payload["reynolds_results"][0]["reynolds_number"] == 100000.0
    assert payload["reynolds_results"][1]["cl_max"] == 0.9


def test_analyze_airfoil_neuralfoil_diagrams_returns_urls(fresh_airfoil_table, monkeypatch):
    _store(fresh_airfoil_table, "mh32")

    def _mock_run_neuralfoil_analysis(*_, **__):
        alpha = np.array([-2.0, 0.0, 2.0], dtype=float)
        return alpha, [
            {
                "reynolds_number": 150000.0,
                "cl": np.array([-0.2, 0.1, 0.5], dtype=float),
                "cd": np.array([0.03, 0.018, 0.025], dtype=float),
                "cm": np.array([-0.05, -0.03, -0.02], dtype=float),
                "cl_over_cd": np.array([-6.6667, 5.5556, 20.0], dtype=float),
                "analysis_confidence": np.array([0.9, 0.9, 0.9], dtype=float),
                "cl_max": 0.5,
                "alpha_at_cl_max_deg": 2.0,
                "cd_min": 0.018,
                "alpha_at_cd_min_deg": 0.0,
            }
        ]

    monkeypatch.setattr(airfoils, "_run_neuralfoil_analysis", _mock_run_neuralfoil_analysis)

    with TestClient(create_app()) as client:
        response = client.post(
            "/airfoils/mh32/neuralfoil/analysis/diagrams",
            json={"reynolds_numbers": [150000]},
        )

    assert response.status_code == 200
    payload = response.json()
    for key in [
        "cl_vs_alpha_url",
        "cd_vs_alpha_url",
        "cm_vs_alpha_url",
        "cd_vs_cl_url",
        "cl_over_cd_vs_alpha_url",
    ]:
        assert "/static/airfoils/neuralfoil/mh32/" in payload[key]
        static_path = Path(urlparse(payload[key]).path.removeprefix("/static/"))
        assert (Path("tmp") / static_path).exists()

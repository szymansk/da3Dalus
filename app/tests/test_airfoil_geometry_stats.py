"""Tests for the GET /airfoils/{airfoil_name}/geometry-stats endpoint (reads the table row)."""

from fastapi.testclient import TestClient

from app.main import create_app
from app.services import airfoil_service

# Realistic Selig-format data: symmetric NACA-style with ~10% t/c, 0% camber.
_SYMMETRIC_DAT = """\
SYMMETRIC 10%
  1.00000  0.00000
  0.75000  0.03700
  0.50000  0.05000
  0.25000  0.04400
  0.00000  0.00000
  0.25000 -0.04400
  0.50000 -0.05000
  0.75000 -0.03700
  1.00000  0.00000
"""

# Cambered airfoil: upper thicker than lower -> positive camber.
_CAMBERED_DAT = """\
CAMBERED
  1.00000  0.00000
  0.75000  0.06000
  0.50000  0.08000
  0.25000  0.06000
  0.00000  0.00000
  0.25000 -0.02000
  0.50000 -0.02000
  0.75000 -0.01000
  1.00000  0.00000
"""


def _store(factory, name: str, content: str) -> None:
    """Insert the airfoil of a Selig text into the (empty) airfoil table, closed."""
    with factory() as db:
        airfoil_service.create_airfoil(
            db, name, airfoil_service.parse_dat_bytes(content.encode()), closed=True
        )
        db.commit()


class TestGeometryStatsEndpoint:
    """Integration tests for the geometry-stats endpoint."""

    def test_symmetric_airfoil_has_zero_camber(self, fresh_airfoil_table):
        _store(fresh_airfoil_table, "symmetric", _SYMMETRIC_DAT)

        with TestClient(create_app()) as client:
            resp = client.get("/airfoils/symmetric/geometry-stats")

        assert resp.status_code == 200
        data = resp.json()
        assert data["airfoil_name"] == "symmetric"
        # Symmetric -> camber should be ~0
        assert abs(data["max_camber_pct"]) < 0.5
        # Thickness should be ~10% (upper 0.05 - lower -0.05 = 0.10 -> 10%)
        assert 9.0 < data["max_thickness_pct"] < 11.0

    def test_cambered_airfoil_has_positive_camber(self, fresh_airfoil_table):
        _store(fresh_airfoil_table, "cambered", _CAMBERED_DAT)

        with TestClient(create_app()) as client:
            resp = client.get("/airfoils/cambered/geometry-stats")

        assert resp.status_code == 200
        data = resp.json()
        assert data["max_camber_pct"] > 1.0  # clearly cambered
        assert data["max_thickness_pct"] > 0.0

    def test_returns_404_for_unknown_airfoil(self, fresh_airfoil_table):
        with TestClient(create_app()) as client:
            resp = client.get("/airfoils/nonexistent/geometry-stats")

        assert resp.status_code == 404

    def test_response_fields_are_present(self, fresh_airfoil_table):
        _store(fresh_airfoil_table, "testfoil", _SYMMETRIC_DAT)

        with TestClient(create_app()) as client:
            resp = client.get("/airfoils/testfoil/geometry-stats")

        data = resp.json()
        for field in [
            "airfoil_name",
            "max_thickness_pct",
            "max_thickness_x",
            "max_camber_pct",
            "max_camber_x",
        ]:
            assert field in data, f"Missing field: {field}"

    def test_thickness_within_sane_range(self, fresh_airfoil_table):
        _store(fresh_airfoil_table, "sanefoil", _CAMBERED_DAT)

        with TestClient(create_app()) as client:
            resp = client.get("/airfoils/sanefoil/geometry-stats")

        data = resp.json()
        assert 0.0 < data["max_thickness_pct"] < 50.0

    def test_x_positions_within_chord(self, fresh_airfoil_table):
        _store(fresh_airfoil_table, "xcheck", _CAMBERED_DAT)

        with TestClient(create_app()) as client:
            resp = client.get("/airfoils/xcheck/geometry-stats")

        data = resp.json()
        assert 0.0 <= data["max_thickness_x"] <= 1.0
        assert 0.0 <= data["max_camber_x"] <= 1.0


class TestGeometryStatsWithRealAirfoil:
    """Test against the tracked mh32 contour (seeded into the test table, closed)."""

    def test_mh32_returns_valid_stats(self):
        with TestClient(create_app()) as client:
            resp = client.get("/airfoils/mh32/geometry-stats")

        assert resp.status_code == 200
        data = resp.json()
        assert data["airfoil_name"] == "mh32"
        # MH 32 header says 8.7%
        assert 7.0 < data["max_thickness_pct"] < 10.0
        assert 0.0 < data["max_thickness_pct"] < 50.0
        assert 0.0 <= data["max_thickness_x"] <= 1.0
        assert 0.0 <= data["max_camber_x"] <= 1.0

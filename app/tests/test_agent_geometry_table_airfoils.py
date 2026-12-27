"""gh-1583: ``get_geometry`` with ``airfoils: "inline"`` carries every airfoil as coordinates.

The airfoils here exist ONLY as table rows (no file in ``components/airfoils``): one uploaded and
in work, one imported under an ``airfoil-<hash>`` name. A missing airfoil is a clear error naming
it, never a document with a name where the coordinates belong.
"""

from __future__ import annotations

import pytest
from fastmcp.exceptions import ToolError

from app import mcp_agent_server
from app.services import airfoil_service
from app.tests.conftest import seed_integration_aeroplane
from app.tests.test_mcp_agent_put_geometry import call, naca00xx

IN_WORK = "uploaded_in_work"
IMPORTED = "airfoil-0123456789ab"


@pytest.fixture
def session_factory(client_and_db, monkeypatch):
    _, factory = client_and_db
    monkeypatch.setattr(mcp_agent_server, "SessionLocal", factory)
    return factory


def _plane_with(factory, table, names: list[str]):
    """An aircraft whose cross-sections use ``names`` in turn; the table holds the given rows."""
    with table() as db:
        airfoil_service.create_airfoil(db, IN_WORK, naca00xx(0.10), closed=False)
        airfoil_service.create_airfoil(db, IMPORTED, naca00xx(0.14), closed=True)
        db.commit()
    with factory() as db:
        plane = seed_integration_aeroplane(db)
        x_secs = [x for wing in plane.wings for x in wing.x_secs]
        for index, x_sec in enumerate(x_secs):
            x_sec.airfoil = names[index % len(names)]
        db.commit()
        return str(plane.uuid), len(x_secs)


def _airfoils(document: dict) -> list:
    return [x["airfoil"] for wing in document["wings"].values() for x in wing["x_secs"]]


def test_inline_geometry_carries_coordinates_for_airfoils_that_are_only_table_rows(
    session_factory, fresh_airfoil_table
):
    plane_id, count = _plane_with(session_factory, fresh_airfoil_table, [IN_WORK, IMPORTED])
    document = call("get_geometry", {"aircraft_id": plane_id, "airfoils": "inline"})["geometry"]
    airfoils = _airfoils(document)
    assert len(airfoils) == count
    assert all(isinstance(a, dict) and set(a) == {"coordinates"} for a in airfoils)
    assert airfoils[0]["coordinates"] == naca00xx(0.10)
    assert airfoils[1]["coordinates"] == naca00xx(0.14)


def test_inline_is_the_default_mode(session_factory, fresh_airfoil_table):
    plane_id, _ = _plane_with(session_factory, fresh_airfoil_table, [IN_WORK])
    document = call("get_geometry", {"aircraft_id": plane_id})["geometry"]
    assert all(isinstance(a, dict) for a in _airfoils(document))


def test_a_missing_airfoil_is_an_error_naming_it_not_a_name_in_the_document(
    session_factory, fresh_airfoil_table
):
    plane_id, _ = _plane_with(session_factory, fresh_airfoil_table, [IN_WORK, "gone_foil"])
    with pytest.raises(ToolError, match="gone_foil"):
        call("get_geometry", {"aircraft_id": plane_id, "airfoils": "inline"})


def test_a_naca_designation_still_inlines_its_contour(session_factory, fresh_airfoil_table):
    plane_id, _ = _plane_with(session_factory, fresh_airfoil_table, ["naca2412"])
    document = call("get_geometry", {"aircraft_id": plane_id})["geometry"]
    assert all(isinstance(a, dict) for a in _airfoils(document))

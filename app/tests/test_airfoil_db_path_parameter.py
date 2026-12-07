"""GET /airfoils/db/{name} declares its path parameter with fastapi.Path (gh-1519).

The module also imports pathlib.Path. When the annotation used pathlib.Path,
the description was silently dropped on Python <= 3.13 and the app failed to
build the route on Python 3.14.
"""

from fastapi.testclient import TestClient

from app.main import create_app


def test_the_airfoil_name_path_parameter_carries_its_description() -> None:
    with TestClient(create_app()) as client:
        schema = client.get("/openapi.json").json()

    operation = schema["paths"]["/airfoils/db/{name}"]["get"]
    parameter = next(p for p in operation["parameters"] if p["name"] == "name")

    assert parameter["in"] == "path"
    assert parameter["description"] == "Airfoil name (case-insensitive)"

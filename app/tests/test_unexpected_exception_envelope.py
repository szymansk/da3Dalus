"""An unexpected exception leaves the API as the one error envelope (gh-1434, ADR 0019)."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from app.main import app

_SECRET = "secret-path /home/x/y.py"


@pytest.fixture
def exploding_client():
    async def _boom():
        raise RuntimeError(_SECRET)

    app.add_api_route("/__test_boom__", _boom, methods=["GET"])
    try:
        # raise_server_exceptions=False: observe what a real client receives.
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.router.routes.pop()


def test_unexpected_exception_returns_internal_error_envelope(exploding_client):
    response = exploding_client.get("/__test_boom__")
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert error["details"] is None
    assert isinstance(error["message"], str) and error["message"]


def test_unexpected_exception_response_does_not_leak_exception_text(exploding_client):
    response = exploding_client.get("/__test_boom__")
    assert _SECRET not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


def test_unexpected_exception_is_logged_server_side(exploding_client, caplog):
    with caplog.at_level(logging.ERROR):
        exploding_client.get("/__test_boom__")
    assert any(_SECRET in (r.getMessage() + str(r.exc_info)) for r in caplog.records)

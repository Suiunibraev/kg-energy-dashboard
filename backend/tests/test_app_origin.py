"""The iPhone app's pages come from capacitor://localhost, so every analysis request is cross-origin."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


def preflight(origin: str):
    return TestClient(app).options(
        "/api/v1/fields/analysis/weather",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"},
    )


def test_the_iphone_app_may_call_the_analysis():
    r = preflight("capacitor://localhost")
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "capacitor://localhost"
    assert "access-control-allow-credentials" not in r.headers  # requests never carry cookies


@pytest.mark.parametrize("origin", ["capacitor://localhost.example.com", "capacitor://example", "https://localhost.example.com", "null"])
def test_look_alike_origins_are_refused(origin):
    r = preflight(origin)
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers

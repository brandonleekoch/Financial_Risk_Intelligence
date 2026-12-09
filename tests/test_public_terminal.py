"""Release checks for the portable-only HTTP boundary."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from financial_risk_intelligence.terminal.api import PAGES, routes

BUNDLE = Path(__file__).resolve().parents[1] / "terminal-demo"


@pytest.fixture
def public_client(tmp_path):
    (tmp_path / "index.html").write_text(
        '<script src="/assets/main-12345678.js"></script>'
    )
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "main-12345678.js").write_text("window.ready = true;")
    with TestClient(routes(BUNDLE, tmp_path, public=True)) as client:
        yield client


def test_public_routes_headers_and_assets(public_client):
    for path in ("/", *(f"/{p}" for p in PAGES), "/ready"):
        result = public_client.get(path)
        assert result.status_code == 200
        assert result.headers["x-content-type-options"] == "nosniff"
        assert result.headers["x-frame-options"] == "DENY"
        assert result.headers["cache-control"] == "no-store"
        assert "script-src 'self'" in result.headers["content-security-policy"]
    asset = public_client.get("/assets/main-12345678.js")
    assert asset.status_code == 200
    assert asset.headers["cache-control"].endswith("immutable")
    for path in (
        "/openapi.json",
        "/docs",
        "/redoc",
        "/assets/%2e%2e/index.html",
        "/terminal-demo/manifest.json",
    ):
        assert public_client.get(path).status_code == 404
    assert public_client.post("/api/v1/registry/promote", json={}).status_code == 404


def test_public_bounds_and_financial_cases(public_client):
    endpoint = "/api/v1/calculate/bond"
    assert public_client.post(endpoint, content="x" * 8193).status_code == 413
    assert (
        public_client.post(
            endpoint, content=iter([b"x" * 7000, b"x" * 1200])
        ).status_code
        == 413
    )
    invalid = public_client.post(
        endpoint, content='{"face":NaN}', headers={"Content-Type": "application/json"}
    )
    assert invalid.status_code == 422 and invalid.json() == {
        "detail": "Invalid request parameters"
    }
    assert public_client.post(endpoint, json={}).json()["repriced"] == pytest.approx(
        922.054, abs=0.001
    )
    assert (
        public_client.get("/api/v1/metadata", params={"q": "x" * 2050}).status_code
        == 414
    )
    for profile, n in (("small", 190), ("development", 1000), ("research", 1000)):
        url = f"/api/v1/{profile}/data/anomaly_alerts"
        rows = public_client.get(url, params={"limit": 2}).json()
        assert rows["total"] == n and len(rows["rows"]) == 2
        assert public_client.get(url, params={"limit": 101}).status_code == 422
    export = public_client.get("/api/v1/small/export/stress_credit")
    assert 1 < len(export.text.splitlines()) <= 1001
    assert export.headers["cache-control"] == "no-store"


def test_public_startup_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="missing or unsafe"):
        with TestClient(routes(tmp_path, tmp_path, public=True)):
            pass
    (tmp_path / "manifest.json").write_text("{")
    with pytest.raises(json.JSONDecodeError):
        with TestClient(routes(tmp_path, tmp_path, public=True)):
            pass
    with pytest.raises(ValueError, match="compiled frontend"):
        with TestClient(routes(BUNDLE, tmp_path, public=True)):
            pass


def test_public_refuses_local_mode(tmp_path):
    manifest = json.loads((BUNDLE / "manifest.json").read_text())
    manifest["mode"] = "local"
    manifest["profiles"] = {"small": manifest["profiles"]["small"]}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "small").mkdir()
    for source in (BUNDLE / "small").glob("*.parquet"):
        (tmp_path / "small" / source.name).write_bytes(source.read_bytes())
    with pytest.raises(ValueError, match="portable demo bundle"):
        with TestClient(routes(tmp_path, tmp_path, public=True)):
            pass

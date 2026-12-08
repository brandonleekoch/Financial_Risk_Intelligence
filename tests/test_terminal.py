"""Independent reconciliation and bounded terminal contracts."""

import hashlib
import json
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from financial_risk_intelligence.terminal.api import routes, verify
from financial_risk_intelligence.terminal.contracts import Table
from financial_risk_intelligence.terminal.prepare import (
    build,
    build_table,
    inside,
    raw_snapshot,
)

ROOT = Path(__file__).resolve().parents[1] / "terminal-demo"


@pytest.fixture(scope="module")
def client():
    with TestClient(routes(ROOT, Path("/nonexistent"))) as test_client:
        yield test_client


def get(client, table, *filters, profile="small", **params):
    response = client.get(
        f"/api/v1/{profile}/data/{table}",
        params=[("filter", f) for f in filters] + list(params.items()),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_bundle_readiness_and_real_source(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}
    data = client.get("/api/v1/metadata").json()
    assert data["mode"] == "demo"
    assert set(data["profiles"]) == {"small", "development", "research"}
    s = data["profiles"]["research"]["sources"]
    assert s["scoring"]["scope"]["rows"] == 5_000_000
    assert s["anomaly"]["fingerprint"] == s["scoring"]["fingerprint"]
    assert len(s["anomaly"]["fingerprint"]) == 64
    assert "file:///" not in json.dumps(data)
    # Source Treasury first published 3-month observation in bounded 2022 archive.
    rows = get(
        client, "treasury_actual", "series=ust_3m", start="2022-01-03", end="2022-01-03"
    )
    assert rows["source"]["classification"] == "government_latest_snapshot"
    assert rows["source"]["scope"]["historical_availability"] == "unknown"
    assert rows["rows"][0]["value"] == pytest.approx(0.08)


def test_credit_projection_reconciles_mature_cutoff(client):
    row = get(
        client,
        "credit_behavioral_portfolio",
        "segment=all",
        "group=all",
        "cutoff=2016-12-01",
    )["rows"][0]
    assert row["loans"] == 2713
    assert row["balance_usd"] == pytest.approx(160883844.09)
    assert row["ecl_usd"] == pytest.approx(6779871.44)
    assert row["realized_loss_usd"] == pytest.approx(2427813.15)
    immature = get(
        client,
        "credit_behavioral_portfolio",
        "segment=all",
        "group=all",
        "cutoff=2017-01-01",
    )
    assert immature["rows"][0]["realized_loss_usd"] is None


def test_market_and_portfolio_reconcile(client):
    data = get(
        client,
        "market_tail",
        "portfolio=equal",
        "model=historical",
        "confidence=0.95",
        limit=5100,
    )
    b = get(
        client,
        "market_backtest",
        "portfolio=equal",
        "model=historical",
        "confidence=0.95",
    )["rows"][0]
    rows = data["rows"]
    assert len(rows) == b["n"] == 315
    assert sum(r["loss"] > r["var"] for r in rows) == b["exceptions"]
    assert sum(r["var"] for r in rows) / len(rows) == pytest.approx(b["mean_var"])
    p = get(client, "portfolio_performance", "strategy=equal")["rows"][0]
    wealth = get(
        client,
        "portfolio_history",
        "strategy=equal",
        sort="date",
        descending="true",
        limit=1,
    )["rows"][0]
    assert p["ending_value"] == pytest.approx(wealth["value"])
    assert p["net_return"] == pytest.approx(wealth["value"] / p["initial_capital"] - 1)


def test_stress_and_anomaly_reconcile(client):
    book = get(client, "stress_credit", "scenario=baseline")["rows"]
    base = next(x for x in book if x["product"] == "all")
    assert base["ecl_usd"] == pytest.approx(8942938.69)
    assert base["exposure_usd"] == pytest.approx(
        sum(x["exposure_usd"] for x in book if x["product"] != "all")
    )
    severe = get(client, "stress_credit", "scenario=severe_adverse", "product=all")[
        "rows"
    ][0]
    assert severe["incremental_ecl_usd"] == pytest.approx(
        severe["ecl_usd"] - base["ecl_usd"]
    )
    inv = get(client, "stress_investment", "scenario=baseline", "strategy=equal")[
        "rows"
    ][0]
    assert inv["notional_usd"] == 1_000_000
    assert inv["horizon_months"] == base["horizon_months"] == 12
    model = get(
        client, "anomaly_metrics", "model=ridge", "split=test", profile="development"
    )["rows"][0]
    assert model["positives"] == model["tp"] + model["fn"] == 292
    assert model["average_precision"] == pytest.approx(0.288168, abs=1e-6)
    budget = get(
        client,
        "anomaly_capacity",
        "model=ridge",
        "window=overall",
        "setting_type=fraction",
        profile="development",
    )["rows"]
    k = next(x for x in budget if x["setting"] == 0.01)
    assert (k["alerts"], k["detected"], k["false_alerts"]) == (300, 83, 217)


def test_alert_pages_and_read_only_controls(client):
    one = get(client, "anomaly_alerts", limit=7)
    two = get(client, "anomaly_alerts", limit=7, offset=7)
    assert one["total"] == two["total"] == 190
    assert {x["transaction_id"] for x in one["rows"]}.isdisjoint(
        x["transaction_id"] for x in two["rows"]
    )
    assert "scenario" not in one["rows"][0]
    assert one["rows"][0]["alert_rank"] == 1
    assert client.get("/api/v1/small/data/anomaly_alerts?limit=101").status_code == 422
    assert (
        client.get(
            "/api/v1/small/data/market_tail?sort=var%22%3Bdrop%20table"
        ).status_code
        == 422
    )
    assert (
        client.get("/api/v1/small/data/market_tail?filter=arbitrary%3D1").status_code
        == 422
    )
    assert not get(client, "market_tail", "portfolio=equal' OR '1'='1")["rows"]
    assert (
        client.get(
            "/api/v1/small/data/market_tail?start=2023-01-01&end=2020-01-01"
        ).status_code
        == 422
    )
    assert client.get("/api/v1/small/data/%2e%2e%2fmanifest.json").status_code == 404
    assert client.get("/api/v1/small/export/anomaly_alerts").status_code == 403
    assert (
        "strategy,days" in client.get("/api/v1/small/export/portfolio_performance").text
    )
    assert client.post("/api/v1/small/registry/promote", json={}).status_code == 404


def test_calculators_and_ops(client):
    response = client.post(
        "/api/v1/small/calculate/portfolio",
        json={"weights": {f"SYN0{i}": 0.25 for i in range(1, 5)}},
    )
    assert response.status_code == 200
    p = response.json()
    assert p["daily_return"] == pytest.approx(0.0002573826966640827)
    assert p["daily_volatility"] == pytest.approx(0.00013081007259744607**0.5)
    assert (
        client.post(
            "/api/v1/small/calculate/portfolio", json={"weights": {"SYN01": 0.9}}
        ).status_code
        == 422
    )
    b = client.post("/api/v1/calculate/bond", json={}).json()
    assert b["price"] == pytest.approx(1000)
    assert b["repriced"] == pytest.approx(922.05419, abs=1e-4)
    assert (
        client.post("/api/v1/calculate/bond", json={"maturity": 100}).status_code == 422
    )
    o = client.get("/api/v1/metadata").json()["profiles"]["small"]["operations"]
    assert o["aliases"] == {"champion": 1, "challenger": 3}
    assert o["versions"][0]["validation"] == "failed"
    assert o["replay"]["identical"] is True
    assert next(d for d in o["drift"] if d["mode"] == "shift")[
        "alert_rate"
    ] == pytest.approx(0.074)


def test_prepare_validation_and_projection(tmp_path):
    missing = tmp_path / "config.json"
    missing.write_text('{"small": {}}')
    with pytest.raises(KeyError):
        build(missing, tmp_path / "missing", "local")
    missing.write_text("[]")
    with pytest.raises(ValueError):
        build(missing, tmp_path / "missing", "local")
    with pytest.raises(ValueError):
        inside(tmp_path, "../not-allowed")
    data = tmp_path / "cents.csv"
    data.write_text("amount_cents,date\n12500,2024-02-01\n")
    manifest = {
        "classification": "synthetic",
        "files": [
            {"path": data.name, "sha256": hashlib.sha256(data.read_bytes()).hexdigest()}
        ],
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    fingerprint = hashlib.sha256(
        json.dumps(manifest, sort_keys=True).encode()
    ).hexdigest()
    assert raw_snapshot(tmp_path, "synthetic", fingerprint) == {}
    with pytest.raises(ValueError, match="classification"):
        raw_snapshot(tmp_path, "synthetic_market", fingerprint)
    with pytest.raises(ValueError, match="fingerprint"):
        raw_snapshot(tmp_path, "synthetic", "0" * 64)
    with duckdb.connect() as connection:
        stats = build_table(
            connection,
            Table("credit", data.name, "amount_cents date", date="date"),
            data,
            tmp_path / "compact.parquet",
            "local",
        )
        assert stats["rows"] == 1 and stats["first"] == "2024-02-01"
        assert connection.sql("select amount_usd from prepared").fetchone() == (125.0,)
        with pytest.raises(duckdb.BinderException):
            build_table(
                connection,
                Table("credit", data.name, "bogus_column"),
                data,
                tmp_path / "bad.parquet",
                "local",
            )
    data.write_text("modified")
    with pytest.raises(ValueError, match="checksum"):
        raw_snapshot(tmp_path, "synthetic", fingerprint)
    with pytest.raises((ValueError, KeyError)):
        verify(tmp_path)

"""Controlled source-shape fixtures. These tests make no provider requests."""

import hashlib
import io
import json
import tomllib
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest

from financial_risk_intelligence.public import (
    Downloader,
    load_public,
    parse_fed,
    parse_french,
    parse_sec,
)
from financial_risk_intelligence.research import (
    corporate_asof,
    economic_asof,
    lagged_economic_features,
)
from financial_risk_intelligence.warehouse import connect

OBSERVED_AT = "2025-01-01T15:00:00+00:00"
META = {
    "id": "FIXTURE",
    "title": "Fixture output",
    "frequency_short": "Q",
    "units": "Index",
    "seasonal_adjustment": "Seasonally Adjusted",
    "observation_start": "2015-01-01",
    "observation_end": "2015-04-01",
}
ROWS = [
    {
        "date": "2015-01-01",
        "realtime_start": "2015-04-20",
        "realtime_end": "2015-06-30",
        "value": "100",
    },
    {
        "date": "2015-01-01",
        "realtime_start": "2015-07-01",
        "realtime_end": "9999-12-31",
        "value": "102",
    },
    {
        "date": "2015-04-01",
        "realtime_start": "2015-07-20",
        "realtime_end": "9999-12-31",
        "value": ".",
    },
]
SEC_ROWS = [
    {
        "start": "2014-10-01",
        "end": "2014-12-31",
        "filed": "2015-02-01",
        "val": 14000,
        "form": "10-K",
        "accn": "fixture-001",
        "fy": 2014,
        "fp": "FY",
    },
    {
        "start": "2014-10-01",
        "end": "2014-12-31",
        "filed": "2015-03-01",
        "val": 15000,
        "form": "10-K/A",
        "accn": "fixture-002",
        "fy": 2014,
        "fp": "FY",
    },
]
REGISTRY = tomllib.loads(
    (Path(__file__).parents[1] / "configs" / "providers.toml").read_text()
)["source"]


def sec_payload(rows):
    return {
        "cik": 1,
        "entityName": "Fixture company",
        "facts": {
            "us-gaap": {
                "NetIncomeLoss": {"units": {"USD": rows}},
                "Assets": {
                    "units": {
                        "USD": [
                            {
                                "end": "2014-12-31",
                                "filed": "2015-02-01",
                                "val": 100000,
                                "form": "10-K",
                                "accn": "fixture-001",
                            }
                        ]
                    }
                },
            }
        },
    }


def french_payload(csv):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("fixture.csv", csv)
    return stream.getvalue()


def snapshot(root, provider, payloads):
    root.mkdir()
    files = []
    for name, payload in payloads.items():
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        (root / name).write_bytes(data)
        files.append(
            {
                "path": name,
                "retrieved_at": OBSERVED_AT,
                "source_url": "https://example.invalid",
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        )
    (root / "manifest.json").write_text(
        json.dumps(
            {
                "classification": "real",
                "provider": provider,
                "since": "2014-01-01",
                "version": "1",
                "files": files,
            }
        )
    )
    return root


def test_fed_native_units_missing_vintages_and_asof(tmp_path):
    payload = {
        "FIXTURE-meta.json": {"seriess": [META]},
        "FIXTURE-0.json": {"observations": ROWS},
    }
    alfred = snapshot(tmp_path / "alfred", "ALFRED", payload)
    fred = snapshot(
        tmp_path / "fred",
        "FRED",
        {
            **payload,
            "FIXTURE-0.json": {"observations": [ROWS[1]]},
        },
    )
    with connect(":memory:") as db:
        load_public(db, alfred, REGISTRY)
        load_public(db, alfred, REGISTRY)
        load_public(db, fred, REGISTRY)
        assert economic_asof(db, "2015-04-20").empty
        assert economic_asof(db, "2015-07-01")["value"].tolist() == [100.0]
        assert economic_asof(db, "2015-07-02")["value"].tolist() == [102.0]
        later = lagged_economic_features(db, "2015-08-01")
        assert later["is_missing"].tolist() == [False, True]
        assert later["lagged_value"].iloc[1] == 102.0
        assert set(later["provider"]) == {"ALFRED"}
        assert db.execute(
            "select units from dim_economic_series limit 1"
        ).fetchone() == ("Index",)
        assert db.execute("select count(*) from ingestion_run").fetchone() == (2,)
    assert (
        parse_fed(
            META, [dict(ROWS[0], realtime_start="1776-07-04")], "ALFRED", OBSERVED_AT
        )[1][0][5]
        is None
    )
    with pytest.raises(ValueError, match="unsupported frequency"):
        parse_fed(dict(META, frequency_short="A"), ROWS, "ALFRED", OBSERVED_AT)


def test_sec_filing_cutoff_distinct_periods_and_amendments(tmp_path, caplog):
    root = snapshot(
        tmp_path / "sec", "SEC", {"CIK0000000001.json": sec_payload(SEC_ROWS)}
    )
    with connect(":memory:") as db:
        load_public(db, root, REGISTRY)
        assert corporate_asof(db, "2015-02-01").empty
        assert corporate_asof(db, "2015-02-02")["value"].tolist() == [100000, 14000]
        revised = corporate_asof(db, "2015-03-02")
        assert revised["value"].tolist() == [100000, 15000]
        assert revised["period_kind"].tolist() == ["instant", "quarter"]
        assert revised["amended"].tolist() == [False, True]
    with pytest.raises(ValueError, match="conflicting SEC"):
        parse_sec(
            sec_payload([SEC_ROWS[0], dict(SEC_ROWS[0], val=9)]),
            OBSERVED_AT,
            date(2014, 1, 1),
        )
    with pytest.raises(ValueError, match="malformed SEC period"):
        parse_sec(
            sec_payload([dict(SEC_ROWS[0], start="2015-01-01")]),
            OBSERVED_AT,
            date(2014, 1, 1),
        )

    _, facts = parse_sec(
        sec_payload([dict(SEC_ROWS[0], filed="2014-12-01"), SEC_ROWS[1]]),
        OBSERVED_AT,
        date(2014, 1, 1),
    )
    assert {fact[1] for fact in facts} == {"fixture-001", "fixture-002"}
    assert [fact[1] for fact in facts if fact[2] == "NetIncomeLoss"] == ["fixture-002"]
    assert "period end after filing" in caplog.text


def test_french_monthly_only_normalization_and_unknown_availability(tmp_path):
    payload = french_payload(
        "Header\n,Mkt-RF,RF\n201601,2.5,0.1\n201602,-99.99,0.2\n\n,Annual\n2016,4\n"
    )
    root = snapshot(tmp_path / "french", "FRENCH", {"five_factors.zip": payload})
    with connect(":memory:") as db:
        load_public(db, root, REGISTRY)
        rows = db.execute("""
            select period_end, return_decimal, is_missing, available_on
            from fact_factor_return where series_id='Mkt-RF' order by period_end
        """).fetchall()
        assert rows == [
            (date(2016, 1, 31), 0.025, False, None),
            (date(2016, 2, 29), None, True, None),
        ]
    with pytest.raises(ValueError, match="below -100"):
        parse_french(
            french_payload(",Industry\n201601,-152\n"),
            "industry_49",
            "fixture",
            OBSERVED_AT,
            date(2014, 1, 1),
        )


def test_http_retries_and_credential_redaction(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "financial_risk_intelligence.public.time.sleep", lambda _delay: None
    )
    attempts = []

    def handler(request):
        attempts.append(request)
        return httpx.Response(503 if len(attempts) < 3 else 200, content=b"fixture")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        downloader = Downloader(tmp_path, client)
        assert (
            downloader.download(
                "fixture", "https://example.invalid", {"api_key": "secret"}
            )
            == b"fixture"
        )
        assert len(attempts) == 3
        assert "secret" not in json.dumps(downloader.files)

    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(403))
    ) as client:
        with pytest.raises(RuntimeError, match="HTTP 403") as error:
            Downloader(tmp_path, client).download(
                "fixture", "https://example.invalid", {"api_key": "secret"}
            )
        assert "secret" not in str(error.value)


def test_incremental_refresh_retains_earlier_history_and_conflict_rolls_back(tmp_path):
    early = snapshot(
        tmp_path / "early",
        "ALFRED",
        {
            "FIXTURE-meta.json": {"seriess": [META]},
            "FIXTURE-0.json": {"observations": ROWS},
        },
    )
    late = snapshot(
        tmp_path / "late",
        "ALFRED",
        {
            "FIXTURE-meta.json": {"seriess": [META]},
            "FIXTURE-0.json": {"observations": [dict(ROWS[2], value="110")]},
        },
    )
    manifest_path = late / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["since"] = "2015-04-01"
    manifest_path.write_text(json.dumps(manifest))
    conflict = snapshot(
        tmp_path / "bad",
        "ALFRED",
        {
            "FIXTURE-meta.json": {"seriess": [META]},
            "FIXTURE-0.json": {"observations": [ROWS[0], dict(ROWS[0], value="5")]},
        },
    )
    with connect(":memory:") as db:
        load_public(db, early, REGISTRY)
        load_public(db, late, REGISTRY)
        with pytest.raises(ValueError, match="conflicting source rows"):
            load_public(db, conflict, REGISTRY)
        assert economic_asof(db, "2015-08-01")["value"].tolist() == [102.0, 110.0]
        assert db.execute("select count(*) from ingestion_run").fetchone() == (2,)
        assert db.execute("""
            select value from archived_economic_vintage
            where observation_date = '2015-04-01' order by value nulls first
        """).fetchall() == [(None,), (110.0,)]


def test_fed_credential_precedence_and_missing(monkeypatch, tmp_path):
    from financial_risk_intelligence.public import fed_api_key, fetch

    monkeypatch.setenv("FRED_API", "preferred-fixture")
    monkeypatch.setenv("FRED_API_KEY", "legacy-fixture")
    assert fed_api_key() == "preferred-fixture"
    monkeypatch.delenv("FRED_API")
    assert fed_api_key() == "legacy-fixture"
    monkeypatch.delenv("FRED_API_KEY")
    assert fed_api_key() is None
    with pytest.raises(ValueError, match=r"FRED_API \(or FRED_API_KEY\)"):
        fetch(tmp_path / "failed", "FRED", {}, date(2020, 1, 1), rights_confirmed=True)
    assert not list(tmp_path.iterdir())


def test_fed_pagination_and_partial_snapshot_recovery(monkeypatch, tmp_path):
    import financial_risk_intelligence.public as public

    params = []
    offsets = []

    def download(self, name, url, query):
        params.append(query["api_key"])
        offset = query.get("offset")
        if offset is None:
            return json.dumps({"seriess": [META]})
        offsets.append(offset)
        if offset == 1 and len(offsets) == 2:
            return json.dumps({"offset": 0, "count": 2, "observations": [ROWS[1]]})
        return json.dumps(
            {"offset": offset, "count": 2, "observations": [ROWS[offset]]}
        )

    monkeypatch.setenv("FRED_API", "fixture")
    monkeypatch.setattr(public.Downloader, "download", download)
    config = {"fed": {"series": ["FIXTURE"], "vintage_series": ["FIXTURE"]}}
    root = tmp_path / "snapshot"
    with pytest.raises(ValueError, match="inconsistent pagination"):
        public.fetch(root, "ALFRED", config, date(2020, 1, 1), rights_confirmed=True)
    assert not list(tmp_path.iterdir())
    public.fetch(root, "ALFRED", config, date(2020, 1, 1), rights_confirmed=True)
    assert offsets == [0, 1, 0, 1]
    assert params == ["fixture"] * 6


def test_proxy_failure_stops_and_rate_limit_waits(tmp_path, monkeypatch):
    from financial_risk_intelligence.public import connection_failure

    delays = []
    monkeypatch.setattr("financial_risk_intelligence.public.time.sleep", delays.append)
    assert connection_failure(httpx.ConnectError("secret")) == "ConnectError"
    failure = httpx.ProxyError("proxy rejection contains secret")
    attempts = []

    def handler(request):
        attempts.append(request)
        raise failure

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match="proxy connection") as caught:
            Downloader(tmp_path, client).download("fixture", "https://example.invalid")
    assert "secret" not in str(caught.value)
    assert len(attempts) == 1

    responses = iter(
        [httpx.Response(429, headers={"Retry-After": "5"}), httpx.Response(200)]
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: next(responses))
    ) as client:
        Downloader(tmp_path, client).download("fixture", "https://example.invalid")
    assert 5 in delays


def test_sec_compatible_ratio_cutoff(tmp_path):
    from financial_risk_intelligence.research import corporate_ratios_asof

    root = snapshot(
        tmp_path / "sec", "SEC", {"CIK0000000001.json": sec_payload(SEC_ROWS)}
    )
    with connect(":memory:") as db:
        load_public(db, root, REGISTRY)
        assert corporate_ratios_asof(db, "2015-02-01").empty
        original = corporate_ratios_asof(db, "2015-02-02")
        assert original["return_on_ending_assets"].tolist() == [0.14]
        assert original["debt_to_equity"].isna().all()
        revised = corporate_ratios_asof(db, "2015-03-02")
        assert revised["accession"].tolist() == ["fixture-001", "fixture-002"]
        assert revised["return_on_ending_assets"].isna().tolist() == [False, True]


def test_httpx_request_logs_redact_credentials(tmp_path, caplog):
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(200))
        ) as client,
        caplog.at_level("INFO", logger="httpx"),
    ):
        Downloader(tmp_path, client).download(
            "fixture", "https://example.invalid", {"apikey": "sensitive-value"}
        )
    assert "sensitive-value" not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_market_monthly_snapshot_gap_and_latest_partial_month(tmp_path):
    quote = {
        "1. open": "100",
        "2. high": "115",
        "3. low": "98",
        "4. close": "109",
        "5. adjusted close": "100",
        "6. volume": "9950",
        "7. dividend amount": ".5",
    }
    root = snapshot(
        tmp_path / "instrument",
        "ALPHA_VANTAGE",
        {
            "SPY.json": {
                "Meta Data": {"2. Symbol": "SPY"},
                "Monthly Adjusted Time Series": {
                    "2024-08-30": quote,
                    "2024-09-30": {**quote, "5. adjusted close": "105"},
                    "2024-11-29": quote,
                    "2025-01-01": quote,
                },
            }
        },
    )
    path = root / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["storage_rights_confirmed"] = True
    path.write_text(json.dumps(manifest))
    with connect(":memory:") as db:
        load_public(db, root, REGISTRY)
        load_public(db, root, REGISTRY)
        assert db.execute("""
            select observation_date, adjusted_return, available_on from fact_instrument_monthly
            order by observation_date
        """).fetchall() == [
            (date(2024, 8, 30), None, None),
            (date(2024, 9, 30), 0.05, None),
            (date(2024, 11, 29), None, None),
        ]

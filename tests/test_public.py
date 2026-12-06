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


def test_sec_filing_cutoff_distinct_periods_and_amendments(tmp_path):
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
            sec_payload([dict(SEC_ROWS[0], filed="2014-12-01")]),
            OBSERVED_AT,
            date(2014, 1, 1),
        )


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

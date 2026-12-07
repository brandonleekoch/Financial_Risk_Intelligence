"""Official source adapters. No synthetic substitutes or implicit date imputation."""

import calendar
import csv
import hashlib
import io
import json
import logging
import math
import os
import re
import shutil
import socket
import tempfile
import time
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pyarrow as pa

from .market import URL as ALPHA_URL
from .market import US_SYMBOLS, create_market_table, parse_monthly
from .warehouse import record_snapshot, verified_manifest

LOG = logging.getLogger(__name__)

FED = "https://api.stlouisfed.org/fred"
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FRENCH_FILES = {
    "three_factors": "F-F_Research_Data_Factors_CSV.zip",
    "five_factors": "F-F_Research_Data_5_Factors_2x3_CSV.zip",
    "momentum": "F-F_Momentum_Factor_CSV.zip",
    "industry_49": "49_Industry_Portfolios_CSV.zip",
}
SEC = "https://data.sec.gov/api/xbrl/companyfacts"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A"}
CONCEPTS = {
    "RevenueFromContractWithCustomerExcludingAssessedTax": "revenue",
    "SalesRevenueNet": "revenue",
    "Revenues": "revenue",
    "NetIncomeLoss": "net_income",
    "OperatingIncomeLoss": "operating_income",
    "Assets": "assets",
    "Liabilities": "liabilities",
    "StockholdersEquity": "equity",
    "CashAndCashEquivalentsAtCarryingValue": "cash",
    "AssetsCurrent": "current_assets",
    "LiabilitiesCurrent": "current_liabilities",
    "ShortTermBorrowings": "short_term_borrowings",
    "LongTermDebtCurrent": "current_long_term_debt",
    "LongTermDebtNoncurrent": "noncurrent_long_term_debt",
    "NetCashProvidedByUsedInOperatingActivities": "operating_cash_flow",
    "PaymentsToAcquirePropertyPlantAndEquipment": "capital_expenditures",
    "InterestExpense": "interest_expense",
    "InterestAndDebtExpense": "interest_expense",
}
FREQUENCIES = {"D", "W", "M", "Q"}


def iso_day(value):
    return date.fromisoformat(value)


def next_day(value):
    return value + timedelta(days=1)


def number(value, missing):
    if value in missing:
        return None
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"nonfinite source value {value}")
    return parsed


def parse_fed(metadata, observations, provider, retrieved_at):
    series_id = metadata["id"]
    frequency = metadata["frequency_short"]
    if frequency not in FREQUENCIES:
        raise ValueError(f"unsupported frequency {frequency} for {series_id}")
    dimension = (
        series_id,
        provider,
        metadata["title"],
        frequency,
        metadata["units"],
        metadata["seasonal_adjustment"],
        metadata["observation_start"],
        metadata["observation_end"],
        f"https://fred.stlouisfed.org/series/{series_id}",
    )
    records = []
    for row in observations:
        observed, start, end = map(
            iso_day, (row["date"], row["realtime_start"], row["realtime_end"])
        )
        if start > end:
            raise ValueError(f"reversed vintage interval for {series_id} on {observed}")
        value = number(row["value"], {"."})
        # The earliest possible real-time bound is a sentinel. Dates without a timestamp
        # become eligible at the next date boundary, never on the vintage date itself.
        known = (
            next_day(start)
            if provider == "ALFRED"
            and observed <= start < date.max
            and (start > date(1776, 7, 4))
            else None
        )
        records.append(
            (
                series_id,
                provider,
                observed,
                start,
                end,
                known,
                value,
                value is None,
                retrieved_at,
                "real",
            )
        )
    return dimension, records


def parse_french(payload, dataset, url, retrieved_at, since):
    dimensions, records = [], []
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        members = [
            info
            for info in archive.infolist()
            if info.filename.lower().endswith(".csv")
        ]
        if len(members) != 1 or members[0].file_size > 25_000_000:
            raise ValueError("expected one bounded French CSV member")
        content = archive.read(members[0]).decode("utf-8-sig", errors="strict")
    reader = csv.reader(io.StringIO(content))
    header = None
    started = False
    for row in reader:
        token = row[0].strip() if row else ""
        if len(token) != 6 or not token.isascii() or not token.isdigit():
            if started:
                break
            if not token and len(row) > 1:
                header = [cell.strip() for cell in row[1:]]
            continue
        if header is None or len(row) != len(header) + 1:
            raise ValueError(f"missing monthly return header or misaligned row {token}")
        if not started:
            for name in header:
                kind = (
                    "portfolio_total_return"
                    if dataset == "industry_49"
                    else {
                        "RF": "risk_free_return",
                        "Mkt-RF": "market_excess_return",
                    }.get(name, "factor_return")
                )
                dimensions.append((dataset, name, kind, "percent", "USD", "M", url))
        started = True
        year, month = int(token[:4]), int(token[4:])
        period = date(year, month, calendar.monthrange(year, month)[1])
        if period < since:
            continue
        for name, raw in zip(header, row[1:], strict=True):
            value = number(
                raw.strip(), {"-99.99", "-999", "-999.0", "-999.00", "-999.99"}
            )
            if value is not None and dataset == "industry_49" and value < -100:
                raise ValueError(
                    f"industry portfolio return below -100% for {name} in {token}"
                )
            records.append(
                (
                    dataset,
                    name,
                    period,
                    None if value is None else value / 100,
                    value is None,
                    None,
                    retrieved_at,
                    "real",
                )
            )
    if not records:
        raise ValueError("no French monthly rows in requested window")
    return dimensions, records


def parse_sec(payload, retrieved_at, since):
    cik = str(payload["cik"]).zfill(10)
    facts = {}
    for concept, metric in CONCEPTS.items():
        definition = payload["facts"].get("us-gaap", {}).get(concept, {})
        for row in definition.get("units", {}).get("USD", []):
            if row["form"] not in FORMS or iso_day(row["filed"]) < since:
                continue
            end, filed = iso_day(row["end"]), iso_day(row["filed"])
            start = iso_day(row["start"]) if "start" in row else end
            days = (end - start).days + 1
            kind = (
                "instant"
                if "start" not in row
                else "quarter"
                if 75 <= days <= 110
                else "annual"
                if 350 <= days <= 380
                else "duration"
            )
            value = Decimal(str(row["val"]))
            if (
                not value.is_finite()
                or value != value.to_integral_value()
                or start > end
            ):
                raise ValueError(
                    f"malformed SEC period or USD amount: {cik}/{row['accn']}/{concept}"
                )
            # A filing can contain a fact dated after the filing itself. Keep the
            # source snapshot intact and exclude that fact from historical use.
            if end > filed:
                LOG.warning(
                    "skipping SEC fact with period end after filing: %s/%s/%s (%s > %s)",
                    cik,
                    row["accn"],
                    concept,
                    end,
                    filed,
                )
                continue
            key = (cik, row["accn"], concept, "us-gaap", "USD", start, end)
            normalized = (
                *key,
                value,
                metric,
                filed,
                next_day(filed),
                row["form"],
                row.get("fy"),
                row.get("fp"),
                row.get("frame"),
                kind,
                row["form"].endswith("/A"),
                retrieved_at,
                "real",
            )
            if key in facts:
                previous = facts[key]
                if previous[:14] != normalized[:14] or (
                    previous[14] and normalized[14] and previous[14] != normalized[14]
                ):
                    raise ValueError(f"conflicting SEC facts for {key}")
                if not normalized[14]:
                    continue
            facts[key] = normalized
    return (cik, payload["entityName"]), list(facts.values())


def fed_api_key():
    """Prefer the configured runtime credential, with a legacy fallback."""
    return os.getenv("FRED_API") or os.getenv("FRED_API_KEY")


def connection_failure(error):
    cause = error
    while cause:
        if isinstance(cause, socket.gaierror):
            return "DNS resolution failed"
        cause = cause.__cause__
    if isinstance(error, httpx.ProxyError):
        return "proxy connection rejected or unavailable"
    if isinstance(error, httpx.TimeoutException):
        return "request timed out"
    return type(error).__name__


class _CredentialLogFilter(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        clean = re.sub(r"(?i)([?&]api_?key=)[^&\s\\'\"]+", r"\1[REDACTED]", message)
        if clean != message:
            record.msg, record.args = clean, ()
        return True


logging.getLogger("httpx").addFilter(_CredentialLogFilter())


class Downloader:
    def __init__(self, root, client):
        self.root = root
        self.client = client
        self.files = []
        self.last_request = 0.0

    def download(self, name, url, params=None):
        for attempt in range(4):
            time.sleep(max(0, 0.25 - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                response = self.client.get(url, params=params)
            except httpx.RequestError as error:
                if attempt == 3 or isinstance(error, httpx.ProxyError):
                    raise RuntimeError(
                        f"{name}: {connection_failure(error)} accessing {url}"
                    ) from None
            else:
                if response.status_code == 200:
                    break
                if (
                    response.status_code not in {429, 500, 502, 503, 504}
                    or attempt == 3
                ):
                    raise RuntimeError(
                        f"{name}: HTTP {response.status_code} from {url}"
                    )
                retry_after = response.headers.get("Retry-After")
                if (
                    response.status_code == 429
                    and retry_after
                    and (not retry_after.isdecimal() or int(retry_after) > 30)
                ):
                    raise RuntimeError(
                        f"{name}: provider requested a longer retry delay"
                    )
                if retry_after and retry_after.isdecimal():
                    time.sleep(min(30, int(retry_after)))
            time.sleep(2**attempt)
        content = response.content
        (self.root / name).write_bytes(content)
        self.files.append(
            {
                "path": name,
                "source_url": url,
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
        )
        return content


def fetch(
    root,
    provider,
    config,
    since,
    *,
    full_universe=False,
    rights_confirmed=False,
    series_ids=None,
):
    root = Path(root)
    if root.exists():
        raise FileExistsError("snapshot already exists")
    root.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{root.name}-", dir=root.parent))
    try:
        _fetch(
            stage, provider, config, since, full_universe, rights_confirmed, series_ids
        )
        stage.rename(root)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def _fetch(root, provider, config, since, full_universe, rights_confirmed, series_ids):
    if series_ids and provider not in {"FRED", "ALFRED"}:
        raise ValueError("--series applies to FRED and ALFRED only")
    key = fed_api_key()
    agent = os.getenv("SEC_USER_AGENT", "")
    if provider in {"FRED", "ALFRED"}:
        if not key:
            raise ValueError("set FRED_API (or FRED_API_KEY) to a personal API key")
        if not rights_confirmed:
            raise ValueError(
                "review FRED API and series storage rights before confirming acquisition"
            )
    if provider == "FRENCH" and not rights_confirmed:
        raise ValueError(
            "review French library reuse rights before confirming acquisition"
        )
    if provider == "ALPHA_VANTAGE":
        market_key = os.getenv("ALPHA_VANTAGE_API_KEY")
        if not market_key:
            raise ValueError("set ALPHA_VANTAGE_API_KEY to an authorized personal key")
        if not rights_confirmed:
            raise ValueError(
                "confirm Alpha Vantage terms, access and private storage rights"
            )
    if provider == "SEC" and not re.fullmatch(r".+\s[^\s@]+@[^\s@]+\.[^\s@]+", agent):
        raise ValueError(
            "set SEC_USER_AGENT to your application name and contact email"
        )

    with httpx.Client(
        timeout=30,
        headers={
            "User-Agent": agent
            if provider == "SEC"
            else "Financial Risk Intelligence/0.1"
        },
    ) as client:
        download = Downloader(root, client)
        if provider in {"FRED", "ALFRED"}:
            fed = config["fed"]
            series_selection = (
                series_ids or fed["series" if provider == "FRED" else "vintage_series"]
            )
            if len(set(series_selection)) != len(series_selection) or not set(
                series_selection
            ) <= set(fed["series"]):
                raise ValueError("select unique configured Fed series")
            for series in series_selection:
                common = {"series_id": series, "api_key": key, "file_type": "json"}
                metadata = json.loads(
                    download.download(f"{series}-meta.json", f"{FED}/series", common)
                )["seriess"]
                if len(metadata) != 1 or metadata[0]["id"] != series:
                    raise ValueError(f"unexpected series metadata for {series}")
                params = {
                    **common,
                    "observation_start": since.isoformat(),
                    "limit": 100000,
                }
                if provider == "ALFRED":
                    params.update(
                        realtime_start="1776-07-04",
                        realtime_end="9999-12-31",
                        output_type=1,
                    )
                offset = 0
                expected_count = None
                while True:
                    body = json.loads(
                        download.download(
                            f"{series}-{offset}.json",
                            f"{FED}/series/observations",
                            {**params, "offset": offset},
                        )
                    )
                    rows = len(body["observations"])
                    count = body["count"]
                    if expected_count is None:
                        expected_count = count
                    if (
                        body["offset"] != offset
                        or count != expected_count
                        or offset + rows > count
                    ):
                        raise ValueError(f"inconsistent pagination for {series}")
                    if offset + rows == count:
                        break
                    if rows == 0:
                        raise ValueError(f"empty page before end of {series}")
                    offset += rows
        elif provider == "SEC":
            download.download("company-tickers.json", SEC_TICKERS)
            selection = "universe_ciks" if full_universe else "validation_ciks"
            for cik in config["sec"][selection]:
                payload = json.loads(
                    download.download(f"CIK{cik:010}.json", f"{SEC}/CIK{cik:010}.json")
                )
                if payload["cik"] != cik:
                    raise ValueError(f"unexpected Companyfacts CIK for {cik:010}")
        elif provider == "ALPHA_VANTAGE":
            symbols = config["market"]["symbols"]
            if (
                not 0 < len(set(symbols)) == len(symbols)
                or not set(symbols) <= US_SYMBOLS
            ):
                raise ValueError(
                    "select unique symbols from the verified US-listed pilot"
                )
            for symbol in symbols:
                name = f"{symbol}.json"
                body = download.download(
                    name,
                    ALPHA_URL,
                    {
                        "function": "TIME_SERIES_MONTHLY_ADJUSTED",
                        "symbol": symbol,
                        "apikey": market_key,
                    },
                )
                parse_monthly(
                    json.loads(body), symbol, since, download.files[-1]["retrieved_at"]
                )
        elif provider == "FRENCH":
            for dataset, filename in FRENCH_FILES.items():
                download.download(f"{dataset}.zip", FRENCH + filename)
        else:
            raise ValueError(f"unsupported provider {provider}")
    manifest = {
        "classification": "real",
        "provider": provider,
        "since": since.isoformat(),
        "version": "1",
        "files": download.files,
        "licensing": "provider terms apply; local use only",
        "storage_rights_confirmed": rights_confirmed,
        "created_at": datetime.now(UTC).isoformat(),
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def insert_rows(db, table, rows, key_length, *, replace=False):
    # Collapse byte-equivalent normalized records. A conflicting source key aborts refresh.
    unique = {}
    for row in rows:
        key = row[:key_length]
        if key in unique and unique[key] != row:
            raise ValueError(f"conflicting source rows in {table}: {key}")
        unique[key] = row
    if rows:
        columns = zip(*unique.values(), strict=True)
        batch = pa.table({f"field_{i}": values for i, values in enumerate(columns)})
        db.register("_normalized_batch", batch)
        try:
            action = "insert or replace" if replace else "insert"
            db.execute(f"{action} into {table} select * from _normalized_batch")
        finally:
            db.unregister("_normalized_batch")


def load_public(db, root: Path, registry):
    manifest, fingerprint = verified_manifest(root, "real")
    provider = manifest["provider"]
    files = {item["path"]: item for item in manifest["files"]}
    since = iso_day(manifest["since"])

    def read(name):
        return (root / name).read_bytes()

    db.begin()
    try:
        if db.execute(
            "select count(*) from dataset_manifest where fingerprint=?", [fingerprint]
        ).fetchone()[0]:
            db.rollback()
            return
        if provider in {"FRED", "ALFRED"}:
            for name in sorted(files):
                if not name.endswith("-meta.json"):
                    continue
                metadata = json.loads(read(name))["seriess"][0]
                series = metadata["id"]
                pages = [p for p in files if p.startswith(f"{series}-") and p != name]
                if not pages:
                    raise ValueError(f"missing observation payload for {series}")
                if name != f"{series}-meta.json":
                    raise ValueError("Fed series metadata does not match manifest file")
                dimension, _ = parse_fed(
                    metadata, [], provider, files[name]["retrieved_at"]
                )
                rows = [
                    row
                    for page in pages
                    for row in parse_fed(
                        metadata,
                        json.loads(read(page))["observations"],
                        provider,
                        files[page]["retrieved_at"],
                    )[1]
                    if row[2] >= since
                ]
                db.execute(
                    "delete from dim_economic_series where provider=? and series_id=?",
                    [provider, series],
                )
                insert_rows(db, "dim_economic_series", [dimension], 2)
                # Economic key includes vintage start as the fourth column.
                insert_rows(db, "fact_economic_observation", rows, 4, replace=True)
                if provider == "ALFRED":
                    db.execute("""
                        create table if not exists archived_economic_vintage as
                        select ''::varchar as fingerprint, *
                        from fact_economic_observation where false
                    """)
                    insert_rows(
                        db,
                        "archived_economic_vintage",
                        [(fingerprint, *row) for row in rows],
                        5,
                    )
        elif provider == "SEC":
            db.execute("""
                create table if not exists dim_company_ticker (
                    cik varchar, ticker varchar, retrieved_at timestamptz,
                    primary key (cik, ticker, retrieved_at)
                )
            """)
            tickers = {}
            if "company-tickers.json" in files:
                for entry in json.loads(read("company-tickers.json")).values():
                    tickers.setdefault(str(entry["cik_str"]).zfill(10), set()).add(
                        entry["ticker"]
                    )
            for name, file in files.items():
                if name == "company-tickers.json":
                    continue
                company, facts = parse_sec(
                    json.loads(read(name)), file["retrieved_at"], since
                )
                if name != f"CIK{company[0]}.json":
                    raise ValueError("Companyfacts CIK does not match manifest file")
                db.execute("delete from dim_company where cik=?", [company[0]])
                insert_rows(db, "dim_company", [company], 1)
                if company[0] in tickers:
                    insert_rows(
                        db,
                        "dim_company_ticker",
                        [
                            (
                                company[0],
                                ticker,
                                files["company-tickers.json"]["retrieved_at"],
                            )
                            for ticker in sorted(tickers[company[0]])
                        ],
                        3,
                        replace=True,
                    )
                insert_rows(
                    db, "fact_corporate_financial_statement", facts, 7, replace=True
                )
        elif provider == "ALPHA_VANTAGE":
            create_market_table(db)
            if len(files) > 5 or not manifest.get("storage_rights_confirmed"):
                raise ValueError("expected bounded authorized market snapshot")
            for name, file in files.items():
                symbol = Path(name).stem
                if symbol not in US_SYMBOLS:
                    raise ValueError("invalid instrument snapshot filename")
                rows = parse_monthly(
                    json.loads(read(name)), symbol, since, file["retrieved_at"]
                )
                # The API can restate adjusted prices after splits or dividends. Keep the
                # raw snapshot for each retrieval and update the current instrument window.
                db.execute(
                    "delete from fact_instrument_monthly where provider=? and symbol=? and observation_date>=?",
                    [provider, symbol, since],
                )
                insert_rows(db, "fact_instrument_monthly", rows, 3)
        elif provider == "FRENCH":
            for name, file in files.items():
                dataset = Path(name).stem
                series, returns = parse_french(
                    read(name), dataset, file["source_url"], file["retrieved_at"], since
                )
                db.execute(
                    "delete from fact_factor_return where dataset=? and period_end>=?",
                    [dataset, since],
                )
                db.execute("delete from dim_market_series where dataset=?", [dataset])
                insert_rows(db, "dim_market_series", series, 2)
                insert_rows(db, "fact_factor_return", returns, 3)
        else:
            raise ValueError(f"unsupported provider {provider}")
        db.executemany(
            "insert or replace into data_source_registry values (?, ?)",
            [(name, json.dumps(details)) for name, details in registry.items()],
        )
        record_snapshot(db, manifest, fingerprint)
        db.commit()
    except Exception:
        db.rollback()
        raise

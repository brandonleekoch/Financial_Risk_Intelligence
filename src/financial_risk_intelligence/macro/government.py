"""Bounded, credential-free downloads from BLS, Treasury and the Federal Reserve Board."""

import csv
import io
import json
from datetime import UTC, datetime

import httpx
import pandas as pd

from .data import observations, snapshot

BLS = {
    "CUUR0000SA0": ("CPI-U all items, U.S. city average", "index_1982_84_100", "NSA"),
    "CUSR0000SA0": ("CPI-U all items, U.S. city average", "index_1982_84_100", "SA"),
    "CUSR0000SA0L1E": (
        "CPI-U all items less food and energy",
        "index_1982_84_100",
        "SA",
    ),
    "LNS14000000": ("Civilian unemployment rate, age 16 and older", "percent", "SA"),
    "CES0000000001": ("Total nonfarm payroll employment", "thousand_persons", "SA"),
}
MATURITIES = {
    "3 Mo": "3m",
    "6 Mo": "6m",
    "1 Yr": "1y",
    "2 Yr": "2y",
    "5 Yr": "5y",
    "10 Yr": "10y",
    "20 Yr": "20y",
    "30 Yr": "30y",
}
BLS_BASE = "https://api.bls.gov/publicAPI/v2/timeseries/data"
TREASURY_BASE = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates"
)


def parse_bls(body, series, start, end):
    if body.get("status") != "REQUEST_SUCCEEDED" or body.get("message"):
        raise ValueError("BLS returned a failure or coverage warning")
    results = body.get("Results", {}).get("series", [])
    if len(results) != 1 or results[0]["seriesID"] != series:
        raise ValueError("unexpected BLS series")
    rows = [
        (item["year"], item["period"][1:], item["value"])
        for item in results[0]["data"]
        if item["period"] in {f"M{i:02}" for i in range(1, 13)}
    ]
    frame = pd.DataFrame(rows, columns=["year", "month", "value"])
    frame["date"] = (
        pd.to_datetime(frame.year + "-" + frame.month, format="%Y-%m")
        + pd.offsets.MonthEnd()
    )
    actual = pd.DatetimeIndex(frame.date.sort_values())
    expected = pd.date_range(f"{start}-01-31", f"{end}-12-31", freq="ME")
    values = pd.to_numeric(frame.value.replace({"-": None, "": None}))
    if not actual.equals(expected) or not values.dropna().gt(0).all():
        raise ValueError("BLS has incomplete, duplicate or invalid monthly records")
    return observations(series, frame.date, values)


def parse_treasury(payload, year):
    frame = pd.read_csv(io.BytesIO(payload))
    dates = pd.to_datetime(frame.Date, format="%m/%d/%Y")
    if not len(dates) or not dates.dt.year.eq(year).all() or dates.duplicated().any():
        raise ValueError("invalid Treasury dates")
    rows = []
    for original, maturity in MATURITIES.items():
        numeric = (
            pd.to_numeric(frame[original])
            if original in frame
            else pd.Series(float("nan"), index=frame.index)
        )
        if not numeric.dropna().between(-10, 40).all():
            raise ValueError("unexpected Treasury yield units")
        rows.append(observations(f"ust_{maturity}", dates, numeric))
    return pd.concat(rows, ignore_index=True)


FED_G17 = "https://www.federalreserve.gov/releases/g17/related_data/US3_IP.csv"
FED_SERIES = {
    "AIP_SA_IX": ("Industrial production, total", "SA"),
    "AIP_IX": ("Industrial production, total", "NSA"),
}


def parse_g17(payload, start, end):
    raw = list(csv.reader(io.StringIO(payload.decode("utf-8-sig"))))
    header = next(
        (row for row in raw if row[:3] == ["INDICATOR", "INDICATOR Name", "Base_Per"]),
        None,
    )
    if header is None or ["FREQ", "M"] not in raw:
        raise ValueError("invalid Board G.17 structure or frequency")
    idx = (
        pd.to_datetime(header[3:], format="%Y-%m", errors="raise")
        + pd.offsets.MonthEnd()
    )
    if idx.has_duplicates or not idx.is_monotonic_increasing:
        raise ValueError("invalid Board G.17 dates")
    mask = (idx.year >= start) & (idx.year <= end)
    expected = pd.date_range(f"{start}-01-31", f"{end}-12-31", freq="ME")
    if not idx[mask].equals(expected):
        raise ValueError("incomplete Board G.17 coverage")
    frames, meta = [], []
    for key, (definition, sa) in FED_SERIES.items():
        rows = [row for row in raw if row and row[0] == key]
        if len(rows) != 1 or len(rows[0]) != len(header) or not rows[0][2].isdigit():
            raise ValueError("invalid Board G.17 index row")
        values = pd.to_numeric(
            pd.Series(rows[0][3:]).replace({"": None, "-": None, "ND": None})
        )
        if not values[mask].dropna().gt(0).all():
            raise ValueError("invalid Board G.17 index levels")
        frames.append(observations(key, idx[mask], values[mask]))
        meta.append((key, definition, "M", f"index_{rows[0][2]}_100", sa))
    return pd.concat(frames, ignore_index=True), meta


def bounded_get(client, url, params=None):
    chunks, size = [], 0
    with client.stream("GET", url, params=params) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > 2_000_000:
                raise ValueError("government response exceeded two megabytes")
            chunks.append(chunk)
        return b"".join(chunks), str(response.url)


def acquire(root, providers, start, end):
    if root.exists():
        raise ValueError("choose a new government snapshot directory")
    if not 1990 <= start <= end < datetime.now(UTC).year or end - start >= 9:
        raise ValueError("choose 1–9 complete years, from 1990 onward")
    if (
        not providers
        or set(providers) - {"BLS", "TREASURY", "FED_BOARD"}
        or len(set(providers)) != len(providers)
    ):
        raise ValueError("providers must be unique BLS, TREASURY or FED_BOARD")
    frames, sources, metadata = [], [], {}
    with httpx.Client(timeout=25, follow_redirects=False) as client:
        for provider in providers:
            keys = {
                "BLS": list(BLS),
                "TREASURY": range(start, end + 1),
                "FED_BOARD": ["g17"],
            }[provider]
            for key in keys:
                if provider == "BLS":
                    url, params = (
                        f"{BLS_BASE}/{key}",
                        {"startyear": start, "endyear": end},
                    )
                elif provider == "FED_BOARD":
                    url, params = FED_G17, None
                else:
                    url = f"{TREASURY_BASE}/daily-treasury-rates.csv/{key}/all"
                    params = {
                        "type": "daily_treasury_yield_curve",
                        "field_tdr_date_value": key,
                        "page": "",
                        "_format": "csv",
                    }
                payload, final_url = bounded_get(client, url, params)
                retrieved_at = datetime.now(UTC).isoformat()
                if provider == "BLS":
                    rows = parse_bls(json.loads(payload), key, start, end)
                    definition, unit, sa = BLS[key]
                    series = [(key, definition, "M", unit, sa)]
                elif provider == "FED_BOARD":
                    rows, series = parse_g17(payload, start, end)
                else:
                    rows = parse_treasury(payload, key)
                    series = [
                        (
                            f"ust_{maturity}",
                            f"Daily Treasury par yield {label}",
                            "D",
                            "percent_yield",
                            "NSA",
                        )
                        for label, maturity in MATURITIES.items()
                    ]
                dataset, rights = {
                    "BLS": (
                        "Public Data API v2",
                        "BLS public-domain data; cite publisher and retrieval",
                    ),
                    "TREASURY": (
                        "Daily Treasury Par Yield Curve Rates",
                        "U.S. government yield statistics; cite Treasury",
                    ),
                    "FED_BOARD": (
                        "G.17 total industrial production (SDDS)",
                        "Board-produced statistics; cite Board, non-Board material excluded",
                    ),
                }[provider]
                filename = (
                    f"{provider.lower()}-{key}.{'json' if provider == 'BLS' else 'csv'}"
                )
                sources.append(
                    (
                        filename,
                        payload,
                        {
                            "file": filename,
                            "publisher": provider,
                            "dataset": dataset,
                            "url": final_url,
                            "retrieved_at": retrieved_at,
                            "method": "GET",
                        },
                    )
                )
                frames.append(
                    rows.assign(source_file=filename, retrieved_at=retrieved_at)
                )
                for name, definition, freq, unit, sa in series:
                    metadata[name] = {
                        "series": name,
                        "definition": definition,
                        "frequency": freq,
                        "unit": unit,
                        "seasonal_adjustment": sa,
                        "publisher": provider,
                        "dataset": dataset,
                        "url": url,
                        "revision_policy": "latest retrieved snapshot",
                        "availability": "unknown historical availability",
                        "rights": rights,
                        "transformation": "native source values; no scale conversion on load",
                    }
    return snapshot(
        root,
        pd.concat(frames, ignore_index=True),
        pd.DataFrame(metadata.values()),
        "government_macro",
        config={"start": start, "end": end},
        sources=sources,
    )

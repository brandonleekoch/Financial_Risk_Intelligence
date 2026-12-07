"""Versioned economic snapshots, release-aware queries and synthetic economy."""

import hashlib
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..warehouse import quoted_list, record_snapshot, verified_manifest

VARS = [
    "growth",
    "inflation",
    "unemployment",
    "policy",
    "credit_spread",
    "housing_growth",
]
MONTHLY = {
    **{name: "decimal" for name in VARS},
    "employment_growth": "decimal",
    "treasury_3m": "decimal_yield",
    "treasury_2y": "decimal_yield",
    "treasury_10y": "decimal_yield",
    "slope": "decimal_yield_difference",
    "price_index": "index_100",
    "housing_index": "index_100",
    "output_index": "index_100",
    "financial_conditions": "index",
}
DATES = ["observation", "initial_publication", "vintage", "revision", "available_on"]
SCHEMA_VERSION = 1


def observations(
    series, index, values, *, publication=None, revision=None, release_no=None
):
    index = pd.DatetimeIndex(index)

    def date(x):
        return pd.DatetimeIndex(x if x is not None else [pd.NaT] * len(index))

    first, revised = date(publication), date(revision)
    vintage = revised.where(revised.notna(), first)
    return pd.DataFrame(
        {
            "series": series,
            "observation": index,
            "value": np.asarray(values, dtype=float),
            "initial_publication": first,
            "vintage": vintage,
            "revision": revised,
            "available_on": vintage + pd.Timedelta(days=1),
            "release_no": pd.array([release_no] * len(index), dtype="Int8"),
        }
    )


def simulate(months, seed, *, start="1965-01-31"):
    """Stylized persistent economy with common and idiosyncratic innovations."""
    if not 100 <= months <= 1200 or seed < 0:
        raise ValueError("require 100–1200 months and nonnegative seed")
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=months, freq="ME", name="observation")
    truth = np.empty((months, 7))
    previous = np.array([0.002, 0.002, 0.05, 0.035, 0.018, 0.002])
    regime = False
    for i, shocks in enumerate(rng.normal(size=(months, 6))):
        if rng.random() < (0.19 if regime else 0.035):
            regime = not regime
        growth = (
            0.002 + 0.44 * (previous[0] - 0.002) - 0.010 * regime + 0.004 * shocks[0]
        )
        inflation = (
            0.0022
            + 0.66 * (previous[1] - 0.0022)
            + 0.0006 * regime
            + 0.0018 * shocks[1]
        )
        unemployment = (
            0.05
            + 0.91 * (previous[2] - 0.05)
            - 0.25 * (growth - 0.002)
            + 0.0014 * shocks[2]
        )
        policy = (
            0.033
            + 0.91 * (previous[3] - 0.033)
            + 0.38 * (inflation - 0.0022)
            - 0.045 * (unemployment - 0.05)
            + 0.002 * shocks[3]
        )
        spread = (
            0.018
            + 0.78 * (previous[4] - 0.018)
            + 0.006 * regime
            - 0.13 * (growth - 0.002)
            + 0.0025 * shocks[4]
        )
        housing = (
            0.002
            + 0.55 * (previous[5] - 0.002)
            + 0.38 * (growth - 0.002)
            - 0.04 * (policy - 0.033)
            + 0.005 * shocks[5]
        )
        previous = np.array(
            [
                growth,
                inflation,
                np.clip(unemployment, 0.015, 0.30),
                np.clip(policy, 0.0, 0.25),
                np.clip(spread, 0.001, 0.25),
                housing,
            ]
        )
        truth[i] = [*previous, regime]
    frame = pd.DataFrame(truth, index=dates, columns=[*VARS, "recession"])
    frame["recession"] = frame.recession.astype(bool)
    frame["employment_growth"] = (
        0.001 - 0.4 * frame.unemployment.diff().fillna(0) + rng.normal(0, 0.001, months)
    )
    frame["treasury_3m"] = frame.policy + 0.0005
    frame["treasury_2y"] = 0.8 * frame.policy + 0.010 + rng.normal(0, 0.001, months)
    frame["treasury_10y"] = (
        0.5 * frame.policy
        + 0.023
        - 0.16 * (frame.credit_spread - 0.018)
        + rng.normal(0, 0.0014, months)
    )
    frame["slope"] = frame.treasury_10y - frame.treasury_3m
    for level, rate in [
        ("price_index", "inflation"),
        ("housing_index", "housing_growth"),
        ("output_index", "growth"),
    ]:
        frame[level] = 100 * np.exp(frame[rate].cumsum())
    frame["financial_conditions"] = (frame.credit_spread - 0.018) * 50 + (
        frame.policy - 0.033
    ) * 10
    releases, metadata = [], []
    quarterly = frame.output_index.resample("QE").mean().iloc[: months // 3]
    for name, series, freq, unit in [
        *((n, frame[n], "M", unit) for n, unit in MONTHLY.items()),
        ("gdp_quarterly", quarterly, "Q", "synthetic_index_100"),
    ]:
        lag = (
            28
            if freq == "Q"
            else 20
            if name in {"growth", "output_index", "housing_index", "housing_growth"}
            else 12
        )
        if name in {"policy", "treasury_3m", "treasury_2y", "treasury_10y", "slope"}:
            lag = 0
        scale = max(float(series.std()) * 0.09, 1e-5)
        pub = series.index + pd.Timedelta(days=lag)
        error = rng.normal(0, scale, len(series)) if lag else np.zeros(len(series))
        releases.append(
            observations(
                name, series.index, series + error, publication=pub, release_no=1
            )
        )
        if lag:
            releases.extend(
                [
                    observations(
                        name,
                        series.index,
                        series + error * 0.33,
                        publication=pub,
                        revision=pub + pd.Timedelta(days=60),
                        release_no=2,
                    ),
                    observations(
                        name,
                        series.index,
                        series,
                        publication=pub,
                        revision=pub + pd.Timedelta(days=180),
                        release_no=3,
                    ),
                ]
            )
        metadata.append(
            {
                "series": name,
                "definition": name.replace("_", " "),
                "frequency": freq,
                "unit": unit,
                "seasonal_adjustment": "synthetic",
                "publisher": "FRI simulator",
                "dataset": "macro-1",
                "url": None,
                "revision_policy": "scheduled synthetic revisions"
                if lag
                else "unrevised",
                "availability": "next day after dated release",
                "rights": "synthetic research and publication",
                "transformation": "native value; *_growth and inflation are monthly log changes",
            }
        )
    return (
        pd.concat(releases, ignore_index=True),
        pd.DataFrame(metadata),
        frame.reset_index(),
    )


def snapshot(
    root, rows, metadata, classification, *, truth=None, config=None, sources=None
):
    root.mkdir(parents=True, exist_ok=False)
    files = []
    series = (
        rows.groupby("series")
        .agg(
            first_observation=("observation", "min"),
            last_observation=("observation", "max"),
            versions=("observation", "size"),
        )
        .reset_index()
    )
    metadata = metadata.merge(series, on="series", how="left", validate="one_to_one")
    metadata["url"] = metadata["url"].astype("string")
    rows = rows.reindex(
        columns=[
            *rows.columns.drop(["source_file", "retrieved_at"], errors="ignore"),
            "source_file",
            "retrieved_at",
        ]
    )
    rows[["source_file", "retrieved_at"]] = rows[
        ["source_file", "retrieved_at"]
    ].astype("string")
    payloads = {"observations.parquet": rows, "series.parquet": metadata}
    if truth is not None:
        payloads["truth.parquet"] = truth
    for name, frame in payloads.items():
        path = root / name
        frame.to_parquet(path, index=False, compression="zstd")
        files.append(
            {
                "path": name,
                "rows": len(frame),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    for name, payload, _ in sources or []:
        path = root / name
        path.write_bytes(payload)
        files.append({"path": name, "sha256": hashlib.sha256(payload).hexdigest()})
    manifest = {
        "classification": classification,
        "version": SCHEMA_VERSION,
        "config": config or {},
        "files": files,
        "sources": [meta for _, _, meta in sources or []],
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def generate(root, months, seed):
    rows, metadata, truth = simulate(months, seed)
    return snapshot(
        root,
        rows,
        metadata,
        "synthetic_macro",
        truth=truth,
        config={"months": months, "seed": seed, "version": "macro-1"},
    )


@dataclass(frozen=True)
class Snapshot:
    db: object
    fingerprint: str
    manifest: dict

    def asof(self, cutoff):
        return self.db.execute(
            """
            select series, observation, value, available_on, vintage
            from macro.observations
            where fingerprint = ? and available_on <= ?::date and value is not null
            qualify row_number() over (partition by series, observation order by vintage desc) = 1
            order by observation, series
            """,
            [self.fingerprint, cutoff],
        ).df()

    def targets(self, release):
        if release not in {"first", "final"}:
            raise ValueError("unknown target release")
        order = "asc" if release == "first" else "desc"
        return self.db.execute(
            f"""
            select series, observation, value, available_on
            from macro.observations where fingerprint = ? and value is not null
            qualify row_number() over (partition by series, observation order by release_no {order}) = 1
            order by observation, series
            """,
            [self.fingerprint],
        ).df()


def load(db, root, classification):
    root = root.resolve()
    manifest, fingerprint = verified_manifest(root, classification)
    expected = {entry["path"]: entry.get("rows") for entry in manifest["files"]}
    if manifest["version"] != SCHEMA_VERSION or not {
        "series.parquet",
        "observations.parquet",
    } <= set(expected):
        raise ValueError("invalid macro snapshot manifest")
    metadata = pd.read_parquet(root / "series.parquet")
    rows = pd.read_parquet(root / "observations.parquet")
    if (
        len(rows) != expected["observations.parquet"]
        or len(metadata) != expected["series.parquet"]
    ):
        raise ValueError("macro snapshot row count mismatch")
    known = rows.available_on.notna()
    first = rows.initial_publication
    if (
        rows.observation.isna().any()
        or metadata.series.duplicated().any()
        or not set(rows.series) <= set(metadata.series)
        or rows.duplicated(["series", "observation", "vintage"]).any()
        or np.isinf(rows.value).any()
        or (first.notna() & first.lt(rows.observation)).any()
        or (rows.revision.notna() & (first.isna() | rows.revision.le(first))).any()
        or not known.equals(rows.vintage.notna())
        or not rows.loc[known, "available_on"]
        .eq(rows.loc[known, "vintage"] + pd.Timedelta(days=1))
        .all()
        or not rows.vintage.fillna(pd.Timestamp.min)
        .eq(rows.revision.fillna(first).fillna(pd.Timestamp.min))
        .all()
    ):
        raise ValueError("invalid macro observations, duplicate keys or release dates")
    if classification == "synthetic_macro" and (
        not known.all() or "truth.parquet" not in expected
    ):
        raise ValueError(
            "synthetic observations require dated releases and isolated outcomes"
        )
    if classification == "government_macro" and (
        known.any() or "truth.parquet" in expected
    ):
        raise ValueError(
            "government snapshot must declare unknown historical availability"
        )
    db.begin()
    try:
        db.execute(
            "create schema if not exists macro; create schema if not exists macro_simulation"
        )
        for table, data in [("series", metadata), ("observations", rows)]:
            db.register("incoming_macro", data.assign(fingerprint=fingerprint))
            try:
                db.execute(
                    f"create table if not exists macro.{table} as select * from incoming_macro where false"
                )
                db.execute(
                    f"delete from macro.{table} where fingerprint = ?", [fingerprint]
                )
                db.execute(
                    f"insert into macro.{table} by name select * from incoming_macro"
                )
            finally:
                db.unregister("incoming_macro")
        if classification == "synthetic_macro":
            truth_path = quoted_list([str(root / "truth.parquet")])
            db.execute(
                f"create or replace view macro_simulation.outcomes as select * from read_parquet({truth_path})"
            )
            if (
                db.execute("select count(*) from macro_simulation.outcomes").fetchone()[
                    0
                ]
                != expected["truth.parquet"]
            ):
                raise ValueError("synthetic outcome count mismatch")
        record_snapshot(db, manifest, fingerprint)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return Snapshot(db, fingerprint, manifest)


def transform(series, frequency, operation):
    periods = {"M": 12, "Q": 4, "D": 1}
    if (
        frequency not in periods
        or not series.index.is_monotonic_increasing
        or series.index.has_duplicates
    ):
        raise ValueError("invalid frequency or chronology")
    if frequency == "D" and operation in {"yoy", "annualized_quarter"}:
        raise ValueError("daily YoY needs a declared matched-day methodology")
    if frequency in {"M", "Q"}:
        series = series.asfreq("ME" if frequency == "M" else "QE")
    if operation in {"pp", "bp"}:
        return series.diff() * (100 if operation == "pp" else 10000)
    if operation == "rolling3":
        return series.rolling(3).mean()
    if operation == "log":
        if (series.dropna() <= 0).any():
            raise ValueError("log difference requires positive levels")
        return np.log(series).diff()
    if operation not in {"growth", "yoy", "annualized_quarter"} or (
        operation == "annualized_quarter" and frequency != "Q"
    ):
        raise ValueError("incompatible economic transformation")
    if (series.dropna() <= 0).any():
        raise ValueError("growth requires positive level values")
    lag = periods[frequency] if operation == "yoy" else 1
    return (series / series.shift(lag)) ** (
        4 if operation == "annualized_quarter" else 1
    ) - 1


def mixed_panel(rows, origins, series):
    """At each origin, take the newest eligible period then its newest vintage."""
    output = []
    for origin in pd.DatetimeIndex(origins):
        eligible = rows[rows.available_on.le(origin) & rows.series.isin(series)]
        latest = eligible.sort_values(["observation", "vintage"]).drop_duplicates(
            "series", keep="last"
        )
        value = latest.set_index("series").value.reindex(series)
        output.append(value.rename(origin))
    return pd.DataFrame(output, columns=series).rename_axis("origin")

"""Synthetic daily market snapshots and validated financial time series."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..warehouse import quoted_list, record_snapshot, verified_manifest

FACTORS = ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "Mom"]
INVESTABLE = {
    "total_return",
    "portfolio_total_return",
    "price_return",
    "risk_free_return",
}
PER_YEAR = {"B": 252, "M": 12}


def validate_series(values, frequency, kind="total_return"):
    if frequency not in PER_YEAR or kind not in INVESTABLE | {
        "market_excess_return",
        "factor_return",
        "excess_return",
    }:
        raise ValueError("unsupported frequency or return classification")
    index = values.index
    if (
        not isinstance(index, pd.DatetimeIndex)
        or index.hasnans
        or not index.is_unique
        or not index.is_monotonic_increasing
    ):
        raise ValueError("expected unique ascending dates")
    if values.empty or not np.isfinite(values.to_numpy(dtype=float)).all():
        raise ValueError("empty, missing or nonfinite returns")
    expected = pd.date_range(
        index[0], index[-1], freq="B" if frequency == "B" else "ME"
    )
    if not index.equals(expected):
        raise ValueError("missing or off-calendar observations")
    if kind in INVESTABLE and (values.to_numpy() < -1).any():
        raise ValueError("return below -100%")
    return values


def price_returns(prices, frequency, *, logarithmic=False):
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any():
        raise ValueError("prices must be positive and finite")
    validate_series(prices, frequency, "excess_return")
    relative = (prices / prices.shift(1)).iloc[1:]
    return np.log(relative) if logarithmic else relative - 1


def excess_returns(asset, risk_free, frequency):
    validate_series(asset, frequency)
    validate_series(risk_free, frequency, "risk_free_return")
    if not asset.index.equals(risk_free.index):
        raise ValueError("asset and risk-free dates must match")
    return asset - risk_free


def wealth(returns, kind="total_return"):
    if (
        kind not in INVESTABLE
        or not np.isfinite(returns.to_numpy()).all()
        or (returns.to_numpy() < -1).any()
    ):
        raise ValueError("wealth requires finite investable returns at or above -100%")
    return (1 + returns).cumprod()


def performance(returns, frequency, kind="total_return", window=63):
    if window < 1:
        raise ValueError("window must be positive")
    validate_series(returns, frequency, kind)
    curve = wealth(returns, kind)
    drawdown = curve / curve.cummax().clip(lower=1) - 1
    rolling = (1 + returns).rolling(window)
    return pd.DataFrame(
        {
            "return": returns,
            "wealth": curve,
            "drawdown": drawdown,
            "rolling_return": rolling.apply(np.prod, raw=True) - 1,
            "rolling_volatility_annual": returns.rolling(window).std()
            * np.sqrt(PER_YEAR[frequency]),
            "trailing_peak_drawdown": curve / curve.rolling(window).max() - 1,
        }
    )


def annualized_return(returns, frequency, kind="total_return"):
    validate_series(returns, frequency, kind)
    return float(
        wealth(returns, kind).iloc[-1] ** (PER_YEAR[frequency] / len(returns)) - 1
    )


def compound_blocks(returns, days):
    """Nonoverlapping block returns with buy-and-hold within each block."""
    if not 1 <= days <= 21:
        raise ValueError("horizon must be 1–21 simulated weekdays")
    validate_series(returns, "B")
    blocks = len(returns) // days
    if not blocks:
        raise ValueError("not enough returns for one horizon block")
    used = blocks * days
    values = returns.iloc[:used].to_numpy().reshape(blocks, days, returns.shape[1])
    return pd.DataFrame(
        np.prod(1 + values, axis=1) - 1,
        index=returns.index[days - 1 : used : days],
        columns=returns.columns,
    )


def episodes(curve):
    """Full peak, trough and recovery episodes, including an initial capital peak."""
    records = []
    peak, peak_date, trough, trough_date, underwater = 1.0, pd.NaT, 1.0, pd.NaT, 0
    for day, value in curve.items():
        if value >= peak or np.isclose(value, peak, rtol=1e-12, atol=0):
            if underwater:
                records.append(
                    (peak_date, trough_date, day, trough / peak - 1, underwater)
                )
            peak, peak_date, trough, underwater = max(peak, value), day, value, 0
        else:
            underwater += 1
            if value < trough:
                trough, trough_date = value, day
    if underwater:
        records.append((peak_date, trough_date, pd.NaT, trough / peak - 1, underwater))
    return pd.DataFrame(
        records,
        columns=["peak", "trough", "recovery", "drawdown", "underwater_periods"],
    )


def simulate(days, assets, scenario, seed):
    if not 240 <= days <= 10000 or not 2 <= assets <= 40 or seed < 0:
        raise ValueError("invalid synthetic dimensions or seed")
    if scenario not in {"normal", "clustered"}:
        raise ValueError("unknown market scenario")
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2000-01-03", periods=days, freq="B", name="date")
    names = [f"SYN{i:02d}" for i in range(1, assets + 1)]
    beta = rng.normal(0, 0.26, (len(FACTORS), assets))
    beta[0] = rng.uniform(0.65, 1.4, assets)
    fixed_scale = np.array([0.009, 0.004, 0.004, 0.003, 0.003, 0.004])
    residual_scale = rng.uniform(0.005, 0.013, assets)
    innovations = rng.standard_normal((days, len(FACTORS) + assets + 1))
    clustered = scenario == "clustered"
    if clustered:
        innovations *= np.sqrt(5 / rng.chisquare(7, size=(days, 1)))
    factor_path = np.empty((days, len(FACTORS)))
    noise = np.empty((days, assets))
    states = np.empty((days, 4))
    h, elevated = 1.0, False
    jumps = {int(days * 0.32): -0.055, int(days * 0.76): -0.08} if clustered else {}
    for t, draws in enumerate(innovations):
        if clustered and rng.random() < (0.045 if elevated else 0.009):
            elevated = not elevated
        correlation = (0.40 if elevated else 0.12) if clustered else 0.12
        multiplier = 1.55 if elevated else 1.0
        factor_path[t] = np.sqrt(h) * multiplier * fixed_scale * draws[: len(FACTORS)]
        shock = jumps.get(t, 0.0)
        factor_path[t, 0] += 0.00022 + shock
        common = np.sqrt(correlation) * draws[-1]
        independent = np.sqrt(1 - correlation) * draws[len(FACTORS) : -1]
        noise[t] = np.sqrt(h) * multiplier * residual_scale * (common + independent)
        # Standardized innovations govern next-period variance, never the current forecast inputs.
        states[t] = h, elevated, correlation, shock
        if clustered:
            h = (
                0.045
                + (0.88 + 0.075 * draws[0] ** 2) * h
                + 0.045 * draws[0] ** 2 * h * (draws[0] < 0)
            )
    rf = np.full(days, 0.00008)
    returns = pd.DataFrame(
        rf[:, None] + factor_path @ beta + noise, index=dates, columns=names
    )
    validate_series(returns, "B")
    factors = pd.DataFrame(factor_path, index=dates, columns=FACTORS).assign(RF=rf)
    truth = pd.DataFrame(
        states,
        index=dates,
        columns=["variance_multiplier", "elevated", "idio_correlation", "shock"],
    )
    exposures = pd.DataFrame(
        beta.T, index=pd.Index(names, name="asset"), columns=FACTORS
    )
    return returns, factors, truth, exposures


def generate(root, *, days, assets, scenario, seed):
    returns, factors, truth, exposures = simulate(days, assets, scenario, seed)
    root.mkdir(parents=True, exist_ok=False)
    files = []
    assets_long = returns.reset_index().melt(
        "date", var_name="asset", value_name="return_decimal"
    )
    for name, frame in [
        ("returns", assets_long.set_index(["date", "asset"])),
        ("factors", factors),
        ("states", truth),
        ("exposures", exposures),
    ]:
        path = root / f"{name}.parquet"
        frame.to_parquet(path, compression="zstd")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        files.append({"path": path.name, "rows": len(frame), "sha256": digest})
    manifest = {
        "classification": "synthetic_market",
        "version": 1,
        "calendar": "Monday–Friday, no holiday exclusions",
        "currency": "USD",
        "frequency": "B",
        "return_type": "total_return",
        "unit": "decimal",
        "config": {"days": days, "assets": assets, "scenario": scenario, "seed": seed},
        "files": files,
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def load(db, root):
    root = Path(root).resolve()
    manifest, fingerprint = verified_manifest(root, "synthetic_market")
    files = {entry["path"]: entry["rows"] for entry in manifest["files"]}
    expected = {
        "returns.parquet",
        "factors.parquet",
        "states.parquet",
        "exposures.parquet",
    }
    if (
        set(files) != expected
        or manifest.get("unit") != "decimal"
        or manifest.get("frequency") != "B"
    ):
        raise ValueError("unexpected synthetic market schema or units")
    db.begin()
    try:
        db.execute("create schema if not exists market_simulation")
        for name, relation in {
            "returns": "research.synthetic_market_returns",
            "factors": "research.synthetic_market_factors",
            "states": "market_simulation.states",
            "exposures": "market_simulation.exposures",
        }.items():
            file = f"{name}.parquet"
            db.execute(
                f"create or replace view {relation} as select * from read_parquet({quoted_list([str(root / file)])})"
            )
            if (
                db.execute(f"select count(*) from {relation}").fetchone()[0]
                != files[file]
            ):
                raise ValueError(f"row count mismatch: {file}")
        rows = db.execute(
            "select date, asset, return_decimal from research.synthetic_market_returns order by date, asset"
        ).df()
        returns = rows.pivot(index="date", columns="asset", values="return_decimal")
        validate_series(returns, "B")
        factors = (
            db.execute("select * from research.synthetic_market_factors order by date")
            .df()
            .set_index("date")
        )
        validate_series(factors, "B", "factor_return")
        cfg = manifest["config"]
        if not returns.index.equals(factors.index) or returns.shape != (
            cfg["days"],
            cfg["assets"],
        ):
            raise ValueError("unaligned synthetic return panel")
        record_snapshot(db, manifest, fingerprint)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return returns, factors, manifest, fingerprint

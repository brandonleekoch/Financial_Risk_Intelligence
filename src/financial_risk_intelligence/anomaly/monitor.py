"""Reference-fixed drift measures, delayed performance and controlled experiments."""

from time import perf_counter

import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon
from scipy.stats import ks_2samp, wasserstein_distance
from threadpoolctl import threadpool_limits

from ..market_risk.report import chart
from ..synthetic import write_part
from ..warehouse import quoted_list
from .evaluation import by_family, metrics
from .features import CATEGORIES, NUMERIC, build, connect, raw_source, read_features
from .lifecycle import dump
from .models import is_probability, portable_score
from .simulation import balance


def psi(reference, current):
    a, b = np.asarray(reference, float), np.asarray(current, float)
    if (
        a.shape != b.shape
        or a.ndim != 1
        or not len(a)
        or (a < 0).any()
        or (b < 0).any()
        or not np.isfinite([a, b]).all()
    ):
        raise ValueError("invalid drift histogram")
    p, q = (a + 0.5) / (a.sum() + 0.5 * len(a)), (b + 0.5) / (b.sum() + 0.5 * len(b))
    return float(np.sum((q - p) * np.log(q / p)))


def measures(reference, comparison, limits):
    rows = []
    for key in [*NUMERIC, "score"]:
        ref = reference[key].dropna().to_numpy(float)
        cur = comparison[key].dropna().to_numpy(float)
        row = {
            "feature": key,
            "kind": "prediction" if key == "score" else "numeric",
            "reference_missing": reference[key].isna().mean(),
            "comparison_missing": comparison[key].isna().mean(),
        }
        if len(ref) and len(cur):
            bins = np.r_[
                -np.inf, np.unique(np.quantile(ref, np.arange(0.1, 1, 0.1))), np.inf
            ]
            ks = ks_2samp(
                ref, cur, method="exact" if min(len(ref), len(cur)) < 10 else "asymp"
            )
            row.update(
                reference_mean=float(ref.mean()),
                comparison_mean=float(cur.mean()),
                reference_sd=float(ref.std()),
                comparison_sd=float(cur.std()),
                outside_reference_range=float(
                    ((cur < ref.min()) | (cur > ref.max())).mean()
                ),
                psi=psi(np.histogram(ref, bins)[0], np.histogram(cur, bins)[0]),
                ks=float(ks.statistic),
                ks_p=float(ks.pvalue),
                wasserstein=float(wasserstein_distance(ref, cur)),
            )
        row["drift_flag"] = bool(
            row.get("psi", 0) > limits["psi"]
            or abs(row["comparison_missing"] - row["reference_missing"])
            > limits["missing"]
        )
        rows.append(row)
    for key in CATEGORIES:
        a = reference[key].fillna("<missing>").value_counts()
        b = comparison[key].fillna("<missing>").value_counts()
        levels = sorted(set(a.index) | set(b.index))
        p, q = a.reindex(levels, fill_value=0), b.reindex(levels, fill_value=0)
        js = float(jensenshannon(p + 0.5, q + 0.5, base=2) ** 2)
        rows.append(
            {
                "feature": key,
                "kind": "categorical",
                "js_divergence": js,
                "new_categories": ",".join(
                    sorted(set(b.index) - set(a.index) - {"<missing>"})
                ),
                "reference_missing": reference[key].isna().mean(),
                "comparison_missing": comparison[key].isna().mean(),
                "drift_flag": bool(
                    js > limits["js"]
                    or abs(comparison[key].isna().mean() - reference[key].isna().mean())
                    > limits["missing"]
                ),
            }
        )
    return pd.DataFrame(rows)


def monitor(
    store,
    selector,
    features,
    output,
    *,
    since,
    until=None,
    raw=None,
    asof=None,
    label_delay=30,
    limit=8000,
    psi_limit=0.2,
    js_limit=0.1,
    missing_limit=0.1,
    compare=None,
):
    if (
        not 100 <= limit <= 60000
        or label_delay < 0
        or min(psi_limit, js_limit, missing_limit) <= 0
    ):
        raise ValueError("invalid monitoring workload or effect-size thresholds")
    start = perf_counter()
    info, fingerprint, files = read_features(features)
    v = store.resolve(selector)
    model, validation, reference_file = store.verify(v)
    ref = pd.read_parquet(reference_file)
    criteria = {"psi": psi_limit, "js": js_limit, "missing": missing_limit}
    dates = [
        pd.Timestamp(since),
        pd.Timestamp(until)
        if until
        else pd.Timestamp(info["last"]) + pd.Timedelta(seconds=1),
    ]
    if dates[1] <= dates[0]:
        raise ValueError("monitoring period must be nonempty")
    with connect() as db, threadpool_limits(limits=2):
        db.execute(
            f"create temp view observed as select * from read_parquet({quoted_list(files)})"
        )
        volumes = db.execute(
            """
            select date_trunc('day',timestamp) as day,count(*) n from observed
            where timestamp>=? and timestamp<? group by day order by day
        """,
            dates,
        ).df()
        frame = db.execute(
            """
            select * from observed where timestamp>=? and timestamp<? order by hash(transaction_id,913),transaction_id limit ?
        """,
            [*dates, limit],
        ).df()
        if frame.empty:
            raise ValueError("no comparison observations")
        frame["score"] = portable_score(model, frame)
        frame["alert"] = frame.score.ge(model["threshold"])
        drift = measures(ref, frame, criteria)
        recorded = {
            "n": len(frame),
            "population": int(volumes.n.sum()),
            "alert_rate": float(frame.alert.mean()),
            "reference_alert_rate": float(ref.score.ge(model["threshold"]).mean()),
            "threshold": model["threshold"],
            "score_mean": float(frame.score.mean()),
            "inference_failures": 0,
        }
        if compare:
            challenger = store.resolve(compare)
            alternate, _, _ = store.verify(challenger)
            other = portable_score(alternate, frame) >= alternate["threshold"]
            recorded.update(
                comparison_version=str(challenger.version),
                alert_disagreement=float((other != frame.alert).mean()),
            )
        performance = {}
        families = []
        if raw is not None:
            if asof is None:
                raise ValueError("matured monitoring requires an explicit as-of date")
            manifest, source, _, truth = raw_source(raw)
            if source != info["source_fingerprint"]:
                raise ValueError("monitoring truth does not match feature snapshot")
            delay = pd.Timestamp(asof) - pd.Timedelta(days=label_delay)
            usable = frame[frame.timestamp <= delay]
            db.register("matured_predictions", usable)
            severity = (
                "severity"
                if manifest["classification"] == "synthetic_anomaly"
                else "'legacy'"
            )
            labels = db.execute(f"""
              select p.*,y.scenario,{severity} as severity from matured_predictions p
              join read_parquet({quoted_list(truth)}) y using (transaction_id)
            """).df()
            if len(labels) != len(usable):
                raise ValueError("missing matured source labels")
            out = metrics(
                labels.scenario.ne("ordinary"),
                labels.score,
                model["threshold"],
                is_probability(model["name"]),
            )
            performance = {
                "asof": str(asof),
                "label_delay_days": label_delay,
                "eligible": len(usable),
                "immature": len(frame) - len(usable),
                **out,
            }
            families = by_family(labels, model["threshold"], model["name"])
    elapsed = perf_counter() - start
    output.mkdir(parents=True, exist_ok=False)
    drift.to_csv(output / "feature_and_score_drift.csv", index=False)
    volumes.to_csv(output / "daily_volume.csv", index=False)
    pd.DataFrame(families).to_csv(output / "matured_family_detection.csv", index=False)
    observed_days = max(1, (dates[1].ceil("D") - dates[0].floor("D")).days)
    ref_period = validation["bounds"]
    ref_population = validation["datasets"]["population"]["train"]
    ref_days = max(
        1,
        (
            pd.Timestamp(ref_period["validation"]) - pd.Timestamp(ref_period["start"])
        ).days,
    )
    record = {
        "feature_fingerprint": fingerprint,
        "training_fingerprint": v.tags["training_fingerprint"],
        "comparison_source_fingerprint": info["source_fingerprint"],
        "version": str(v.version),
        "reference_rows": len(ref),
        "reference_start": ref_period["start"],
        "reference_end": ref_period["validation"],
        "comparison_start": str(dates[0]),
        "comparison_end": str(dates[1]),
        "reference_events_per_day": ref_population / ref_days,
        "comparison_events_per_day": int(volumes.n.sum()) / observed_days,
        "thresholds": criteria,
        **recorded,
        "matured_performance": performance,
        "drift_flags": int(drift.drift_flag.sum()),
        "seconds": elapsed,
    }
    dump(output / "manifest.json", record)
    numeric = drift.dropna(subset=["psi"]).nlargest(10, "psi")
    if len(numeric):
        chart(
            output,
            "monitoring_drift",
            lambda ax: numeric.set_index("feature").psi.plot.barh(ax=ax),
            "Monitoring population stability",
            "PSI",
            "Feature",
        )
    return record


def controlled(raw, output, seed=127, mode="shift", since=None):
    """Recompute the ledger after explicit synthetic interventions."""
    manifest, origin, parts, truth = raw_source(raw)
    n = manifest["config"]["transactions"]
    if (
        manifest["classification"] != "synthetic_anomaly"
        or n > 100000
        or mode not in {"shift", "control", "malformed"}
    ):
        raise ValueError(
            "controlled drift is bounded to enhanced snapshots with <=100,000 events"
        )
    with connect() as db:
        events = db.execute(
            f"select * from read_parquet({quoted_list([p for p, _ in parts])}) order by transaction_id"
        ).df()
        labels = db.execute(
            f"select * from read_parquet({quoted_list(truth)}) order by transaction_id"
        ).df()
    result = events.merge(labels, on="transaction_id", validate="one_to_one")
    date = pd.Timestamp(since) if since else pd.Timestamp("2017-04-01")
    threshold = int(date.timestamp())
    rng = np.random.default_rng(seed)
    if mode != "control":
        eligible = result.timestamp.ge(date)
        ordinary = eligible & result.scenario.eq("ordinary")
        hits = ordinary & (rng.random(len(result)) < 0.48)
        result.loc[hits, "amount_cents"] = (
            (result.loc[hits, "amount_cents"] * 1.9).round().astype("int64")
        )
        result.loc[ordinary & (rng.random(len(result)) < 0.62), "channel"] = "online"
        result.loc[
            ordinary & result.direction.eq("debit") & (rng.random(len(result)) < 0.26),
            "category",
        ] = "luxury"
        result.loc[ordinary & (rng.random(len(result)) < 0.18), "region"] = None
        intense = eligible & result.scenario.ne("ordinary")
        result.loc[intense, "amount_cents"] = (
            (result.loc[intense, "amount_cents"] * 1.45).round().astype("int64")
        )
        repeat = result[ordinary].sample(frac=0.28, random_state=seed).copy()
        repeat["transaction_id"] = np.arange(n, n + len(repeat))
        max_date = pd.Timestamp(manifest["panel_end_exclusive"]) - pd.Timedelta(
            seconds=1
        )
        repeat["timestamp"] = (repeat.timestamp + pd.Timedelta(seconds=31)).clip(
            upper=max_date
        )
        reversed_mask = rng.random(len(repeat)) < 0.13
        repeat.loc[reversed_mask, "scenario"] = "rapid_reversal"
        repeat.loc[reversed_mask, "severity"] = "higher"
        repeat.loc[reversed_mask, "direction"] = np.where(
            repeat.loc[reversed_mask, "direction"].eq("debit"), "credit", "debit"
        )
        result = pd.concat([result, repeat], ignore_index=True)
        stamp = result.timestamp.astype("datetime64[s]").astype("int64").to_numpy()
        assert np.any(stamp >= threshold)
        result["balance_after_cents"] = balance(
            result.transaction_id.to_numpy(),
            result.borrower_id.to_numpy(),
            stamp,
            result.amount_cents.to_numpy(),
            result.direction.eq("credit").to_numpy(),
        )
        if mode == "malformed":
            result.loc[result.timestamp.idxmax(), "amount_cents"] = 0
    output.mkdir(parents=True, exist_ok=False)
    files = [
        write_part(
            output,
            "fact_financial_transaction",
            0,
            {key: result[key] for key in events},
        ),
        write_part(
            output, "transaction_truth", 0, {key: result[key] for key in labels}
        ),
    ]
    config = {
        **manifest["config"],
        "transactions": len(result),
        "control_mode": mode,
        "drift_since": str(date),
        "reference_fingerprint": origin,
        "intervention_seed": seed,
    }
    dump(output / "manifest.json", {**manifest, "config": config, "files": files})
    return config


def drift_demo(store, selector, raw, root, *, since, asof, seed=127):
    root.mkdir(parents=True, exist_ok=False)
    rows = []
    for mode in ("control", "shift", "malformed"):
        directory = root / mode
        source, features = directory / "raw", directory / "features"
        controlled(raw, source, seed, mode, since)
        try:
            build(source, features)
        except ValueError as error:
            if mode != "malformed":
                raise
            rows.append({"mode": mode, "rejected": True, "reason": str(error)})
            continue
        result = monitor(
            store,
            selector,
            features,
            directory / "monitor",
            since=since,
            raw=source,
            asof=asof,
            label_delay=30,
            compare="challenger" if selector == "champion" else "champion",
        )
        rows.append({"mode": mode, "rejected": False, **result})
    dump(root / "comparison.json", rows)
    return rows

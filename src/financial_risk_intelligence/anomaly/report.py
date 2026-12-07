"""Bounded temporal anomaly comparison, artifacts and MLflow run logging."""

import json
import resource
import sys
import warnings
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..market_risk.report import chart
from ..warehouse import quoted_list
from .evaluation import (
    by_family,
    capacities,
    curves,
    fixed_threshold,
    metrics,
    uncertainty,
)
from .features import (
    INPUTS,
    KEYS,
    SCHEMA,
    audit,
    connect,
    raw_source,
    read_features,
    registry,
)
from .lifecycle import code_version, dump, versions
from .models import (
    DEPLOYABLE,
    MODELS,
    artifact,
    calibrate,
    convert_score,
    encode,
    encoded_names,
    explain,
    fit_model,
    is_probability,
    portable_score,
    raw_score,
    validate_artifact,
)
from .simulation import FAMILIES


def bounds_of(info):
    start = pd.Timestamp(info["first"]).floor("D")
    end = pd.Timestamp(info["last"]).ceil("D") + pd.Timedelta(seconds=1)
    days = (end - start).days
    return {
        "start": str(start),
        "validation": str(start + pd.Timedelta(days=int(days * 0.55))),
        "test": str(start + pd.Timedelta(days=int(days * 0.76))),
        "end": str(end),
    }


def sampled(db, info, files, truth, bounds, train_size, eval_size, seed):
    source = quoted_list(files)
    raw = quoted_list(truth)
    db.execute(f"create temp view events as select * from read_parquet({source})")
    severity = (
        "severity"
        if info["source_classification"] == "synthetic_anomaly"
        else "'legacy'"
    )
    db.execute(f"""
        create temp view labels as select transaction_id,scenario,{severity} as severity
        from read_parquet({raw})
    """)
    counts = db.execute(
        """
        select case when timestamp < ?::timestamp then 'train'
                    when timestamp < ?::timestamp then 'validation' else 'test' end as split,count(*)
        from events group by split
    """,
        [bounds["validation"], bounds["test"]],
    ).fetchall()
    splits = {}
    for name, lower, upper, n in [
        ("train", "start", "validation", train_size),
        ("validation", "validation", "test", eval_size),
        ("test", "test", "end", eval_size),
    ]:
        scope = db.execute(
            """
            with sample as (select * from events where timestamp>=?::timestamp and timestamp<?::timestamp
                  order by hash(transaction_id,?),transaction_id limit ?)
            select sample.*,labels.scenario,labels.severity from sample left join labels using (transaction_id)
            order by timestamp,transaction_id
        """,
            [bounds[lower], bounds[upper], seed, n],
        ).df()
        if (
            scope.empty
            or scope.scenario.isna().any()
            or scope.transaction_id.duplicated().any()
        ):
            raise ValueError("missing or ambiguous evaluation labels")
        scope["anomaly"] = scope.scenario.ne("ordinary")
        splits[name] = scope
    return splits, {str(k): int(v) for k, v in counts}


def feature_importance(fitted, test, probability, calibration, seed):
    rng = np.random.default_rng(seed)
    sample = test.sample(n=min(1200, len(test)), random_state=seed).copy()
    y = sample.anomaly.to_numpy()
    base = convert_score(raw_score(fitted, sample), calibration)
    reference = metrics(y, base, 0.0, probability)["average_precision"]
    result = []
    for key in INPUTS:
        permuted = sample.copy()
        permuted[key] = rng.permutation(permuted[key].to_numpy())
        value = metrics(
            y, convert_score(raw_score(fitted, permuted), calibration), 0.0, probability
        )["average_precision"]
        result.append(
            {
                "model": fitted["name"],
                "feature": key,
                "permutation_ap_drop": reference - value
                if reference is not None and value is not None
                else None,
            }
        )
    return result


def train(
    raw,
    features,
    output,
    store,
    *,
    seed=127,
    train_size=50000,
    eval_size=30000,
    lof_size=2500,
    review=0.01,
    holdout="duplicate_payment",
    selected=None,
    absolute=(20, 100),
):
    if (
        not 200 <= train_size <= 150000
        or not 100 <= eval_size <= 60000
        or not 100 <= lof_size <= 5000
        or seed < 0
    ):
        raise ValueError("invalid anomaly sampling limits")
    if holdout not in FAMILIES:
        raise ValueError(
            "choose a held-out family from the enhanced transaction contract"
        )
    if not 0 < review <= 0.2 or not absolute or min(absolute) < 1:
        raise ValueError("invalid review budget")
    start = perf_counter()
    source, raw_fingerprint, _, truth = raw_source(raw)
    info, feature_fingerprint, files = read_features(features)
    if info["source_fingerprint"] != raw_fingerprint:
        raise ValueError("training truth does not match feature snapshot")
    output.mkdir(parents=True, exist_ok=False)
    bounds = bounds_of(info)
    with connect(output / ".spill") as db:
        splits, populations = sampled(
            db, info, files, truth, bounds, train_size, eval_size, seed
        )
    families, periods, _ = audit(raw)
    families.to_csv(output / "family_audit.csv", index=False)
    periods.to_csv(output / "monthly_prevalence.csv", index=False)
    dataset = {
        "source": source["classification"],
        "population": populations,
        "sample_sizes": {k: len(v) for k, v in splits.items()},
        "sample_positives": {k: int(v.anomaly.sum()) for k, v in splits.items()},
    }
    names = tuple(selected or MODELS)
    if len(set(names)) != len(names) or set(names) - set(MODELS):
        raise ValueError("unknown or duplicated detector")
    (
        metadata,
        comparisons,
        family,
        alerts,
        rocs,
        capacity,
        unseen,
        importance,
        losses,
    ) = ([] for _ in range(9))
    score_distributions, pca_examples = [], []
    registered = {}
    versions_data = versions()
    with threadpool_limits(limits=2):
        for name in names:
            try:
                with store.run(
                    name,
                    tags={
                        "data_fingerprint": raw_fingerprint,
                        "classification": source["classification"],
                        "schema": SCHEMA,
                        "code_sha": code_version() or "unknown",
                    },
                ) as run:
                    fit_start = perf_counter()
                    training = splits["train"]
                    if not is_probability(name):
                        training = training[KEYS + INPUTS]
                    with warnings.catch_warnings(record=True) as captured:
                        warnings.simplefilter("always")
                        model, n = fit_model(
                            name, training, seed, lof_sample=lof_size, holdout=holdout
                        )
                    fit_warnings = [str(w.message) for w in captured][:8]
                    fit_time = perf_counter() - fit_start
                    probability = is_probability(name)
                    # Calibrate on older validation dates; freeze threshold on the later dates.
                    val = splits["validation"]
                    midpoint = (
                        pd.Timestamp(bounds["validation"])
                        + (
                            pd.Timestamp(bounds["test"])
                            - pd.Timestamp(bounds["validation"])
                        )
                        / 2
                    )
                    calibration_rows = val[val.timestamp.lt(midpoint)]
                    threshold_rows = val[val.timestamp.ge(midpoint)]
                    if name == "heldout_ridge":
                        calibration_rows = calibration_rows[
                            calibration_rows.scenario.ne(holdout)
                        ]
                        threshold_rows = threshold_rows[
                            threshold_rows.scenario.ne(holdout)
                        ]
                    if calibration_rows.empty or threshold_rows.empty:
                        raise ValueError(
                            "validation chronology lacks calibration or threshold rows"
                        )
                    calibration = (
                        calibrate(
                            raw_score(model, calibration_rows), calibration_rows.anomaly
                        )
                        if probability
                        else None
                    )
                    threshold = fixed_threshold(
                        convert_score(raw_score(model, threshold_rows), calibration),
                        review,
                    )
                    timing = perf_counter()
                    model_metrics = {}
                    for split, frame in splits.items():
                        if split == "train" and name == "lof":
                            # Reference inlier scores are incomparable to novelty scores.
                            continue
                        if split == "train" and name == "heldout_ridge":
                            frame = frame[frame.scenario.ne(holdout)]
                        p = convert_score(raw_score(model, frame), calibration)
                        m = metrics(frame.anomaly, p, threshold, probability)
                        model_metrics[split] = m
                        comparisons.append({"model": name, "split": split, **m})
                        for key, value in m.items():
                            if isinstance(value, (int, float)) and np.isfinite(value):
                                store.client.log_metric(
                                    run.info.run_id, f"{split}.{key}", value
                                )
                        if split == "test":
                            test = frame[
                                KEYS + ["anomaly", "scenario", "severity"]
                            ].assign(score=p)
                    score_time = perf_counter() - timing
                    family.extend(by_family(test, threshold, name))
                    capacity.append(
                        capacities(test, absolute=absolute).assign(model=name)
                    )
                    rocs.extend(curves(test.anomaly, test.score, name, probability))
                    mixed = test[test.scenario.isin(["ordinary", holdout])]
                    unseen.append(
                        {
                            "model": name,
                            "excluded_from_supervised_training": name
                            == "heldout_ridge",
                            "family": holdout,
                            **metrics(
                                mixed.anomaly, mixed.score, threshold, probability
                            ),
                        }
                    )
                    if name == "pca":
                        top = test.nlargest(25, "score")
                        x = encode(splits["test"].loc[top.index], model["encoder"])
                        residual = (
                            x
                            - model["estimator"].inverse_transform(
                                model["estimator"].transform(x)
                            )
                        ) ** 2
                        fields = encoded_names(model["encoder"])
                        for transaction_id, row in zip(
                            top.transaction_id, residual, strict=True
                        ):
                            for k in np.argsort(-row, kind="stable")[:4]:
                                pca_examples.append(
                                    {
                                        "transaction_id": int(transaction_id),
                                        "encoded_feature": fields[k],
                                        "squared_residual": float(row[k]),
                                    }
                                )
                    forecast = test.score.to_numpy()
                    targets = test.anomaly.to_numpy()
                    boxes = pd.DataFrame(
                        {
                            "class": np.where(targets, "injected", "ordinary"),
                            "score": forecast,
                        }
                    )
                    for group, block in boxes.groupby("class"):
                        quantiles = block.score.quantile(
                            [0, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1]
                        )
                        score_distributions.extend(
                            {"model": name, "class": group, "quantile": q, "score": p}
                            for q, p in quantiles.items()
                        )
                    t = model_metrics["test"]
                    for price in (2.0, 8.0, 20.0):
                        for miss in (25.0, 100.0):
                            losses.append(
                                {
                                    "model": name,
                                    "cost_per_review_usd": price,
                                    "penalty_per_miss_usd": miss,
                                    "review_budget_cost_usd": price
                                    * (t["fp"] + t["tp"]),
                                    "hypothetical_total_usd": price
                                    * (t["fp"] + t["tp"])
                                    + miss * t["fn"],
                                    "flagged_anomaly_amount_cents": int(
                                        test.loc[
                                            test.anomaly & test.score.ge(threshold),
                                            "amount_cents",
                                        ].sum()
                                    ),
                                }
                            )
                    if name in {"ridge", "isolation_forest", "pca"}:
                        importance.extend(
                            feature_importance(
                                model, splits["test"], probability, calibration, seed
                            )
                        )
                    context = {
                        "bounds": bounds,
                        "datasets": dataset,
                        "inputs": INPUTS,
                        "schema": SCHEMA,
                        "feature_registry": registry(),
                        "training_fingerprint": raw_fingerprint,
                        "feature_fingerprint": feature_fingerprint,
                        "threshold": threshold,
                        "review_cap": review,
                        "calibration": calibration,
                        "holdout": holdout if name == "heldout_ridge" else None,
                        "dependencies": versions_data,
                        "seed": seed,
                        "python": sys.version.split()[0],
                        "model_family": name,
                        "fit_rows": n,
                        "fit_seconds": fit_time,
                        "fit_warnings": fit_warnings,
                        "scoring_seconds": score_time,
                        "peak_rss_kib_linux": resource.getrusage(
                            resource.RUSAGE_SELF
                        ).ru_maxrss,
                        "metrics": model_metrics,
                        "gates": {},
                    }
                    est = model.get("estimator")
                    parameters = est.get_params() if est is not None else model["rules"]
                    if name == "ridge":
                        context["borrower_cluster_ap_interval95"] = uncertainty(
                            test, seed
                        )
                    if name in DEPLOYABLE:
                        folder = output / "candidates" / name
                        folder.mkdir(parents=True)
                        writable = validate_artifact(
                            artifact(model, calibration, threshold)
                        )
                        dump(folder / "model.json", writable)
                        reloaded = validate_artifact(
                            json.loads((folder / "model.json").read_text())
                        )
                        p = portable_score(reloaded, splits["test"])
                        delta = float(np.max(np.abs(p - test.score)))
                        context["portable_max_abs_error"] = delta
                        context["gates"] = {
                            "temporal": all(
                                splits[left].timestamp.max()
                                < splits[right].timestamp.min()
                                for left, right in [
                                    ("train", "validation"),
                                    ("validation", "test"),
                                ]
                            ),
                            "finite_scores": bool(np.isfinite(p).all()),
                            "threshold_verified": bool(np.isfinite(threshold)),
                            "portable_parity": bool(delta <= 1e-10),
                            "complete_evaluation": all(
                                model_metrics[s]["n"] > 0
                                for s in ("train", "validation", "test")
                            ),
                        }
                        ref = splits["train"].sample(
                            n=min(5000, len(splits["train"])), random_state=seed
                        )
                        ref[KEYS + INPUTS].assign(
                            score=portable_score(reloaded, ref)
                        ).to_parquet(folder / "reference.parquet", index=False)
                        top = test[test.score.ge(threshold)].nlargest(80, "score")
                        if len(top):
                            reason = explain(reloaded, splits["test"].loc[top.index])
                            alert_frame = top.drop(
                                columns=["scenario", "severity", "anomaly"]
                            ).join(reason)
                            alerts.append(alert_frame.assign(model=name))
                        dump(folder / "evaluation.json", context)
                        store.client.log_artifacts(
                            run.info.run_id, str(folder), artifact_path="model"
                        )
                    store.client.log_dict(run.info.run_id, context, "evaluation.json")
                    store.client.log_dict(
                        run.info.run_id, parameters, "parameters.json"
                    )
                    for key, value in {
                        "seed": seed,
                        "fit_rows": n,
                        "threshold": threshold,
                        "feature_fingerprint": feature_fingerprint,
                    }.items():
                        store.client.log_param(run.info.run_id, key, value)
                    metadata.append(
                        {
                            "model": name,
                            "status": "complete",
                            "run_id": run.info.run_id,
                            "fit_rows": n,
                            "fit_seconds": fit_time,
                            "fit_warnings": fit_warnings,
                            "score_seconds": score_time,
                        }
                    )
                if name in DEPLOYABLE:
                    v = store.register(run.info.run_id)
                    registered[name] = {
                        "version": str(v.version),
                        "run_id": v.run_id,
                        **store.validate(str(v.version)),
                    }
            except (ValueError, RuntimeError, FloatingPointError) as error:
                metadata.append(
                    {"model": name, "status": "failed", "reason": str(error)}
                )
    frames = {
        "training_runs": pd.DataFrame(metadata),
        "metrics": pd.DataFrame(comparisons),
        "family_detection": pd.DataFrame(family),
        "unseen_family": pd.DataFrame(unseen),
        "review_cost": pd.DataFrame(losses),
        "feature_importance": pd.DataFrame(importance),
        "score_distributions": pd.DataFrame(score_distributions),
        "pca_reconstruction_examples": pd.DataFrame(pca_examples),
    }
    for group, items in [
        ("review_capacity", capacity),
        ("roc_pr_calibration", rocs),
        ("alert_examples", alerts),
    ]:
        if items:
            frames[group] = pd.concat(items, ignore_index=True)
    for name, frame in frames.items():
        frame.to_csv(output / f"{name}.csv", index=False)
    dump(output / "feature_registry.json", registry())
    if "roc_pr_calibration" in frames:
        points = frames["roc_pr_calibration"]
        subset = points[
            points.kind.eq("pr")
            & points.model.isin(
                ["stat_context", "isolation_forest", "lof", "pca", "ridge", "boosted"]
            )
        ]
        if not subset.empty:

            def draw(ax):
                for key, part in subset.groupby("model"):
                    ax.plot(part.x, part.y, label=key)
                ax.legend(fontsize=8)

            chart(
                output,
                "precision_recall",
                draw,
                "Synthetic test precision–recall",
                "Recall",
                "Precision",
            )
    if "review_capacity" in frames:
        cap = frames["review_capacity"].query(
            "window=='overall' and setting_type=='fraction'"
        )
        picked = cap[
            cap.model.isin(
                ["ridge", "stat_context", "boosted", "lof", "isolation_forest"]
            )
        ]
        if len(picked):
            chart(
                output,
                "alert_capacity",
                lambda ax: picked.pivot(
                    index="setting", columns="model", values="precision"
                ).plot(ax=ax),
                "Retrospective alert review capacity",
                "Review share",
                "Precision",
            )
    if len(periods):
        prev = (
            periods.assign(abnormal=periods.n.where(periods.scenario.ne("ordinary"), 0))
            .groupby("month")[["n", "abnormal"]]
            .sum()
        )
        chart(
            output,
            "class_prevalence",
            lambda ax: (prev.abnormal / prev.n).plot(ax=ax),
            "Synthetic injected prevalence",
            "Month",
            "Share",
        )
    if len(frames["feature_importance"]):
        ranking = (
            frames["feature_importance"]
            .query("model=='ridge'")
            .nlargest(10, "permutation_ap_drop")
        )
        if len(ranking):
            chart(
                output,
                "feature_importance",
                lambda ax: ranking.set_index("feature").permutation_ap_drop.plot.barh(
                    ax=ax
                ),
                "Ridge permutation importance",
                "Decrease in average precision",
                "Feature",
            )
    if len(frames["score_distributions"]):
        quantiles = frames["score_distributions"].query("model=='ridge'")
        if len(quantiles):
            chart(
                output,
                "score_distributions",
                lambda ax: quantiles.pivot(
                    index="quantile", columns="class", values="score"
                ).plot(ax=ax),
                "Ridge score quantiles",
                "Quantile",
                "Score",
            )
    if len(frames["family_detection"]):
        f = frames["family_detection"].query(
            "kind=='scenario' and model=='ridge' and label!='ordinary'"
        )
        if len(f):
            chart(
                output,
                "family_detection",
                lambda ax: f.groupby("label").alert_rate.mean().plot.barh(ax=ax),
                "Ridge alert rate by scenario",
                "Alert rate",
                "Family",
            )
    records = {
        "data_fingerprint": raw_fingerprint,
        "feature_fingerprint": feature_fingerprint,
        "schema": SCHEMA,
        "parameters": {
            "seed": seed,
            "review": review,
            "lof_size": lof_size,
            "train_size": train_size,
            "eval_size": eval_size,
            "holdout": holdout,
            "absolute_review_counts": absolute,
        },
        "bounds": bounds,
        "datasets": dataset,
        "dependencies": versions_data,
        "code_sha": code_version(),
        "models": metadata,
        "registered": registered,
        "seconds": perf_counter() - start,
        "rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "storage_bytes": sum(
            p.stat().st_size for p in output.rglob("*") if p.is_file()
        ),
        "files": sorted(p.name for p in output.iterdir() if not p.name.startswith("."))
        + ["manifest.json"],
    }
    dump(output / "manifest.json", records)
    if not any(row["status"] == "complete" for row in metadata):
        raise ValueError("all anomaly runs failed")
    return records

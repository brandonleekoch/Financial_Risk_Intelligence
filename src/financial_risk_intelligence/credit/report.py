"""Reproducible credit experiment and machine-readable portfolio reports."""

import json
import resource
import subprocess
import sys
from dataclasses import asdict
from importlib.metadata import version
from time import perf_counter

import matplotlib
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import precision_recall_curve, roc_curve
from threadpoolctl import threadpool_limits

from ..warehouse import load_synthetic, verified_manifest
from .cohorts import (
    FEATURES,
    describe,
    feature_names,
    label,
    landmarks,
    partition,
    terminal_outcomes,
)
from .finance import (
    errors,
    expected_cents,
    exposure_predictions,
    hazard_backtest,
    hazard_model,
    incidence,
    migration,
    portfolio,
    risk_sets,
)
from .models import loss_predictions, metrics, pd_experiment

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402

MODEL_VERSION = "credit-1"


def save(frame, root, name):
    frame.to_csv(root / f"{name}.csv", index=False)


def chart(frame, x, y, group, root, name):
    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    for key, part in frame.groupby(group, observed=True):
        ax.plot(part[x], part[y], label=key)
    ax.set(xlabel=x.replace("_", " "), ylabel=y.replace("_", " "))
    if not frame.empty:
        ax.legend(fontsize=8)
    fig.savefig(root / f"{name}.png", dpi=130)
    plt.close(fig)


def curves(test, predictions, root):
    roc, pr, calibration = [], [], []
    for name, p in predictions.items():
        frame = pd.DataFrame({"pd": p, "default": test.default.to_numpy(dtype=int)})
        frame["decile"] = pd.cut(frame.pd, np.linspace(0, 1, 11), include_lowest=True)
        reliability = (
            frame.groupby("decile", observed=True)
            .agg(
                predicted=("pd", "mean"),
                observed=("default", "mean"),
                n=("default", "size"),
            )
            .reset_index()
        )
        calibration.append(reliability.assign(model=name))
        if frame.default.nunique() == 2:
            fpr, tpr, _ = roc_curve(frame.default, p)
            precision, recall, _ = precision_recall_curve(frame.default, p)
            roc.append(pd.DataFrame({"fpr": fpr, "tpr": tpr, "model": name}))
            pr.append(
                pd.DataFrame({"recall": recall, "precision": precision, "model": name})
            )
    save(pd.concat(calibration), root, "calibration")
    chart(pd.concat(calibration), "predicted", "observed", "model", root, "calibration")
    if roc:
        for parts, x, y, name in [
            (roc, "fpr", "tpr", "roc"),
            (pr, "recall", "precision", "pr"),
        ]:
            table = pd.concat(parts)
            save(table, root, name)
            chart(table, x, y, "model", root, name)


def lift(test, p):
    risk = pd.DataFrame({"pd": p, "default": test.default.to_numpy(dtype=int)})
    risk["band"] = (
        pd.qcut(risk.pd, 10, duplicates="drop") if risk.pd.nunique() > 1 else "all"
    )
    table = (
        risk.groupby("band", observed=True)
        .agg(n=("default", "size"), defaults=("default", "sum"), mean_pd=("pd", "mean"))
        .sort_index(ascending=False)
    )
    table["lift"] = (
        table.defaults / table.n / risk.default.mean() if risk.default.sum() else np.nan
    )
    table["gain"] = (
        table.defaults.cumsum() / risk.default.sum() if risk.default.sum() else np.nan
    )
    return table.reset_index()


def uncertainty(rows, p, seed, repetitions=100):
    """Resample entire borrower histories, conditional on trained models and cutoffs."""
    groups = (
        pd.DataFrame(
            {
                "borrower": rows.borrower_id.to_numpy(),
                "sq_error": (rows.default.to_numpy(float) - p) ** 2,
            }
        )
        .groupby("borrower")
        .sq_error.agg(["sum", "size"])
    )
    if len(groups) < 2:
        return None
    rng = np.random.default_rng(seed)
    error, size = groups["sum"].to_numpy(), groups["size"].to_numpy()
    results = []
    for _ in range(repetitions):
        draw = rng.integers(len(groups), size=len(groups))
        results.append(error[draw].sum() / size[draw].sum())
    return np.quantile(results, [0.025, 0.975]).tolist()


def explain(models, validation, test, names, seed, root):
    logistic = models["ridge_logistic"]
    design, fit = logistic.steps[0][1], logistic.steps[-1][1]
    save(
        pd.DataFrame(
            {
                "feature": design.get_feature_names_out(),
                "coefficient": fit.coef_[0],
                "odds_ratio": np.exp(fit.coef_[0]),
            }
        ),
        root,
        "logistic_coefficients",
    )
    explanation = validation.sample(n=min(4000, len(validation)), random_state=seed)
    result = permutation_importance(
        models["boosted_7"],
        explanation[names],
        explanation.default.astype(int),
        scoring="neg_brier_score",
        n_repeats=3,
        random_state=seed,
    )
    save(
        pd.DataFrame(
            {
                "feature": names,
                "mean_brier_increase": result.importances_mean,
                "std": result.importances_std,
            }
        ),
        root,
        "permutation_importance",
    )
    card = models["scorecard"]
    bins = []
    for j, (name, table) in enumerate(card.tables.items()):
        edge = card.edges.get(name)
        bins.append(
            table.rename_axis("bin")
            .reset_index()
            .assign(
                feature=name,
                iv=table.iv_contribution.sum(),
                points=-card.points_to_double
                / np.log(2)
                * table.woe.to_numpy()
                * card.model.coef_[0, j],
                edges=str(edge.tolist()) if edge is not None else "",
                pooled=",".join(sorted(card.pool[name])),
            )
        )
    save(pd.concat(bins), root, "scorecard_bins")
    points = card.points(test[names])
    points["score"] = points.sum(axis=1)
    points["score_pd"] = card.pd_from_score(points.score)
    points["loan_id"] = test.loan_id
    points["cutoff"] = test.cutoff
    return points


def segments(test, predictions, threshold):
    records = []
    for key in ("product", "cutoff", "borrower_seen", "risk_band"):
        for value, group in test.groupby(key, observed=True):
            candidates = (
                predictions
                if key == "product"
                else {"selected": predictions["selected"]}
            )
            for name, p in candidates.items():
                records.append(
                    {
                        "segment": key,
                        "group": str(value),
                        "model": name,
                        **metrics(group.default, p.loc[group.index], threshold),
                    }
                )
    return pd.DataFrame(records)


def run_cohort(db, cohort, months, stride, limits, panel_end, terminal, seed, root):
    root.mkdir()
    names = feature_names(cohort)
    candidates = landmarks(db, cohort, panel_end - pd.Timedelta(days=1), stride)
    landmark_columns = candidates.columns
    rows = label(candidates, terminal, months, panel_end)
    del candidates
    splits = partition(rows, limits)
    train, validation, test = (
        splits[key].copy() for key in ("train", "validation", "test")
    )
    if min(map(len, (train, validation, test))) == 0:
        raise ValueError(f"empty {cohort} split; adjust dates, horizon or stride")
    meta = {name: describe(part) for name, part in splits.items()}
    meta["all_landmarks"] = describe(rows)
    meta["excluded_immature"] = int((~rows.mature).sum())
    meta["excluded_mature_purge_or_outside_boundaries"] = int(
        rows.mature.sum() - sum(map(len, splits.values()))
    )
    # The test observation boundary also caps recoveries for conditional evaluation.
    test["lgd"] = test.lgd.where(test.recovery_end.lt(limits[2]))
    test["loss_mature"] &= (test.horizon_end + pd.DateOffset(months=6)).lt(limits[2])
    test["borrower_seen"] = test.borrower_id.isin(
        pd.concat([train.borrower_id, validation.borrower_id])
    )
    models, predict, pd_meta = pd_experiment(train, validation, names, seed)
    threshold = pd_meta["threshold"]
    predictions = predict(test)
    meta["pd"] = {
        **pd_meta,
        "test": {
            name: metrics(test.default, p, threshold) for name, p in predictions.items()
        },
    }
    meta["pd"]["test_selected_brier_borrower_bootstrap_95"] = uncertainty(
        test, predictions["selected"], seed
    )
    test["pd"] = predictions["selected"]
    test["risk_band"] = pd.cut(
        test.pd,
        [-np.inf, 0.02, 0.05, 0.10, np.inf],
        labels=["≤2%", "2–5%", "5–10%", ">10%"],
    )
    save(
        segments(
            test,
            {k: pd.Series(p, index=test.index) for k, p in predictions.items()},
            threshold,
        ),
        root,
        "pd_segments",
    )
    save(lift(test, test.pd.to_numpy()), root, "lift")
    curves(test, predictions, root)
    points = explain(models, validation, test, names, seed, root)

    survival = hazard_model(train, months)
    observed = {"all": incidence(risk_sets(rows, months))}
    for product, group in rows.groupby("product", observed=True):
        observed[product] = incidence(risk_sets(group, months))
    for name, collection in [
        ("observed_survival", observed),
        ("trained_hazards", survival),
    ]:
        table = pd.concat(
            [frame.assign(product=product) for product, frame in collection.items()]
        )
        save(table, root, name)
        chart(table, "month", "cif_defaulted", "product", root, f"{name}_cif")
        chart(
            table, "month", "event_free_survival", "product", root, f"{name}_survival"
        )
    # Keep administrative censoring in the observational survival backtest.
    survival_test = rows[(rows.cutoff >= limits[1]) & (rows.cutoff < limits[2])]
    if limits[2] < panel_end:
        survival_test = label(
            survival_test[landmark_columns], terminal, months, limits[2]
        )
    backtest = hazard_backtest(survival_test, survival, months)
    save(backtest, root, "survival_backtest")
    meta["survival_at_horizon"] = backtest.iloc[-1].to_dict()

    lgd_train = train[train.lgd.notna() & train.recovery_end.lt(limits[0])]
    lgds, direct_loss = loss_predictions(lgd_train, test, names, seed)
    eads = exposure_predictions(train, test, survival, months)
    rows_errors = []
    for outcome, predicted, eligible in [
        ("lgd", lgds, test.lgd.notna()),
        ("ead_cents", eads, test.ead_cents.notna()),
    ]:
        for product in ["all", *sorted(test["product"].unique())]:
            mask = (
                eligible if product == "all" else eligible & test["product"].eq(product)
            )
            for name, p in predicted.items():
                for weighting in ["loan", "exposure"] if outcome == "lgd" else ["loan"]:
                    weights = (
                        test.loc[mask, "ead_cents"] if weighting == "exposure" else None
                    )
                    rows_errors.append(
                        {
                            "target": outcome,
                            "product": product,
                            "model": name,
                            "weighting": weighting,
                            **errors(test.loc[mask, outcome], p[mask], weights),
                        }
                    )
    save(pd.DataFrame(rows_errors), root, "conditional_errors")
    meta["lgd_training_observations"] = len(lgd_train)
    meta["conditional_test_overall"] = [r for r in rows_errors if r["product"] == "all"]
    scores = test[
        ["loan_id", "borrower_id", "cutoff", "product", "currency", "balance_cents"]
    ].copy()
    scores["default"] = test.default
    scores["pd"] = test.pd
    scores["lgd"] = lgds["product"]
    scores["ead_cents"] = eads["amortized"]
    scores["direct_ecl_cents"] = expected_cents(
        scores.pd, np.ones(len(scores)), direct_loss
    )
    scores["realized_loss_cents"] = np.where(
        test.loss_mature, test.loss_cents.fillna(0), np.nan
    )
    scores["realized_ead_cents"] = test.ead_cents
    scores["realized_lgd"] = test.lgd
    scores["horizon_months"] = months
    scores["model_version"] = MODEL_VERSION
    for name, p in predictions.items():
        scores[f"pd_{name}"] = p
    for name, p in lgds.items():
        scores[f"lgd_{name}"] = p
    for name, p in eads.items():
        scores[f"ead_{name}_cents"] = p
    scores["ecl_cents"] = expected_cents(scores.pd, scores.lgd, scores.ead_cents)
    scores.to_parquet(root / "scores.parquet", index=False)
    points.to_parquet(root / "scorecard_points.parquet", index=False)
    summaries = portfolio(scores)
    save(summaries, root, "portfolio")
    compare = summaries[
        summaries.segment.eq("all") & summaries.realized_loss_cents.notna()
    ]
    meta["mature_ecl_by_cutoff"] = (
        compare[
            [
                "cutoff",
                "loans",
                "balance_cents",
                "ecl_cents",
                "direct_ecl_cents",
                "realized_loss_cents",
            ]
        ]
        .assign(cutoff=lambda d: d.cutoff.astype(str))
        .to_dict("records")
    )
    return meta


def heatmap(matrix, root):
    data = matrix[matrix["product"].eq("all") & matrix.vintage.eq("all")]
    if data.empty:
        return
    values = data.pivot(index="from_state", columns="to_state", values="probability")
    fig, ax = plt.subplots(figsize=(7, 5), layout="constrained")
    img = ax.imshow(values, vmin=0, vmax=1, cmap="Blues")
    ax.set_xticks(range(len(values.columns)), values.columns, rotation=35, ha="right")
    ax.set_yticks(range(len(values.index)), values.index)
    ax.set(xlabel="Next state", ylabel="Previous state")
    fig.colorbar(img, ax=ax, label="Observed probability")
    fig.savefig(root / "migration.png", dpi=130)
    plt.close(fig)


def experiment(db, snapshot, output, *, months, boundaries, stride, seed, threads):
    if not 1 <= months <= 60 or not 1 <= threads <= 16 or stride < 1 or seed < 0:
        raise ValueError("invalid horizon, stride, seed or thread limit")
    started = perf_counter()
    load_synthetic(db, snapshot.resolve())
    manifest, fingerprint = verified_manifest(snapshot, "synthetic")
    panel = pd.Timestamp(manifest["panel_end_exclusive"])
    boundaries = tuple(map(pd.Timestamp, boundaries))
    if (
        len(boundaries) != 3
        or not boundaries[0] < boundaries[1] < boundaries[2] <= panel
    ):
        raise ValueError(
            "require three ascending boundaries ending no later than snapshot coverage"
        )
    db.execute("set threads = ?", [threads])
    output.mkdir(parents=True, exist_ok=False)
    terminal = terminal_outcomes(db)
    results = {}
    with threadpool_limits(limits=threads):
        for cohort in ("origination", "behavioral"):
            results[cohort] = run_cohort(
                db,
                cohort,
                months,
                stride,
                boundaries,
                panel,
                terminal,
                seed,
                output / cohort,
            )
    table = migration(db)
    save(table, output, "migration")
    transition_summary = table[table.denominator.gt(0)].copy()
    severity = {"current": 0, "30_dpd": 1, "60_dpd": 2, "severe_dpd": 3, "defaulted": 4}
    old = transition_summary.from_state.map(severity)
    new = transition_summary.to_state.map(severity)
    transition_summary["cure"] = transition_summary.probability.where(
        old.gt(0) & new.eq(0), 0
    )
    transition_summary["deterioration"] = transition_summary.probability.where(
        new.gt(old), 0
    )
    transition_summary["default"] = transition_summary.probability.where(new.eq(4), 0)
    save(
        transition_summary.groupby(
            ["product", "vintage", "from_state"], as_index=False
        ).agg(
            denominator=("denominator", "first"),
            cure=("cure", "sum"),
            deterioration=("deterioration", "sum"),
            default=("default", "sum"),
        ),
        output,
        "migration_summary",
    )
    heatmap(table, output)
    observed = table[table["product"].eq("all") & table.vintage.eq("all")]
    counts = {
        folder: int(
            sum(
                f["rows"]
                for f in manifest["files"]
                if f["path"].split("/")[0] == folder
            )
        )
        for folder in sorted({f["path"].split("/")[0] for f in manifest["files"]})
    }
    code = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    report = {
        "code_sha": code.stdout.strip() or None,
        "model_version": MODEL_VERSION,
        "estimands": {
            "pd": "Default cumulative incidence in (cutoff, horizon end].",
            "lgd": "Undiscounted net charge-off / opening principal on mature default.",
            "ead": "Opening principal conditional on default in the scoring horizon.",
            "ecl": "Selected PD × product mean LGD × timing-weighted scheduled EAD; round each loan half-even.",
        },
        "model_config": {
            "logistic_c": 1e5,
            "regularized_logistic_c": 0.1,
            "woe_logistic_c": 1,
            "scorecard_base": 600,
            "scorecard_base_good_bad_odds": 20,
            "scorecard_points_to_double_odds": 50,
            "boosted_max_iterations": 100,
            "boosted_leaf_candidates": [7, 15],
            "boosted_l2": 2,
            "lgd_ridge_alpha": 100,
            "lgd_boosted_leaves": 7,
            "lgd_boosted_iterations": 75,
            "product_hazard_pseudo_count": 25,
        },
        "generation_config": manifest["config"],
        "fingerprint": fingerprint,
        "source": "synthetic",
        "currency": "USD",
        "monetary_unit": "cent",
        "python": sys.version.split()[0],
        "dependencies": {
            k: version(k)
            for k in ("numpy", "pandas", "duckdb", "scikit-learn", "pyarrow", "scipy")
        },
        "seed": seed,
        "horizon_months": months,
        "behavioral_stride_months": stride,
        "threads": threads,
        "boundaries_exclusive": [str(x.date()) for x in boundaries],
        "panel_end_exclusive": str(panel.date()),
        "features": {k: asdict(v) for k, v in FEATURES.items()},
        "counts": counts,
        "cohorts": results,
        "migration_observed_transitions": int(observed.transitions.sum()),
        "artifacts": sorted(
            str(p.relative_to(output)) for p in output.rglob("*") if p.is_file()
        )
        + ["manifest.json"],
        "seconds": perf_counter() - started,
        "peak_rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }
    (output / "manifest.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    return {"fingerprint": fingerprint, "counts": counts, "output": str(output)}

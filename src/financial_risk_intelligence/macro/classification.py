"""Synthetic recession onset and separately versioned macro-linked credit research."""

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..credit.models import metrics
from .data import mixed_panel

CREDIT_VERSION = "synthetic-macro-linked-1"
OBSERVABLE = [
    "growth",
    "inflation",
    "unemployment",
    "policy",
    "credit_spread",
    "housing_growth",
    "slope",
]


def exante_features(snapshot, origins):
    rows = snapshot.db.execute(
        "select series, observation, value, vintage, available_on from macro.observations where fingerprint = ?",
        [snapshot.fingerprint],
    ).df()
    features = mixed_panel(rows, origins, OBSERVABLE)
    features["unemployment_change_3m"] = features.unemployment.diff(3)
    return features


def onset_labels(regime, horizon, observed_through):
    """Any new false-to-true transition in (origin, origin+h], with a 60-day dating lag."""
    onsets = regime.astype(bool) & ~regime.astype(bool).shift(fill_value=False)
    onsets.iloc[0] = False
    future = pd.concat([onsets.shift(-i) for i in range(1, horizon + 1)], axis=1)
    maturity = regime.index + pd.offsets.MonthEnd(horizon) + pd.Timedelta(days=60)
    label = future.eq(True).any(axis=1).astype("Int8").mask(maturity > observed_through)
    return label, onsets, pd.Series(maturity, index=regime.index)


def splits(dates, matured, last, train, validation, *, observed_end_inclusive=False):
    observed = matured.le(last) if observed_end_inclusive else matured.lt(last)
    return {
        "train": dates.lt(train) & matured.lt(train),
        "validation": dates.ge(train) & dates.lt(validation) & matured.lt(validation),
        "test": dates.ge(validation) & observed,
    }


def recession(snapshot, truth, seed, horizons=(3, 6, 12)):
    dates = truth.index
    train, test, last = (
        dates[int(len(dates) * 0.58)],
        dates[int(len(dates) * 0.78)],
        dates[-1],
    )
    x = exante_features(snapshot, dates)
    clean = x.notna().all(axis=1)
    predictions, summary, event_rows, curves = [], [], [], []
    for horizon in horizons:
        labels, onsets, maturity = onset_labels(truth.recession, horizon, last)
        date_series = pd.Series(dates, index=dates)
        masks = splits(
            date_series, maturity, last, train, test, observed_end_inclusive=True
        )
        samples = {
            k: (x.loc[mask & clean], labels.loc[mask & clean].astype(int))
            for k, mask in masks.items()
        }
        train_x, train_y = samples["train"]
        validation_x, validation_y = samples["validation"]
        test_x, test_y = samples["test"]
        rate = float(train_y.mean())
        models = {
            "prevalence": None,
            "logistic": make_pipeline(
                StandardScaler(), LogisticRegression(C=1e5, max_iter=500)
            ),
            "ridge": make_pipeline(StandardScaler(), LogisticRegression(C=0.2)),
            "boosted": HistGradientBoostingClassifier(
                max_iter=45,
                max_leaf_nodes=5,
                min_samples_leaf=18,
                random_state=seed,
                early_stopping=False,
            ),
        }
        for name, model in models.items():
            if model is not None and train_y.nunique() < 2:
                summary.append(
                    {"horizon": horizon, "model": name, "status": "one training class"}
                )
                continue
            if model is None:
                val_p, test_p = (
                    np.full(len(validation_y), rate),
                    np.full(len(test_y), rate),
                )
            else:
                model.fit(train_x, train_y)
                val_p = model.predict_proba(validation_x)[:, 1]
                test_p = model.predict_proba(test_x)[:, 1]
            grid = np.linspace(0.05, 0.8, 16)
            threshold = max(
                grid, key=lambda t: f1_score(validation_y, val_p >= t, zero_division=0)
            )
            flags = pd.Series(test_p >= threshold, index=test_x.index)
            for onset in onsets[onsets].index:
                eligible = flags.loc[
                    (flags.index < onset)
                    & (flags.index >= onset - pd.offsets.MonthEnd(horizon))
                ]
                if not eligible.empty:
                    alerts = eligible[eligible]
                    lead = (
                        onset.to_period("M").ordinal
                        - alerts.index[0].to_period("M").ordinal
                        if len(alerts)
                        else None
                    )
                    event_rows.append(
                        {
                            "horizon": horizon,
                            "model": name,
                            "onset": onset,
                            "detected": bool(len(alerts)),
                            "first_lead_months": lead,
                        }
                    )
            summary.append(
                {
                    "horizon": horizon,
                    "model": name,
                    "status": "ok",
                    "train_n": len(train_y),
                    "validation_n": len(validation_y),
                    "threshold": threshold,
                    "validation_log_loss": metrics(validation_y, val_p)["log_loss"],
                    "false_alarm_months": int((flags & test_y.eq(0)).sum()),
                    **metrics(test_y, test_p, threshold),
                }
            )
            block = pd.DataFrame(
                {
                    "origin": test_x.index,
                    "outcome": test_y.to_numpy(),
                    "probability": test_p,
                    "alarm": flags.to_numpy(),
                    "model": name,
                    "horizon": horizon,
                }
            )
            predictions.append(block)
            block = block.assign(
                bin=pd.cut(block.probability, np.linspace(0, 1, 6), include_lowest=True)
            )
            curves.append(
                block.groupby("bin", observed=True, as_index=False)
                .agg(
                    n=("outcome", "size"),
                    observed=("outcome", "mean"),
                    predicted=("probability", "mean"),
                )
                .assign(model=name, horizon=horizon)
            )
    return [
        pd.concat(predictions, ignore_index=True),
        pd.DataFrame(summary),
        pd.DataFrame(event_rows),
        pd.concat(curves, ignore_index=True),
    ]


def linked_credit(snapshot, truth, seed, loans_per_month=60, horizon=12):
    """Generate paired competing terminal events on the economic simulator calendar."""
    if not 12 <= loans_per_month <= 1000 or not 1 <= horizon <= 24:
        raise ValueError("invalid linked credit cohort size or horizon")
    dates = truth.index
    x = exante_features(snapshot, dates)
    train, test, last = (
        dates[int(len(dates) * 0.58)],
        dates[int(len(dates) * 0.78)],
        dates[-1],
    )
    rng = np.random.default_rng(seed)
    blocks = []
    for i in range(6, len(dates) - horizon):
        date = dates[i]
        if x.loc[date].isna().any():
            continue
        quality = rng.normal(size=loans_per_month)
        secured = rng.random(loans_per_month) < 0.6
        dti = rng.beta(2, 5, loans_per_month)
        principal = np.rint(rng.lognormal(14, 0.55, loans_per_month)).astype("int64")
        uniforms = rng.random((horizon, loans_per_month))
        recovery = rng.beta(2, 5, loans_per_month)
        delay = rng.integers(1, 7, loans_per_month)
        states = np.zeros((2, loans_per_month), dtype=np.int8)
        losses = np.zeros_like(states, dtype=np.int64)
        for step in range(horizon):
            macro = truth.iloc[i + step + 1]
            for j, shift in enumerate((0.0, 0.02)):
                unemployment = macro.unemployment + shift
                growth = macro.growth - shift * 0.35
                spread = macro.credit_spread + shift * 0.45
                logodds = (
                    -4.6
                    + 0.85 * quality
                    + 1.4 * dti
                    + 27 * (unemployment - 0.05)
                    - 40 * growth
                    + 26 * (spread - 0.018)
                )
                pd_monthly = expit(logodds)
                prepay = 0.014 * np.exp(-4 * unemployment - 7 * spread)
                open_loans = states[j] == 0
                default = open_loans & (uniforms[step] < pd_monthly)
                prepaid = open_loans & ~default & (uniforms[step] < pd_monthly + prepay)
                states[j, default], states[j, prepaid] = 1, 2
                exposure = np.rint(principal[default] * (36 - step) / 36).astype(
                    "int64"
                )
                lgd = np.clip(
                    1
                    - recovery[default]
                    - 0.22 * secured[default]
                    + 3 * (unemployment - 0.05),
                    0,
                    1,
                )
                if i + step + 1 < len(dates):
                    complete = (i + step + 1 + delay[default]) < len(dates)
                    losses[j, default] = np.where(
                        complete, np.rint(exposure * lgd), -1
                    ).astype("int64")
        blocks.append(
            pd.DataFrame(
                {
                    "cutoff": date,
                    "maturity": dates[i + horizon],
                    "quality": quality,
                    "secured": secured,
                    "dti": dti,
                    "principal": principal,
                    "default": states[0] == 1,
                    "adverse_default": states[1] == 1,
                    "loss_cents": losses[0],
                    "adverse_loss_cents": losses[1],
                    **x.loc[date].to_dict(),
                }
            )
        )
    rows = pd.concat(blocks, ignore_index=True)
    masks = splits(
        rows.cutoff, rows.maturity, last, train, test, observed_end_inclusive=True
    )
    borrower = ["quality", "secured", "dti", "principal"]
    results, scores = [], []
    for name, columns in (
        ("borrower", borrower),
        ("borrower_macro", borrower + list(x.columns)),
    ):
        training, validation, testing = (
            rows[masks[k]] for k in ("train", "validation", "test")
        )
        model = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=500))
        model.fit(training[columns], training.default)
        zero_cost = testing[["cutoff", "default", "principal", "loss_cents"]].copy()
        for split, part in [("validation", validation), ("test", testing)]:
            prob = model.predict_proba(part[columns])[:, 1]
            results.append(
                {
                    "model": name,
                    "split": split,
                    "train_n": len(training),
                    "development_cutoff": str(train.date()),
                    "test_cutoff": str(test.date()),
                    **metrics(part.default, prob),
                }
            )
            if split == "test":
                zero_cost["probability"] = prob
        # Entire windows mature for loss comparison, regardless of early recoveries.
        mature_losses = zero_cost.cutoff.add(pd.offsets.MonthEnd(horizon + 6)).le(last)
        lgd_ratio = (
            training.loc[training.default & training.loss_cents.ge(0), "loss_cents"]
            / training.loc[training.default & training.loss_cents.ge(0), "principal"]
        )
        zero_cost["predicted_loss_cents"] = np.rint(
            zero_cost.probability * zero_cost.principal * lgd_ratio.mean()
        )
        results[-1].update(
            loss_mature_n=int(mature_losses.sum()),
            ecl_cents=float(zero_cost.loc[mature_losses, "predicted_loss_cents"].sum()),
            realized_loss_cents=int(zero_cost.loc[mature_losses, "loss_cents"].sum()),
        )
        scores.append(zero_cost.assign(model=name))
    mature = rows[
        masks["test"] & rows.cutoff.add(pd.offsets.MonthEnd(horizon + 6)).le(last)
    ]
    paired = {
        "version": CREDIT_VERSION,
        "cohort_rows": len(rows),
        "mature_paired": len(mature),
        "baseline_defaults": int(mature.default.sum()),
        "adverse_defaults": int(mature.adverse_default.sum()),
        "baseline_loss_cents": int(mature.loss_cents.sum()),
        "adverse_loss_cents": int(mature.adverse_loss_cents.sum()),
    }
    return pd.DataFrame(results), pd.concat(scores, ignore_index=True), paired

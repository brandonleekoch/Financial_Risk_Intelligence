"""Train-only encoders, statistical rules and anomaly estimators."""

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from sklearn.covariance import LedoitWolf
from sklearn.decomposition import PCA
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.neighbors import LocalOutlierFactor

from .features import CATEGORIES, INPUTS, NUMERIC, SCHEMA

DEPLOYABLE = {"logistic", "ridge", "stat_context"}


def values(frame):
    x = frame[NUMERIC].to_numpy(float)
    if np.isinf(x).any():
        raise ValueError("nonfinite numeric features")
    return x


def fit_encoder(frame):
    x = values(frame)
    # A whole column can lack history on a cold-start population.
    center = [
        float(np.median(v[np.isfinite(v)])) if np.isfinite(v).any() else 0.0
        for v in x.T
    ]
    fill = np.where(np.isnan(x), center, x)
    scale = np.where(fill.std(axis=0) > 1e-8, fill.std(axis=0), 1.0)
    levels = {
        name: sorted(frame[name].dropna().astype(str).unique().tolist())
        for name in CATEGORIES
    }
    return {"median": center, "scale": scale.tolist(), "levels": levels}


def encode(frame, enc):
    x = values(frame)
    missing = np.isnan(x)
    center, scale = np.asarray(enc["median"]), np.asarray(enc["scale"])
    numeric = np.clip((np.where(missing, center, x) - center) / scale, -15, 15)
    parts = [numeric, missing.astype(float)]
    for name in CATEGORIES:
        levels = enc["levels"][name]
        data = frame[name].fillna("").astype(str).to_numpy()
        equal = data[:, None] == np.array(levels, dtype=str)
        parts.extend([equal, ~equal.any(axis=1, keepdims=True)])
    return np.column_stack(parts)


def encoded_names(enc):
    return [
        *NUMERIC,
        *[f"{x}:missing" for x in NUMERIC],
        *[
            f"{name}={key}"
            for name in CATEGORIES
            for key in [*enc["levels"][name], "<unseen_or_missing>"]
        ],
    ]


def get(frame, name, default=0.0):
    return frame[name].fillna(default).to_numpy(float)


def fit_rules(frame):
    amount = get(frame, "log_amount")
    q1, q3 = np.quantile(amount, [0.25, 0.75])
    median = np.median(amount)
    return {
        "mean": float(amount.mean()),
        "std": float(max(amount.std(), 0.05)),
        "median": float(median),
        "mad": float(max(np.median(np.abs(amount - median)) * 1.4826, 0.05)),
        "q1": float(q1),
        "q3": float(q3),
        "iqr": float(max(q3 - q1, 0.05)),
        "q995": float(np.quantile(amount, 0.995)),
        "velocity": float(max(1.0, np.quantile(get(frame, "velocity_1h"), 0.99))),
    }


def rules(frame, params, name):
    x = get(frame, "log_amount")
    if name == "amount_threshold":
        return x - params["q995"]
    if name == "zscore":
        return np.abs(x - params["mean"]) / params["std"]
    if name == "mad":
        return np.abs(x - params["median"]) / params["mad"]
    if name == "iqr":
        return np.maximum(x - params["q3"], params["q1"] - x) / params["iqr"]
    rel = get(frame, "amount_deviation")
    relative = np.where(
        get(frame, "prior_count") >= 3,
        np.abs(rel) / np.maximum(get(frame, "prior_log_sd", 0.5), 0.35),
        0.0,
    )
    if name == "borrower_relative":
        return relative
    velocity = np.log1p(get(frame, "velocity_1h") / params["velocity"])
    if name == "velocity":
        return velocity
    duplicate = np.log1p(
        3 * get(frame, "exact_matches_24h") + get(frame, "near_matches_1h")
    )
    if name == "duplicates":
        return duplicate
    if name != "stat_context":
        raise ValueError(f"unknown statistical rule {name}")
    amount = np.abs(x - params["median"]) / params["mad"]
    return np.maximum.reduce([amount, relative, 2 * velocity, 1.4 * duplicate])


RULES = (
    "amount_threshold",
    "zscore",
    "mad",
    "iqr",
    "borrower_relative",
    "velocity",
    "duplicates",
    "stat_context",
)
MODELS = (
    *RULES,
    "isolation_forest",
    "lof",
    "pca",
    "mahalanobis",
    "logistic",
    "ridge",
    "boosted",
    "heldout_ridge",
)


def fit_model(name, frame, seed, *, lof_sample=2500, holdout="duplicate_payment"):
    if name in RULES:
        return {"name": name, "rules": fit_rules(frame)}, len(frame)
    if name == "heldout_ridge":
        frame = frame[frame.scenario.ne(holdout)]
    enc = fit_encoder(frame)
    x = encode(frame, enc)
    y = (
        frame.scenario.ne("ordinary").to_numpy()
        if name in {"logistic", "ridge", "boosted", "heldout_ridge"}
        else None
    )
    rng = np.random.default_rng(seed)
    if name == "isolation_forest":
        ref = rng.choice(len(x), min(20000, len(x)), replace=False)
        model = IsolationForest(
            n_estimators=80, max_samples=min(384, len(ref)), random_state=seed, n_jobs=2
        ).fit(x[ref])
    elif name == "lof":
        ref = rng.choice(len(x), min(lof_sample, len(x)), replace=False)
        model = LocalOutlierFactor(
            n_neighbors=min(25, len(ref) - 1), novelty=True, n_jobs=2
        ).fit(x[ref])
    elif name == "pca":
        ref = np.arange(len(x))
        model = PCA(
            n_components=min(12, x.shape[1] - 1, len(x) - 1), random_state=seed
        ).fit(x)
    elif name == "mahalanobis":
        ref = np.arange(len(x))
        model = LedoitWolf().fit(x)
    elif name in {"logistic", "ridge", "heldout_ridge"}:
        ref = np.arange(len(x))
        model = LogisticRegression(
            C=1000.0 if name == "logistic" else 0.1, max_iter=700
        ).fit(x, y)
    elif name == "boosted":
        ref = np.arange(len(x))
        model = HistGradientBoostingClassifier(
            max_iter=110,
            max_leaf_nodes=15,
            min_samples_leaf=32,
            early_stopping=False,
            class_weight="balanced",
            random_state=seed,
        ).fit(x, y)
    else:
        raise ValueError(f"unknown model {name}")
    return {"name": name, "encoder": enc, "estimator": model}, len(ref)


def raw_score(model, frame):
    name = model["name"]
    if name in RULES:
        return rules(frame, model["rules"], name)
    x = encode(frame, model["encoder"])
    estimator = model["estimator"]
    if name in {"isolation_forest", "lof"}:
        return -estimator.score_samples(x)
    if name == "pca":
        return np.mean(
            (x - estimator.inverse_transform(estimator.transform(x))) ** 2, axis=1
        )
    if name == "mahalanobis":
        return estimator.mahalanobis(x)
    if name == "boosted":
        return logit(np.clip(estimator.predict_proba(x)[:, 1], 1e-8, 1 - 1e-8))
    return estimator.decision_function(x)


def is_probability(name):
    return name in {"logistic", "ridge", "boosted", "heldout_ridge"}


def calibrate(raw, y):
    if len(np.unique(y)) < 2 or np.std(raw) < 1e-12:
        return [1.0, 0.0]
    fit = LogisticRegression(C=1e4).fit(raw[:, None], y)
    slope, intercept = float(fit.coef_[0, 0]), float(fit.intercept_[0])
    p = expit(slope * raw + intercept)
    if slope <= 0 or log_loss(y, p, labels=[0, 1]) >= log_loss(
        y, expit(raw), labels=[0, 1]
    ):
        return [1.0, 0.0]
    return [slope, intercept]


def convert_score(raw, transform):
    if transform is None:
        return raw
    return np.clip(expit(raw * transform[0] + transform[1]), 1e-15, 1 - 1e-15)


def artifact(model, calibration, threshold):
    name = model["name"]
    if name not in DEPLOYABLE:
        raise ValueError("only declarative score families can be registered")
    content = {
        "format": "fri-anomaly-json-1",
        "schema": SCHEMA,
        "inputs": INPUTS,
        "name": name,
        "threshold": float(threshold),
        "calibration": calibration,
    }
    if name == "stat_context":
        return {**content, "rules": model["rules"]}
    est = model["estimator"]
    return {
        **content,
        "encoder": model["encoder"],
        "coef": est.coef_[0].tolist(),
        "intercept": float(est.intercept_[0]),
    }


def validate_artifact(model):
    if (
        model.get("format") != "fri-anomaly-json-1"
        or model.get("schema") != SCHEMA
        or model.get("inputs") != INPUTS
        or model.get("name") not in DEPLOYABLE
        or not np.isfinite(model.get("threshold", np.nan))
    ):
        raise ValueError("model artifact or feature schema incompatible")
    if model["name"] == "stat_context":
        keyset = {"mean", "std", "median", "mad", "q1", "q3", "iqr", "q995", "velocity"}
        if (
            set(model.get("rules", {})) != keyset
            or not np.isfinite(list(model["rules"].values())).all()
        ):
            raise ValueError("invalid statistical model parameters")
        if (
            any(model["rules"][k] <= 0 for k in ("std", "mad", "iqr", "velocity"))
            or model["calibration"] is not None
        ):
            raise ValueError("invalid statistical calibration")
    else:
        enc = model["encoder"]
        lengths = (len(enc["median"]), len(enc["scale"]))
        if (
            lengths != (len(NUMERIC), len(NUMERIC))
            or set(enc["levels"]) != set(CATEGORIES)
            or any(
                not isinstance(v, list)
                or len(v) > 300
                or len(set(v)) != len(v)
                or any(not isinstance(x, str) for x in v)
                for v in enc["levels"].values()
            )
            or not 0 <= model["threshold"] <= 1
        ):
            raise ValueError("invalid fitted encoding")
        n = len(encoded_names(enc))
        if (
            len(model["coef"]) != n
            or len(model["calibration"]) != 2
            or not np.isfinite(
                [
                    *enc["median"],
                    *enc["scale"],
                    *model["coef"],
                    model["intercept"],
                    *model["calibration"],
                ]
            ).all()
            or min(enc["scale"]) <= 0
            or model["calibration"][0] <= 0
        ):
            raise ValueError("invalid portable logistic parameters")
    return model


def portable_score(model, frame):
    if model["name"] == "stat_context":
        return rules(frame, model["rules"], "stat_context")
    raw = encode(frame, model["encoder"]) @ model["coef"] + model["intercept"]
    return convert_score(raw, model["calibration"])


def explain(model, frame):
    rel = get(frame, "amount_deviation")
    checks = np.column_stack(
        [
            rel > 1.1,
            get(frame, "velocity_1h") >= 2,
            get(frame, "exact_matches_24h") > 0,
            get(frame, "category_share", 1.0) < 0.08,
            get(frame, "amount_to_balance") > 0.9,
        ]
    )
    labels = [
        "unusually_high_amount",
        "elevated_recent_frequency",
        "recent_matching_payment",
        "unusual_borrower_category",
        "large_relative_balance_movement",
    ]
    reasons = [
        "|".join(label for label, b in zip(labels, row, strict=True) if b)
        or "combined_model_score"
        for row in checks
    ]
    top = [""] * len(frame)
    if model["name"] in {"ridge", "logistic"}:
        contributions = encode(frame, model["encoder"]) * model["coef"]
        names = np.array(encoded_names(model["encoder"]))
        best = np.argmax(contributions, axis=1)
        top = [
            f"{names[i]}={row[i]:+.6f}"
            for row, i in zip(contributions, best, strict=True)
        ]
    return pd.DataFrame(
        {"reason_codes": reasons, "top_logit_contribution": top}, index=frame.index
    )

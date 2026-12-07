"""PD model fitting, train-only scorecard and validation-only sigmoid calibration."""

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    log_loss,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

EPS = 1e-7


def logits(probability):
    return logit(np.clip(np.asarray(probability), EPS, 1 - EPS))


def preprocessing(names, scale=True):
    numerical = make_pipeline(
        SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    )
    if scale:
        numerical.steps.append(("scale", StandardScaler()))
    return ColumnTransformer(
        [
            ("numeric", numerical, [name for name in names if name != "product"]),
            (
                "category",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                ["product"],
            ),
        ]
    )


class Scorecard:
    """Positive WOE represents higher good:bad odds. Higher scores mean lower PD."""

    base_score = 600
    base_odds = 20
    points_to_double = 50

    def _bins(self, series, name):
        if name == "product":
            return series.astype("string").fillna("missing")
        return (
            pd.cut(series, self.edges[name], labels=False)
            .astype("Int64")
            .astype("string")
            .fillna("missing")
        )

    def fit(self, X, y):
        self.edges, self.tables, self.pool = {}, {}, {}
        for name in X:
            if name != "product":
                observed = X[name].dropna()
                inner = np.unique(observed.quantile([0.2, 0.4, 0.6, 0.8]).dropna())
                self.edges[name] = np.r_[-np.inf, inner, np.inf]
            bins = self._bins(X[name], name)
            counts = bins.value_counts()
            self.pool[name] = set(counts[counts < max(10, len(X) * 0.01)].index) - {
                "missing"
            }
            bins = bins.replace(dict.fromkeys(self.pool[name], "sparse"))
            stats = pd.crosstab(bins, y).reindex(columns=[0, 1], fill_value=0)
            good = (stats[0] + 0.5) / (stats[0].sum() + 0.5 * len(stats))
            bad = (stats[1] + 0.5) / (stats[1].sum() + 0.5 * len(stats))
            woe = np.log(good / bad)
            self.tables[name] = pd.DataFrame(
                {
                    "good": stats[0],
                    "bad": stats[1],
                    "woe": woe,
                    "iv_contribution": (good - bad) * woe,
                }
            )
        self.model = LogisticRegression(C=1).fit(self.transform(X), y)
        return self

    def transform(self, X):
        return pd.DataFrame(
            {
                name: self._bins(X[name], name)
                .replace(dict.fromkeys(self.pool[name], "sparse"))
                .map(table.woe)
                .fillna(0.0)
                for name, table in self.tables.items()
            },
            index=X.index,
        )

    def predict_proba(self, X):
        return self.model.predict_proba(self.transform(X))

    def points(self, X):
        factor = self.points_to_double / np.log(2)
        components = -factor * self.transform(X) * self.model.coef_[0]
        components["base_points"] = self.base_score - factor * (
            np.log(self.base_odds) + self.model.intercept_[0]
        )
        return components

    def pd_from_score(self, score):
        return expit(
            (self.base_score - score) * np.log(2) / self.points_to_double
            - np.log(self.base_odds)
        )


def empirical(train, target):
    values = train.groupby("product", observed=True)[target].mean()
    return float(train[target].mean()), values


def metrics(y, p, threshold=0.5, *, calibration=True):
    if len(y) == 0:
        return {"n": 0}
    y = np.asarray(y, dtype=int)
    p = np.clip(p, EPS, 1 - EPS)
    tn, fp, fn, tp = confusion_matrix(y, p >= threshold, labels=[0, 1]).ravel()
    both = len(np.unique(y)) == 2
    fit = None
    if calibration and both and np.ptp(p) > EPS:
        fit = LogisticRegression(C=1e5).fit(logits(p).reshape(-1, 1), y)
    return {
        "n": len(y),
        "events": int(y.sum()),
        "mean_pd": float(p.mean()),
        "prevalence": float(y.mean()),
        "roc_auc": roc_auc_score(y, p) if both else None,
        "average_precision": average_precision_score(y, p) if both else None,
        "brier": brier_score_loss(y, p),
        "log_loss": log_loss(y, p, labels=[0, 1]),
        "calibration_intercept": float(fit.intercept_[0]) if fit is not None else None,
        "calibration_slope": float(fit.coef_[0, 0]) if fit is not None else None,
        "confusion": [int(i) for i in (tn, fp, fn, tp)],
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "specificity": tn / (tn + fp) if tn + fp else None,
    }


def pd_experiment(train, validation, names, seed):
    dates = validation.cutoff.sort_values().unique()
    if len(dates) < 2 or train.default.nunique() < 2:
        raise ValueError(
            "PD fitting needs both training classes and two validation dates"
        )
    boundary = dates[len(dates) // 2]
    tuning = validation[validation.cutoff < boundary]
    calibration = validation[validation.cutoff >= boundary]
    X, y = train[names], train.default.astype(int)
    models = {
        "logistic": make_pipeline(
            preprocessing(names), LogisticRegression(C=1e5, max_iter=500)
        ),
        "ridge_logistic": make_pipeline(
            preprocessing(names), LogisticRegression(C=0.1, max_iter=500)
        ),
        "scorecard": Scorecard(),
    }
    for leaves in (7, 15):
        models[f"boosted_{leaves}"] = make_pipeline(
            preprocessing(names, scale=False),
            HistGradientBoostingClassifier(
                max_leaf_nodes=leaves,
                max_iter=100,
                min_samples_leaf=30,
                l2_regularization=2,
                early_stopping=False,
                random_state=seed,
            ),
        )
    for model in models.values():
        model.fit(X, y)

    overall, product = empirical(train, "default")

    def raw(rows):
        return {
            "overall": np.full(len(rows), overall),
            "product": rows["product"].map(product).fillna(overall).to_numpy(float),
            **{
                name: model.predict_proba(rows[names])[:, 1]
                for name, model in models.items()
            },
        }

    tuning_metrics = {
        name: metrics(tuning.default, p, calibration=False)
        for name, p in raw(tuning).items()
    }
    best = min(tuning_metrics, key=lambda name: tuning_metrics[name]["log_loss"])
    observed = calibration.default.astype(int)
    prob = raw(calibration)[best]
    sigmoid = None
    if observed.nunique() == 2 and np.ptp(prob) > EPS:
        sigmoid = LogisticRegression(C=1e3).fit(logits(prob).reshape(-1, 1), observed)

    def calibrated(p):
        return sigmoid.predict_proba(logits(p).reshape(-1, 1))[:, 1] if sigmoid else p

    adjusted = calibrated(prob)
    use_calibration = (
        sigmoid is not None
        and sigmoid.coef_[0, 0] > 0
        and log_loss(observed, adjusted, labels=[0, 1])
        < log_loss(observed, prob, labels=[0, 1])
    )
    selected = adjusted if use_calibration else prob

    def separation(t):
        values = metrics(observed, selected, t, calibration=False)
        return (values["recall"] or 0) + (values["specificity"] or 0)

    thresholds = np.unique(np.r_[np.quantile(selected, np.linspace(0.1, 0.9, 17)), 0.5])
    threshold = float(max(thresholds, key=separation))

    def predict(rows):
        predictions = raw(rows)
        predictions["calibrated"] = calibrated(predictions[best])
        predictions["selected"] = predictions["calibrated" if use_calibration else best]
        return predictions

    meta = {
        "selected_raw": best,
        "uses_sigmoid": bool(use_calibration),
        "threshold": threshold,
        "tuning_metrics": tuning_metrics,
        "tuning_count": len(tuning),
        "tuning_end": str(tuning.cutoff.max()),
        "calibration_start": str(calibration.cutoff.min()),
        "calibration_count": len(calibration),
        "calibration_raw": metrics(observed, prob, threshold),
        "calibration_sigmoid": metrics(observed, adjusted, threshold),
        "sigmoid_coef": float(sigmoid.coef_[0, 0]) if sigmoid else None,
        "sigmoid_intercept": float(sigmoid.intercept_[0]) if sigmoid else None,
    }
    return models, predict, meta


def loss_predictions(train, test, names, seed):
    """Conditional severity and direct net-loss models on recovery-mature defaults."""
    if train.empty:
        raise ValueError("no recovery-mature training defaults")
    overall, product = empirical(train, "lgd")
    ridge = make_pipeline(preprocessing(names), Ridge(alpha=100))
    boost = make_pipeline(
        preprocessing(names, scale=False),
        HistGradientBoostingRegressor(
            max_iter=75,
            max_leaf_nodes=7,
            l2_regularization=2,
            min_samples_leaf=20,
            early_stopping=False,
            random_state=seed,
        ),
    )
    ridge.fit(train[names], train.lgd)
    boost.fit(train[names], train.lgd)
    direct = make_pipeline(preprocessing(names), Ridge(alpha=100))
    direct.fit(train[names], train.loss_cents / train.balance_cents)
    return {
        "overall": np.full(len(test), overall),
        "product": test["product"].map(product).fillna(overall).to_numpy(float),
        "ridge": ridge.predict(test[names]).clip(0, 1),
        "boosted": boost.predict(test[names]).clip(0, 1),
    }, direct.predict(test[names]).clip(0, 1) * test.balance_cents.to_numpy()

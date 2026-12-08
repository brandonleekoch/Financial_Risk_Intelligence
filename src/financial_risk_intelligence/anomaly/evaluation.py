"""Rare-event metrics, validation thresholds and retrospective alert capacity."""

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    log_loss,
    precision_recall_curve,
    roc_auc_score,
    roc_curve,
)

CAPACITIES = (0.001, 0.005, 0.01, 0.02, 0.05)


def metrics(y, score, threshold, probability):
    y = np.asarray(y, dtype=bool)
    score = np.asarray(score, dtype=float)
    if (
        y.shape != score.shape
        or not np.isfinite(score).all()
        or not np.isfinite(threshold)
    ):
        raise ValueError("finite aligned score and label arrays required")
    if probability and not ((score >= 0) & (score <= 1)).all():
        raise ValueError("invalid probabilities")
    if not len(y):
        return {"n": 0}
    tn, fp, fn, tp = map(
        int, confusion_matrix(y, score >= threshold, labels=[False, True]).ravel()
    )
    both = bool(y.any() and not y.all())
    out = {
        "n": len(y),
        "positives": int(y.sum()),
        "prevalence": float(y.mean()),
        "roc_auc": float(roc_auc_score(y, score)) if both else None,
        "average_precision": float(average_precision_score(y, score)) if both else None,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        "false_positive_rate": fp / (fp + tn) if fp + tn else None,
        "false_negative_rate": fn / (fn + tp) if fn + tp else None,
        "alerts_per_1000": 1000 * (tp + fp) / len(y),
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
    }
    if probability:
        out["brier"] = float(brier_score_loss(y, score))
        out["log_loss"] = float(log_loss(y, score, labels=[False, True]))
    return out


def fixed_threshold(score, capacity):
    score = np.asarray(score, dtype=float)
    if not len(score) or not np.isfinite(score).all() or not 0 < capacity <= 1:
        raise ValueError("invalid validation capacity or score")
    k = max(1, int(np.floor(len(score) * capacity)))
    cutoff = np.partition(score, len(score) - k)[-k]
    # Drop an entire tied boundary if accepting it would exceed the review budget.
    return float(
        np.nextafter(cutoff, np.inf) if (score >= cutoff).sum() > k else cutoff
    )


def ranked(frame, k):
    if k < 0:
        raise ValueError("nonnegative review capacity required")
    return frame.sort_values(
        ["score", "timestamp", "transaction_id"], ascending=[False, True, True]
    ).head(k)


def capacities(frame, rates=CAPACITIES, absolute=(20, 100)):
    rows = []
    for window in ("overall", "monthly"):
        groups = (
            [frame]
            if window == "overall"
            else list(frame.groupby(frame.timestamp.dt.to_period("M")))
        )
        blocks = groups if window == "overall" else [group for _, group in groups]
        for label, choices in (("fraction", rates), ("count", absolute)):
            for setting in choices:
                selected = []
                for block in blocks:
                    k = (
                        max(1, int(np.floor(len(block) * setting)))
                        if label == "fraction"
                        else int(setting)
                    )
                    selected.append(ranked(block, k))
                joined = pd.concat(selected, ignore_index=True)
                count = int(joined.anomaly.sum())
                precision = count / len(joined) if len(joined) else None
                prevalence = frame.anomaly.mean()
                rows.append(
                    {
                        "window": window,
                        "setting_type": label,
                        "setting": setting,
                        "alerts": len(joined),
                        "detected": count,
                        "missed": int(frame.anomaly.sum()) - count,
                        "false_alerts": len(joined) - count,
                        "precision": precision,
                        "recall": count / int(frame.anomaly.sum())
                        if prevalence
                        else None,
                        "lift": precision / prevalence
                        if prevalence and precision is not None
                        else None,
                        "detected_transaction_amount_cents": int(
                            joined.loc[joined.anomaly, "amount_cents"].sum()
                        ),
                    }
                )
    return pd.DataFrame(rows)


def by_family(frame, threshold, model):
    result = []
    for key in ("scenario", "severity"):
        for group, part in frame.groupby(key, dropna=False):
            flags = part.score.ge(threshold)
            result.append(
                {
                    "model": model,
                    "kind": key,
                    "label": group,
                    "n": len(part),
                    "alerted": int(flags.sum()),
                    "alert_rate": float(flags.mean()),
                }
            )
    return result


def curves(y, p, model, probability):
    trues = np.asarray(y, dtype=bool)
    if not trues.any() or trues.all():
        return []
    fpr, tpr, _ = roc_curve(trues, p)
    precision, recall, _ = precision_recall_curve(trues, p)
    tables = [
        pd.DataFrame({"model": model, "kind": "roc", "x": fpr, "y": tpr}),
        pd.DataFrame({"model": model, "kind": "pr", "x": recall, "y": precision}),
    ]
    if probability:
        table = pd.DataFrame({"model": model, "score": p, "outcome": trues})
        table["bin"] = pd.cut(table.score, np.linspace(0, 1, 11), include_lowest=True)
        tables.append(
            table.groupby("bin", observed=True, as_index=False)
            .agg(n=("score", "size"), x=("score", "mean"), y=("outcome", "mean"))
            .assign(model=model, kind="reliability")
            .drop(columns="bin")
        )
    return tables


def uncertainty(frame, seed, repeats=60):
    y = frame.anomaly.to_numpy(bool)
    p = frame.score.to_numpy()
    groups = pd.factorize(frame.borrower_id)[0]
    rng = np.random.default_rng(seed)
    scores = []
    for _ in range(repeats):
        weights = rng.multinomial(
            groups.max() + 1, np.full(groups.max() + 1, 1 / (groups.max() + 1))
        )[groups]
        available = weights > 0
        if y[available].any() and not y[available].all():
            scores.append(
                average_precision_score(
                    y[available], p[available], sample_weight=weights[available]
                )
            )
    return np.quantile(scores, [0.025, 0.975]).tolist() if scores else [None, None]

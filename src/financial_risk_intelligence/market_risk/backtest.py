"""Likelihood-ratio coverage tests and joint VaR/ES diagnostics."""

import numpy as np
import pandas as pd
from scipy.special import xlogy
from scipy.stats import binomtest, chi2

from .risk import confidence_level


def bernoulli_ll(failures, successes, probability):
    return xlogy(successes, probability) + xlogy(failures, 1 - probability)


def coverage(exceptions, confidence):
    confidence_level(confidence)
    raw = np.asarray(exceptions)
    if raw.ndim != 1 or not np.isin(raw, [0, 1]).all():
        raise ValueError("exceptions must be a binary vector")
    flags = raw.astype(int)
    n = len(flags)
    hits = int(flags.sum())
    alpha = 1 - confidence
    counts = np.bincount(2 * flags[:-1] + flags[1:], minlength=4)
    n00, n01, n10, n11 = map(int, counts)
    result = {
        "n": n,
        "exceptions": hits,
        "expected_exceptions": n * alpha,
        "exception_rate": hits / n if n else None,
        "n00": n00,
        "n01": n01,
        "n10": n10,
        "n11": n11,
        "kupiec_df": 1,
        "independence_df": 1,
        "conditional_df": 2,
        **dict.fromkeys(
            [
                "kupiec_lr",
                "kupiec_p",
                "independence_lr",
                "independence_p",
                "conditional_lr",
                "conditional_p",
                "exact_p",
                "rate_low",
                "rate_high",
            ]
        ),
    }
    if n == 0:
        return result
    exact = binomtest(hits, n, alpha)
    interval = exact.proportion_ci()
    uc = max(
        0.0,
        2
        * (
            bernoulli_ll(n - hits, hits, hits / n) - bernoulli_ll(n - hits, hits, alpha)
        ),
    )
    result.update(
        exact_p=exact.pvalue,
        rate_low=interval.low,
        rate_high=interval.high,
        kupiec_lr=uc,
        kupiec_p=chi2.sf(uc, 1),
    )
    if n < 3 or not (n00 + n01 and n10 + n11):
        return result
    pooled = (n01 + n11) / (n - 1)
    alternate = bernoulli_ll(n00, n01, n01 / (n00 + n01)) + bernoulli_ll(
        n10, n11, n11 / (n10 + n11)
    )
    ind = max(0.0, 2 * (alternate - bernoulli_ll(n00 + n10, n01 + n11, pooled)))
    result.update(
        independence_lr=ind,
        independence_p=chi2.sf(ind, 1),
        conditional_lr=uc + ind,
        conditional_p=chi2.sf(uc + ind, 2),
    )
    return result


def tail_diagnostics(
    loss, var, es, confidence, seed, *, block_size=10, repetitions=200
):
    confidence_level(confidence)
    y, v, e = [np.asarray(x, dtype=float) for x in (loss, var, es)]
    if not (y.ndim == 1 and y.shape == v.shape == e.shape) or not all(
        np.isfinite(x).all() for x in (y, v, e)
    ):
        raise ValueError("tail arrays must be finite and aligned")
    if (e + 1e-12 < v).any() or block_size < 1 or repetitions < 1:
        raise ValueError("incoherent ES or invalid bootstrap")
    hit = y > v
    alpha = 1 - confidence
    probability_score = np.where(hit, confidence * (y - v), alpha * (v - y))
    # Upper-tail FZ0 obtained by sign reversal of the lower-tail score.
    joint = (
        ((hit * (y - v) / alpha + v) / e + np.log(e) - 1).mean()
        if len(y) and (e > 0).all()
        else None
    )
    moment = hit * (y - v) - alpha * (e - v)
    ci = [None, None]
    if len(y) >= 2 * block_size:
        rng = np.random.default_rng(seed)
        starts = rng.integers(
            len(y), size=(repetitions, int(np.ceil(len(y) / block_size)))
        )
        indices = (starts[:, :, None] + np.arange(block_size)) % len(y)
        means = moment[indices.reshape(repetitions, -1)[:, : len(y)]].mean(axis=1)
        ci = np.quantile(means, [0.025, 0.975]).tolist()
    return {
        **coverage(hit, confidence),
        "mean_loss_on_exceptions": y[hit].mean() if hit.any() else None,
        "mean_es_on_exceptions": e[hit].mean() if hit.any() else None,
        "mean_var": v.mean() if len(y) else None,
        "mean_es": e.mean() if len(y) else None,
        "quantile_loss": probability_score.mean() if len(y) else None,
        "fz0": joint,
        "es_moment_mean": moment.mean() if len(y) else None,
        "es_moment_block_ci_low": ci[0],
        "es_moment_block_ci_high": ci[1],
    }


def summarize(forecasts, seed):
    records = []
    for (portfolio, model, confidence), original in forecasts.groupby(
        ["portfolio", "model", "confidence"]
    ):
        data = original.sort_values("date")
        regime_scores = []
        for regime, group in data.groupby("regime"):
            eligible = group.dropna(subset=["var", "es"])
            if not eligible.empty:
                summary = tail_diagnostics(
                    eligible.loss, eligible["var"], eligible.es, confidence, seed
                )
                # Transition tests are inappropriate on nonconsecutive regime slices.
                for key in (
                    "n",
                    "exceptions",
                    "mean_es",
                    "quantile_loss",
                    "fz0",
                    "mean_loss_on_exceptions",
                ):
                    regime_scores.append((str(regime), key, summary[key]))
        available = data.dropna(subset=["var", "es"])
        if not available.empty:
            summary = tail_diagnostics(
                available.loss, available["var"], available.es, confidence, seed
            )
            # Adjacent available rows can span forecast failures and aren't first-order daily transitions.
            if len(available) != len(data):
                for key in (
                    "n00",
                    "n01",
                    "n10",
                    "n11",
                    "independence_lr",
                    "independence_p",
                    "conditional_lr",
                    "conditional_p",
                    "es_moment_block_ci_low",
                    "es_moment_block_ci_high",
                ):
                    summary[key] = None
        else:
            summary = tail_diagnostics([], [], [], confidence, seed)
        records.append(
            {
                "portfolio": portfolio,
                "model": model,
                "confidence": confidence,
                "missing": len(data) - len(available),
                **summary,
                **{f"{regime}_{key}": value for regime, key, value in regime_scores},
            }
        )
    return pd.DataFrame(records)

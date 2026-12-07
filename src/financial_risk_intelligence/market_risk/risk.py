"""Loss-positive tail estimators, covariance and Euler portfolio attribution."""

import numpy as np
from scipy.stats import norm, t
from sklearn.covariance import LedoitWolf


def confidence_level(level):
    if not 0 < level < 1:
        raise ValueError("confidence must lie strictly between zero and one")


def empirical_tail(losses, confidence):
    """Inverse empirical CDF and integrated quantile including fractional atoms."""
    confidence_level(confidence)
    values = np.sort(np.asarray(losses, dtype=float))
    if values.ndim != 1 or not len(values) or not np.isfinite(values).all():
        raise ValueError("expected finite one-dimensional losses")
    position = confidence * len(values)
    nearest = round(position)
    if abs(position - nearest) < 1e-10 and 0 < nearest < len(values):
        position = float(nearest)
    boundary = int(np.ceil(position)) - 1
    full = int(position)
    tail_sum = (
        values[full:].sum() - (position - full) * values[min(full, len(values) - 1)]
    )
    return float(values[boundary]), float(tail_sum / (len(values) - position))


def parametric_tail(mean_return, sigma, confidence, df=None):
    confidence_level(confidence)
    if not np.isfinite([mean_return, sigma]).all() or sigma < 0:
        raise ValueError("invalid mean or volatility")
    if df is None:
        q = norm.ppf(confidence)
        return -mean_return + sigma * q, -mean_return + sigma * norm.pdf(q) / (
            1 - confidence
        )
    if not np.isfinite(df) or df <= 2:
        raise ValueError("Student t requires finite variance (df > 2)")
    scale = sigma * np.sqrt((df - 2) / df)
    q = t.ppf(confidence, df)
    return -mean_return + scale * q, -mean_return + scale * (
        (df + q * q) / (df - 1) * t.pdf(q, df) / (1 - confidence)
    )


def weights_array(values, size):
    w = np.asarray(values, dtype=float)
    if (
        w.shape != (size,)
        or not np.isfinite(w).all()
        or (w < 0).any()
        or not np.isclose(w.sum(), 1, atol=1e-10, rtol=0)
    ):
        raise ValueError("expected finite nonnegative weights summing to one")
    return w


def ewma_variance(returns, initial, decay):
    if not 0 < decay < 1 or not np.isfinite(initial) or initial < 0:
        raise ValueError("invalid EWMA parameters")
    variance = initial
    for value in returns:
        variance = decay * variance + (1 - decay) * value**2
    return variance


def covariance(returns, method="sample", decay=0.97):
    x = np.asarray(returns, dtype=float)
    if x.ndim != 2 or len(x) < 2 or x.shape[1] < 1 or not np.isfinite(x).all():
        raise ValueError("covariance requires finite aligned observations")
    if method == "sample":
        return np.atleast_2d(np.cov(x, rowvar=False, ddof=1))
    if method == "ledoit_wolf":
        return LedoitWolf().fit(x).covariance_
    if method != "ewma" or not 0 < decay < 1:
        raise ValueError("invalid covariance estimator or decay")
    weights = decay ** np.arange(len(x) - 1, -1, -1)
    weights /= weights.sum()
    centered = x - np.average(x, axis=0, weights=weights)
    return centered.T @ (centered * weights[:, None])


def covariance_root(matrix):
    a = np.asarray(matrix, dtype=float)
    if (
        a.ndim != 2
        or a.shape[0] != a.shape[1]
        or not np.isfinite(a).all()
        or not np.allclose(a, a.T, atol=1e-12, rtol=0)
    ):
        raise ValueError("expected a finite symmetric covariance")
    eig, vectors = np.linalg.eigh(a)
    tolerance = max(np.max(np.abs(eig)), 1e-15) * 1e-10
    if eig[0] < -tolerance:
        raise ValueError("covariance is not positive semidefinite")
    return (vectors * np.sqrt(np.maximum(eig, 0))) @ vectors.T


def simulate_returns(matrix, draws, seed, df=None):
    if not 1 <= draws <= 250000:
        raise ValueError("simulation count out of bounds")
    root = covariance_root(matrix)
    rng = np.random.default_rng(seed)
    x = rng.standard_normal((draws, len(root))) @ root
    if df is not None:
        if not np.isfinite(df) or df <= 2:
            raise ValueError("Student t requires finite variance")
        x *= np.sqrt((df - 2) / rng.chisquare(df, draws))[:, None]
    return x


def attribution(matrix, weights):
    covariance_root(matrix)
    cov = np.asarray(matrix)
    w = weights_array(weights, len(cov))
    sigma = np.sqrt(max(w @ cov @ w, 0))
    individual = np.sqrt(np.diag(cov).clip(min=0))
    marginal = cov @ w / sigma if sigma else np.full(len(w), np.nan)
    component = w * marginal
    return {
        "weights": w,
        "individual_volatility": individual,
        "portfolio_volatility": sigma,
        "marginal": marginal,
        "component": component,
        "risk_share": component / sigma if sigma else component,
        "diversification_ratio": w @ individual / sigma if sigma else np.nan,
    }

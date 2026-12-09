"""Estimated portfolio moments at the input return frequency."""

import numpy as np


def estimated_moments(weights, mean, covariance):
    weights = np.asarray(weights, dtype=float)
    expected = float(np.asarray(mean, dtype=float) @ weights)
    variance = float(weights @ np.asarray(covariance, dtype=float) @ weights)
    return expected, variance, float(np.sqrt(max(variance, 0)))

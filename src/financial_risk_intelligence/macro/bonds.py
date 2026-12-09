"""Fixed-rate bullet bond pricing and sensitivities."""

import numpy as np


def bond(face, coupon, maturity, frequency, annual_yield):
    """Regular coupon bullet bond, with nominal yield compounded per coupon period."""
    if (
        not np.isfinite([face, coupon, maturity, annual_yield]).all()
        or face <= 0
        or coupon < 0
    ):
        raise ValueError("invalid bond inputs")
    if (
        frequency not in (1, 2, 4, 12)
        or maturity <= 0
        or not float(maturity * frequency).is_integer()
        or annual_yield <= -frequency
    ):
        raise ValueError("invalid cash flow schedule or nominal yield")
    n = int(maturity * frequency)
    t = np.arange(1, n + 1)
    flows = np.full(n, face * coupon / frequency)
    flows[-1] += face
    base = 1 + annual_yield / frequency
    pv = flows * base ** (-t)
    price = float(pv.sum())
    macaulay = float((t / frequency) @ pv / price)
    modified = macaulay / base
    convexity = float((t * (t + 1)) @ pv / (frequency**2 * base**2 * price))
    return {
        "price": price,
        "macaulay": macaulay,
        "modified": modified,
        "convexity": convexity,
        "dv01": price * modified * 0.0001,
    }

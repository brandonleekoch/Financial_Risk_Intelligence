"""Separate deterministic transaction simulator with observable financial accounting."""

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from ..synthetic import write_part

FAMILIES = (
    "large_amount",
    "frequency_burst",
    "duplicate_payment",
    "rare_category",
    "balance_movement",
    "coordinated_cluster",
)
CATEGORIES = np.array(
    ["groceries", "transport", "utilities", "retail", "payroll", "luxury", "transfer"]
)
CHANNELS = np.array(["card", "online", "transfer", "branch"])
REGIONS = np.array(["Northeast", "Midwest", "South", "West"])
START = np.datetime64("2015-01-01", "s")
DAY = 86400


def balance(ids, owners, timestamp, amount, credit):
    signed = np.where(credit, amount, -amount)
    order = np.lexsort((ids, timestamp, owners))
    result = np.empty_like(amount)
    result[order] = (
        500000 + pd.Series(signed[order]).groupby(owners[order], sort=False).cumsum()
    )
    return result


def generate_batch(rng, start, stop, left, right, days, prevalence, severity):
    n, borrowers = right - left, stop - start
    if not n:
        raise ValueError("a transaction partition must be nonempty")
    activity = rng.lognormal(0, 0.65, borrowers)
    owner = rng.choice(borrowers, n, p=activity / activity.sum())
    opening = np.where(
        rng.random(borrowers) < 0.7, 0, rng.integers(0, int(days * 0.82), borrowers)
    )
    day = rng.integers(opening[owner], days)
    second = rng.integers(0, DAY, n)
    preference = rng.integers(0, 4, borrowers)
    channel_pref = rng.choice([0, 1, 2, 3], borrowers, p=[0.49, 0.32, 0.15, 0.04])
    category = np.where(
        rng.random(n) < 0.38,
        preference[owner],
        rng.choice(7, n, p=[0.29, 0.17, 0.12, 0.24, 0.11, 0.025, 0.045]),
    )
    channel = np.where(
        rng.random(n) < 0.62,
        channel_pref[owner],
        rng.choice(4, n, p=[0.48, 0.31, 0.17, 0.04]),
    )
    late = day > days * 0.7
    channel[late & (rng.random(n) < 0.15)] = 1
    monthly_rent = np.rint(rng.lognormal(10.9, 0.33, borrowers)).astype("int64")
    income = np.rint(rng.lognormal(12, 0.44, borrowers)).astype("int64")
    spend = rng.lognormal(0, 0.6, borrowers)
    season = 1 + 0.19 * np.cos(2 * np.pi * (day - 345) / 365)
    amount = np.rint(
        rng.lognormal(8.05, 0.92, n) * spend[owner] * season * np.where(late, 1.12, 1.0)
    ).astype("int64")
    recurring = (category == 2) & (rng.random(n) < 0.45)
    amount[recurring] = monthly_rent[owner[recurring]]
    day[recurring] = np.maximum(
        opening[owner[recurring]], day[recurring] // 30 * 30 + 3
    )
    day = np.minimum(day, days - 1)
    amount[category == 4] = income[owner[category == 4]]
    benign_high = rng.random(n) < 0.025
    amount[benign_high] = np.rint(
        amount[benign_high] * rng.uniform(2.0, 7.0, benign_high.sum())
    )
    credit = (category == 4) | ((category == 6) & (rng.random(n) < 0.48))
    labels = np.full(n, "ordinary", dtype="U24")
    strength = np.full(n, "ordinary", dtype="U12")
    ids = np.arange(left, right)
    stamp = day * DAY + second
    ordered = np.lexsort((ids, stamp, owner))
    prior = np.roll(ordered, 1)
    eligible = owner[ordered] == owner[prior]
    eligible[0] = False
    picks = rng.permutation(n)[: round(n * prevalence)]
    selected = set(picks.tolist())
    benign_pool = np.flatnonzero(eligible & ~np.isin(ordered, picks))
    benign = rng.choice(
        benign_pool, min(len(benign_pool), round(n * 0.018)), replace=False
    )
    first, donor = ordered[benign], prior[benign]
    for array in (amount, category, channel, credit):
        array[first] = array[donor]
    stamp[first] = np.minimum(
        stamp[donor] + rng.integers(60, 3600, len(first)), days * DAY - 1
    )
    groups = np.array_split(picks, len(FAMILIES))
    for name, ix in zip(FAMILIES, groups, strict=True):
        labels[ix] = name
        intensity = severity * rng.uniform(0.65, 1.35, len(ix))
        strength[ix] = np.where(intensity >= severity, "higher", "lower")
        if name == "large_amount":
            amount[ix] = np.rint(
                amount[ix] * (1 + rng.uniform(1.1, 3.7, len(ix)) * intensity)
            )
        elif name == "frequency_burst":
            for chunk in np.array_split(ix, max(1, int(np.ceil(len(ix) / 5)))):
                if len(chunk):
                    anchor = chunk[0]
                    owner[chunk] = owner[anchor]
                    stamp[chunk] = np.minimum(
                        stamp[anchor] + rng.integers(15, 4800, len(chunk)),
                        days * DAY - 1,
                    )
        elif name == "duplicate_payment":
            borrowers_prior = np.full(n, -1)
            borrowers_prior[ordered[eligible]] = prior[eligible]
            donors = borrowers_prior[ix]
            for j, donor_id in zip(ix, donors, strict=True):
                if donor_id >= 0 and donor_id not in selected:
                    category[j], channel[j], credit[j] = (
                        category[donor_id],
                        channel[donor_id],
                        credit[donor_id],
                    )
                    amount[j] = round(
                        amount[donor_id] * rng.choice([1.0, 0.99, 1.01, 1.025])
                    )
                    stamp[j] = min(
                        stamp[donor_id] + rng.integers(3, 5400), days * DAY - 1
                    )
                else:
                    amount[j] = round(amount[j] * 1.15)
        elif name == "rare_category":
            category[ix] = rng.choice([3, 5, 6], len(ix), p=[0.18, 0.64, 0.18])
            credit[ix] = False
        elif name == "balance_movement":
            amount[ix] = np.rint(amount[ix] * (1.5 + 3.5 * intensity))
            credit[ix] = rng.random(len(ix)) < 0.19
        else:
            for chunk in np.array_split(ix, max(1, int(np.ceil(len(ix) / 7)))):
                if len(chunk):
                    anchor = max(
                        stamp[chunk[0]], int(opening[owner[chunk]].max()) * DAY
                    )
                    stamp[chunk] = np.minimum(
                        anchor + rng.integers(0, 7200, len(chunk)), days * DAY - 1
                    )
                    amount[chunk] = np.rint(
                        np.median(amount[chunk]) * rng.uniform(0.84, 1.16, len(chunk))
                    )
                    channel[chunk] = rng.choice(
                        [0, 1, 2], len(chunk), p=[0.22, 0.61, 0.17]
                    )
    amount = np.maximum(amount, 1).astype("int64")
    result = balance(ids, owner, stamp, amount, credit)
    regions = rng.choice(REGIONS, borrowers)
    return {
        "transaction_id": ids,
        "borrower_id": owner + start,
        "timestamp": START + stamp.astype("timedelta64[s]"),
        "amount_cents": amount,
        "direction": np.where(credit, "credit", "debit"),
        "category": CATEGORIES[category],
        "merchant_category": CATEGORIES[category],
        "channel": CHANNELS[channel],
        "region": regions[owner],
        "balance_after_cents": result,
        "currency": "USD",
    }, {"transaction_id": ids, "scenario": labels, "severity": strength}


def generate(
    root,
    *,
    borrowers,
    transactions,
    months,
    seed=127,
    prevalence=0.01,
    severity=1.0,
    batch_size=2000,
):
    if not 20 <= borrowers <= 200000 or not borrowers <= transactions <= 5_000_000:
        raise ValueError("invalid transaction dimensions")
    if (
        not 6 <= months <= 180
        or not 0 < prevalence <= 0.10
        or not 0.3 <= severity <= 3
        or seed < 0
    ):
        raise ValueError("invalid simulation assumptions")
    root.mkdir(parents=True, exist_ok=False)
    end = np.datetime64("2015-01", "M") + np.timedelta64(months, "M")
    days = int(
        (end.astype("datetime64[D]") - START.astype("datetime64[D]")).astype(int)
    )
    files = []
    for batch, start in enumerate(range(0, borrowers, batch_size)):
        stop = min(start + batch_size, borrowers)
        rng = np.random.default_rng(np.random.SeedSequence([seed, batch]))
        events, truth = generate_batch(
            rng,
            start,
            stop,
            start * transactions // borrowers,
            stop * transactions // borrowers,
            days,
            prevalence,
            severity,
        )
        files.extend(
            [
                write_part(root, "fact_financial_transaction", batch, events),
                write_part(root, "transaction_truth", batch, truth),
            ]
        )
    manifest = {
        "classification": "synthetic_anomaly",
        "version": "transactions-enhanced-1",
        "currency": "USD",
        "money_unit": "cent",
        "panel_end_exclusive": str(end.astype("datetime64[D]")),
        "created_at": datetime.now(UTC).isoformat(),
        "config": {
            "borrowers": borrowers,
            "transactions": transactions,
            "months": months,
            "seed": seed,
            "prevalence": prevalence,
            "severity": severity,
            "batch_size": batch_size,
        },
        "files": files,
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest

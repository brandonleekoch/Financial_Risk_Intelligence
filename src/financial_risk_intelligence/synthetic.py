"""Versioned USD portfolio simulation with integer-cent accounting."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, Field, model_validator

PRODUCTS = ("personal", "auto", "mortgage", "business", "revolving")
REGIONS = ("Northeast", "Midwest", "South", "West")
VERSION = "1"


class Profile(BaseModel, extra="forbid"):
    borrowers: int = Field(gt=0)
    loans: int = Field(gt=0)
    months: int = Field(ge=6, le=360)
    transactions: int = Field(gt=0)
    seed: int = Field(default=127, ge=0)
    batch_size: int = Field(default=2000, gt=0, le=5000)

    @model_validator(mode="after")
    def borrower_coverage(self):
        if self.loans < self.borrowers:
            raise ValueError("loans must be at least borrowers")
        return self


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def month_date(index):
    return np.datetime64("2015-01", "M") + np.asarray(index).astype("timedelta64[M]")


def write_part(root, name, batch, columns):
    folder = root / name
    folder.mkdir(exist_ok=True)
    table = pa.Table.from_pandas(pd.DataFrame(columns), preserve_index=False)
    path = folder / f"{batch:05}.parquet"
    pq.write_table(table, path, compression="zstd")
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "path": str(path.relative_to(root)),
        "rows": table.num_rows,
        "sha256": checksum,
    }


def generate(root: Path, config: Profile):
    root.mkdir(parents=True, exist_ok=False)
    manifests = []
    # Only a completed snapshot receives a manifest.
    for batch, start in enumerate(range(0, config.borrowers, config.batch_size)):
        stop = min(start + config.batch_size, config.borrowers)
        rng = np.random.default_rng(np.random.SeedSequence([config.seed, batch]))
        for name, frame in simulate_batch(rng, config, start, stop).items():
            manifests.append(write_part(root, name, batch, frame))
    manifest = {
        "version": VERSION,
        "classification": "synthetic",
        "source": "simulation",
        "currency": "USD",
        "money_unit": "cent",
        "config": config.model_dump(),
        "created_at": datetime.now(UTC).isoformat(),
        "files": manifests,
        "panel_end_exclusive": str(month_date(config.months).astype("datetime64[D]")),
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def simulate_batch(rng, cfg, start, stop):
    n = stop - start
    borrowers = np.arange(start, stop)
    income = np.rint(rng.lognormal(11.05, 0.52, n) * 100).astype("int64")
    score = rng.normal(690, 67, n).clip(300, 850).astype("int16")
    utilization = rng.beta(2, 4, n)
    debt = np.rint(income / 12 * rng.beta(2, 6, n)).astype("int64")
    past_due = rng.poisson(0.35 + 1.7 * utilization)
    region = rng.choice(REGIONS, n)
    opened = rng.integers(0, cfg.months - 4, n)
    lo, hi = start * cfg.loans // cfg.borrowers, stop * cfg.loans // cfg.borrowers
    loan_id = np.arange(lo, hi)
    owner = np.searchsorted(
        (borrowers + 1) * cfg.loans // cfg.borrowers, loan_id, side="right"
    )
    m = len(loan_id)
    product = rng.choice(5, m, p=[0.35, 0.24, 0.18, 0.08, 0.15])
    principal = np.rint(
        np.array([12000, 24000, 240000, 55000, 7500])[product]
        * rng.lognormal(0, 0.40, m)
        * 100
    ).astype("int64")
    apr = (
        np.array([0.11, 0.071, 0.049, 0.089, 0.149])[product]
        + (850 - score[owner]) / 5200
    )
    term = np.array([36, 60, 360, 60, 48])[product]
    orig = opened[owner] + rng.integers(0, 4, m)
    maturity = orig + term
    monthly = apr / 12
    payment = np.rint(
        principal * monthly / -np.expm1(-term * np.log1p(monthly))
    ).astype("int64")
    ltv = np.where(np.isin(product, [1, 2]), rng.uniform(0.50, 0.98, m), np.nan)
    collateral = pd.array(
        np.where(np.isnan(ltv), np.nan, np.rint(principal / ltv)), dtype="Int64"
    )
    dti = debt * 12 / income
    base_risk = (
        (675 - score[owner]) / 100
        + 1.7 * dti[owner]
        + 0.8 * utilization[owner]
        + 0.18 * past_due[owner]
        + 3 * (apr - 0.1)
    )
    loan_data = {
        "loan_id": loan_id,
        "borrower_id": borrowers[owner],
        "product": np.asarray(PRODUCTS)[product],
        "origination_date": month_date(orig),
        "maturity_date": month_date(maturity),
        "original_principal_cents": principal,
        "annual_rate_decimal": apr,
        "term_months": term,
        "scheduled_payment_cents": payment,
        "payment_frequency": "monthly",
        "loan_to_value": ltv,
        "collateral_cents": collateral,
        "currency": "USD",
    }
    borrower_data = {
        "borrower_id": borrowers,
        "account_open_date": month_date(opened),
        "region": region,
        "annual_income_cents": income,
        "employment_months": rng.integers(0, 360, n),
        "monthly_debt_cents": debt,
        "credit_score": score,
        "debt_to_income": dti,
        "credit_utilization": utilization,
        "historical_delinquencies": past_due,
        "currency": "USD",
    }
    performance, truth = loan_history(
        rng,
        cfg.months,
        loan_id,
        orig,
        maturity,
        principal,
        monthly,
        payment,
        product,
        base_risk,
    )
    transactions, anomalies = transaction_history(
        rng, cfg, start, stop, borrowers, opened, region
    )
    return {
        "dim_borrower": borrower_data,
        "dim_loan": loan_data,
        "fact_loan_performance": performance,
        "credit_truth": truth,
        "fact_financial_transaction": transactions,
        "transaction_truth": anomalies,
    }


def loan_history(
    rng, months, ids, orig, maturity, principal, rate, payment, product, risk
):
    balance = principal.copy()
    delinquency = np.zeros(len(ids), dtype="int16")
    arrears = np.zeros_like(principal)
    distress = np.zeros(len(ids))
    closed = np.zeros(len(ids), dtype=bool)
    history, ground_truth = [], []
    for month in range(1, months):
        ix = np.flatnonzero((orig < month) & (maturity >= month) & ~closed)
        beginning = balance[ix]
        interest = np.rint(beginning * rate[ix]).astype("int64")
        due = np.where(
            month == maturity[ix],
            beginning,
            np.minimum(beginning, payment[ix] - interest),
        )
        prior_dpd = delinquency[ix]
        distress[ix] = 0.8 * distress[ix] + rng.normal(0, 0.4, len(ix))
        macro = 0.7 * np.sin(month / 10)
        miss_prob = sigmoid(-3.9 + risk[ix] + distress[ix] + macro + prior_dpd / 45)
        miss = rng.random(len(ix)) < miss_prob
        dpd = np.where(miss, np.minimum(prior_dpd + 30, 180), 0)
        default = miss & (
            (dpd >= 90)
            | ((dpd >= 60) & (rng.random(len(ix)) < 0.15))
            | (month == maturity[ix])
        )
        prepay_prob = sigmoid(-5 + 4 * rate[ix] - 0.6 * risk[ix])
        prepay = (
            ~miss
            & (prior_dpd == 0)
            & (due < beginning)
            & (rng.random(len(ix)) < prepay_prob)
        )
        principal_paid = np.where(miss, 0, np.where(prepay, beginning, due))
        interest_paid = np.where(miss, 0, interest + arrears[ix])
        arrears[ix] = np.where(miss & ~default, arrears[ix] + interest, 0)
        chargeoff = np.where(default, beginning, 0)
        closing = beginning - principal_paid - chargeoff
        recovery_rate = np.where(
            np.isin(product[ix], [1, 2]),
            rng.beta(4, 3, len(ix)),
            rng.beta(1.5, 6, len(ix)),
        )
        recovery = np.where(default, np.rint(chargeoff * recovery_rate), 0).astype(
            "int64"
        )
        recovery_lag = rng.integers(1, 7, len(ix))
        observed_recovery = default & (recovery > 0) & (month + recovery_lag < months)
        complete = closing == 0
        status = np.select(
            [default, prepay, complete, miss],
            ["defaulted", "prepaid", "paid", "delinquent"],
            default="current",
        )
        date = month_date(month).astype("datetime64[D]")
        history.append(
            pd.DataFrame(
                {
                    "loan_id": ids[ix],
                    "performance_date": np.full(len(ix), date),
                    "beginning_principal_cents": beginning,
                    "scheduled_principal_cents": due,
                    "scheduled_interest_cents": interest,
                    "actual_payment_cents": principal_paid + interest_paid,
                    "principal_paid_cents": principal_paid,
                    "interest_paid_cents": interest_paid,
                    "ending_principal_cents": closing,
                    "days_past_due": dpd,
                    "status": status,
                    "default_event": default,
                    "prepayment": prepay,
                    "chargeoff_cents": chargeoff,
                    "closed": complete,
                }
            )
        )
        ground_truth.append(
            pd.DataFrame(
                {
                    "loan_id": ids[ix],
                    "event_date": np.full(len(ix), date),
                    "latent_distress": distress[ix],
                    "miss_probability": miss_prob,
                    "exposure_at_default_cents": chargeoff,
                    "recovery_date": np.where(
                        observed_recovery,
                        month_date(month + recovery_lag).astype("datetime64[D]"),
                        np.datetime64("NaT", "D"),
                    ),
                    "recovery_cents": np.where(observed_recovery, recovery, 0),
                }
            )
        )
        balance[ix], delinquency[ix], closed[ix] = closing, dpd, complete
    return pd.concat(history, ignore_index=True), pd.concat(
        ground_truth, ignore_index=True
    )


def transaction_history(rng, cfg, start, stop, borrowers, opened, region):
    left = start * cfg.transactions // cfg.borrowers
    right = stop * cfg.transactions // cfg.borrowers
    ids = np.arange(left, right)
    n = len(ids)
    owner = rng.integers(0, len(borrowers), n)
    first = month_date(opened[owner]).astype("datetime64[s]").astype("int64")
    end = month_date(cfg.months).astype("datetime64[s]").astype("int64")
    timestamp = rng.integers(first, end)
    amount = np.rint(rng.lognormal(4.1, 1, n) * 100).astype("int64")
    category = rng.choice(
        ["groceries", "transport", "utilities", "retail", "payroll"], n
    )
    channel = rng.choice(["card", "online", "transfer", "branch"], n)
    labels = np.full(n, "ordinary", dtype="U24")
    anomalous = rng.permutation(n)[: n // 100]
    groups = np.array_split(anomalous, 6)
    for label, ix in zip(
        (
            "large_amount",
            "frequency_burst",
            "duplicate_payment",
            "rare_category",
            "balance_movement",
            "coordinated_cluster",
        ),
        groups,
        strict=True,
    ):
        labels[ix] = label
    large, burst, duplicate, rare, movement, cluster = groups
    amount[large] *= 35
    amount[movement] *= 60
    category[rare] = "luxury"
    direction = np.where(category == "payroll", "credit", "debit")
    source = (duplicate + 1) % max(n, 1)
    for array in (owner, timestamp, amount, category, channel, direction):
        array[duplicate] = array[source]
    timestamp[burst] = np.maximum(first[burst], end - 900) + rng.integers(
        0, 60, len(burst)
    )
    if len(burst):
        owner[burst] = owner[burst[0]]
    timestamp[cluster] = end - 60 + rng.integers(0, 30, len(cluster))
    amount[cluster] = 97500
    channel[cluster] = "online"
    signed = np.where(direction == "credit", amount, -amount)
    order = np.lexsort((ids, timestamp, owner))
    cumulative = pd.Series(signed[order]).groupby(owner[order]).cumsum().to_numpy()
    resulting = np.empty(n, dtype="int64")
    resulting[order] = 500000 + cumulative
    return (
        {
            "transaction_id": ids,
            "borrower_id": borrowers[owner],
            "timestamp": timestamp.astype("datetime64[s]"),
            "amount_cents": amount,
            "direction": direction,
            "category": category,
            "merchant_category": category,
            "channel": channel,
            "region": region[owner],
            "balance_after_cents": resulting,
            "currency": "USD",
        },
        {"transaction_id": ids, "scenario": labels},
    )

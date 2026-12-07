"""Monthly instrument observations from Alpha Vantage."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

URL = "https://www.alphavantage.co/query"
US_SYMBOLS = {"SPY", "AGG", "GLD", "VNQ"}
PRICES = {
    "1. open": "open",
    "2. high": "high",
    "3. low": "low",
    "4. close": "close",
    "5. adjusted close": "adjusted_close",
    "7. dividend amount": "dividend",
}


def parse_monthly(payload, symbol, since, retrieved_at):
    """Validate US dollar exchange-traded prices. Missing months break return chains."""
    if symbol not in US_SYMBOLS:
        raise ValueError("instrument is outside the verified USD pilot universe")
    if "Monthly Adjusted Time Series" not in payload:
        if "Note" in payload:
            raise ValueError("Alpha Vantage reported a request quota limit")
        raise ValueError(
            "Alpha Vantage did not return monthly adjusted data; check access and key"
        )
    if payload.get("Meta Data", {}).get("2. Symbol") != symbol:
        raise ValueError("Alpha Vantage response symbol does not match request")
    retrieved = datetime.fromisoformat(retrieved_at).date()
    current_month = retrieved.year * 12 + retrieved.month
    rows = []
    previous_month = previous_adjusted = None
    for label, data in sorted(payload["Monthly Adjusted Time Series"].items()):
        try:
            day = date.fromisoformat(label)
            prices = {name: Decimal(data[field]) for field, name in PRICES.items()}
            volume = int(data["6. volume"])
        except (TypeError, ValueError, InvalidOperation, KeyError):
            raise ValueError("malformed monthly instrument observation") from None
        month = day.year * 12 + day.month
        if (
            (previous_month is not None and month <= previous_month)
            or any(not price.is_finite() for price in prices.values())
            or prices["dividend"] < 0
            or min(prices[name] for name in PRICES.values() if name != "dividend") <= 0
            or not prices["low"] <= min(prices["open"], prices["close"])
            or not prices["high"] >= max(prices["open"], prices["close"])
            or volume < 0
        ):
            raise ValueError("invalid or duplicate monthly instrument observation")
        adjusted = prices["adjusted_close"]
        change = (
            float(adjusted / previous_adjusted - 1)
            if previous_month == month - 1
            else None
        )
        if day >= since and month < current_month:
            rows.append(
                (
                    "ALPHA_VANTAGE",
                    symbol,
                    day,
                    "USD",
                    *prices.values(),
                    volume,
                    change,
                    None,
                    retrieved_at,
                    "real",
                )
            )
        previous_month, previous_adjusted = month, adjusted
    if not rows:
        raise ValueError("no monthly instrument observations in requested window")
    return rows


def create_market_table(db):
    db.execute("""
        create table if not exists fact_instrument_monthly (
            provider varchar, symbol varchar, observation_date date, currency varchar not null,
            open decimal(20,8), high decimal(20,8), low decimal(20,8), close decimal(20,8),
            adjusted_close decimal(20,8), dividend decimal(20,8), volume bigint,
            adjusted_return double, available_on date, retrieved_at timestamptz not null,
            classification varchar not null check (classification = 'real'),
            primary key (provider, symbol, observation_date)
        )
    """)

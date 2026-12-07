# Instrument-level market data

Alpha Vantage publishes a monthly adjusted endpoint with up to 20+ years of history for supported symbols. It returns monthly open, high, low and close, adjusted close, volume and dividends. Daily adjusted data are listed as premium. The monthly endpoint is a zero-cost candidate subject to key entitlement and the provider's use restrictions. Its free key requires registration and accepting terms. The default license is private individual noncommercial use with eligibility restrictions, including some financial-services affiliations. Verify storage and use eligibility for the target machine. Keep payloads and derived rows private. [API documentation](https://www.alphavantage.co/documentation/#monthlyadj), [Terms](https://www.alphavantage.co/terms_of_service/), [Key registration](https://www.alphavantage.co/support/)

The proposed four-symbol universe uses SPY for US large-cap equity, AGG for broad US investment-grade bonds, GLD for gold exposure, and VNQ for US listed real estate. Current listings create survivor selection. Independently audit dividend treatment, splits, distributions, and delisting coverage before using adjusted-close changes as total returns. The workflow retains dividends and raw close, treats adjusted-price changes as descriptive, and avoids computing a return across a missing month. The in-progress month is omitted. All historical availability dates remain unknown.

After the eligible owner obtains a key and sets `ALPHA_VANTAGE_API_KEY` securely, run on the authorized machine.

```sh
uv run --locked fri acquire ALPHA_VANTAGE data/raw/market-pilot --since 2006-01-01 --confirm-storage-rights
uv run --locked fri load-public data/raw/market-pilot
```

The four requests produce a bounded snapshot if the key permits them. Live symbol coverage, adjusted-price methodology and total-return validation remain open. French factor returns live in a separate table and serve factor and benchmark research. A separately licensed provider with historical membership and delisting returns may be needed for survivorship-aware optimization.

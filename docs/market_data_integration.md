# Instrument-level market data

Alpha Vantage publishes a monthly adjusted endpoint with up to 20+ years of history for supported symbols. It returns monthly open, high, low and close, adjusted close, volume and dividends. Daily adjusted data are listed as premium. The monthly endpoint is a zero-cost candidate subject to key entitlement and the provider's use restrictions. Its free key requires registration and accepting terms. The default license is private individual noncommercial use with eligibility restrictions, including some financial-services affiliations. Verify storage and use eligibility for the target machine. Keep payloads and derived rows private. [API documentation](https://www.alphavantage.co/documentation/#monthlyadj), [Terms](https://www.alphavantage.co/terms_of_service/), [Key registration](https://www.alphavantage.co/support/)

The proposed four-symbol universe uses SPY for US large-cap equity, AGG for broad US investment-grade bonds, GLD for gold exposure, and VNQ for US listed real estate. Current listings create survivor selection. Independently audit dividend treatment, splits, distributions, and delisting coverage before using adjusted-close changes as total returns. The workflow retains dividends and raw close, treats adjusted-price changes as descriptive, and avoids computing a return across a missing month. The in-progress month is omitted. All historical availability dates remain unknown.

After the eligible owner obtains a key and sets `ALPHA_VANTAGE_API_KEY` securely, run on the authorized machine.

```sh
uv run --locked fri acquire ALPHA_VANTAGE data/raw/market-pilot --since 2006-01-01 --confirm-storage-rights
uv run --locked fri load-public data/raw/market-pilot
```

The four requests produce a bounded snapshot if the key permits them. Live symbol coverage, adjusted-price methodology and total-return validation remain open. French factor returns live in a separate table and serve factor and benchmark research. A separately licensed provider with historical membership and delisting returns may be needed for survivorship-aware optimization.

## Milestone 3 data scope

The fixed monthly French adapter and its existing private descriptive scope were reused. The current library supplies no verified publication history for individual observations and displays the authors' copyright notice. Monthly outputs stay private, including the local retrospective factor fits, correlation and tail summaries. The public milestone contains synthetic charts and methods. [Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)

| Daily candidate | Availability, financial basis and decision |
| --- | --- |
| French daily files | Downloadable aggregate research factor and portfolio series without a key. Review CRSP-based construction, portfolio history, missingness and revisions. Daily dates alone establish no publication history. Existing permissions cover local monthly descriptive research, so the daily predictive and publication scope remains unverified. [Data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) |
| U.S. Treasury | Daily par yields are publicly accessible. Yields are curve quotes and require a bond pricing, coupon accrual and reinvestment convention to become an asset return series. Retrospective observations also require publication and revision verification for forecasting. [Interest rate statistics](https://home.treasury.gov/resource-center/data-chart-center/interest-rates) |
| CRSP academic databases | A research license can provide corporate-action, delisting and historical security data. Access and redistribution depend on institutional agreements and entitlements. Those rights were not available in this project. [CRSP US stock databases](https://www.crsp.org/research/crsp-us-stock-databases/) |
| Alpha Vantage | Adjusted daily prices with split and dividend data are documented as premium. The established free monthly path uses account credentials and private use terms. A current symbol panel also requires explicit historical membership and delisting checks. [API documentation](https://www.alphavantage.co/documentation/#dailyadj) |

Daily acquisition was deferred. The synthetic weekday calendar and observable inputs support daily forecast validation without assuming exchange calendars, historical dataset availability or publication rights.

## Milestone 4 authorization decision

The official API page still documents monthly adjusted close and dividends, with coverage advertised up to 25+ years for some symbols. The SPY, AGG, GLD and VNQ adapter remains a bounded four-symbol pilot. Current owner eligibility, key entitlement, storage, quantitative modeling rights and publication rights were not established for this run. An eligible owner would need to review the applicable terms, supply an authorized key privately, and confirm the research and retention scope before acquisition. A later run would also need to audit dividends and split adjustments, delisting coverage, common inception dates, revisions and survivor selection. The published results use only synthetic instruments. The established private descriptive French scope remains distinct from predictive portfolio research. [API documentation](https://www.alphavantage.co/documentation/#monthlyadj) · [Provider terms](https://www.alphavantage.co/terms_of_service/)

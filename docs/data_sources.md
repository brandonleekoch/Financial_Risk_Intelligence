# Data source registry

The checked-in [provider registry](../configs/providers.toml) records access, retrieval, coverage, native units, reliability, availability, use and redistribution conditions. The public loaders register these entries in the warehouse as JSON. Official documentation and series pages were reviewed on December 6, 2026. The follow-up Cloud run reached every listed host and loaded 14,940 French library factor and portfolio records. See the [measured acquisition report](../reports/public_data_integration_validation.md).

| Provider | Acquisition and limitations |
| --- | --- |
| FRED | Version 1 series metadata and paginated observations require a personal API key. The service can change request limits. Current snapshots have unknown historical availability. Series-specific copyrights and source coverage apply. [API terms](https://fred.stlouisfed.org/docs/api/terms_of_use.html), [FRED legal notices](https://fred.stlouisfed.org/legal/) |
| ALFRED | The official observations endpoint supports real-time intervals. Full-range queries can return multiple revisions for an observation. Eligible vintage dates use a conservative next-day cutoff. Archival coverage is series-dependent. [Observations API](https://fred.stlouisfed.org/docs/api/fred/series_observations.html), [Real-time periods](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) |
| SEC EDGAR | Public Companyfacts JSON uses no key. Supply an application name and contact email. SEC limits automated traffic to ten requests per second across machines. This adapter runs serially with at least 250 ms between its own requests and bounded retries. The validation list contains three CIKs and the optional convenience universe contains 50. [EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [Webmaster FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions) |
| Kenneth French | Provider-hosted CSV ZIPs for US three and five factors, momentum, and 49 value-weighted industry portfolios. No key and no published numerical request quota located. Monthly returns requested from 2006 onward by default, subject to file coverage. Recent and historical source construction can change. Publication dates remain unknown in the adapter. [Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) |
| Freddie Mac | The Standard dataset contains selected single-family mortgage originations from 1999 onward, monthly performance and loss fields. Register in Clarity and accept applicable terms. Covered noncommercial use is free. Commercial redistribution requires a licensing agreement. Coverage is retrospective and subject to revisions and sample selection. [Standard dataset and access](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset) |

## Macroeconomic series

The API metadata is authoritative for exact coverage, seasonal adjustment and native units at retrieval. Spend and output levels carry USD or chained USD units. Rates and returns use different field types. ICE spread pages say FRED retains only three years beginning April 2026. University of Michigan sentiment carries a third-party copyright notice. Source-specific permissions can require removing those series from a local acquisition list.

| Series | Purpose | Frequency and native units |
| --- | --- | --- |
| [GDPC1](https://fred.stlouisfed.org/series/GDPC1), [A191RL1Q225SBEA](https://fred.stlouisfed.org/series/A191RL1Q225SBEA) | Real GDP level and annualized quarter-over-quarter growth | Quarterly, chained 2017 USD billions and percentage change |
| [CPIAUCSL](https://fred.stlouisfed.org/series/CPIAUCSL), [CPILFESL](https://fred.stlouisfed.org/series/CPILFESL) | Headline and core CPI | Monthly indexes, 1982–84 = 100 |
| [PCE](https://fred.stlouisfed.org/series/PCE), [PCEPI](https://fred.stlouisfed.org/series/PCEPI), [PCEPILFE](https://fred.stlouisfed.org/series/PCEPILFE) | Consumption and headline/core deflators | Monthly, USD billions or price index |
| [FEDFUNDS](https://fred.stlouisfed.org/series/FEDFUNDS), [DFF](https://fred.stlouisfed.org/series/DFF) | Effective federal funds rate | Monthly and daily, percent |
| [DGS2](https://fred.stlouisfed.org/series/DGS2), [DGS10](https://fred.stlouisfed.org/series/DGS10), [T10Y2Y](https://fred.stlouisfed.org/series/T10Y2Y) | Constant-maturity Treasury yields and curve spread | Daily, percent or percentage-point spread |
| [UNRATE](https://fred.stlouisfed.org/series/UNRATE), [ICSA](https://fred.stlouisfed.org/series/ICSA), [PAYEMS](https://fred.stlouisfed.org/series/PAYEMS) | Unemployment, initial claims and payrolls | Monthly percent, weekly count, monthly thousands of persons |
| [INDPRO](https://fred.stlouisfed.org/series/INDPRO), [RSAFS](https://fred.stlouisfed.org/series/RSAFS), [UMCSENT](https://fred.stlouisfed.org/series/UMCSENT) | Output, retail and sentiment | Monthly, index, USD millions and index |
| [HOUST](https://fred.stlouisfed.org/series/HOUST), [MORTGAGE30US](https://fred.stlouisfed.org/series/MORTGAGE30US) | Housing starts and mortgage rate | Monthly thousands of units annualized, weekly percent |
| [BAMLC0A0CM](https://fred.stlouisfed.org/series/BAMLC0A0CM), [BAMLH0A0HYM2](https://fred.stlouisfed.org/series/BAMLH0A0HYM2) | Investment-grade and high-yield credit spreads | Daily percentage-point spreads |
| [NFCI](https://fred.stlouisfed.org/series/NFCI), [USREC](https://fred.stlouisfed.org/series/USREC), [GDPPOT](https://fred.stlouisfed.org/series/GDPPOT) | Financial conditions, recession chronology and potential output | Weekly index, monthly binary indicator, quarterly chained 2017 USD billions |

Recession dates can become known well after the period dated. Potential output can include projections. The point-in-time macro parser excludes rows whose periods are later than the vintage date. Researchers should still assess release semantics series by series.

## Optional live use

On a network that permits provider access, export `SEC_USER_AGENT` with your application and contact address. The SEC defaults fetch Apple, Microsoft and Alphabet. Use `--full-universe` for the configured 50 CIKs after validating a small run.

```sh
uv run --locked fri acquire SEC data/raw/sec
uv run --locked fri load-public data/raw/sec
```

For FRED and ALFRED obtain a personal API key and set `FRED_API` securely, with `FRED_API_KEY` as a fallback. For FRED, ALFRED and FRENCH, review applicable storage rights before passing `--confirm-storage-rights`. Use `--series` for a subset of registered FRED or ALFRED series. Official terms restrict the project's intended FRED use until authorized. Use `--since YYYY-MM-DD` to bound observations, monthly market periods or SEC filing dates. Refresh into a new raw directory every time. The raw payloads include the original series notes and other source metadata.

See the [FRED](fred_integration.md), [ALFRED](alfred_integration.md), [SEC](sec_edgar_integration.md), [Freddie Mac](freddie_mac_integration.md), and [instrument market data](market_data_integration.md) workflows.

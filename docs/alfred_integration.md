# ALFRED integration

ALFRED uses the same FRED credential and official API. A bounded `series/vintagedates` call returned HTTP 200. Historical persistence is subject to the permissions in the [FRED integration guide](fred_integration.md).

With authorization, start with one revision-sensitive series and a short observation window. The default selection contains eight series. Expand after checking vintage counts, memory, date coverage, and licensing for each series.

```sh
uv run --locked fri acquire ALFRED data/raw/alfred-pilot --series GDPC1 --since 2020-01-01 --confirm-storage-rights
uv run --locked fri load-public data/raw/alfred-pilot
```

The observations endpoint supplies inclusive real-time start and end dates. The real-time start identifies the row's vintage. `economic_asof` uses previous-day eligibility for date-only releases and excludes unknown dates and current FRED snapshots. An observation date refers to the measured period. Explicit missing values stay null. Refreshes preserve keys omitted from newer downloads and update matching keys and vintage end dates. Retain manifests and raw snapshots to trace source corrections. [API observations](https://fred.stlouisfed.org/docs/api/fred/series_observations.html), [Real-time periods](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html)

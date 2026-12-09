# Build a research terminal

Begin with the setup in the [terminal guide](../financial_risk_terminal.md#run-the-portable-demonstration). The repository includes measured prepared outputs, so these exercises work offline after installing dependencies. Use a separate output path for any experimental bundle.

## 1. Trace a KPI

Open Executive Overview and inspect the credit exposure request in the browser network panel. Identify the selected cutoff, population, source fingerprint and units. Follow the value from the UI through the API projection to the behavioral portfolio source. USD 160,883,844.09 at the Small mature cutoff corresponds to 16,088,384,409 original cents.

**Python exercise.** Fetch the cutoff with the HTTP client and reconcile realized loss and expected loss. Keep missing realized loss distinct from zero. Add an assertion that the benchmark credit exposure is not added to the stress investment notional.

## 2. Query Parquet with bounded SQL

Prepared files are typed Parquet even when the origin file is CSV. DuckDB reads the projection without constructing a permanent database.

```sql
select count(*) as n,
       count(*) filter (where loss > var) as exceptions,
       avg(var) as mean_daily_var
from read_parquet('terminal-demo/small/market_tail.parquet')
where portfolio = 'equal' and model = 'historical' and confidence = 0.95;
```

Check that `n` is 315 and reconcile exceptions and average VaR to `market_backtest`. Add a bounded date range. Try using parameters in Python, and compare the result to a catalog-approved URL filter. Explain why SQL identifiers come from a resource registry while filter values are bound.

## 3. Follow a typed endpoint

Open the local OpenAPI UI at `/docs` and try an alert request with a 15-row limit. Then pass an unsupported sort column, offset, and date range. Observe when the API returns empty rows and when it rejects input. Update a local experimental TypeScript interface to render an additional table value. Keep schema metadata available to the components without duplicating SQL.

**React exercise.** Choose another research profile while a slow request is in flight. Trace the fetch effect cleanup and identify how the component rejects stale responses. Add a small test for your change. Keep direct URL navigation and keyboard navigation working.

## 4. Choose a financial visualization

Compare the tail forecast, credit migration, return histogram and efficient frontier. Describe why dates are appropriate for one view, risk–return coordinates for another, and state-transition pairs for a matrix. Inspect the difference between a confidence level and a model probability. Confirm that historical Treasury percent is displayed differently from decimal simulated yields.

**TypeScript exercise.** Add a chart tooltip that displays the event date and actual historical or simulated source scope. Keep unit conversion in a presentation formatter. Use the originating value for all derived percentages.

## 5. Evaluate bounded financial interactions

For assets with weights `w`, expected returns `μ` and covariance `Σ`, compare `μᵀw` and `sqrt(wᵀΣw)` to the portfolio calculator. Confirm that changing weights changes both measures, and that a weight vector totaling 0.9 is rejected. Compare a bond's exact repricing under a 100-bp shock to the duration approximation. In stress, explain why an integrated macro scenario can be compared across books even though the loss measures cannot be summed.

## 6. Test the application end to end

Run the Python and Playwright suites. Extend the Playwright checks to select a different forecast, inspect an alert page, navigate with Tab, and simulate a failed fetch. Review the screenshot at a small viewport. A successful build proves compilation. A browser test proves the chart and controls render and respond to real API output.

## 7. Review release controls

Follow a report's source and projection digests. Change a single byte in a copied bundle and check that a fresh server fails readiness. Try a path-like resource name and a registry mutation. Explain why a model card and a sanitized approval receipt can be published without distributing the model artifact. Discuss the difference between an authenticated maintainer approving a local research candidate and the terminal displaying that approval.

## Discussion

- Which dates define a strict forecast evaluation and which dates describe when a source was retrieved?
- How would you preserve extreme returns when thinning a chart for a constrained device?
- Why can an accurate ROC-AUC coexist with an impractical alert review queue?
- What part of a dashboard should fail if a required table changes schema?
- What would you measure before selecting a memory limit or running multiple workers?

[Measured validation](../../reports/milestone_7_validation.md) · [Application architecture](../financial_risk_terminal.md)

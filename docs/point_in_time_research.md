# Point-in-time research

Use date cutoffs consistently. ALFRED and SEC helpers use start-of-day dates. A known day with unknown publication time becomes eligible at the following date boundary. This conservative one-day convention avoids look-ahead from same-day ordering. Synthetic credit helpers use end-of-day scoring with deterministic accrued monthly states available at the modeled performance dates.

- `economic_asof(db, cutoff)` selects the archived version whose source interval covers the previous day. Unknown vintages and FRED snapshots are excluded. Explicit missing releases remain missing. `lagged_economic_features` shifts only retrieved observations within their native series.
- `corporate_asof(db, cutoff)` considers filings available by the cutoff and takes the latest filed version per company, concept, unit and period. Same-day filing ties remain visible. Resolve them with accessions or finer-grained timestamps before using them in a feature join.
- `asof_join` aligns entity-level events to the latest explicitly available feature by timestamp. Resolve right-hand ties and align key/time types before joining.
- `loan_features_asof` builds an allowlisted open-loan cohort using only available borrower, origination and performance fields. `default_labels` looks forward in a separate call.
- `chronological_split` assigns disjoint windows and purges features with label horizons that reach the next split. Filter censored labels before fitting and fit transforms using training rows only.

A default label is defined on `(cutoff, cutoff + horizon]` for open, originated loans as of cutoff. A known terminal nondefault is a competing outcome and can be zero. Unresolved cases have a null label if the observation window has not matured. The caller's observation cap is also bounded by the stored snapshot extent. For time-to-event work, retain terminal reason and censoring instead of assuming that all zeros have full exposure time.

Never fill a publication gap with later values. Aggregate mixed frequencies only after applying the cutoff, retain coverage dates, and document any permissible forward carry policy. French rows have unknown historical availability and remain descriptive until dated files or verified historical release information can support as-of use.

Instrument adjusted prices and Freddie Mac release snapshots lack verified historical publication dates. The mortgage strict performance view excludes them until availability is established. Treat French monthly factors as descriptive. SEC ratio rows retain accession and first eligible date, and missing inputs remain null. [Freddie Mac methodology](freddie_mac_integration.md), [SEC ratios](sec_edgar_integration.md)

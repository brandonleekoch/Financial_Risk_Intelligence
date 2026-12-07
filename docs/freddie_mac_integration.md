# Freddie Mac mortgage ingestion

The supported layout is the July 2026 Standard and sample layout introduced in release 47. Each file is headerless and pipe-delimited. Earlier releases have different fields and signed loss conventions and require their own layout mapping before import. The current files expose first payment and maturity months. Exact loan origination dates are unavailable in this layout. [Dataset, guide, layout, and release notes](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset)

## Obtain one sample

1. Register or sign in to Clarity Data Intelligence using the link on the Freddie Mac dataset page.
2. Review the current terms and confirm personal or internal credit research eligibility. Accept the applicable terms yourself if you agree.
3. Under **Data Download**, choose one **Single-Family Loan-Level Dataset Sample** year, preferably 2010, using the release 47 or later layout. Download `sample_2010.zip` into the git-ignored `data/raw/freddie/` directory.

The guide describes a sample of 50,000 loans per full vintage year with separate origination and performance members. The download portal returned HTTP 401 when accessed without authentication. The published guide documents authenticated downloads through Clarity. No authorized unattended download API was verified. [User guide](https://www.freddiemac.com/fmac-resources/research/pdf/user_guide.pdf), [Dataset terms](https://capitalmarkets.freddiemac.com/crt/docs/pdfs/fre_terms_conditions_sflld.pdf)

```sh
uv run --locked fri import-freddie data/processed/freddie-sample-2010 data/raw/freddie/sample_2010.zip --layout 2026-07 --confirm-storage-rights
```

For extracted input, pass both `sample_orig_2010.txt` and `sample_perf_2010.txt` in place of the ZIP. Standard releases use `historical_data_YYYYQn.zip` or the corresponding `orig_YYYYQn.txt` and `perf_YYYYQn.txt`. To load an existing Parquet snapshot after an interrupted database write, repeat the command with the snapshot path and rights flag, omitting source filenames. Use a new snapshot path for changed inputs. `--fixture` explicitly classifies controlled inputs and keeps them out of real-mortgage research views.

Inspect the raw row counts, checksummed manifest, warehouse growth and elapsed time after the first real import. Parsing writes Parquet in batches of 25,000 rows. DuckDB can spill validation and analytical joins to disk. Actual sample disk usage and peak application memory remain unknown until a real sample is imported.

## Research definitions

- Keep releases separate via `release_id`. Multiple releases and the Standard population can overlap; select one consistent release and one population. Use first payment month as an explicit cohort proxy when grouping vintages.
- Use `mortgage.performance_features` for descriptive monthly states. `mortgage.strict_performance_features` remains empty until independent release availability is established. Reporting month describes the mortgage state. Outcome and loss fields live in `mortgage.lifecycle`.
- First observed distress is the first disclosed 90+ day delinquency or REO acquisition status. A loan already distressed on the first observed month is left-truncated. The exact default date is unknown. The prior contiguous month's UPB is an exposure proxy, with missing gaps preserved.
- Code 01 is voluntary payoff or maturity. An earlier-than-scheduled 01 may be a prepayment candidate, with modification and maturity changes evaluated before assigning a clean label. Third-party sale, short sale or charge-off, REO disposition, whole-loan sale, reperforming securitization and defect removal stay distinguishable. Last observed records without a disclosed termination are right-censored at the observed reporting boundary. Treat intervening observation gaps explicitly.
- Keep provider-reported actual loss and recovery amounts in USD. For supported terminal codes, a reconstructed loss is available when every signed component is present and there is no defect settlement. Loss divided by removal UPB is a descriptive measure with its own denominator.
- Keep data and derived artifacts local. The terms describe a conditional allowance for some noncommercial research publication that cannot reconstruct data or identify individuals. They also restrict third-party distribution of data and derived products. Confirm the applicable agreement and obtain clarification or written permission before releasing analyses, datasets, models or weights. Never link records for re-identification. [Dataset terms](https://capitalmarkets.freddiemac.com/crt/docs/pdfs/fre_terms_conditions_sflld.pdf), [Licensing agreement](https://www.freddiemac.com/fmac-resources/research/pdf/dataset_licensing_agreement.pdf)

After the sample is live-validated, consider four sample vintages in one release. Use 2007 and 2010 for training cohorts, 2014 for validation, and 2019 for out-of-time evaluation, with a defined horizon such as 24 months and outcomes purged at chronological split boundaries. These vintages span the financial crisis, recovery, and pandemic exposure. Count credit events, left truncation, missing months, competing outcomes, and right-censoring before committing to the design. This plan is mortgage-specific.

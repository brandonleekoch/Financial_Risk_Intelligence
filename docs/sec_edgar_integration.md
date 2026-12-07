# SEC EDGAR integration

The official hosts returned HTTP 200 on connectivity checks. Companyfacts requires the owner's application identifier and legitimate contact email in `SEC_USER_AGENT`, and uses no API key. Set the variable securely in the target environment before running the commands. The HTTP client uses the contact only for SEC requests. [EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [Fair access](https://www.sec.gov/about/webmaster-frequently-asked-questions)

```sh
uv run --locked fri acquire SEC data/raw/sec-pilot --since 2006-01-01
uv run --locked fri --database data/sec-pilot.duckdb load-public data/raw/sec-pilot
# After validating the pilot, load the full snapshot into the main local warehouse.
uv run --locked fri acquire SEC data/raw/sec-universe --since 2006-01-01 --full-universe
uv run --locked fri load-public data/raw/sec-universe
```

The pilot is Apple, Microsoft and Alphabet. Compare distinct CIKs, accession numbers, forms, reporting periods, units and nonzero fact counts before repeating with a fresh path and `--full-universe`. The 50-company convenience universe is contemporaneous and survivorship-prone. The current ticker mapping is captured separately with retrieval time and can include multiple share classes. It has no historical validity assumption.

USD US-GAAP facts from 10-K, 10-Q and their amendments retain exact concepts, accession, filing date, period and amendment form. Fiscal year and fiscal period are filing context. Period length identifies quarter, annual and other duration observations. `corporate_asof` excludes future filings and leaves same-day ties visible. `corporate_ratios_asof` combines exact concept tags in a single filing and period, using matching period-end balance sheets for stock inputs. Incomplete formulas return null. ROA and ROE use ending balances and retain native period length. Debt-to-equity requires all three debt components. Free cash flow uses matching operating cash flow and cash payments for property, plant and equipment. Ratios remain accession-specific so amendments cannot silently inherit inputs from other filings.

The loader logs and excludes facts whose reporting period ends after their filing date. The raw snapshots preserve those source records for inspection. SAP and TotalEnergies returned Companyfacts and company metadata, with zero facts in the supported taxonomy, currency and form scope. The full validation measures coverage, filing-day cutoffs, and formula availability. [Measured SEC results](../reports/public_data_integration_validation.md)

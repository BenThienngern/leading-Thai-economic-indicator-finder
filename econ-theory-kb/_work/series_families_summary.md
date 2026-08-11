# Phase 0 — Series-family index: summary for user review

**Input**: `series_index_full_catalog.csv` — 30,368 series (code, description, frequency, category).
**Output**: `series_families.json` — 250 families across 29 themes.
**Method**: normalize the `category` column (the source's own table names: 335 raw → 269 after merging cosmetic variants), then assign each table to a theme via ordered keyword rules; tables with <8 series pooled per theme. Script: `build_series_families.py` (rerunnable).

## Theme overview (series / families)

| Theme | Series | Families | Relevance to Y = broad money |
|---|---|---|---|
| direct_investment | 12,862 | 16 | Country×sector FDI breakdowns; 42% of catalog, mostly fine-grained noise — aggregates matter |
| bank_credit | 5,466 | 19 | Core: claims on private sector |
| banking_system | 2,373 | 31 | Bank balance sheets, soundness, LCR |
| labour_market | 2,009 | 25 | Distant driver of credit demand |
| foreign_trade | 1,446 | 25 | Current-account leg of NFA |
| sectoral_balance_sheets | 1,129 | 7 | ODC/CB/SFI balance sheets — near-identity to M2 |
| balance_of_payments | 661 | 4 | NFA flows |
| bank_deposits_loans | 630 | 7 | M2 components by holder/size/province |
| interest_rates | 580 | 11 | Policy transmission |
| fiscal | 384 | 13 | Net claims on government |
| payment_systems | 357 | 23 | Currency/deposit substitution signals |
| debt_securities | 338 | 13 | BOT bond sterilization, holder shifts |
| domestic_demand_indicators | 257 | 10 | PCI/PII, retail index |
| portfolio_flows | 237 | 4 | Hot-money leg of NFA |
| monetary_aggregates | 227 | 4 | **Y itself**: M1/M2, DC survey, currency |
| external_position | 189 | 4 | External debt, IIP |
| prices | 187 | 6 | CPI, RPPI |
| exchange_rates | 175 | 3 | USD/THB, NEER/REER |
| property | 171 | 3 | Collateral / credit-cycle channel |
| consumer_credit | 169 | 3 | Credit cards, personal loans |
| bot_balance_sheet | 139 | 1 | BOT operations footprint |
| tourism | 78 | 1 | Services exports → NFA |
| others (agriculture, national_accounts, sentiment, fx_reserves, industrial, equity, energy, other) | ~300 | 18 | Mixed |

Key Y-side families: `monetary aggregates and components` (MFDC00BM… codes, 33 series incl. broad money), `depository corporations survey` (ECMFBOT0M…, 83 series — the monetary survey identity counterparts), `currency in circulation` (15), `other depository corporations survey` (96).

## Catalog quirks

1. **Source typos**: e.g. category `mports Classified by Economic Classification (US$)` (missing "I"); `northestern`, `nothern` misspellings in regional table names.
2. **Systematic duplication**: most external-sector tables exist twice (THB and US$ units) with distinct codes; several tables exist in vintage pairs (`(2002-present)`, `(2005- present)`) and ISIC Rev.3/Rev.4 pairs — likely discontinued vs. continuing versions. De-dup at extraction, not here.
3. **Extreme tail concentration**: 6 FDI table groups = 12.8k series (country × sector cells). Family-level treatment is essential; individual codes there are near-useless as candidates.
4. **65 rows have empty `frequency`**; a handful of descriptions contain embedded commas/quotes that break naive CSV parsing (parse with a proper CSV reader).
5. **Frequency mix**: Quarterly 18,430; Monthly 10,744; Annual 772; Daily 283; Semi-annual 62; Weekly 12. Monthly series are the practical candidate pool for leading-indicator work on monthly M2.
6. 250 families is slightly above the ~100–200 target; the 29-theme layer provides the coarser view. Themes with many families (banking_system 31, labour_market 25) reflect real table diversity, not noise.

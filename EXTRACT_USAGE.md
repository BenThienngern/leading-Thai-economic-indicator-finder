# extract.py — fetching BOT series on demand

`extract.py` fetches Bank of Thailand (BOT) time series from the live API and
merges them into this project's data files. Use it whenever you need a series
that isn't in `all_series.csv` yet, or to refresh a series with the latest data.

## Files it expects (keep them next to `extract.py`)

| File | Role |
| --- | --- |
| `all_series.csv` | Wide table: a `date` index, one column per `series_code`. **Written to.** |
| `series_metadata.csv` | One row per series (unit, type, names, frequency, category, coverage). **Written to.** |
| `series_index_full_catalog.csv` | Lookup of **every** BOT `series_code` → description / frequency / category. Read-only; used to name/categorise new series and for `search_catalog`. |

Override locations with env vars if they live elsewhere: `BOT_DATA_DIR`, or
individually `BOT_ALL_SERIES_CSV`, `BOT_METADATA_CSV`, `BOT_CATALOG_CSV`.

## Prerequisite: API key ⚠️

Set **`BOT_CLIENT_ID`** in this project's environment (e.g. a `.env` file at the
project root, or the process env). Without it `extract.py` raises immediately.
Get the Client ID from https://portal.api.bot.or.th/ (app must be subscribed to
the *observations* product). Dependencies: `requests`, `pandas` (and optionally
`python-dotenv` to auto-load `.env`).

```bash
# .env
BOT_CLIENT_ID=your_client_id_here
```

## What it does (upsert semantics)

For each requested `series_code`, over the date window `[start, end]`:
1. Calls the BOT observations API and pages through BOT's 120-points-per-response
   cap to get the full series in the window.
2. **`all_series.csv`** — adds a new column if the series isn't there; if it is,
   updates it (freshly fetched values win, so revisions and newer dates are
   merged in; history *outside* the requested window is preserved). Existing
   column order is kept; new series are appended as new columns.
3. **`series_metadata.csv`** — if the `series_code` is new, appends a row filling
   every column (unit, series_type, names, frequency, category, obs_start/end,
   n_obs). If it already exists, refreshes its coverage (`obs_start`, `obs_end`,
   `n_obs`, `last_update_date`).

Robustness: retry-with-backoff (incl. BOT's transient `HTTP 400 "technical
error"`), polite rate-limiting, and per-series failures are **collected and
reported, never raised** — one bad code won't abort the batch.

## Use it from Python (recommended for the agent)

```python
from extract import extract_series, search_catalog

# 1) (optional) find the codes you need by keyword:
search_catalog("commercial banks loans")
# -> [{'series_code': 'FICBARSM00294', 'description': 'Loans of Commercial Banks',
#      'frequency': 'Monthly', 'category': '...'}, ...]

# 2) fetch/update them:
summary = extract_series(
    ["FICBARSM00294", "FICBARSM00295"],   # str or list of series codes
    start="2010-01-01",                    # optional, default 2000-01-01
    end="2026-06-30",                      # optional, default today
)
```

`extract_series(...)` returns a JSON-serialisable summary:

```python
{
  "requested": 2,
  "succeeded": ["FICBARSM00294", "FICBARSM00295"],
  "failed": {},                       # {series_code: reason}
  "all_series_added": [],             # codes added as new columns
  "all_series_updated": ["FICBARSM00294", "FICBARSM00295"],
  "metadata_added": [],               # new metadata rows
  "metadata_refreshed": ["FICBARSM00294", "FICBARSM00295"],
  "start": "2010-01-01", "end": "2026-06-30",
  "all_series_shape": [8964, 611],
}
```

## Use it from the CLI

```bash
python extract.py FICBARSM00294 FICBARSM00295 --start 2010-01-01 --end 2026-06-30
python extract.py --search "broad money"          # look up codes, fetch nothing
python extract.py FICBARSM00294 --json            # print the summary as JSON (parseable)
```

## Agent workflow

1. Resolve the concept to `series_code`(s): call `search_catalog("...")`, or grep
   `series_index_full_catalog.csv`. Prefer national-aggregate names over
   per-province / size-bucket breakdowns.
2. Call `extract_series(codes, start=..., end=...)`.
3. Read the returned summary. Anything in `failed` was not written — surface it;
   don't retry the same code in a tight loop (backoff already ran).

## Good to know

- **Frequencies are mixed** (monthly/quarterly/daily/…), so a new column may be
  sparse in the shared date index — that's expected.
- **Revision breaks**: some monetary-survey aggregates were restructured in 2024
  (current codes start 2024-07; the long history lives under a prior-revision
  code). Fetch both and chain them if you need continuous history.
- **Not every catalog code is served by the observations API** — a small number
  return a real (non-transient) error; those are reported in `failed`.
- Calls are rate-limited (`BOT_SLEEP`, default 0.3s). Fetching many series, or
  daily series over long windows, takes proportionally longer.

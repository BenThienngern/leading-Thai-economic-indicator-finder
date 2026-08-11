# Leading-Indicator Score Extraction Pipeline (X → Y)

For a chosen pair of time series — a candidate **leading indicator X** and a
**target Y** — this runs a battery of 16 statistical tests across 5 families and
extracts a *score* from each, so a human (or a downstream agent) can judge
whether X leads Y. **No verdict is computed**: every score is shown beside its
reference threshold.

It is a plain statistical **script**, not an AI model. No network calls.

```
pipeline.py   ← ALL statistical logic (stages 0–8, tests #1–#16). No UI.
app.py        ← Streamlit UI. Imports everything from pipeline.py.
data/
  all_series.csv        wide, daily-indexed CSV (one column per series_code)
  series_metadata.csv   one row per series (frequency, series_type, units, …)
```

## Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Moving to another machine (e.g. a Windows laptop, by e-mail)

The project is pure Python + Streamlit — **no Chrome extension, MCP, or special
permissions are required**, only the pip packages below. PDF export reuses a
browser that is already installed (on Windows that is the built-in **Microsoft
Edge**); if none is found the HTML reports are still produced and you can turn
them into PDF with the browser's own *Print → Save as PDF*.

**1. Zip and e-mail only these (~7.2 MB total):**
```
pipeline.py  app.py  backtest.py  requirements.txt  README.md
.streamlit/config.toml
data/all_series.csv          (6.9 MB)
data/series_metadata.csv     (0.27 MB)
```
Do **not** send `.venv/`, `.claude/`, `data/csv/`, `data/raw_json/`, or
`series_index*.csv` — the pipeline reads only the two CSVs above.

**2. On the Windows laptop** (needs Python 3.10+; all packages have Windows wheels):
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```
Packages installed: `pandas numpy scipy statsmodels matplotlib ruptures
latex2mathml streamlit`.

**3. Run:**
```bat
streamlit run app.py
```
Pick X and Y, click **Run pipeline**, read the report inline, and download
`score_report.pdf` / `calculation_backlog.pdf` / `agent_summary.json` (HTML is
offered if no browser is available for PDF).

## Run — UI

```bash
streamlit run app.py
# or point at custom files:
streamlit run app.py -- --data data/all_series.csv --meta data/series_metadata.csv
```

Pick X and Y from the dropdowns (populated from the metadata), optionally narrow
the **analysis window** (defaults to the full overlapping span), then click
**Run**. The score report renders inline, flags show prominently, and the three
outputs are offered for download.

## Run — headless CLI

```bash
python pipeline.py \
  --data data/all_series.csv \
  --meta data/series_metadata.csv \
  --x PSBFM000017 --y XTRSV00000M00697 \
  --start 2005-01-01 --end 2020-12-31 \
  --out outputs/example
```

Single entry point:
`run_pair(data_path, meta_path, x_code, y_code, out_dir=None, seed=12345,
start_date=None, end_date=None) -> dict`. `start_date`/`end_date` restrict the
analysis window (default = full overlap). The returned dict maps
`score_report` / `calculation_backlog` / `agent_summary` to the primary file
paths, plus `html` and `pdf` sub-dicts with the explicit per-format paths.

## The three outputs (per run)

Both reports are written as **HTML and PDF** (`score_report.{html,pdf}`,
`calculation_backlog.{html,pdf}`). HTML → PDF conversion uses headless
Chrome / Chromium / Edge if present (set `CHROME_BIN` to override), falling back
to `weasyprint`; if neither is available the HTML is kept and the gap is noted.

1. **`score_report.pdf`** — human-readable. Header block (pair, target
   frequency, aggregation, sample T, d_X/d_Y, modeling space, flags), a
   **Lead time & real-time actionability** block (see below), the two series
   plotted (dual-axis raw + standardized overlay), and one table per family:
   *test · what it measures · **score(s)** (highlighted) · reference threshold*.
2. **`calculation_backlog.pdf`** — a fully traceable, human-readable ledger.
   Opens with a **"Data used"** section showing sample columns (first & last 6
   rows) of the actual aligned series at each stage: raw → transformed →
   stationary. Then one card per stage/test in execution order, each with
   **Input / Pseudo-code (data → outcome) / Formula / Output / How to read the
   score (rationale) / Assumptions / Notes** plus a status badge — so every
   number can be re-derived and every score explained by hand. Formulas render
   as native **MathML** (pure-Python `latex2mathml`) — no JavaScript, no network.
   A **Flags** section explains any flag raised for the pair.
3. **`agent_summary.json`** — machine-ingestible. Pair + metadata, per-test
   `{scores, threshold, pass_relative_to_threshold}` (a *mechanical* comparison,
   not a verdict), routing facts (integration orders, modeling space,
   cointegration rank), all flags, and a compact `signal_profile`. Includes
   `schema_version`; designed so an agent can join many X's on one Y.

## The tests

| # | Test | Family | Stage |
|---|------|--------|-------|
| 1 | ADF stationarity | routing | 2 |
| 2 | Integration order (d_X, d_Y, d_max) | routing | 2 |
| 3 | Pre-whitened cross-correlation (CCF) | Lead-Lag | 3 |
| 4 | VAR impulse response (IRF) | Lead-Lag | 3 |
| 5 | Granger causality (standard, *reference only*) | Causality | 4 |
| 6 | Toda–Yamamoto Granger (implemented manually) | Causality | 4 |
| 7 | Transfer entropy (gated on a BDS nonlinearity check) | Causality | 4 |
| 8 | Spectral Granger (Breitung–Candelon) | Causality | 4 |
| 9 | Johansen cointegration | Long-Run | 5 |
| 10 | VECM error-correction term (ECT) | Long-Run | 5 |
| 11 | Relative RMSFE (ratio) | Out-of-Sample | 6 |
| 12 | Clark–West | Out-of-Sample | 6 |
| 13 | Pesaran–Timmermann | Out-of-Sample | 6 |
| 14 | Bai–Perron-style breaks (ruptures) | Stability | 7 |
| 15 | Rolling-window robustness | Stability | 7 |
| 16 | Multiple-testing / FDR (batch level) | Stability | 7 |

(#5 is unassigned in the original spec; the "reference-only"
`grangercausalitytests` is slotted there.)

## Design notes

- **Frequency reconciliation** uses the *coarser* of X and Y; the finer series
  is aggregated down by `series_type` (flow→SUM, stock→END-OF-PERIOD,
  rate/ratio/index→AVERAGE; percent stocks→AVERAGE). Coarse series are never
  interpolated up. Overlap respects each series' `last_update` staleness.
- **Routing**: both I(0)→levels; both I(1)→differences for lead-lag, levels for
  long-run (Johansen eligible); mixed order→Johansen/VECM marked N/A.
- **Graceful degradation**: any test that cannot run (small sample, missing
  optional library, numerical failure) records a *"could not compute + reason"*
  entry in all three outputs instead of crashing the run.
- **Determinism**: bootstrap seeds are fixed and recorded.
- **Long samples**: frequency-scaled windows are capped so daily-frequency
  pairs (thousands of points) still finish quickly.

## Lead time & real-time actionability

Beyond *whether* X leads Y, the report estimates *by how long*:

- **Approximate lead time** = `|k*|` periods from the pre-whitened cross-correlation
  peak (test #3; negative `k*` ⇒ X leads), converted to calendar time via the target
  frequency, and corroborated by (or fallen back to) the VAR-IRF peak horizon (#4).
  A lead is only called "meaningful" if `|ρ| ≥ 0.30` (or the IRF bands exclude zero).
- **Actionable after publication lag**: X's freshest observation is `gap = today −
  last_obs(X)` days old. If `lead_time > gap`, then X's latest reading still points to a
  Y move that has not yet happened — so X is usable in real time *after* accounting for
  its publication lag. This raises the `actionable_leading_indicator` flag. Use
  `--as-of YYYY-MM-DD` (CLI) or `run_pair(..., as_of=...)` to fix "today".

## Validation (backtest)

`backtest.py` checks the statistical logic against synthetic data with known
ground truth — lead direction/length, causality significance, integration order,
cointegration, out-of-sample gain — plus unit tests of the transforms and the
frequency aggregation. Run it any time:

```bash
python backtest.py      # exit 0 = all checks pass (currently 30/30)
```

## Batch / FDR mode (test #16)

FDR is meaningful only across *many* X's tested on one Y. For a single pair the
headline p-values are stored and marked "batch level". To control false
discoveries across a set of pairs, collect their p-values and call:

```python
from pipeline import batch_fdr, romano_wolf_adjust
batch_fdr({"X1": p1, "X2": p2, ...}, q=0.05)        # Benjamini–Hochberg
romano_wolf_adjust({...}, q=0.05)                    # for cross-correlated X's
```

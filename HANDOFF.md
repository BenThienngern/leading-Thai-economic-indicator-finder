# SESSION HANDOFF — Thai Leading-Indicator Pipeline

> Read this fully first. Then skim `QUANT_REDESIGN_INSTRUCTIONS.md` (the current spec — supersedes
> the older `PIPELINE_BUILD_INSTRUCTIONS.md` / `PROJECT_BRIEF.md` for stages 3/4/6). This file is the
> source of truth for "where we are"; the two older build docs have a SUPERSEDED banner at the top.

## 1. What this project is
Find leading economic indicators: series **X** whose movements precede movements in a Thai
system-liquidity target **Y** (default `BROAD_MONEY_PCT_YOY`, nominal broad-money YoY%, monthly,
2004→2026-04 coverage). Deliverable per surviving X: one PDF report (economic rationale, plain-language
quant evidence, lead-type, crisis/episode behavior, publication lag, two charts). Plain **Python +
Anthropic Messages API** (NOT LangGraph). Hard budget cap **$10/run**.

## 2. Fixed assets — DO NOT rebuild (build AROUND them)
- `extract.py` — BOT data fetch (`extract_series`, `search_catalog`); needs `BOT_CLIENT_ID`.
- `pipeline.py` — 16-test quant battery; entry `run_pair(data, meta, x, y, out_dir, start_date, end_date, as_of)`
  → writes `agent_summary.json` (has `signal_profile`, `tests`, `headline_pvalues`, `lead_time`). Uses pyplot.
- `data/` — `all_series.csv` (wide, ~611 local series, `date` col + one col per code), `series_metadata.csv`,
  `series_index_full_catalog.csv` (30k, read-only).
- Three KBs: `econ-theory-kb/`, `quant-interpretation-kb/` (has `thresholds.json`), `crisis-events-kb/`
  (has `spike_detect.py` + frozen `detect_config.json` + `episodes/episodes-broad-money.json`).
- `.env` — `ANTHROPIC_API_KEY` + `BOT_CLIENT_ID` are set. `.venv/` exists (Python 3.13). git NOT initialized.

## 3. What I built — the `leadind/` package (all my code; run around the fixed tools)
- `config.py` — paths, `model_for(role, dev_mode, smoke)`, `RunConfig`, `config_hash()` (includes `MODES_VERSION`),
  budget caps (10/8.5/9.5), mode-detection knobs (`INFLECTION_PROMINENCE`, `WINDOW_ROLL`, etc.).
- `llm/adapter.py` `llm_call(...)` (prompt-caches system blocks, budget-gated, capability-gates effort/thinking:
  Opus4.8+Sonnet5 get adaptive thinking+effort, Haiku4.5 gets neither); `llm/budget.py` `BudgetTracker`;
  `llm/prices.json` (per-MTok, VERIFY); `llm/jsonio.py` `extract_json` (arrays) / `extract_obj` (objects) —
  `strict=False` (tolerates literal newlines), strips // and /* */ comments + trailing commas.
- `data_io.py` — series load, `to_monthly`, `publication_lag_months`, `series_name`. **No matplotlib.**
- `kb/loader.py` — routed KB bundles per role + `local_series_catalog()` (grounds the proposer in local codes).
- `kb/catalog_search.py` — **deterministic retriever over the full 30,368-series catalog** (no LLM/network):
  `expand_family` (join 30k on category↔`series_families.json` member_tables), `keyword_search`, `retrieve`
  (Monthly+Quarterly pool, per-concept cap, US$/vintage/ISIC de-dup, marks already-local), `format_shortlist`.
- `spike_detect_bridge.py` — imports `crisis-events-kb/spike_detect.py` + frozen config.
- `mpl_safe.py` — **forces `MPLBACKEND=Agg` before any matplotlib import** + `MPL_LOCK` (RLock) to serialize
  all pyplot across worker threads. Imported first in `app_leadind.py`, `__main__.py`, `report/charts.py`.
- `lead_modes.py` — **THE QUANT_REDESIGN ENGINE (Change 1).** Scores an X–Y pair on 5 modes: `global`,
  `inflection`, `spike`, `directional`, `window`. Each returns `{verdict: pass|fail|insufficient_events, metrics}`.
  Reads bands from `thresholds.json → modes`. Also `passed_modes`, `near_miss_margin`, `lead_type_from_modes`,
  `REGIME_MODES`.
- `stages/`: `stage0_target` (episodes via frozen spike_detect), `stage1_propose` (**TWO-PHASE catalog-wide
  proposer** when `--fetch` is on: SCOUT LLM emits retrieval requests → `kb/catalog_search.py` builds a ranked
  shortlist of concrete codes from the full 30,368-series catalog via the 250-family index → SELECT LLM picks
  final N; falls back to the legacy single-call local-catalog proposer when fetch is off or the catalog is
  absent; saves scout_raw/proposer_raw to logs/), `stage2_extract` (local or fetch via extract.py — fetch
  upserts new codes into all_series.csv **and** series_metadata.csv),
  `stage3_score` (`run_pair` + event_study + **`compute_modes` → modes/lead_type/modes_passed**),
  `event_study` (episode hit-rate), `stage4_analyst` (**mode-aware** plain-language prose, `economic_rationale`
  with NO pre-registered hypothesis in report), `stage5_stress` (episode narrative),
  `stage6_review` (**SLIM reviewer, Change 5** — Haiku in dev/Sonnet in full, no KBs, 2 questions:
  numbers_support_prose + non_technical_readable → ACCEPT|REVISE), `stage7_compile` (deterministic lead-type,
  exploratory banner, mode-based §3 + charts).
- `report/charts.py` (matplotlib, mpl-safe; overlay + mode-aware lead-highlight), `report/render.py` (HTML→PDF
  via pipeline `_html_to_pdf`; exploratory red banner).
- `cache.py` — legacy filesystem report registry. **Superseded for exclusion by `tracking.py`** (kept for
  `report_pdf`/`cache_entry` helpers; its folder-scan `cached_codes` is no longer the exclusion source).
- `tracking.py` — **OUTCOME TRACKING (accumulates across runs).** `track_run(cfg, ledger)` after each run:
  (1) finalizes each accepted report folder → `reports/<y_id>/<series-name-slug>/` holding ONLY
  `<slug>_report.pdf` + `score_report.pdf` (copies score_report from `run/<id>/scores/<code>_pipeline/`,
  prunes everything else); (2) appends to two sheets in `leading indicator compile.xlsx` — **Passed**
  (modes_passed non-empty) and **All Tested** (every candidate incl. rejected + why); (3) records
  `reports/tested_candidates.csv` — the manually-editable exclusion registry. `tested_codes(cfg)` feeds the
  proposer's `exclude_codes` so a run NEVER re-proposes an already-tested series (delete a registry row to
  allow re-testing). `parse_chain()` derives `a->b->c->m2` from the rationale. One-shot migration/backfill:
  `python -m leadind.tracking [y_id]` (idempotent).
- `orchestrator.py` — `run_pipeline(cfg)`: **Phase A** extract+score+modes (deterministic, NO LLM) →
  **Phase B** `_survive_modes` (survive = ≥1 mode passes; **never empty** — best few by near-miss margin as
  EXPLORATORY) → **Phase C** analyst+stress+slim-review+compile (LLM, survivors only). Builds `_build_ledger`
  (per-candidate: why proposed, mode verdicts, outcome+why) + `_summary` + `_render_digest`.
- `__main__.py` — CLI `python -m leadind` (`--y --start --end --candidates --dev --smoke --fetch --cap --run-id`;
  clamps dates to Y's available range). Prints the candidate ledger.
- `app_leadind.py` — **SIMPLE Streamlit UI**: inputs only (Y, dates, N, dev/fetch checkboxes), imports NO
  matplotlib/orchestrator, **launches `python -m leadind` as a detached subprocess**, renders no output.
- `tests/test_lead_modes.py`, `tests/test_budget.py` — pass. (Old `test_survival.py` deleted; logic replaced.)

## 4. QUANT_REDESIGN status (all 5 changes implemented + wired)
1. 5-mode scoring — DONE (`lead_modes.py`; synthetic tests pass; real re-score works).
2. thresholds.json `modes` bands + `scores-reference.md` mode blocks — DONE.
3. Deterministic mode survival + never-empty exploratory — DONE (`_survive_modes`).
4. Deterministic lead-type from mode profile — DONE (`lead_type_from_modes`; report/UI consume it).
5. Slim reviewer — DONE (`stage6_review.py`, Haiku in dev).
Docs supersession banners added to `PIPELINE_BUILD_INSTRUCTIONS.md` + `PROJECT_BRIEF.md`.

## 5. ⚠️ USER'S THRESHOLDS EDIT (2026-07-13) — READ THIS
User rewrote `thresholds.json` with a new PHILOSOPHY: **mode gates are PERMISSIVE** (pass any feature that
shows an "acceptable sign of a lead"); **score bands GRADE strength for the report, they do NOT gate survival.**
User LOOSENED all mode bands (see the `_revision_record` in thresholds.json):
global 2-of-3 (was all-3), inflection recall 0.33 / false-signal 0.60, spike hit 0.50 / false-alarm 0.60,
directional uplift 0.05, window corr 0.25 / min_months 18. Evidence-count floors (min_events≥4, min_n≥24) kept.

**The mode functions in `lead_modes.py` read the loosened `recall_min`/`hit_rate_min`/`uplift_min`/`corr_min`/
`min_months` from thresholds.json automatically — those are correct.**
**DONE (2026-07-13): `mode_global()` now passes on 2-of-3 (`sum([ccf_ok, granger_ok, oos_ok]) >= 2`; adds
`n_subcriteria_passed`/`n_subcriteria_required` to metrics). `near_miss_margin` now reads the loosened bands
from thresholds.json instead of the old hardcoded 0.1/0.6/0.5/0.3. The `score_report.pdf` display
(`pipeline.py` TESTS[3]/TESTS[11] + the top note) was updated to state the grading-not-gating philosophy and
the 2-of-3 global rule.**

## 6. Verified vs NOT verified
VERIFIED: UI boots clean (no matplotlib in-process); lead-mode synthetic tests; real re-score of the previously
all-dropped candidates → 2/6 now pass `window` ("partial lead (windowed)"); the full Phase-C LLM path piecewise
(analyst mode-aware → Haiku slim reviewer ACCEPT → compile with deterministic lead-type + mode-based §3, PDF written).
NOT VERIFIED: a full continuous `python -m leadind` run through the rewritten orchestrator (Phase A→B→C wiring) —
user stopped before it. So Phase A→B→C is verified piecewise, not in one run.

## 7. TODO for the next session (in order)
1. ~~Fix `mode_global` to 2-of-3~~ **DONE 2026-07-13.** Also done same session: per-feature report naming
   (`reports/<y_id>/<x_code>/<feature-slug>_report.pdf`, no more generic `report.pdf` — `cache.find_report_pdf`
   locates it by glob, legacy `report.pdf` still resolves) and **rejected-feature reports** (deterministic
   `run/<id>/rejected/<feature-slug>_rejected_report.pdf` for every proposed feature not published: concise
   reason + per-mode diagnostics vs the loosened bands; wired via `orchestrator._write_rejection_reports`,
   surfaced in the ledger/digest/summary and `__main__` printout). Verified piecewise + the deterministic
   `_write_rejection_reports` against a real RunConfig; NOT yet inside a full live `python -m leadind` run.
2. **Run one full end-to-end**: `python -m leadind --dev --candidates 4` — confirm Phase A→B→C runs continuously,
   produces reports under `reports/broad-money/`, the rejection reports under `run/<id>/rejected/`, and the
   ledger/digest. (~$0.5–1.) Fix any wiring bug found.
3. Confirm the EXPLORATORY fallback path renders (force a run where nothing passes) — banner + weak-evidence label.
4. Consider flipping the `modes` bands' `"proposed": true` (user's `_revision_record` is effectively sign-off).
5. Optional polish: spike mode is always `insufficient_events` on the default nominal Y (only 2 episodes < min 4) —
   that's expected; note it, don't "fix" by lowering min_events (guardrail).

## 8. How to run
```bash
cd "/Users/BenT/Desktop/Code/SCB 2026/full leading indicator"
source .venv/bin/activate
python -m leadind --dev --candidates 4          # CLI (Sonnet, $10 cap); prints ledger
streamlit run app_leadind.py                    # UI: fills inputs, launches CLI subprocess; open PDFs yourself
python tests/test_lead_modes.py                 # free
```
Outputs: `reports/broad-money/<x_code>/report.pdf`; `run/<run_id>/run_digest.md` (per-candidate ledger);
`run/<run_id>/run_summary.json`; `run/ui_last_run.log` (subprocess log the UI tails).

## 9. Gotchas / invariants (do NOT regress)
- **macOS Streamlit + matplotlib = hard segfault ("Python quit unexpectedly").** The UI must NEVER import
  matplotlib or run the pipeline in-process — it launches a subprocess. Keep it that way.
- matplotlib in orchestrator worker threads is safe ONLY because of `mpl_safe.MPL_LOCK` + Agg backend; keep the
  `with MPL_LOCK:` around `run_pair` (stage3) and `compile_report` (orchestrator).
- LLM JSON parsing: proposer returns an ARRAY → `extract_json`; analyst/stress/reviewer return OBJECTS → `extract_obj`.
- Survival is DETERMINISTIC from mode verdicts — do NOT reintroduce analyst-gated/comparative survival.
- Lead-type is COMPUTED (`lead_type_from_modes`) — agents must not assert it.
- Models: Opus 4.8 (`claude-opus-4-8`) proposer+full; Sonnet 5 (`claude-sonnet-5`) analyst/stress/full-reviewer;
  Haiku 4.5 (`claude-haiku-4-5`) dev-reviewer/smoke. `--dev` = Sonnet everywhere except Haiku reviewer.
- Budget: ~$6–7 already spent testing this session; be economical. Each dev 3–4 candidate run ≈ $0.5–1.5.
- Default Y is nominal broad money → only 2 spike episodes detected → spike mode `insufficient_events` (expected).
- **Proposer catalog reach:** with `--fetch` the proposer now searches the full 30k catalog (two-phase scout→
  retrieve→select) and can propose codes NOT in `all_series.csv`; stage2 fetches them. Without `--fetch` it stays
  local (legacy path). The 30k→250-family index is `econ-theory-kb/_work/series_families.json`; the mechanism-
  node→family map is `series-mapping.md`. A dev n=3 scout+select ≈ $0.3 (two proposer calls; scout is low-effort).
- **Fetch failure semantics:** `ensure_series` fetches FULL history (start=None) then windows it; "BOT fetch
  failed" now means genuinely empty/API error, while a discontinued series (data exists but not in the run
  window) reports "fetch OK (N obs, first..last) but … does not cover the window". Fetch itself works.
- **Report folders are name-based + 2 PDFs only** (`<series-name-slug>/{<slug>_report.pdf, score_report.pdf}`);
  NO meta.json/pngs/html in them anymore. `tracking.py` owns this + the two xlsx sheets + `tested_candidates.csv`
  exclusion registry (the durable metadata store now that meta.json is pruned). Never re-propose a tested series;
  the registry is manually editable (delete a row to re-enable). Migration already run for the 9 existing reports.

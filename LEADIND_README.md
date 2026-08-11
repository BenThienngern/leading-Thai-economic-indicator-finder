# Leading-Indicator Discovery Pipeline (`leadind/`)

Orchestration layer that finds series **X** whose movements precede movements in a Thai
system-liquidity target **Y** (default: broad money YoY%). Built *around* the existing
assets — it never reimplements their statistics.

## What this is (and isn't)

- **Built here** (`leadind/`): the agent orchestration, report generation, caching, budget
  tracking, and the Streamlit UI.
- **Reused, never rebuilt**: `pipeline.py` (`run_pair` — the single source of quantitative
  truth), `extract.py` (`extract_series` — data fetching), the three KBs (loaded per their
  `SKILL.md` routing), and `crisis-events-kb/spike_detect.py` (frozen episode detection).

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Add keys to `.env` (git-ignored; template in `.env.example`):

```
ANTHROPIC_API_KEY=sk-ant-...     # agents
BOT_CLIENT_ID=...                # only if fetching series not already in data/
```

## Run

**UI (recommended):**
```bash
streamlit run app_leadind.py
```
Pick Y (default broad money YoY%), timeframe (default 2006→2026), click *Run*. Live
per-candidate progress, a budget meter, and report cards with PDF download. The report
library has delete buttons (delete = force a rerun of that X).

**Headless CLI:**
```bash
python -m leadind --dev --candidates 3 --cap 5          # dev_mode (Sonnet), $5 cap
python -m leadind --candidates 20 --cap 10              # full mode (Opus proposer), $10 cap
python -m leadind --y <CODE> --start 2010-01-01 --end 2026-01-01
```

## Pipeline stages (spec §3)

| Stage | Module | Model |
|---|---|---|
| 0 Target + episodes (frozen detector) | `stages/stage0_target.py` | — |
| 1 Proposer (pre-registers hypotheses) | `stages/stage1_propose.py` | Opus / Sonnet(dev) |
| 2 Data extraction | `stages/stage2_extract.py` | — |
| 3 Quant scoring (`run_pair`) + episode event-study | `stages/stage3_score.py`, `event_study.py` | — |
| 4 Analyst screening (+ Opus arbitration) | `stages/stage4_analyst.py` | Sonnet / Opus |
| 5 Stress-test (episode narrative) | `stages/stage5_stress.py` | Sonnet |
| 6 Reviewer (fresh context, gates) | `stages/stage6_review.py` | Sonnet |
| 7 Report compiler (PDF + charts) | `stages/stage7_compile.py`, `report/` | — |

Orchestration, concurrency, checkpoint/resume, budget stops, comparative survival:
`orchestrator.py`. Report cache (filesystem registry): `cache.py`. Budget tracker + model
adapter: `llm/`.

## Budget (spec §7)

Hard cap enforced in the model adapter from `llm/prices.json` (**verify those prices**).
Soft stop at cap−1.5 (no new candidates), hard stop at cap−0.5 (compile what's accepted),
never exceed the cap. Live total persisted to `run/<id>/budget.json`.

## Artifacts

```
run/<run_id>/  candidates.json episodes.json scores/ analysis/ stress/ verdicts/
               logs/ budget.json status.json run_summary.json
reports/<y_id>/<x_code>/  report.pdf report.html overlay.png highlight.png meta.json artifacts.json
```

## Tests

```bash
python tests/test_budget.py      # budget math + caps
python tests/test_survival.py    # comparative survival + clear-lead logic
```

## Notes

- **Dev vs full mode**: `--dev` runs every role on Sonnet (cheap) and caps candidates at 3;
  full mode uses Opus for the proposer + borderline arbitration only. Build/test in dev_mode,
  flip to full when ready.
- **Survival is honest**: a candidate the analyst rates `lead_type: none` is not published,
  even in a weak field — an honest 0-report run beats rubber-stamping non-leads.
- **Publication lag** is always its own report section and never a rejection reason.

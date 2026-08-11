# BUILD INSTRUCTIONS — Leading-Indicator Discovery Pipeline + Streamlit UI

> **⚠️ SUPERSEDED IN PART BY `QUANT_REDESIGN_INSTRUCTIONS.md` (implemented).** Stage 3 now
> scores a five-mode lead PROFILE (global / inflection / spike / directional / window in
> `leadind/lead_modes.py`, bands in `thresholds.json → modes`). Stage 4 survival is now
> DETERMINISTIC (survive = ≥1 mode passes; never an empty run — best few shown as
> EXPLORATORY). Lead-type is computed from the mode profile, not asserted by an agent.
> Stage 6 is a slim reviewer (Haiku in dev / Sonnet in full; prose-vs-numbers + readability
> only, no KBs). The UI (`app_leadind.py`) launches `python -m leadind` as a subprocess and
> renders no output (macOS matplotlib-in-Streamlit crash). Read that file for §3/§4/§6.

> For Claude Code. Read this file fully, then `PROJECT_BRIEF.md`, before writing any code.
> The brief is the decision record; this file is the implementation spec. If they conflict,
> this file wins. If something is ambiguous, ask the user — do not guess on design decisions.

---

## 0. Orientation — do this before planning

1. Read `PROJECT_BRIEF.md`.
2. Inventory the working folder. You will find (do NOT rebuild any of these):
   - `extract.py` — data fetching tool. **Read its README in the working folder.** Use it to
     fetch any series not already in the data folder. Originally I had it build to support langgrah
     so make any adjustment to this to make it work for this project.
   - `pipeline.py` — the quantitative scoring logic for an (X, Y) pair. **Read its README.**
     This is the single source of quantitative truth; your code calls it, never reimplements
     or "improves" its statistics.
   - `econ-theory-kb/` — economic reasoning KB (mechanism map + Thai institutions + reasoning
     protocol). Read its `SKILL.md` to learn its routing.
   - `quant-interpretation-kb/` — score reading KB. Contains `thresholds.json` — the single
     source of truth for numeric score bands. Read its `SKILL.md`.
   - `crisis-events-kb/` — crisis registry + narratives + `spike_detect.py` +
     `detect_config.json` (frozen, never modify) + `episodes/` derived files. Read its `SKILL.md`.
   - `data/` — locally available series, including broad money YoY% (the default Y).
   - A CSV series catalog (~30k series) and/or the derived series-family index inside
     econ-theory-kb (`series-mapping.md`, `_work/series_families.json` if present).
3. Read the SKILL.md of all three KBs and the two tool READMEs. Then produce a short plan of
   the module layout and confirm it against this spec before building.

**Prime directive: plan the pipeline around the existing tools and KBs. You are building the
orchestration, agents, report generation, caching, and UI — nothing that already exists.**

---

## 1. Goal and output expectations (the user's success criteria)

Find leading economic indicators: series X whose movements precede movements in Thai system
liquidity Y. Y defaults to broad money YoY% but is user-selectable — keep everything Y-agnostic.

There is no expectation of a perfect universal lead. **A good report is one that demonstrates
some kind of lead** — over certain periods, for upward or downward spikes, around crises —
even if not across all scores or the entire timeframe. "Survives" means **the best candidates
of the run**, not candidates that pass every threshold. Thresholds inform judgment; they are
not a guillotine.

**Each surviving X–Y pair gets one PDF report** containing, in order:

1. **Economic rationale** — why X should lead Y, argued through explicit mechanisms
   (may chain multiple), grounded in econ-theory-kb. States the pre-registered hypothesis.
2. **Quantitative evidence — written for a non-technical reader.** Every score mentioned
   follows the pattern: "The [score] of [value] measures …, which shows that …". A reader
   with no statistics background must be able to follow and buy the argument. No jargon
   without immediate plain-language translation. This is a hard requirement the reviewer
   checks.
3. **Lead-type classification** — perfect / partial / spike / crisis lead; horizon; regime;
   honest statement of when the lead does NOT hold.
4. **Crisis / episode behavior** — event-study results across detected spike episodes
   (hit-rate), narrated in the context of linked crises.
5. **Publication lag — its own separate section, never a rejection reason.** Compute lag from
   the series' last available observation date vs today. Explain plainly: "This series is
   published with roughly N months delay. Its statistical lead of M months therefore gives
   about M−N months of effective early warning." If effective lead ≤ 0, say so honestly —
   the report still stands if the statistical lead is real.
6. **Two charts (see §5)** — full-timeframe overlay and a lead-highlight window.

---

## 2. Architecture

- Plain **Python pipeline + Claude Agent SDK**. No LangGraph.
- **Model-adapter layer**: one thin interface (`llm_call(role, messages, model, max_tokens)`)
  wrapping the Anthropic SDK, so a different provider can be swapped in later with one file.
  All agent calls go through it — this is also where budget tracking lives (§7).
- **All intermediate artifacts are JSON**, checkpointed per candidate under a run directory.
  Prose only at final compile. A crashed/stopped run resumes from checkpoints.
- **Prompt-cache the KB contents** (system blocks with cache_control) — they are identical
  across calls within a stage.
- KBs are loaded per the routing in their SKILL.md files: give each agent only the files its
  task needs, not all three KBs wholesale.

Suggested layout (adapt as sensible, confirm in your plan):

```
run/<run_id>/
  candidates.json  scores/  analysis/  stress/  verdicts/  logs/  budget.json
reports/<y_id>/<x_code>/report.pdf + meta.json + artifacts.json
```

---

## 3. Pipeline stages

### Stage 0 — Target setup
Input from UI: Y series (default broad money YoY% from `data/`), timeframe (default
2006-01-01 → 2026-01-01). Load Y, run `crisis-events-kb/spike_detect.py` with the frozen
`detect_config.json` over the selected timeframe → episode list for this run. If Y is not the
calibrated broad-money series, still run detection with the frozen config but tag the output
`recalibration_recommended: true` and surface that in the UI as a notice.

### Stage 1 — Proposer agent (**Opus**)
- Context: series-family index (never the raw 30k CSV), econ-theory-kb per its SKILL.md
  (mechanism map, reasoning protocol, theory selector), Y definition + episode summary.
- Task: propose ~20 candidate X series. For each: `series_code`, a thoughtful one paragraph economic
  rationale that may chain multiple mechanisms (follow the reasoning protocol: chain →
  timing per link → framework → rival view → strongest failure reason), and a
  **pre-registered hypothesis**: expected sign, lead horizon (months), mechanism (reference
  mechanism-map node/edge ids), regime (normal / spike / crisis).
- Components of Y are allowed if they plausibly move earlier.
- **Before finalizing: check the report cache (§6).** Cached candidates are marked
  `cached: true` and skip stages 2–6 entirely; their existing reports are returned as-is.
  Encourage the proposer toward some fresh candidates if many hit cache, but never rerun a
  cached X.
- Output: `candidates.json`.

### Stage 2 — Data extraction (no LLM)
For each non-cached candidate: if the series is in `data/`, use it; otherwise fetch via
`extract.py` exactly as its README documents. Record each series' last available observation
date (needed for publication lag). Candidates whose data cannot be fetched or is too short
for the timeframe are marked `data_unavailable` and reported as such — not silently dropped.

### Stage 3 — Quant scoring (no LLM)
Run `pipeline.py` per X–Y pair per its README, over the UI-selected timeframe. Additionally
run the episode event-study: for each detected episode, did X move in the pre-registered
direction within its hypothesized lead horizon before episode start? → per-candidate hit-rate.
(If pipeline.py already provides this, use its output; check its README first.)
Output: `scores/<x_code>.json`.

### Stage 4 — Analyst / screening agent (**Sonnet**, escalate borderline to **Opus**)
- Context: quant-interpretation-kb (scores-reference, thresholds.json, pitfalls),
  the candidate's pre-registered hypothesis, its scores JSON.
- Task per candidate: read scores against thresholds.json bands and against the hypothesis;
  write the plain-language quant explanation (§1.2 style); classify preliminary lead type;
  compute and note publication lag (flag only); score the candidate on a 0–100 quality scale
  with a one-paragraph justification.
- **Survival semantics — comparative, not absolute**: after all candidates are scored, keep
  roughly the top half, always keeping any candidate with a clearly demonstrated lead of any
  kind (spike-only or crisis-only leads count). Do not reject for publication lag. Do not
  require all thresholds passed. Borderline candidates (middle of the ranking, or scores and
  rationale disagree) get one **Opus** arbitration call each.
- Output: `analysis/<x_code>.json` with keep/drop + reasons.

### Stage 5 — Stress-test agent (**Sonnet**)
- Context: crisis-events-kb per its SKILL.md (registry, narratives, episode-method), the
  candidate's event-study results.
- Task per surviving candidate: narrate episode behavior — for each episode where X led,
  place it in its linked crisis context ("during episode E under crisis C, X moved [sign]
  ~[k] months before the spike"); be explicit about episodes where the lead failed; the
  three cases (crisis spike / non-crisis spike / crisis without spike) are all reportable.
  May request a rerun of `pipeline.py` over a sub-timeframe once per candidate if needed.
- Output: `stress/<x_code>.json`.

### Stage 6 — Reviewer agent (**Sonnet**, fresh context per candidate)
- Context: ALL three KBs (per their SKILL.md routing) + the candidate's **raw scores JSON**
  + the assembled draft report JSON.
- Checks: illogical or non-sequitur rationale; any claim that contradicts the raw numbers;
  hallucinated scores or dates; mechanism claims that contradict mechanism-map.json;
  quant section not understandable by a non-technical reader (this is a failing condition);
  publication lag misused as a rejection or buried instead of its own section.
- Verdict: ACCEPT / REVISE (send back to stage 4 with notes, **max one loop**) / REJECT
  (with reasons logged). The reviewer does not add content; it gates it.
- Output: `verdicts/<x_code>.json`.

### Stage 7 — Report compiler (no LLM for layout; deterministic)
Assemble accepted candidates' JSON into the PDF report (§5), write to
`reports/<y_id>/<x_code>/`, update `meta.json`. Also emit a run summary JSON for the UI:
kept / rejected / cached / data-unavailable / skipped-for-budget, with one-line reasons.

---

## 4. Concurrency & checkpointing

Process candidates with modest parallelism (2–3 concurrent) to keep budget burn observable.
Checkpoint after every stage per candidate. A stopped run (crash, budget stop, user abort)
must resume without repeating completed work.

---

## 5. Report spec (PDF, one per X–Y pair)

Sections exactly as §1. Charts (matplotlib, clean modern styling, no gridline clutter):

1. **Full-timeframe overlay**: X and Y (YoY% or standardized as appropriate) over the entire
   selected timeframe, dual axis or z-scored, spike episodes lightly shaded, crises labeled.
2. **Lead-highlight window**: zoom into ONE window where X visibly leads Y — prefer the
   episode with the clearest event-study hit (ideally ahead of a crisis-linked spike);
   if no episode hit, use the window with the strongest rolling lead-correlation. Annotate:
   marker/arrow on X's move, marker on Y's later move, plain caption ("X turned down in
   [month]; Y followed ~[k] months later"). If no visually convincing window exists, say so
   in the caption and show the best available — never fabricate a visual story.

Charts are generated deterministically from the data (matplotlib code, not LLM-drawn).
PDF via a standard HTML→PDF or reportlab path; readable typography; charts embedded at high
resolution. Filename: `reports/<y_id>/<x_code>/report.pdf`.

## 6. Report cache & rerun semantics

- Cache key: `(x_series_code, y_id)`; `meta.json` stores the config hash (timeframe, Y,
  detection config, thresholds version) and dates.
- On each run, stage 1 checks the cache: **if `report.pdf` exists → return it as-is, do not
  rerun that X** (mark "cached" in the UI). If the user deleted the PDF (report not found) →
  full rerun for that X. If config hash differs, still return the cached report but badge it
  "config changed — delete the PDF to force a rerun." Keep it that simple — the filesystem is
  the registry.

## 7. Models & budget (hard requirements)

- **Opus** (`claude-opus-*` latest available): stage 1 proposer; stage 4 borderline
  arbitration only.
- **Sonnet** (`claude-sonnet-*` latest): stages 4, 5, 6 and any glue calls.
- **Budget: hard cap $10.00 per run.** Implement a budget tracker inside the model adapter:
  count actual input/output/cache tokens from every API response, price them from a small
  editable price table (`prices.json` — fill with current per-MTok prices and tell the user
  to verify), persist running total to `budget.json`, display live in the UI.
  - At **$8.50**: stop launching new candidates; finish in-flight stages.
  - At **$9.50**: stop all LLM calls; compile everything already accepted; list skipped
    candidates in the run summary as "skipped — budget".
  - Never exceed $10. A partial run with honest reporting beats a complete run over budget.
- **Feasibility**: with prompt caching, ~20 candidates, Opus confined to one proposer call +
  a handful of arbitrations, and Sonnet for the rest, a run should land in roughly the $3–7
  range. If your implementation-time estimates say otherwise, tell the user and propose
  scaling down (fewer candidates per run or Sonnet-only) rather than silently degrading.
- **`dev_mode` config flag**: during development and testing, ALL roles run on Sonnet (or
  Haiku for smoke tests) and candidate count is capped at 3. Build and test everything in
  dev_mode; the user flips to full mode.

## 8. Streamlit UI (simple, modern)

Single page, minimal custom CSS (generous whitespace, one accent color, no default Streamlit
clutter). Components:

1. **Y selector** — dropdown of series available in `data/` (default: broad money YoY%).
2. **Timeframe** — date range picker, default 2006 → 2026 (20 years back from 2026).
3. **Run button** — starts the pipeline; disable while running.
4. **Progress panel** — stage-by-stage progress per candidate (simple status table is fine),
   live budget meter ($ used / $10), and notices (recalibration recommended, budget stops).
5. **Results** — card or row per surviving report: X name, lead-type badge, "cached" badge
   where applicable, inline PDF view or download button. Include cached reports from previous
   runs for the same Y so the page shows the full known picture.
6. A small "report library" section listing everything under `reports/` with delete buttons
   (delete = the user's way to force a rerun).

Long runs: run the pipeline in a background thread/process with a polled status file so the
UI stays responsive.

## 9. Build order

1. Skeleton + config + model adapter + budget tracker (unit-test the budget math).
2. Stage 0/2/3 non-LLM path end-to-end with the default Y and 2 hand-picked X series.
3. Report compiler + charts + PDF on that non-LLM output (dummy prose) — get the PDF right early.
4. Stages 1, 4, 5, 6 in dev_mode; then cache semantics; then the UI.
5. End-to-end smoke test in dev_mode (3 candidates): verify artifacts, resume-from-checkpoint,
   cache hit on second run, budget stop behavior (simulate a low cap like $0.50).
6. Report results honestly to the user: what works, what's untested at full scale.

## 10. Acceptance checklist

- [ ] Uses extract.py and pipeline.py per their READMEs; no reimplemented statistics
- [ ] KBs loaded per their SKILL.md routing; no KB content duplicated into prompts by hand
- [ ] Pre-registration flows from stage 1 through every downstream stage
- [ ] Survival = comparative best, spike/crisis-only leads survive, publication lag never rejects
- [ ] Publication lag is its own report section with the effective-warning explanation
- [ ] Both charts render; lead-highlight window chosen by the documented rule
- [ ] Quant sections pass the non-technical-reader test (reviewer enforces)
- [ ] Cache: second run with same X returns cached report; deleting PDF forces rerun
- [ ] Budget: caps enforced at 8.50/9.50/10.00; partial-run compile works; dev_mode works
- [ ] UI: defaults correct (broad money YoY%, 2006–2026), progress + budget meter live

## 11. After building

Ask the user to add their API key(s) to `.env` (`ANTHROPIC_API_KEY=...`); provide
`.env.example`; ensure `.env` is git-ignored and never printed to logs. Then walk the user
through one dev_mode run before suggesting a full run.

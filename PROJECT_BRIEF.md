# PROJECT BRIEF — Leading Indicators of Thai System Liquidity

> **⚠️ §9 (and the stage-3/4/6 design) SUPERSEDED by `QUANT_REDESIGN_INSTRUCTIONS.md`
> (implemented).** Scoring is now a five-mode lead profile; survival is deterministic
> (≥1 mode passes; never empty — exploratory fallback); lead-type is computed from the
> profile; the reviewer is a slim prose-vs-numbers check. Everything below stands except
> where the redesign changes it.

> Purpose of this document: self-contained context for any new work session on this project.
> Read this fully before doing anything. It records decisions already made — do not relitigate
> them; flag concerns instead.

## 1. Project goal

Use AI to find **leading economic indicators**: series (X) whose movements precede movements
in Thai system liquidity (Y). Current Y = **broad money** (may switch later — design everything
Y-agnostic). There is no expectation of a perfect universal lead; we want indicators that lead
under certain periods or conditions — leading an upward spike, a downward spike, a trend, or
crisis behavior — anything that provides useful information for monitoring Y.

**Final deliverable of the pipeline**: one vetted, human-readable report per X–Y pair containing:

1. A thoughtful economic rationale (may chain multiple mechanisms) for why X leads Y
2. A plain-language quantitative section ("score …, which measures …, shows that …") —
   simple enough for non-technical readers to follow and buy the argument
3. Lead-type classification: perfect / partial / spike / crisis lead, horizon, regime
4. Behavior under past crises / spike episodes (event-study hit-rate + crisis context)
5. Publication lag as its OWN section (effective lead = statistical lead − publication lag,
   computed from last available observation vs today) — informational, never a rejection reason
6. Two charts: full-timeframe X/Y overlay (episodes shaded) + a zoomed lead-highlight window
   where X visibly leads Y (ideally ahead of a crisis-linked spike)

Reports are delivered as PDFs (one per pair) via a Streamlit UI, and cached on disk — a
re-proposed X returns its existing report instead of rerunning (delete the PDF to force rerun).

## 2. Agreed pipeline design

Plain **Python pipeline + Claude Agent SDK** (not LangGraph). Thin model-adapter layer per step
so providers can be swapped (Claude ↔ others). Candidates processed as a fan-out loop,
checkpointed per candidate. All intermediate artifacts are token-efficient JSON; prose is
rendered only at final compile. Knowledge bases are prompt-cached.

Steps (0–7):

0. **Define target** — Y = broad money. Or another systematic liquidity measure that will be
   specified by user. Y variants fixed up front: growth, acceleration, turning points,
   spike episodes (crisis-linked or not — see §7).
1. **Proposer agent** — scans the series catalog; proposes ~20 candidates with thoughtful
   economic rationale. **Pre-registers a hypothesis per candidate**: expected sign, lead
   horizon, transmission mechanism, regime (normal/spike/crisis). Quant stage then tests
   hypotheses, not post-hoc stories. Components of Y are allowed if they plausibly move earlier.
2. **Data extraction** — `extract.py` per candidate (series_code → API pull + prep).
3. **Quant scoring** — static script per X–Y pair × Y-variant × lag range: lag correlation,
   Granger, out-of-sample forecast gain vs AR baseline, turning-point lead, episode lead
   hit-rate (event-study, see §7). **Multiple-testing guard**: relationship must hold across
   split samples / rolling windows.
4. **Analyst/screening agent** — reads scores against the pre-registered hypothesis using
   deterministic thresholds (thresholds.json) AND LLM judgment. Writes plain-language quant
   explanation. **Survival semantics (AMENDED — see §9): comparative, not absolute.** Keep
   roughly the best half of the run; a candidate with any clearly demonstrated lead (spike-only,
   crisis-only, partial-period) survives even if not all thresholds pass. Thresholds inform
   judgment, they are not a guillotine. **Publication lag is computed and flagged in the
   report but is never a rejection reason.**
5. **Stress-test agent** — **episode-based (AMENDED — see §7; supersedes the earlier
   fixed-crisis-window design).** Unit of analysis is a detected spike episode in Y's YoY%,
   not a fixed crisis window. For each surviving X and each episode: event-study check — did X
   move in the hypothesized direction within its hypothesized lead horizon before episode
   start? → hit-rate across episodes. The narrative is then argued in the context of the
   crisis linked to that episode (if any). May loop back to rerun quant over sub-timeframes.
6. **Reviewer agent** — independent; connected to ALL knowledge bases AND raw scores. Catches
   illogical rationale, claims contradicting the numbers, hallucinated scores. Verdict:
   ACCEPT / REVISE (back to step 4, max one loop) / REJECT.
7. **Report compiler** — deterministic render of accepted JSON → final md reports.

## 3. Existing assets

All assets below are **BUILT and present in the working folder** (project status: ready for
pipeline implementation — see §9):

- **`extract.py`** — series_code → API extraction + data prep. README in working folder.
  Used to fetch any series not already in `data/`.
- **`pipeline.py`** — the quantitative scoring logic for any (X, Y) pair → scores + report.
  README in working folder. Single source of quantitative truth — never reimplement.
- **`data/`** — locally available series, including broad money YoY% (default Y).
- **Series catalog**: CSV of ~30,000 series names/codes (+ derived series-family index in
  econ-theory-kb).
- **`econ-theory-kb/`** — ✓ BUILT (design §5); installed as a skill.
- **`quant-interpretation-kb/`** — ✓ BUILT (design §6); contains `thresholds.json`.
- **`crisis-events-kb/`** — ✓ BUILT (design §7); contains `spike_detect.py` + frozen
  `detect_config.json` + derived `episodes/` files.
- Diagrams of the pipeline (detailed SVG + overview slide).

## 4. Knowledge bases — three separate output folders

1. **`econ-theory-kb/`** — economic theory + Thai systemic liquidity. **✓ BUILT** (design in §5).
2. **`quant-interpretation-kb/`** — how to read the quantitative scores. **✓ BUILT** (design in §6).
3. **`crisis-events-kb/`** — crises + spike-episode method. **✓ BUILT** (design in §7).

## 5. Agreed design of econ-theory-kb

Core principle: **the model already has textbook macro in its weights — do not paste generic
theory in.** The KB adds (a) Thailand-specific institutional facts with citations, (b) an
explicit causal mechanism map, (c) reasoning procedures and retrieval keys that activate
latent knowledge.

Folder structure (each content file ≤ ~4–5k tokens; SKILL.md is a thin router):

```
econ-theory-kb/
├── SKILL.md                  # index + when-to-load table + reasoning protocol summary
├── mechanism-map.md          # core file: causal graph of Thai liquidity drivers (prose)
├── mechanism-map.json        # same graph, machine-readable edge list (dual format)
├── thailand-institutions.md  # BOT ops framework, FX regime, banking structure, FIDF
├── external-sector.md        # capital flows, trade, USD/THB, Fed spillovers
├── fiscal-channel.md         # government deposits, treasury ops, disbursement cycles
├── credit-channel.md         # bank lending, deposit creation, credit demand drivers
├── theory-selector.md        # ~15 frameworks with one-line "use when" triggers
├── reasoning-protocol.md     # how to argue X leads Y; worked exemplars; fallacy checklist
└── series-mapping.md         # mechanism nodes → families of actual catalog series
```

Key construction decisions already made:

- **Mechanism map is identity-first.** Layer 1 is the monetary survey accounting identity
  (M2 ≈ NFA + net claims on government + claims on private sector − other items) — mechanically
  true, not hypothesis. Behavioral/causal edges hang off that spine. Expand layer by layer,
  one branch per session; stop at 3–4 layers when drivers become exogenous (Fed, oil, global
  demand) — keep those as boundary nodes.
- **Edge schema** (enforced): `{from, to, sign, channel, typical_lag, regime_conditions,
  confidence, source}`. Lags/regime conditions require a source or `confidence: low`.
  An honest "uncertain" edge is fine; an invented lag is poison.
- **Dual format**: prose + JSON edge list, so downstream agents can mechanically check
  claimed lags/signs against the map.
- **Latent-knowledge activation** instead of textbook content: named frameworks as retrieval
  keys (theory-selector), precise terminology, procedural checklists (chain → timing per link →
  framework → rival framework's view → strongest failure reason), and 2–3 hand-curated worked
  exemplars (one straightforward, one multi-hop, one regime-dependent).
- **The 30k CSV is grounding, not content**: process it programmatically into ~100–200 series
  families; `series-mapping.md` links mechanism nodes to families. Never load raw CSV in context.
- **Build file-by-file, never one-shot.** Research-first with web grounding (BOT publications,
  IMF Article IV Thailand, BIS). Every Thailand-specific claim carries a source + date.
  Separate verification pass and eval pass at the end.

## 6. Agreed design of quant-interpretation-kb (keep simple)

Job: know each quantitative score the pipeline uses, how to read it, and how to turn a value
into a clear explanation a non-technical human understands.

```
quant-interpretation-kb/
├── SKILL.md              # router + reading order
├── scores-reference.md   # per score: what it measures, method, scale/range, strong/weak
│                         #   thresholds, caveats, and a fill-in explanation template
├── thresholds.json       # SINGLE SOURCE OF TRUTH for numeric pass/fail thresholds —
│                         #   the step-4 deterministic gate and the KB both reference this file
└── pitfalls.md           # how each statistical pitfall shows up in these specific scores
```

Decisions:

- Built from the user-provided score list + descriptions (do not invent scores or thresholds;
  where the user's descriptions don't state a threshold, propose one and flag for user sign-off).
- Explanation templates per score: "A [score] of [value] means …, which measures …, showing
  that …" — these produce the pipeline's consistent plain-language quant sections.
- Thresholds live ONLY in `thresholds.json`; prose refers to it, never restates numbers,
  so the screening code and the KB cannot drift apart.

## 7. Agreed design of crisis-events-kb + the episode approach (AMENDMENT)

**Background**: fixed crisis windows proved ineffective — windows and events are not
consistent with the Y trend; Y may fluctuate in multiple directions within one crisis.

**New approach — separate data from knowledge, three layers:**

1. **Episode detection = code, not KB content.** A deterministic, parameterized script
   (`spike_detect.py`) takes any Y series, computes YoY%, and returns spike episodes
   `{start, peak, end, direction, magnitude}` (e.g. deviation from rolling median beyond
   k·MAD, or local extrema above a magnitude threshold). Parameters are calibrated ONCE
   against the spikes the user visually identifies on broad money, then frozen in a config.
   The agent never eyeballs spikes at run time. Switching Y = rerun detection, no KB rewrite.
2. **Crisis registry = knowledge (Y-invariant).** The user's crisis spreadsheet is converted
   to `crisis-registry.json`: `{crisis_id, name, macro_window, trigger, transmission_channels,
   how_thai_markets_moved, sources}` + researched, cited narratives. Macro windows are kept
   but demoted from unit-of-analysis to context.
3. **Linking layer = derived artifact per Y.** `episodes-<Y>.json` maps each detected episode
   to zero or more crises by date overlap, with a one-line annotation. It is OK for a spike to
   be a smaller part of a crisis timeframe. All three cases are informative and recorded:
   spike within a crisis (main case), spike with no crisis (still a testable spike-lead
   event), crisis with no spike (null case — disciplines the narrative agents).

```
crisis-events-kb/
├── SKILL.md               # router + how to argue an episode-level lead claim
├── crisis-registry.json   # from user's spreadsheet, enriched + cited
├── crisis-narratives.md   # per crisis: what happened, transmission to Thai liquidity
├── episode-method.md      # spike definition, frozen detection params, linking rules,
│                          #   argument template: "during episode E under crisis C,
│                          #   X moved [sign] [k] months before episode start"
├── spike_detect.py        # deterministic episode detection (Y-agnostic)
└── episodes/              # DERIVED, regenerated per Y: episodes-broad-money.json, …
```

**Pipeline consequences (remember for the Claude Code prompt):**

- The quant script's "crisis windows baked in" decision is superseded: episode detection is
  baked in instead; the crisis registry provides context only.
- The stress-test agent's unit of work is the episode. Its quantitative core is an
  event-study: for each episode, did X move in the pre-registered direction within its lead
  horizon before episode start? Output = hit-rate per candidate across episodes, plus a
  crisis-contextualized narrative for episodes linked to a crisis.

## 8. Out of scope for KB build sessions (historical — KB builds are complete)

- Building the pipeline code, agents, or quant scripts (spike_detect.py is the one exception —
  it ships inside crisis-events-kb)
- Choosing AI APIs, cost setup, or orchestration details

## 9. Implementation-phase decisions (current phase)

Full spec: `PIPELINE_BUILD_INSTRUCTIONS.md` (implementation spec wins over this summary).

- **UI**: single-page Streamlit; Y selector (default broad money YoY% from `data/`),
  timeframe picker (default 2006 → 2026), Run button, live progress + budget meter, results
  as PDF cards, report library with delete-to-force-rerun.
- **Survival semantics**: comparative best-of-run, not all-thresholds-passed. Any clearly
  demonstrated lead of any kind survives. Publication lag never rejects.
- **Report cache**: filesystem is the registry — `reports/<y_id>/<x_code>/report.pdf` +
  meta.json. Cache hit → return existing report, skip rerun. Deleted PDF → rerun.
- **Models**: Opus = proposer + borderline arbitration; Sonnet = analyst, stress-test,
  reviewer, glue. `dev_mode` runs everything on Sonnet/Haiku with ≤3 candidates.
- **Budget**: hard cap $10/run via token tracker in the model adapter; soft stop $8.50
  (no new candidates), hard stop $9.50 (compile what exists, list skipped candidates).
  Expected normal-run cost with caching: ~$3–7.
- **Tools are fixed**: extract.py fetches missing data; pipeline.py is the quantitative
  logic; both have READMEs in the working folder; agents/orchestration are built AROUND them.
- After build: user adds API keys to `.env` (`.env.example` provided, git-ignored).

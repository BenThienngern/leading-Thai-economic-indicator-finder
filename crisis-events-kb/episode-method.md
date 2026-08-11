# Episode method — definitions, linking, argument templates

## Episode definition

An **episode** is a run of months where the Y series' YoY% deviates from its
full-sample median by more than k·MAD (rule `global_mad` in `spike_detect.py`),
grouped with a minimum separation, minimum peak magnitude, and minimum length. All
parameter values live in **`detect_config.json` — frozen, user-approved 2026-07-10;
run-time agents must not change them** (recalibration only on explicit user request,
e.g. after switching Y). The rolling-MAD alternative (`rolling_mad`) is implemented but
was rejected at calibration: its band inflates after large swings and under-detects
(2009 surge, 2022–23 stall missed). Y-agnostic: rerun the same script + config on any Y.

Basis note: calibration Y is **real** broad money YoY (user convention); the band is
recomputed from whatever series is supplied.

## Linking rules

Episode ↔ crisis links are by **date overlap with the registry `macro_window`**
(any shared month). An episode overlapping no window is `noncrisis_spike`; overlapping
one or more is `crisis_spike` (multiple links possible; each gets its own annotation).
A spike being a small part of a long crisis window is expected — the annotation says
*which phase* of the crisis the spike corresponds to. Ambiguous or missing annotations
are flagged in the linking file for user review.

## The three cases and what each is evidence for

1. **crisis_spike** (episode ∩ crisis): the crisis narrative explains the spike; test
   candidate X's pre-registered *crisis-regime* behavior here (did X lead the episode
   start?).
2. **noncrisis_spike** (episode, no crisis): money moved without a registry crisis —
   either a missing registry entry (report to user) or a purely domestic/mechanical
   driver (fiscal calendar, definitional change). These discipline over-fitting of
   "crisis leads": an X that leads only crisis spikes but misses these is a crisis-lead,
   not a spike-lead.
3. **crises_without_episode** (crisis, no episode): the crisis did not move Y beyond
   band — evidence that Y is insulated from that crisis type (e.g. pure-FX events under
   full sterilization); candidates claiming that crisis as their mechanism should NOT
   be credited with a lead.

**Current sample** (`episodes/episodes-broad-money.json`): 5 episodes, all
`crisis_spike`, each linked to exactly one crisis (gfc_2008 gets two — the H1-08 real
contraction and the post-Lehman surge); no noncrisis spikes and no crises without
episodes. Cases 2 and 3 are therefore vacuously absent in this Y/sample — the taxonomy
still applies to future Y variants and extended samples.

## Argument template (stress-test agent)

> "During episode E ([start]–[end], [direction], peak [peak]), under crisis C
> ([crisis_id]), X moved [sign] approximately [k] months before episode start,
> [consistent/inconsistent] with its pre-registered hypothesis ([expected sign,
> horizon, regime])."

Fill from: episode fields (linking file), pre-registered hypothesis (pipeline step 1),
X's actual path (extract.py). If X's claimed mechanism runs through a branch the crisis
narrative says was inactive, the argument fails regardless of correlation
(cross-check crisis-narratives.md → mechanism-map branches).

## Event-study check (hit rate)

For candidate X with pre-registered lead horizon h and sign s: for each episode, look
at X's movement in the window [start − h − tolerance, start − 1]; a **hit** = X moved
with sign s (relative to its own recent baseline) within that window. Hit-rate = hits /
episodes, reported separately for up and down episodes and per crisis type
(deflator-driven vs flow-driven — see crisis-narratives.md cross-crisis pattern; a
single pooled hit-rate across both types is a category error). With only 5 episodes,
report the count (e.g. "4 of 5"), never a percentage alone, and never a significance
claim.

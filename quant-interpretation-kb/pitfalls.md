# Pitfalls — how each failure mode shows up in THIS battery

Each block: the signature in these specific scores, and the score combination that
exposes it. No textbook exposition.

## Spurious regression / nonstationarity
Signature: fat `ccf_peak` on raw levels, glowing in-sample fits, `ty_granger` "significant".
Exposure: `adf` + `integration_order` run FIRST (workflow step 1) — if either series is
I(1) and the analysis wasn't differenced/T-Y'd/VECM'd, void everything downstream.
CCF is only admissible pre-whitened; T-Y's lag augmentation exists precisely for this.
Tell-tale: `johansen` finds NO cointegration yet levels-based scores look great ⇒ spurious.

## Multiple testing / data mining
Signature: one candidate among ~20 clears `ty_granger` and `clark_west` at exactly ~0.04.
Exposure: `multiple_testing` (batch-level BH/Romano-Wolf) — a pair-level verdict is
incomplete until the batch correction ran. Also: a cherry-picked CCF lag k must match the
pre-registered horizon; a peak at a different k than hypothesized is a NEW hypothesis,
not a confirmation.

## Structural breaks / regime dependence
Signature: strong full-sample `ty_granger` but `rolling_stability` below its weak band,
or `bai_perron` finds an unexplained break.
Exposure: `bai_perron` + `rolling_stability` together (workflow step 7). Break dates that
map to crisis-events-kb registry windows convert a FAIL into a regime-conditional lead —
classify as partial/crisis lead, never suppress. Clustered passing windows = episode-driven.

## COVID outliers
Signature: 2020–21 observations dominate variance; `rel_rmsfe` gain or `ccf_peak`
collapses when 2020-03..2021-02 (registry: covid crisis window) is dummied out.
Exposure: rerun `rel_rmsfe` + `ty_granger` excluding the registry's COVID crisis window;
`bai_perron` breaking at 2020 with recovery afterward is expected and explainable —
a lead that ONLY exists because of COVID is a crisis lead, report as such.
`integration_order` can also flip on COVID — check classification stability.

## Reverse causality
Signature: `ccf_peak` roughly symmetric around k=0, or significant `ty_granger` in BOTH
directions, or `vecm_ect` shows X (not Y) doing the adjusting.
Exposure: bidirectional `ty_granger` + `vecm_ect` (workflow step 5). X adjusting to the
equilibrium means broad money anchors X — the lead claim inverts. Cross-check the
mechanism direction against econ-theory-kb mechanism-map (reverse edge present?).

## Overlapping / definitional X–Y
Signature: absurdly good everything — `ccf_peak` near 1 at k=0/-1, `rel_rmsfe` ≪ strong
band, perfect `pesaran_timmermann`.
Exposure: no score in this battery catches it — it must come from econ-theory-kb
(fallacy #3: X a component/counterpart of M2, e.g. deposits families, currency). Rule:
too-good-to-be-true scores trigger a definitional-overlap check BEFORE celebration;
report mechanical overlap share, strip it, rescore.

## Publication-lag illusion (project-specific)
Signature: all timing scores honest but the practical lead vanishes: statistical lead k
≈ X's publication lag.
Exposure: not in this battery — computed at report stage: effective lead = statistical
lead − publication lag (see econ-theory-kb per-branch lag notes). Never a rejection
reason (project rule); always a flagged caveat.

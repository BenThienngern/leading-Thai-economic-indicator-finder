# Scores reference — the 16-test battery

Source: user's `leading_indicator_tests.xlsx` (Test Reference sheet). Numeric bands live
ONLY in `thresholds.json` — this file references them as strong/moderate/weak by name.
Workflow order (user's Minimal Set): 1 → 3 → 4 → 6 → 9/10 → 11/12 → 14/15, with 16 as a
batch-level overlay. Tests 5, 7, 8, 13 are situational add-ons.

### 1. ADF — `adf` (precondition)
Measures whether a series returns to a fixed mean (no unit root). Family: precondition.
Orientation: lower p is better. Bands: thresholds.json.
Caveats: low power in short/near-unit-root samples; structural breaks masquerade as unit
roots (cross-check with #14); deterministic-trend misspecification flips conclusions.
Template: "An ADF p-value of [value] means the evidence that [series] reverts to a
stable mean is [strong/moderate/weak/absent], which tells us the tests below were run on
[levels/growth-rates] — a modeling choice, not a verdict about the indicator."

### 2. Integration order — `integration_order` (precondition)
Counts differencings until stationary; decides levels vs differences vs VECM. Family:
precondition. Pass/fail: both series classified (no bands).
Caveats: order can differ across subsamples (COVID); mixed orders need ARDL/T-Y routes,
not abandonment.
Template: "[X] is I([d1]) and broad money is I([d2]), meaning [each needs d
differencings to settle]; so the analysis was run in [form], and [long-run cointegration
was / was not] a meaningful question."

### 3. Cross-correlation function — `ccf_peak` (correlation)
Peak pre-whitened correlation across lag shifts; negative-lag peak = X moves first.
Family: correlation. Orientation: higher |rho| at k<0 is better.
Caveats: pre-whitening filter choice changes the peak; a positive-lag peak means X LAGS —
reject regardless of size; symmetric peaks suggest a common driver, not a lead.
Template: "The strongest overlap between [X] and broad money occurs when [X] is shifted
[k] months earlier, with a correlation of [value] — a [strong/moderate/weak] tendency
for [X] to move about [k] months ahead."

### 4. Impulse response function — `irf` (causality/timing)
VAR-traced response of Y to an identified X shock: sign, peak horizon, persistence.
Family: causality. Graded categorically (bands file).
Caveats: Cholesky ordering is an assumption — reversing it can erase the "shock";
bootstrap bands widen sharply past short horizons; VAR lag choice moves the peak.
Template: "After a typical surprise move in [X], broad money [rises/falls], with the
largest effect about [h] months later, [fading/persisting] thereafter — the timing
pattern is [strong/moderate/weak]."

### 5. Phase spectrum / wavelet coherence — `wavelet_phase` (correlation, frequency)
Lead measured at business-cycle frequencies; wavelets let it drift over decades.
Family: correlation. Graded categorically.
Caveats: edge effects at sample ends (exactly where you care); frequency resolution is
poor in 20y samples; a lead at noise frequencies is not economic signal.
Template: "Looking only at slow, business-cycle-length swings, [X] leads broad money by
about [months] and this [held across decades / appeared only in [period]] — a
[strong/moderate/weak] persistent-cycle lead."

### 6. Toda–Yamamoto Granger — `ty_granger` (causality)
Does X's past improve prediction of Y beyond Y's own past; T-Y lag augmentation makes it
valid under unit roots/cointegration (replaces plain Granger — see eliminated list).
Family: causality. Orientation: lower p better; full-sample verdict pairs with
`rolling_stability` window share.
Caveats: predictive content ≠ economic causation (common-cause vulnerable); sensitive to
lag length k (report chosen k); significance without out-of-sample gain (#11–12) is
in-sample overfit.
Template: "Knowing [X]'s recent history sharpens next-quarter forecasts of broad money
beyond what its own history provides — evidence [strong/moderate/weak], and it
[does/does not] hold up across rolling windows."

### 7. Transfer entropy — `transfer_entropy` (causality, nonlinear)
Bits of uncertainty about Y(t+1) removed by X's past, surrogate-tested. Use only when
nonlinearity is suspected (user note). Family: causality.
Caveats: data-hungry — 244 monthly obs is marginal; estimator/binning choices move TE;
significant TE with insignificant #6 suggests nonlinearity, not stronger evidence.
Template: "[X]'s past removes [strong/moderate/weak] additional uncertainty about where
broad money goes next, including nonlinear patterns a straight-line test would miss."

### 8. Spectral Granger — `spectral_granger` (causality, frequency)
Breitung–Candelon test of where in the frequency band predictive power sits. Family:
causality.
Caveats: high-frequency-only causality is usually noise or publication-timing artifact;
band definition ("business-cycle") must be pre-declared.
Template: "[X]'s predictive power for broad money sits in [slow business-cycle / fast
noise] frequencies — [consistent/inconsistent] with an economically meaningful lead."

### 9. Johansen cointegration — `johansen` (long-run)
Rank test for stable long-run combinations among I(1) series (replaces Engle-Granger).
Family: long-run. Graded categorically.
Caveats: rank is sensitive to lag choice and deterministic terms; cointegration is
symmetric — says nothing alone about who leads (needs #10).
Template: "[X] and broad money [do/don't] share a stable long-run relationship they
keep returning to; the tie is [strong/moderate/weak]."

### 10. VECM error-correction term — `vecm_ect` (long-run, direction)
Which variable adjusts back to equilibrium and how fast. X is a useful lead when **Y
does the adjusting**. Family: long-run. Graded categorically.
Caveats: wrong-signed ECT = explosive spec, not evidence; both-adjust cases dilute the
lead claim; half-life implied by the coefficient should be economically plausible.
Template: "When the two drift apart, it is [broad money / X] that closes the gap,
at roughly [pct]% per month — so [X] [acts as an anchor that broad money follows /
follows broad money, weakening the lead claim]."

### 11. Relative RMSFE — `rel_rmsfe` (forecast-gain; decisive layer)
Out-of-sample forecast error with X vs AR baseline; ratio <1 = genuine gain. Family:
forecast-gain. Orientation: lower better. Strong/moderate bands are user-set.
Caveats: ratio without #12 significance can be luck; single-origin evaluation windows
overfit crisis episodes — pair with `rolling_stability`; gain concentrated in one
episode is a crisis-lead, not a general lead (report as such).
Template: "Adding [X] cut real-time forecast errors for broad money by [pct]% versus
using broad money's own history alone — a [strong/defensible/weak] genuine improvement."

### 12. Clark–West — `clark_west` (forecast-gain, significance)
Nested-model corrected test that the RMSFE gain is real (replaces Diebold-Mariano —
biased for nested comparisons). Family: forecast-gain.
Caveats: only valid for nested pairs (AR vs AR+X); one-sided by construction;
significance with a ratio ≈1 means "real but tiny".
Template: "The forecast improvement from [X] is [statistically real / plausibly luck]
([strong/moderate/weak] evidence)."

### 13. Pesaran–Timmermann — `pesaran_timmermann` (event-based/directional)
Direction-call hit rate vs independence benchmark; turning-point skill. Family:
event-based. Both hit-rate and p must clear their band.
Caveats: ignores magnitude — can pass while missing every big move; unbalanced
up/down samples inflate naive hit rates (the test corrects, but report the base rate);
few turning points in-sample = wide uncertainty.
Template: "[X] called the direction of broad money's next move correctly [pct]% of the
time, [better than / no better than] chance — [strong/moderate/weak] turning-point
skill."

### 14. Bai–Perron breakpoints — `bai_perron` (stability)
Finds coefficient-shift dates; you want none, or one that maps to a known event and
recovers. Family: stability. Graded categorically.
Caveats: breaks at sample edges are unreliable; a break mapping to a registry crisis
(crisis-events-kb) is interpretable — an unexplained one is disqualifying for a
"universal lead" claim but may still support a regime-conditional lead.
Template: "The [X]–broad-money relationship [held steady / shifted around [date],
coinciding with [event], then recovered / shifted at [date] with no clear cause] —
stability is [strong/moderate/weak]."

### 15. Rolling-window Granger / forecast — `rolling_stability` (stability)
Share of sliding windows where #6 stays significant and #11 beats baseline. Family:
stability. Orientation: higher shares better; moderate = user's pass.
Caveats: window length trades off power vs responsiveness (report it); clustered passing
windows = episode-driven lead — cross-reference the episode dates against
crisis-events-kb before calling it durable.
Template: "The lead held in [pct]% of rolling windows across the sample — [durable /
concentrated in [period], suggesting a regime-conditional lead]."

### 16. Multiple-testing correction — `multiple_testing` (batch safeguard)
BH-FDR (or Romano–Wolf under cross-correlated candidates) applied across the ~20
candidate batch. Not an X→Y score — a verdict safeguard. Graded categorically.
Caveats: applies at batch level — never interpret for a single pair in isolation;
Romano-Wolf is the right variant when candidates are correlated (they are — many share
families); passing raw but failing adjusted = report as "suggestive only".
Template: "After correcting for the fact that [N] candidates were screened
simultaneously, [X]'s result [survives / does not survive] — [it is unlikely to be /
it may well be] a lucky draw."

## Eliminated tests (user's decisions — do not re-request)
KPSS (folded into #1 as cross-check), plain Granger (→#6), Engle-Granger (→#9),
Diebold-Mariano (→#12, nested bias), CCM (→#7), CUSUM (→#14+#15),
Mincer-Zarnowitz (optional add-back), Giacomini-White (→#15), TVAR/MS-VAR (modeling
extension, not a score). Rationale in xlsx 'Eliminated' sheet.

## Lead modes (QUANT_REDESIGN — how to read the mode profile)

Candidates are now scored on a PROFILE of five lead modes, each with a verdict
(`pass` | `fail` | `insufficient_events`). Bands live in `thresholds.json → modes`.
Judge a candidate primarily on the mode matching its regime; other passed modes are
secondary findings. `insufficient_events` and `data_unavailable` are reported statuses,
not failures. Publication lag never rejects.

- **global** — the existing full-sample battery (lag correlation, Granger, out-of-sample
  gain). Passing = a perfect/near-universal lead. Template: "Across the whole period, [X]
  reliably moved before [Y]."
- **inflection** — turning points. Recall = share of [Y]'s major turns anticipated by a
  prior [X] turn; false-signal = share of [X] turns not followed by a [Y] turn. Both must
  clear their bands. Template: "Out of [b] major turning points in [Y], [X] turned first in
  [a] of them, on average [m] months earlier."
- **spike** — episode event-study: hit-rate of [X] moving the hypothesized way before an
  episode, plus a false-alarm rate in quiet periods. Needs ≥4 episodes. Template: "In [a] of
  [b] money-supply spikes, [X] moved first, about [k] months ahead."
- **directional** — at the horizon, does sign(Δ[X]) predict sign(Δ[Y]) better than [Y]'s own
  persistence? Judged only as UPLIFT over persistence. Template: "When [X] fell, [Y] fell
  within ~[k] months in [a] of [b] cases — [u] percentage points better than assuming [Y]
  keeps its trend."
- **window** — best sustained window (≥24 months) where the rolling lead-correlation stays
  above the band with the right sign. Passing = a partial lead with dates. Template: "Between
  [start] and [end], [X] led [Y] with a correlation of [r]; outside that window the link
  fades to [r_out]."

Caveats: window can catch shared trends (report inside-vs-outside correlation honestly);
spike is `insufficient_events` whenever fewer than 4 episodes were detected; directional and
inflection must clear their false-signal / baseline discipline, not recall/accuracy alone.

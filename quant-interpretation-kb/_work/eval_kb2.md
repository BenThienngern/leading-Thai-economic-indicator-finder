# KB2 mini-eval — 5 synthetic score bundles → explanations

Each bundle graded against thresholds.json, rendered via scores-reference templates,
checked: plain language? correct threshold reading? caveat included?

## Bundle 1 — "too good" (X = government deposits at BOT, inverted)
adf p=0.01 both I(0) in YoY; ccf_peak |rho|=0.62 at k=−1; ty_granger p=0.001;
rel_rmsfe=0.81; clark_west p=0.002; rolling 88%/78%; bai_perron 0 breaks.
**Rendered**: "The strongest overlap occurs when treasury balances are shifted one month
earlier, with a correlation of 0.62 — a strong tendency to move ahead of broad money.
Adding it cut real-time forecast errors by 19% versus broad money's own history — a
strong, statistically real improvement that held in 88% of rolling windows."
**Caveat applied**: too-good-to-be-true rule → definitional-overlap check: government
deposits are inside the monetary survey (econ-theory-kb fallacy #3) — classified
mechanical/partial lead, overlap share to be stripped before the report.
✓ plain ✓ thresholds (0.62>0.45 strong; 0.81<0.90 strong; 88%>80% strong) ✓ caveat

## Bundle 2 — episode-driven (X = credit-card spending)
ty_granger full p=0.03 (moderate); rolling_stability 45% Granger windows, clustered
2020-03..2021-06; bai_perron one break 2020-04, recovers; rel_rmsfe 0.93 full, 0.99
ex-COVID.
**Rendered**: "Knowing credit-card spending sharpened forecasts of broad money —
moderate evidence — but the lead held in only 45% of rolling windows, concentrated in
the COVID window, and the relationship shifted in April 2020 before recovering.
Excluding the COVID crisis window, the forecast gain disappears (ratio 0.99)."
**Verdict**: fails the durable-lead bar (45% < weak 50%); reclassified crisis lead,
handed to stress-test agent with the covid registry window.
✓ plain ✓ thresholds ✓ caveat (COVID outlier pitfall block applied)

## Bundle 3 — contradictory timing (X = SET equity index)
ccf_peak |rho|=0.38 but at k=+2 (X LAGS); ty_granger X→Y p=0.02, Y→X p=0.008;
vecm_ect: X does the adjusting (correct sign, p=0.01 in X equation).
**Rendered**: "Although the equity index passes the headline predictive test, its
strongest correlation occurs when it is shifted two months LATER than broad money, the
predictive relationship runs in both directions and is stronger from money to equities,
and when the two drift apart it is the equity index that closes the gap. The evidence
points to broad money leading equities, not the reverse."
**Verdict**: REJECT vs pre-registered hypothesis (reverse-causality pitfall). A CCF peak
at positive lag is disqualifying regardless of size.
✓ plain ✓ thresholds (0.38 moderate but at wrong-sign lag → inadmissible) ✓ caveat

## Bundle 4 — marginal (X = business sentiment index)
ccf_peak 0.24 at k=−3 (weak); ty_granger p=0.06 (weak); rel_rmsfe 0.96 (below moderate);
clark_west p=0.04 (moderate); pesaran_timmermann hit 61%, p=0.03 (moderate);
multiple_testing: fails BH q=0.05, survives q=0.10.
**Rendered**: "Sentiment shows a weak tendency to move about three months ahead, and its
forecast improvement is statistically real but tiny (4% error reduction, short of the
defensible band). After correcting for the twenty candidates screened together, the
result may well be a lucky draw."
**Verdict**: deterministic gate fails (rel_rmsfe 0.96 > 0.95, multiple_testing weak);
LLM judgment "suggestive directional skill" — gates disagree ⇒ screened out (both must
agree). Recorded as suggestive-only.
✓ plain ✓ thresholds ✓ caveat (multiple-testing pitfall)

## Bundle 5 — nonstationarity trap (X = outstanding corporate bonds, levels)
adf: both series I(1); analysis mistakenly run in levels: ccf_peak raw 0.91 at k=−6;
johansen r=0; ty_granger (properly T-Y) p=0.31.
**Rendered**: "Both series trend persistently, and in raw levels almost any two trending
series look connected — the apparent 0.91 correlation is exactly this artifact. There is
no stable long-run tie (no cointegration), and once the trend distortion is handled the
predictive test finds nothing (p=0.31)."
**Verdict**: VOID levels-based scores (spurious-regression pitfall); only the T-Y result
stands, and it fails.
✓ plain ✓ thresholds ✓ caveat

## Result
5/5 bundles produce correct band readings, plain-language renders, and the intended
pitfall catch. Templates held up; no threshold numbers were restated in prose beyond the
bundle values themselves.

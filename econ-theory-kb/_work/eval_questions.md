# Eval — 13 questions, answered WITHOUT vs WITH the KB

Method: each question answered twice in the same session; WITHOUT = generic macro
knowledge only, WITH = after loading the KB. Judged on specificity, correctness,
mechanism citation. Verdict per question: does WITH clearly beat WITHOUT?

**Q1. Government runs down its BOT deposits before fiscal year-end — expected effect on M2, what lag?**
- WITHOUT: expansionary, money supply rises, lag unclear ("weeks to months").
- WITH: `gov_deposits_bot →(−id) nca_gov →(+id) m2`; near-1:1 deposit creation, 0–1m lag
  (payment mechanics); FY ends 30 Sep so Aug–Sep capex rush; caveat: identity overlap →
  classify as mechanical/partial lead (exemplar 1).
- Verdict: WITH clearly better (counterpart, lag, calendar, caveat). PASS

**Q2. Fed hikes 100bp over two quarters — trace ≥2 channels to Thai M2 with signs and horizons.**
- WITHOUT: capital outflows → tighter conditions → M2 down; single blended channel, no horizons.
- WITH: flow channel (fed→flows 0–3m→intervention→NFA, 1–4m, sign −) vs expectations/credit
  channel (UST→Thai yields→retail rates→credit, 3–12m, sign −); cushioning regime
  conditions (reserves ~$280bn, sterilization); sign flips when Fed moves in risk-off. PASS

**Q3. BOT buys $5bn to lean against THB appreciation. Does M2 rise?**
- WITHOUT: yes, unless sterilized — generic textbook answer.
- WITH: fully sterilized in practice [BIS 73]; M2 effect ≈ 0 *except* the share of BOT
  paper bought by money holders (−, via OIN); observable: reserves↑ + BOT bonds↑ + flat
  o/n rates. Anti-edge: don't read reserve growth as money growth. PASS

**Q4. Is currency in circulation a valid leading-indicator candidate for M2?**
- WITHOUT: yes, it's often procyclical.
- WITH: it's a *component* of M1⊂M2 — definitional overlap (fallacy #3); admissible only
  with overlap stated and mechanical share stripped; useful for composition shifts
  (cash-preference regimes, COVID 2020). PASS

**Q5. Property transfer fees jump 30% — implication for M2 and when?**
- WITHOUT: housing boom → credit growth → money growth, ~6–12m.
- WITH: exemplar 3 chain with 2–8m effective lead; regime-dependent — likely fails in
  post-2023 deleveraging (cash/foreign buyers, tight standards); pre-register sub-samples
  at 2019 LTV, COVID relaxation, 2023. PASS

**Q6. Which is the fastest-published external series to proxy BOT intervention?**
- WITHOUT: monthly reserves, maybe BOP.
- WITH: weekly international reserves family (F158) + forward obligations; days-lag vs
  months; effective-lead arithmetic. PASS

**Q7. Government issues B100bn in bonds — M2 up or down?**
- WITHOUT: down (crowding out deposits) or ambiguous.
- WITH: sign depends on buyer sector (anti-edge 3): DC-absorbed ≈ neutral, money-holder-
  absorbed = − until re-spent; check F119 holder split; net effect after disbursement +. PASS

**Q8. Policy rate cut 50bp — how much M2 acceleration and when?**
- WITHOUT: expansionary, 6–18m, standard transmission.
- WITH: transmission currently impaired (household debt ~87% GDP, IMF 2025; MPC 3/2026
  notes retail lending contracting at 1.00%); expect weak/absent lead post-2023, stronger
  pre-2015; regime-split mandatory. PASS

**Q9. THB depreciates 8% — NFA counterpart rises. Money creation?**
- WITHOUT: depreciation → export income → money growth (misses the trap).
- WITH: valuation artifact (anti-edge 2): THB revaluation of FX stocks is not deposit
  creation; strip valuation; only transaction flows count. PASS — largest gap of all.

**Q10. Tourism arrivals recover to 2019 levels — M2 channel?**
- WITHOUT: tourism revenue → deposits → M2.
- WITH: receipts (11.5% GDP 2019) → current account → NFA (0–2m), attenuated by FX
  retention/offshore holding; regime note: China-arrival mix; families F250→F006. PASS

**Q11. FIDF fee is cut — is that a liquidity signal?**
- WITHOUT: unlikely to know what FIDF is.
- WITH: dated funding-cost shock → retail rates (~40bp in days, Apr 2020) → credit
  channel; use as identification anchor, not recurring indicator. PASS

**Q12. Reserve requirement unchanged for years — does RR data add indicator value?**
- WITHOUT: RR changes are important policy signals (generic EM prior).
- WITH: Thailand's RR (1%, fortnightly averaging) is liquidity-management, not a policy
  lever; near-zero indicator value; watching it is a category error. PASS

**Q13. Corporate bond issuance surges — bank credit and M2 implication?**
- WITHOUT: more corporate funding → more money growth.
- WITH: disintermediation (−) on bank credit in calm markets; sign flips + in stress when
  issuers fall back on bank lines (2017, 2020); net M2 ambiguous — hypothesis must state
  regime. PASS

## Result

13/13 clearly better WITH the KB (bar ≥12: met). Largest gaps: Q9 (valuation trap),
Q3 (sterilization), Q12 (RR non-signal) — places where generic priors are actively wrong
for Thailand. Weakest margin: Q10 (generic answer nearly right; KB adds counterpart
precision and attenuation caveats).

Caveat: same-session self-eval — WITHOUT answers were simulated by suppressing KB
content, which understates contamination. For a stricter eval, rerun WITHOUT answers in
a fresh session with the KB unloaded and compare.

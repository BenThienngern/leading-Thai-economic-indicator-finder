# Reasoning protocol — how to argue "X leads Y"

## The procedure (apply to every candidate)

1. **Chain**: write the causal chain link-by-link, X → n₁ → n₂ → Y, using
   mechanism-map node ids. Every link must exist in mechanism-map.json or be flagged
   NEW-EDGE with a proposed schema entry. Name the counterpart (NFA / nca_gov /
   claims_private / OIN) the chain passes through.
2. **Timing per link**: assign a lag range to each link, cite the map's
   `typical_lag_months` or mark `to_verify`. Total lead = sum of links. Subtract X's
   publication lag for the *effective* lead.
3. **Framework**: name the framework (theory-selector.md) that predicts each behavioral
   link.
4. **Rival**: name the framework under which the link would be absent/reversed, and what
   observable would distinguish them.
5. **Strongest failure reason**: state the single most likely way the lead is spurious
   or regime-bound. This becomes the headline caveat of the report.

## Fallacy checklist (run all six)

- **Reverse causality**: does Y (money/liquidity) plausibly move X first? (e.g. deposit
  growth → bank bond demand → yields, not vice versa)
- **Common cause**: does a third series (global cycle, election calendar, COVID) drive
  both X and Y at different lags?
- **Definitional overlap with Y**: is X a *component* of M2 (deposits family, currency)
  or an accounting counterpart? Then a "lead" may be an identity artifact. Components
  are allowed as candidates only with the overlap stated and the mechanical share
  stripped.
- **Valuation artifact**: is the co-movement THB-revaluation of stocks (NFA, FX
  deposits) rather than transactions?
- **Data mining / multiple testing**: was the lag cherry-picked? Demand split-sample
  and rolling-window stability (pipeline step 3 enforces).
- **Publication-lag illusion**: X may "lead" only because it is *published* earlier;
  effective lead = statistical lead − publication lag can be ≤0.

---

## Worked exemplar 1 — straightforward (fiscal, single hop)

**Claim**: Government deposits at BOT lead M2 negatively, 0–1 month.

1. Chain: `gov_deposits_bot →(−, identity) nca_gov →(+, identity) m2`. Counterpart:
   nca_gov. One behavioral step behind it: `disbursement →(−) gov_deposits_bot`.
2. Timing: identity links lag 0; disbursement-to-deposit-transfer settles within the
   month. Publication: BOT balance sheet monthly ~1m lag → effective lead ≈ 0, BUT the
   *information* lead is real for forecasting the M2 print 1 month ahead of release.
3. Framework: treasury cash management / TSA mechanics (#14).
4. Rival: Ricardian equivalence-style neutrality (#13) predicts no M2 effect if
   disbursement is financed by simultaneous bond sales to money holders — distinguish by
   checking gov bond issuance to nonbanks in the same window.
5. Strongest failure: partial identity overlap — gov deposits are inside the survey;
   this is closer to *nowcasting the counterpart mix* than a causal lead. Classify as
   partial/mechanical lead; still useful for monitoring, flag the overlap in the report.

## Worked exemplar 2 — multi-hop (external, two channels)

**Claim**: Fed tightening (100bp over two quarters) leads Thai M2 negatively, 1–6 months,
via two channels.

1. Chain A (flow): `fed_policy →(−) portfolio_flows_nr [0–3m] →(+) bot_fx_intervention →(+) nfa`,
   i.e. outflows → BOT sells USD (or stops buying) → NFA growth slows → M2 growth slows.
   Chain B (credit): `fed_policy → UST yields → Thai long yields (expectations channel)
   →(+) retail_rates →(−) credit_demand [3–12m] →(+) bank_lending →(+) claims_private → m2`.
   Counterparts: NFA (A), claims_private (B).
2. Timing: A: 0–3m to flows, +0–1m to NFA ⇒ 1–4m. B: 3–12m. Predict: short-horizon M2
   response is NFA-driven, longer-horizon is credit-driven. Publication lags: flows
   weekly/monthly (fast); credit monthly ~1m.
3. Frameworks: portfolio rebalancing (#9), UIP/carry (#10) for A; interest-rate channel
   (#4) for B.
4. Rivals: for A, trilemma (#3) — if BOT fully absorbs the shock with reserves and full
   sterilization, NFA falls but M2 is cushioned; observable: reserves fall while M2
   stable. For B, impaired transmission (#7, IMF 2025) — currently mutes the channel;
   observable: pass-through to retail rates without credit response.
5. Strongest failure: sign instability — in risk-off episodes where the Fed *cuts*
   (2008, 2020), flows and Fed policy correlate positively with M2 through confidence
   effects; the lead is regime-conditional on *why* the Fed moves. Pre-register separate
   crisis-window behavior.

## Worked exemplar 3 — regime-dependent (credit)

**Claim**: Residential property transactions lead M2 positively, 3–9 months — but only
outside deleveraging regimes.

1. Chain: `property_cycle →(+) bank_lending [0–6m] →(+) claims_private [0m, identity]
   →(+) m2`. Counterpart: claims_private.
2. Timing: transfer-fee/transaction families are near-real-time (monthly, ~1m lag);
   mortgage drawdown follows transactions by ~1–2 quarters (to_verify). Effective lead
   ≈ 2–8 months.
3. Framework: balance-sheet channel / financial accelerator (#6) + loans-create-deposits
   (#8).
4. Rival: debt-overhang (#7) — with household debt ~87% of GDP and standards tight
   [IMF 2025], transactions may rise (cash buyers, foreign buyers) without mortgage
   creation; observable: LTV-constrained mortgage approvals flat while transactions rise.
5. Strongest failure: the 2019 LTV tightening / COVID relaxation / post-2023
   deleveraging create three sub-regimes with different pass-through; a full-sample
   Granger test will average them into mush. Pre-register sub-sample splits at the dated
   macropru changes (thailand-institutions.md timeline) and expect the lead to hold only
   in the build-up regime.

---

**Output discipline**: the proposer's rationale JSON must contain: chain (node ids),
per-link lags, counterpart, framework ids, rival framework + discriminating observable,
strongest failure reason, and regime windows where the lead is expected to hold/fail.

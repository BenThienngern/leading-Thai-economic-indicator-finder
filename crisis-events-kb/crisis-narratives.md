# Crisis narratives — registry crises, cited

One section per `crisis-registry.json` entry. Mechanism references use econ-theory-kb
`mechanism-map.json` node ids. User's macro windows are context; the Y basis is REAL
broad money YoY (user's convention).

## gfc_2008 — Global Financial Crisis (macro window 2007-08 → 2010-09)

**What happened.** Global funding stress began with the August 2007 BNP Paribas fund
freeze and intensified through the September 2008 Lehman collapse; Thai exports
collapsed with world trade while the H1-2008 oil shock pushed CPI's energy component to
a spike before it collapsed in the 2009 downturn [IMF WP/12/269, 2012,
https://www.imf.org/external/pubs/ft/wp/2012/wp12269.pdf; arXiv 2505.05334 CPI
component analysis]. Starting Q3 2008 the BOT cut the policy rate by 250bp to a then
record-low 1.25% [BIS Papers 54 (Thailand chapter), 2010,
https://www.bis.org/publ/bppdf/bispap54x.pdf; IMF 2009 Article IV,
https://www.imf.org/external/pubs/ft/scr/2009/cr09261.pdf]. Thai banks, with little
exposure to US structured products, remained solvent; the shock arrived through trade
and confidence, not bank failures [BIS 54].

**Transmission to liquidity.** Two-phase, matching the user's regime rows: H1-2008 the
oil/CPI spike crushed *real* money growth to −5.5% (a deflator effect — nominal M2 was
steadier: `oil_price → goods_imports → current_account` plus CPI denominator);
post-Lehman, flight-to-deposit-safety plus BOT easing and near-deflation produced the
+13.5% real surge (`global_risk → portfolio_flows_nr` reversal, `policy_rate →
retail_rates → credit`, quasi_money_deposits inflows). Branches: A (external), C
(credit), D (policy).

**What a lead would have shown.** Export orders/global demand proxies and
`portfolio_flows_nr` turning down from late 2007 (crisis_pre window); oil price as the
real-money spoiler H1-08; policy-rate path and deposit-flight indicators (bank deposit
growth by size — large deposits first) ahead of the 2009 surge.

## floods_depositshift_2011 — Deposit-shift boom + Great Floods (2010-10 → 2015-12)

**What happened.** Three overlapping strands. (1) Post-GFC QE-era capital inflows into
EM Asia including Thai bonds (foreign share of local bonds ~5%→11%, 2010–12) [BIS
Papers 73, 2013, https://www.bis.org/publ/bppdf/bispap73y.pdf]. (2) The blanket deposit
guarantee began phasing down from August 2011, with the 50M THB per-depositor cap
taking effect 11 August 2012 (affecting ~40% of total deposits) [Bangkok Post,
https://www.bangkokpost.com/business/619092/; thaiwebsites.com deposit-insurance
timeline]. (The user's sheet shorthand "Aug-11" corresponds to the start of the
phase-down; dating corrected per sources with user approval, 2026-07-10.) (3) The Oct–Dec 2011 floods inundated seven
industrial estates; damage ≈ THB 1.43trn (~$46.5bn, World Bank assessment, Dec 2011)
[World Bank, 2012,
https://documents1.worldbank.org/curated/en/677841468335414861/]; recovery was financed
by BOT soft-loan allocations through banks (e.g. SCB 36.8bn, KBank 28bn, KTB 12bn THB)
plus fiscal stimulus [Bangkok Post "Post-flood relief", 2012,
https://www.bangkokpost.com/business/general/289974/post-flood-relief]. Real money
growth ran 7–12.5%; the boom unwound 2013–15 amid political crisis and the May-2014
coup (user's regime rationale; 2015's real-terms hump is an oil-collapse deflator
artifact).

**Transmission.** Branch A: inflows → `bot_fx_intervention` → `nfa` (sterilized, so
watch nonbank BOT-paper take-up); Branch C: flood soft loans → `bank_lending` →
`claims_private`; Branch B: reconstruction stimulus → `disbursement`; composition:
deposit-guarantee phase-down shifted funds across instruments/institutions
(quasi_money_deposits mix). **User's key note**: no crisis_pre phase — money moved
*before* the flood event (the boom was already running).

**What a lead would have shown.** Foreign bond-flow and reserve-accumulation series
rising through 2010–11 (before the floods); deposit-guarantee calendar dates as
pre-announced regime markers; post-flood, the soft-loan/stimulus disbursement schedule
led the 2012 credit surge.

## covid_2020 — COVID-19 (2020-01 → 2021-12)

**What happened.** The outbreak hit from January 2020 (crisis_pre); lockdowns from
March collapsed tourism (11.5% of GDP in receipts, 2019 [Bangkok Post,
https://www.bangkokpost.com/business/1842844]) and activity. The BOT cut the policy
rate in an emergency March 2020 meeting to 0.75% [Bloomberg, 2020,
https://www.bloomberg.com/news/articles/2020-03-20/], with a further cut in May 2020 —
its last of the cycle [Trading Economics/BOT policy-rate history,
https://tradingeconomics.com/thailand/interest-rate] — alongside FIDF-fee halving to
0.23% and debt moratoria [Moody's Analytics on BOT measures, Apr 2020,
https://www.moodysanalytics.com/regulatory-news/apr-07-20-]. Real broad money growth
peaked at 14.4% (May-20, user's series) on precautionary deposit surge, government cash
transfers, and near-zero inflation; the surge unwound sharply from March 2021 on base
effects (user's regime rationale).

**Transmission.** Branch B dominant and fast: transfer programs → `disbursement` →
`transferable_deposits`; Branch C: credit lines drawn then moratoria
(`lending_standards`, `bank_lending`); Branch D: `policy_rate`, `fidf_fee`; composition:
`currency` demand spiked (cash preference — theory-selector #16). Branch A negative:
`tourism_receipts → current_account → nfa` collapse.

**What a lead would have shown.** Mobility/tourism arrivals collapsing 1–2 months ahead
of the money surge; announced transfer-program budgets ahead of disbursement;
deposit-by-size data showing precautionary inflows from March 2020.

## inflation_stall_2022 — 2022–23 inflation shock & stall (2022-01 → 2025-06)

**What happened.** The Ukraine-war energy shock pushed Thai headline CPI to ~8% at its
2022 peak (annual average 6.08% in 2022, falling to 1.23% in 2023) [World
Bank/Macrotrends CPI series,
https://www.macrotrends.net/global-metrics/countries/tha/thailand/inflation-rate-cpi];
monthly peak "~8%" is the user's figure, `to_verify` against the CPI family. The BOT
tightened from mid-2022 to a 2.50% peak held from September 2023 through September 2024
[Statista/Trading Economics policy-rate history,
https://www.statista.com/statistics/1643393/]. Real broad money contracted (to −2.3%)
— the lowest sustained growth since 2000 (user's series) — as the CPI denominator
surged and nominal money stalled on weak credit; recovery was gradual through 2024–25
into the current baseline.

**Transmission.** Denominator first: CPI spike mechanically crushes *real* M2 (not a
Branch effect — a units effect; econ-theory-kb valuation/deflator cautions apply).
Then Branch C: `policy_rate → retail_rates → credit_demand` with the household-debt
overhang (`household_debt → credit_demand`, deleveraging regime) — credit contraction
did the sustained damage [IMF Article IV 2025, Feb 2026,
https://www.imf.org/en/news/articles/2026/02/13/pr26048-]. Branch A: Fed tightening →
`portfolio_flows_nr` outflows, THB depreciation 2022.

**What a lead would have shown.** Oil/CPI as inverse leads of *real* M2 with ~0-lag
(mechanical); policy-rate expectations and household-debt/NPL series leading the
nominal credit stall by quarters; Fed-cycle proxies leading the flow reversal.

---

**Cross-crisis pattern for the stress-test agent.** Real-money "crises" here are of two
types: deflator-driven (2008-H1, 2022) where the lead is the *price* shock, and
flow-driven (post-Lehman surge, 2011–12 boom, COVID surge) where fiscal/credit/flow
series lead. An indicator should be tested separately against each type; a single
"crisis lead" verdict across both is a category error.

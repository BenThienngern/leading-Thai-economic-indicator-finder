# External sector — capital flows, trade, USD/THB, Fed spillovers

Detail behind Branch A of the mechanism map. Focus: how external shocks reach the NFA
counterpart of M2, and where the standard story breaks.

## Flow anatomy

Thailand's NFA-relevant flows, ranked by speed of impact on depository-corporation NFA:

1. **Nonresident portfolio flows** (days–weeks). Bond flows dominate; foreign share of
   the local bond market rose from ~5% (2010) to ~11% (2012) during the QE surge
   [BIS Papers 73, 2013]. Foreign investors are "sizeable and at times subject to herd
   behaviour"; Thai long yields co-move with UST through flow and expectations channels
   [BIS Papers 113, 2020]. These flows hit M2 only to the extent they end up as THB
   deposits — a fully intervened-and-sterilized inflow can leave M2 unchanged while
   reserves and BOT paper both balloon.
2. **Current account** (months). Goods trade + services. Tourism receipts were 1.9trn
   THB = 11.5% of GDP with 39.8m arrivals in 2019 [Bangkok Post, 2020,
   https://www.bangkokpost.com/business/1842844]; COVID zeroed this for ~2 years —
   the single largest structural swing in Thailand's current account. Oil is the key
   import driver (net energy importer).
3. **FDI** (quarters; lumpy). Outward FDI deliberately encouraged since 2010 to create
   counterflows against appreciation pressure [BIS 73] — so FDI's *net* sign flips
   across regimes.

## Fed spillover — the two-channel decomposition

When pre-registering a "Fed → Thai M2" hypothesis, force the chain through one of:

- **Flow channel**: Fed hikes → UST yields up → nonresident bond outflows →
  (a) THB depreciation and/or (b) BOT sells USD → NFA down → M2 down. Horizon 0–3m to
  flows; the M2 print depends on the intervention/sterilization offset.
- **Expectations channel**: Thai long yields rise in sympathy without flows; affects
  credit conditions (Branch C), not NFA directly [BIS 113].

Regime conditions that mute the spillover: large reserve buffer (~$280bn Mar 2026),
current-account surplus periods, and domestic-story dominance (e.g. 2025–26: BOT cut to
1.00% while holding, decoupled from the Fed cycle) [BOT MPC 3/2026].

## Intervention & sterilization plumbing (what the data will show)

BOT buys USD → bank reserves up, NFA(BOT) up, THB liquidity up → BOT issues bills/bonds
(>60% of absorption), runs BRP, and sell-buy FX swaps until o/n rates sit at policy rate
[BIS 73]. Observable signatures in the catalog:

- Reserves + forward book up (fx_reserves families) with flat interbank rates ⇒
  intervention + full sterilization.
- BOT bond outstanding up (debt_securities families, `bot_balance_sheet` family) ⇒
  sterilization; check *holder* breakdown — nonbank/foreign take-up is the M2-relevant
  share (see mechanism-map anti-edge 1).
- The 30% URR episode (Dec 2006–Mar 2008) and the two-tier THB market are dated
  regime-condition markers for any pre-2010 sample [BIS 73; BIS 113].

## Valuation trap (repeat: the most common NFA misread)

NFA is reported in THB. A 5% THB depreciation mechanically inflates NFA-in-THB by ~5% of
the FX position with **zero** money creation. Any X→NFA→M2 rationale must state whether
the claimed movement is transaction- or valuation-driven, and the quant test should use
valuation-adjusted flows where the catalog offers them (BOP families are flow-based;
sectoral balance sheets are stock-based and valuation-contaminated).

## Publication lags (effective lead = statistical lead − publication lag)

BOP and trade: monthly with ~1-month lag (customs faster than BOP; verify per series).
International reserves: published **weekly** with a lag of days, not months (verify
exact schedule from BOT metadata) — the fastest external-branch series in the catalog
(`international reserves (weekly)` family) and therefore the best real-time proxy for
intervention. Tourism arrivals: monthly, ~1 month. Verify each series' lag from BOT
metadata before computing effective lead; do not assume.

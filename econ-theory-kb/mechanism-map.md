# Mechanism map — drivers of Thai broad money (M2)

Human-readable rendering of `mechanism-map.json` (the JSON is the source of truth; if
they disagree, trust the JSON). Edge notation: `X →(+) Y [confidence]`. Sign = effect of
a rise in X on Y. Most behavioral lags carry `to_verify_against_data: true` — treat them
as hypotheses for the quant stage, not facts.

## Layer 1 — The accounting spine (identities, not hypotheses)

Bank of Thailand compiles broad money under IMF MFSM2000 since 2006 [BOT Stat Horizon,
2006-Q4, see JSON `key_sources`]. Two identities anchor everything:

**Counterpart identity** (Depository Corporations Survey):
`M2 ≈ NFA + net claims on government + claims on other resident sectors − other items net`
Every M2 move is attributable, ex post, to one of these four counterparts. Any causal
story about an indicator X must say *which counterpart X moves through*.

**Component identity**: `M2 = M1 (currency + transferable deposits) + quasi-money
(savings/time/other deposits) + securities included in broad money`. Money issuers since
the 2006 redefinition include BOT, commercial banks, finance companies, SFI banks,
saving cooperatives, and money market mutual funds — a definitional break: pre-2006 M2
and post-2006 broad money are different series [BOT metadata EC_MB_004].

`Net claims on gov = gross claims − government deposits` — so a rise in the treasury
balance at BOT mechanically subtracts from M2's counterpart, before any behavior.

## Branch A — External / NFA

Chain: Fed policy & global risk → nonresident portfolio flows → BOT FX intervention →
NFA → M2, in parallel with current account → NFA.

- `fed_policy →(−) portfolio_flows_nr [high]`: US yield rises pull flows from Thai bonds;
  Thai long yields co-move with UST (flow + expectations channels) [BIS Papers 113, 2020].
  Lag 0–3m, verify.
- `global_risk →(−) portfolio_flows_nr [high]`: herd-like EM outflows in risk-off.
- `carry_differential →(+) portfolio_flows_nr [medium]`: portfolio rebalancing channel;
  note THB carry vs USD is often negative — expected FX gain, not yield, drives inflows.
- `portfolio_flows_nr →(+) bot_fx_intervention [high]`: leaning against the wind during
  surges [BIS Papers 73, 2013].
- `bot_fx_intervention →(+) nfa [high]`: BOT buys USD, pays THB into bank reserves.
  **But** `bot_fx_intervention →(+) bot_bond_issuance [high]`: excess THB is *fully
  sterilized* (BOT bills/bonds >60% of absorption instruments, plus bilateral repo and FX
  swaps) [BIS 73]. Net M2 effect of intervention therefore depends on who ends up holding
  the sterilization paper — see Branch D.
- `current_account →(+) nfa [high]`: net FX earnings sold into the banking system.
  Feeders: goods exports (+, global demand with 1–6m lag), goods imports (−, oil price
  pass-through — Thailand is a net energy importer), tourism receipts (+; 11.5% of GDP in
  2019, collapsed 2020–21) [Bangkok Post, 2020].
- **Valuation trap**: `usdthb →(+) nfa [medium]` is a THB revaluation of FX assets, not
  money creation. Strip valuation before reading NFA-driven M2 moves.

## Branch B — Fiscal / net claims on government

Chain: budget process → disbursement → government deposits at BOT → net claims on gov →
M2. This branch is fast and mechanical relative to the others.

- `disbursement →(−) gov_deposits_bot [high]` and `disbursement →(+)
  transferable_deposits [medium]`: government payments move balances from the treasury
  account at BOT into recipients' bank deposits — direct, near-1:1 M2 creation within
  0–1 months, *for spending out of BOT-held balances*.
- `budget_process →(+) disbursement [high]`: the fiscal year runs Oct–Sep; appropriation
  delays gate capex disbursement. Live example: the FY2024 budget passed only in April
  2024, freezing investment disbursement ~7 months and visibly draining liquidity from
  contractors [Bangkok Post, 2024].
- `gov_bond_issuance →(+) nca_gov [high]` for the bank-absorbed share;
  `gov_bond_issuance →(−) m2 [medium]` for the money-holder-absorbed share (deposits →
  treasury balance until re-spent). **Sign depends on buyer sector** — a pre-registered
  hypothesis on issuance must state the assumed absorption.

## Branch C — Credit / claims on private sector

Chain: rates, standards, balance-sheet health → bank lending → claims on private
sector → M2. `bank_lending →(+) claims_private [high]` is mechanical (loan origination
creates the matching deposit).

- `policy_rate →(+) retail_rates [high, 0–3m]`, then `retail_rates →(−) credit_demand
  [medium, 3–12m]`. The second link is currently **impaired**: with household debt ~87%
  of GDP, deleveraging households don't respond to cheaper credit [IMF Article IV 2025,
  Feb 2026; IMF Selected Issues 25/046].
- `household_debt →(−) credit_demand [high]`: debt-overhang regime since ~2023; the same
  edge ran *positive* during the 2009–15 leverage build-up — regime-dependent sign.
- `lending_standards →(−) bank_lending [high]`: supply-side rationing is the dominant
  constraint in the current high-NPL regime; fed by `npl_ratio (+)` and `household_debt
  (+)`, plus regulatory tightening (2017 credit-card/personal-loan rules, 2019 LTV)
  [BIS 113].
- `property_cycle →(+) bank_lending [medium]`: mortgages are the largest household
  segment; LTV settings modulate.
- `corp_bond_issuance →(−) bank_lending [high]`: disintermediation by large corporates;
  reverses in bond-market stress (2017 unrated defaults, 2020) — regime condition.
- `fidf_fee →(+) retail_rates [high]`: the 0.46% deposit levy is a funding cost; its 2020
  halving to 0.23% was passed through as ~40bp lending-rate cuts within days [Bangkok
  Post, Apr 2020] — a clean natural experiment recurring mid-2020s.

## Branch D — BOT operations (cuts across all branches)

- `policy_rate →(+) interbank_rates [high, same month]`: daily bilateral repo (the policy
  instrument is the 1-day BRP rate; 1.00% as of MPC 3/2026, 24 Jun 2026) plus standing
  facilities pin overnight rates [BOT OMO pages].
- Sterilization mechanics decide how external shocks reach M2:
  `bot_bond_issuance →(−) bank_reserves [high]` is an asset swap with **no direct M2
  effect** when banks buy the paper; `bot_bond_issuance →(−) m2 [medium]` operates only
  through the *nonbank-held* share (deposits → non-BM securities, appearing in OIN).
- `bot_fx_swap_book →(−) bank_reserves [high]`: sell-buy USD/THB swaps absorb THB while
  lending USD (~$23–24bn book, Jan 2013) [BIS 73].
- `reserve_requirement`: 1% of deposit base, fortnightly averaging, used for liquidity
  management — **not** an active policy lever in Thailand; don't read RR as a signal
  [BOT Reserve Requirement page].

## Anti-edges (documented fallacies — see JSON `anti_edges`)

1. Reserves → lending (money multiplier): wrong under rate targeting with full
   sterilization; lending is demand/standards/capital-constrained.
2. FX valuation → M2: NFA valuation moves are not deposit creation.
3. Government bond issuance is always M2-negative: sign hinges on buyer sector and the
   speed of re-spending.

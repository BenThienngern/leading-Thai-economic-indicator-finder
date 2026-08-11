# Fiscal channel — government deposits, treasury ops, disbursement cycle

Detail behind Branch B. This is the most *mechanical* branch: money moves when the
government pays, not when it budgets.

## The plumbing

Central government cash sits in the treasury balance at BOT. In the Depository
Corporations Survey, government deposits enter **negatively** in net claims on
government (`nca_gov = gross claims − gov deposits`), so:

- Disbursement (BOT account → contractor/civil-servant bank deposits): gov deposits ↓,
  M2 ↑, same or next month. Mechanical.
- Tax collection (bank deposits → BOT account): M2 ↓. Peak corporate tax months create
  predictable seasonal M2 drag — verify exact months against data; corporate income tax
  falls due roughly May and August (annual + half-year filings), `confidence: low,
  to_verify_against_data: true`.
- Bond/T-bill issuance: M2 effect depends on buyer (see mechanism-map anti-edge 3).
  Bank-absorbed issuance is M2-neutral at issue; money-holder-absorbed issuance drains
  deposits until re-spent.

## Calendar structure

Fiscal year: **1 Oct – 30 Sep** [Thailand's Budget in Brief FY2025, Budget Bureau].
Testable seasonal hypotheses (all `to_verify_against_data`):

1. Early-FY (Oct–Dec) current-spending disbursement bulge → M2 support in Q4/Q1.
2. Fiscal-year-end (Aug–Sep) use-it-or-lose-it capex rush → gov deposits drawdown →
   M2 bump with 0–1m lag.
3. Tax-due months → M2 drag.

## Regime conditions — when the calendar breaks

- **Budget delays**: FY2024 budget passed only April 2024 (coalition formation),
  freezing investment disbursement for ~7 months; the government then targeted 70% capex
  disbursement in the final 4–5 months [Bangkok Post 2023–24; Nation Thailand 2024,
  https://www.nationthailand.com/news/policy/40038835]. Effect: the *level* of gov
  deposits at BOT became a leading indicator of the release of pent-up liquidity —
  a regime where fiscal series lead M2 strongly and asymmetrically.
- **Stimulus programs**: digital-wallet-type transfer schemes are large, dated,
  lump-sum M2 injections when funded from treasury cash; treat program announcement vs.
  disbursement dates separately (announcement leads money by the implementation lag).
- **Off-budget SFI lending** (BAAC/GSB policy lending) blurs the fiscal/credit boundary:
  it shows up in claims on private sector, not nca_gov, though economically fiscal
  [IMF Article IV 2025, Feb 2026 — targeted fiscal support discussion].

## What the catalog offers (families)

`fiscal` theme: statement of sources and uses of cash (monthly — closest to
disbursement), government revenue/expense classifications, government domestic debt
outstanding by holder (buyer-sector split for the issuance sign), government and state
enterprise debt by instrument/maturity. Cross-check with `debt_securities` families
(holder breakdowns) and `sectoral_balance_sheets` (central bank sheet shows gov deposits
at BOT directly, monthly).

## Publication lags

Fiscal cash statements: monthly, lag ~1 month (verify per series). Debt outstanding:
monthly, ~1–2 months. The BOT balance-sheet route to gov deposits is usually the
fastest observable. Confidence on specific lags: low until checked against metadata.

# Credit channel — bank lending, deposit creation, demand drivers

Detail behind Branch C. Claims on private sector is the largest M2 counterpart; its
swings dominate trend M2, while NFA and fiscal dominate spikes.

## Mechanics

Loan origination creates the borrower's deposit (loans-create-deposits); net credit
growth ≈ contribution to M2 growth through the claims_private counterpart, before
leakages (repayment of FX debt, purchases of non-BM assets from nonresidents). Do NOT
argue reserves→lending (anti-edge 1): under rate targeting with full sterilization,
reserves never constrain Thai bank lending.

## The current regime: impaired transmission (cite this, it's load-bearing)

IMF 2025 Article IV (published Feb 2026): overall credit **contracting**, both demand
and supply subdued, elevated borrower risk; "impaired credit channel from elevated
household debt"; recommends orderly household deleveraging alongside monetary easing
[IMF Country Report 26/041,
https://www.imf.org/en/news/articles/2026/02/13/pr26048-thailand-imf-executive-board-concludes-2025-article-iv-consultation-with-thailand].
Household debt ≈ **87% of GDP through 2025** (16.35trn THB in Q1 2025), edging down via
repayment and lending contraction [BOT via Krungsri Research 2025; CEIC; IMF Selected
Issues 25/046 on deleveraging]. MPC 3/2026: retail lending contracting, SME lending
declining, even at a 1.00% policy rate [BOT MPC 3/2026, Jun 2026].

Consequences for indicator work:

- Rate cuts are weak leading indicators of credit/M2 in this regime; the same series
  may have led strongly pre-2015. Pre-register the regime split (~2023 boundary; test).
- Debt-relief program milestones (FIDF-funded "You Fight, We Help" family) are dated
  supply-side events — likely *spike* leads, not trend leads.

## Demand drivers (leads into credit demand, then lending, then M2)

- **Property cycle**: mortgages are the largest household segment. The catalog's
  property families (transfer/registration fees, land+building transaction values, RPPI)
  are near-real-time demand proxies; LTV changes (tightened 2019, relaxed COVID) are
  dated regime markers [BIS Papers 113, 2020].
- **Income/activity**: PCI, retail sales index, wage and employment families → consumer
  credit demand, lag quarters (verify).
- **Corporate substitution**: large corporates swap between bonds and bank loans;
  corp bond issuance leads bank corporate credit *negatively* in calm markets and
  *positively* in stress (2017 unrated defaults; 2020) [BIS 113]. Use debt_securities
  issuance families with a regime dummy.

## Supply drivers

- **Standards/risk**: NPL families (by sector, by bank group), loan-loss provisions in
  the peer-group P&L families, and the FSI family lead standards; standards lead
  origination by 0–2 quarters (verify — Thailand has no published SLOOS-equivalent in
  the catalog; standards must be proxied by outcomes: approval-sensitive segments like
  SME credit and new mortgage bookings).
- **Funding cost shocks**: FIDF fee changes (0.46→0.23→0.46→0.23) are clean, dated
  pass-through events: ~40bp prime-rate moves within days in Apr 2020 [Bangkok Post,
  2020]. Use as identification anchors, not recurring indicators.
- **SFI policy lending**: state banks (GSB, BAAC, GHB) expand counter-cyclically on
  government programs; commercial-bank-only credit series understate M2-relevant credit.
  Use the SFI sectoral balance sheet family alongside commercial bank credit families.

## Publication lags

Commercial bank/ODC balance sheets and credit aggregates: monthly, ~1–1.5 month lag
(verify per table). Provincial and ISIC credit breakdowns: quarterly, longer lags.
NPLs: quarterly. RPPI/property transactions: monthly, ~1 month. Sentiment (BSI): monthly
with a short publication lag (verify exact lag from BOT metadata) — likely the fastest
credit-adjacent series; test as an early proxy for demand.

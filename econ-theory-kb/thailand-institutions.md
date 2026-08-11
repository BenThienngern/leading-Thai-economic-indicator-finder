# Thailand — institutional facts for liquidity analysis

Thailand-specific facts only; the reader already knows generic central-banking theory.
Every claim cites a source; verify anything used quantitatively.

## Monetary policy framework

Flexible inflation targeting since May 2000, run by the 7-member Monetary Policy
Committee (MPC). Policy instrument: the **1-day bilateral repurchase rate**. As of MPC
3/2026 (24 Jun 2026) the rate is **1.00%**, held with a unanimous vote; the MPC called
the stance "accommodative" against weak growth, contracting retail lending, and
supply-driven inflation expected above target for the rest of 2026 [BOT MPC Decision
3/2026, 2026, https://www.bot.or.th/en/news-and-media/news/mpc/news-20260624-NVHKxr00.html].

Operations framework [BOT OMO pages, https://www.bot.or.th/en/our-roles/monetary-policy/monetary-operations/OMOs.html]:

- **Bilateral repo (BRP)**: daily morning operations (~9:30–9:45) with primary dealers;
  the workhorse for keeping o/n rates at policy rate. Bilateral PD system since 2007,
  replacing the old BOT-centered repo market [BIS Papers 113, 2020,
  https://www.bis.org/publ/bppdf/bispap113_v.pdf].
- **BOT bills/bonds**: main structural absorption instrument (>60% of absorption
  outstanding), issued at sub-3-year tenors by agreement with MOF, which issues longer
  tenors — one seamless sovereign curve [BIS 73; BIS 113]. Large-scale issuance began
  2008 to absorb reserve-accumulation liquidity.
- **FX swaps**: sell-buy USD/THB absorbs THB and lends USD to the market
  (~$23–24bn book in Jan 2013) [BIS Papers 73, 2013, https://www.bis.org/publ/bppdf/bispap73y.pdf].
- **Reserve requirement**: 1% of the deposit base, fortnightly averaging; a liquidity
  management tool, not a policy signal [BOT Reserve Requirement page,
  https://www.bot.or.th/en/our-roles/monetary-policy/monetary-operations/reserve-requirement.html].

## FX regime

Managed float since 2 July 1997. Intervention objective: curb short-term volatility and
misalignment, not defend a level; conducted anonymously via agent banks, spot and
forward, historically leaning against inflow surges (2009–13). Excess THB from USD
purchases is **fully sterilized** so money-market rates track the policy rate; the cost
is negative carry on the BOT balance sheet [BIS 73]. Capital-flow measures used
episodically: 30% URR on short-term inflows Dec 2006–Mar 2008 (effect short-lived);
post-2010 strategy flipped to liberalizing *outflows* [BIS 73]. A "measure to prevent
THB speculation" maintains a two-tier market limiting nonresident THB funding [BIS 113].
Gross reserves ≈ **$280bn (Mar 2026)** [Trading Economics/BOT,
https://tradingeconomics.com/thailand/foreign-exchange-reserves].

## Banking structure

Money issuers (post-2006 MFSM2000 definition): BOT, commercial banks (incl. foreign
branches), finance companies, **SFI banks** (GSB, BAAC, GHB etc. — state-owned,
sizeable deposit takers), saving cooperatives, and money market mutual funds [BOT Stat
Horizon 2006-Q4]. Implication: analyses using only commercial-bank data miss the SFI
share of deposit creation; the catalog's `Depository Specialized Financial Institutions
Sectoral Balance Sheet` family covers it.

Six D-SIB-scale banks dominate (KBank, BBL, KTB, SCB, BAY, TTB) [Bangkok Post, 2020,
https://www.bangkokpost.com/business/1896495/big-banks-cut-rates-by-40-basis-points].
Bank rates are quoted as MLR/MOR/MRR; THOR is the o/n reference rate.

## FIDF

The Financial Institutions Development Fund carries legacy 1997-crisis debt, serviced by
a levy of **0.46% of banks' deposit base**. Cut to **0.23% in Apr 2020–2022** (COVID),
passed through within days as ~40bp cuts in lending rates by the big six [Bangkok Post,
2020]; cut again to 0.23% for three years in the mid-2020s to fund household debt-relief
programs [Bangkok Post, https://www.bangkokpost.com/business/general/2905421/].
The FIDF fee is thus a *discrete, dated, exogenous* funding-cost shock — useful for
identification in the credit branch.

## Macroprudential timeline (credit-relevant)

2017: credit-card and uncollateralised personal-loan limits tightened + responsible
lending guidelines. 2019: mortgage LTV tightened against speculation (relaxed 2021–22
during COVID). [BIS 113]. Mid-2020s: BOT+MOF debt-restructuring programs ("You Fight, We
Help" family), SME liquidity support, Bankruptcy Act amendment plans [IMF Article IV
2025, Feb 2026, https://www.imf.org/en/news/articles/2026/02/13/pr26048-thailand-imf-executive-board-concludes-2025-article-iv-consultation-with-thailand].

## Fiscal institutions

Fiscal year runs **1 Oct–30 Sep** [Thailand's Budget in Brief FY2025, Budget Bureau].
Government cash is held at BOT (treasury balance); disbursement moves it into bank
deposits (see fiscal-channel.md). Budget must pass parliament before capex disbursement;
the FY2024 budget passed only in **April 2024**, a ~7-month freeze widely blamed for a
liquidity squeeze on contractors [Bangkok Post, 2024,
https://www.bangkokpost.com/business/general/2724214/budget-in-the-spotlight].

## Statistical publication facts (for effective-lead calculations)

Monetary aggregates: monthly, **~1-month lag**, released the last business day of the
following month [BOT metadata EC_MB_004]. Old M1/M2/M2a/M3 discontinued Jan 2006;
replaced by Narrow/Broad Money per MFSM2000 — splice with care [EC_MB_004]. The
Depository Corporations Survey (EC_MB_003) is the source table for aggregates and
counterparts.

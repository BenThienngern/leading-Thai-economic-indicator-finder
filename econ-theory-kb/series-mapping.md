# Series mapping — mechanism nodes → catalog series families

Family ids (F###) refer to `_work/series_families.json` (250 families built from the
30,368-series catalog). Map to *families*, not codes, unless a single series is the
canonical measure. The proposer picks concrete codes inside a family at extraction time.

## Target and components

| Node | Families | Notes |
|---|---|---|
| m2, m1, quasi_money_deposits, bm_securities | F199 monetary aggregates and components | Canonical Y source (MFDC00BM… codes); monthly, ~1m publication lag |
| currency | F200 currency in circulation | |
| nfa, nca_gov, claims_private, oin | F198 depository corporations survey; F197 other depository corporations survey | Counterpart decomposition of Y — identity, not candidates |
| bank_reserves, gov_deposits_bot | F067 central bank sectoral balance sheet; F164 monetary authority survey | Gov deposits & reserve balances sit on the BOT sheet |

## Branch A — external

| Node | Families |
|---|---|
| portfolio_flows_nr | F226 portfolio investment by country; F228 foreign portfolio investment position; F007 financial account |
| current_account | F006/F008 balance of payments |
| goods_exports / goods_imports | F133 exports by product group; F137/F138 imports by economic classification; F132 trade by country |
| tourism_receipts | F250 tourism indicators |
| usdthb | F111 exchange rates (Bangkok commercial banks); F112 spot rate and swap point; NEER/REER series (small family, exchange_rates pool) |
| bot_fx_intervention (proxy) | F157 international reserves; **F158 international reserves (weekly)** — fastest external series; forward-obligations series therein |
| fdi_flows | direct_investment theme families (aggregate rows only; avoid the 12.8k country×sector cells) |
| external boundary nodes | F163 external interest rates (Fed proxies); F114 external debt |

## Branch B — fiscal

| Node | Families |
|---|---|
| disbursement, budget_balance | F120 statement of sources and uses of cash (monthly — closest to disbursement); F118/F122/F127/F128 expense classifications |
| gov_deposits_bot | F067 central bank balance sheet (direct) |
| gov_bond_issuance | F119 gov domestic debt by holders (buyer-sector split!); F121/F125 debt by maturity/instrument; F124 savings bonds; F074 new issuances |
| treasury_cash_mgmt | F120 + F119 T-bill lines |

## Branch C — credit

| Node | Families |
|---|---|
| bank_lending / claims_private | F012 credits by business type; F013 total+SME credits; F021 loans to household; F014/F023 by debtor type; F241 SFI balance sheet (**include SFIs** — they are money issuers) |
| credit_demand proxies | F101 PCI; F100 retail sales; F102 wholesale; F246/F247 business sentiment (fast, ~2wk lag); F172/F173 labour/wages |
| lending_standards proxies | F015/F016/F022 NPL families; F048 financial soundness indicators; F036/F037 peer-group ratios & P&L (provisioning) |
| household_debt | F021 loans to household + F069/F068 personal loans/credit cards |
| property_cycle | F237 property indicators (transfer fees, transactions — near-real-time); F230 RPPI; F236 real estate loan report |
| corp_bond_issuance | F073/F077 new private issues by sector; F071 outstanding by holder |
| npl_ratio | F015 gross/net NPLs; F018 asset classification |

## Branch D — policy/BOT

| Node | Families |
|---|---|
| policy_rate, interbank_rates, retail_rates | F161 interest rates in financial market (330 series: policy, interbank, MLR/MRR, THOR); F162 interbank transactions |
| bot_bond_issuance | F072 debt securities sale/registration (BOT lines); F071 outstanding by holder (nonbank take-up = M2-relevant share); F074 new issuances |
| bot_fx_swap_book | F112 swap points; forward obligations in F157/F158 |
| carry_differential | F161 + F163 external rates |

## Cautions

- **Definitional overlap**: F029–F035 deposit families and F199 are components of Y —
  usable only under the overlap rule (reasoning-protocol fallacy #3).
- Theming quirks: F164 (monetary authority survey) and F165 (authorized capital
  changes) are mis-themed under interest_rates in the auto-clustering; F138 is the
  source catalog's own typo twin of F137. Treat family membership as advisory.
- Provincial/ISIC breakdown families (F010, F011 — 4k series) are for *drilling into*
  an accepted aggregate lead, not primary candidate scans.

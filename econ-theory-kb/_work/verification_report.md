# Verification report — adversarial pass (Phase 5)

Reviewer stance: hostile; every file re-read against sources; graph checked
programmatically. Note: this pass ran in the same session as the build (full-build run
requested by user), which weakens independence — a later fresh-session re-verification
is recommended and cheap.

## Programmatic checks (all pass)

- JSON schema: 52 edges, all with sign/channel/lag/regime/confidence/source/to_verify
  fields; 44 nodes; **no orphan nodes**; all source keys resolve to `meta.key_sources`.
- **Zero unsourced Thailand-specific claims at confidence medium+** in the map (single
  `low` edge usdthb→goods_exports has null source, permitted by rules).
- Mixed-sign paths to m2 exist from 7 nodes (policy_rate, fed_policy,
  portfolio_flows_nr, bot_fx_intervention, carry_differential, gov_bond_issuance,
  global_risk) — **all carry regime conditions** explaining when each sign holds
  (sterilization offset; buyer-sector dependence; flow vs credit channel horizons).
  These ambiguities are economically genuine, not errors.
- md/json sign consistency: no contradictions.
- Token budgets: all content files ≤ ~1.4k tokens; mechanism-map.json ~3.6k; SKILL.md
  ~0.5k. All within the ≤4–5k limit.

## Issues found and fixed during the pass

1. credit-channel.md claimed BSI publication lag "~2 weeks" without a source → softened
   to "short lag (verify from BOT metadata)".
2. external-sector.md claimed reserves lag "~1 week" without a source → softened to
   "days, not months (verify exact schedule)".
3. Phase 0 clustering initially misfiled ~600 trade series under `other` due to a
   regex-escaping bug → fixed and rerun; also reclassified gov-debt families to fiscal.
4. Source catalog's own typo (`mports…`) documented rather than silently merged
   (F137/F138 kept as twins, noted in series-mapping).

## Claims challenged and upheld (spot re-verification against sources)

- Full sterilization; BOT bills/bonds >60% of absorption; FX swap book $23–24bn
  (Jan 2013); URR late-2006–early-2008 — all per BIS Papers 73 text as fetched.
- BOT bond issuance at scale from 2008; BOT sub-3y / MOF long-tenor curve split;
  bilateral-repo PD system 2007; foreign bond-holding share 5%→11% (2010–12); 2017
  credit-card/personal-loan tightening; 2019 LTV — per BIS Papers 113 as fetched.
- RR = 1% of deposit base, fortnightly averaging, liquidity-management role — BOT
  Reserve Requirement page (via search snapshot).
- MFSM2000 redefinition of aggregates in 2006; money-issuer perimeter incl. SFI banks,
  saving co-ops, MMMFs; 1-month publication lag — BOT EC_MB_004 metadata + Stat
  Horizon 2006-Q4.
- Policy rate 1.00%, unanimous hold, impaired retail/SME lending — MPC 3/2026
  (24 Jun 2026).
- Household debt ≈87% of GDP through 2025 (16.35trn THB Q1 2025) — BOT via Krungsri
  Research / CEIC.
- FIDF 0.46%→0.23% (Apr 2020) with ~40bp prime-rate pass-through in days — Bangkok
  Post; second 0.23% episode mid-2020s — Bangkok Post 2905421. Exact current status of
  the fee: **not re-verified; treat as to-verify** before citing in a dated report.
- FY2024 budget passed ~April 2024 with capex freeze — Bangkok Post/Nation.

## Remaining weaknesses (accepted, documented)

- Corporate-tax due months (May/Aug) in fiscal-channel.md: confidence low, marked
  to_verify — verify against revenue seasonality in F120 before use.
- "Six D-SIB-scale banks" wording sidesteps official D-SIB list vintage; check BOT's
  current designation if the list matters.
- IMF Article IV 2025 figures cited from press release, not the full staff report PDF;
  numbers used (growth 2.1% in 2025, credit contraction) are direct quotes from the
  release.

## To-verify-with-data queue (23 edges — feed to extract.py + quant script)

Priority order for testing (impact × uncertainty):

1. gov_bond_issuance → m2 (−, buyer-sector split from F119/F071)
2. bot_bond_issuance → m2 (−, nonbank take-up share)
3. disbursement → transferable_deposits (+, F120 vs F199)
4. fed_policy → portfolio_flows_nr (−, 0–3m) and carry_differential → portfolio_flows_nr (+)
5. portfolio_flows_nr → nfa (+, intervention-absorption share; F158 weekly reserves)
6. retail_rates → credit_demand (−, 3–12m; regime split at ~2023)
7. household_debt → credit_demand (− current regime; + pre-2015 — sign-flip test)
8. property_cycle → bank_lending (+, sub-samples at 2019 LTV / COVID / 2023)
9. corp_bond_issuance → bank_lending (−, stress-regime flip)
10. current_account → nfa (+); usdthb → nfa valuation share (strip valuation)
11. oil_price → goods_imports; global_demand → goods_exports (lags)
12. usdthb → goods_exports (low confidence; may be near-zero)
13. Remaining transmission links (policy_rate→retail_rates, interbank→retail,
    npl→standards, credit_demand/standards→lending, budget_balance→gov_deposits,
    fdi→nfa, global_risk→flows)

## Verdict

KB is internally consistent, within budgets, and every medium+ Thailand-specific claim
is sourced. Main caveats: same-session verification (see header) and the three worked
exemplars in reasoning-protocol.md **await user review** — they set the pipeline's
quality bar.

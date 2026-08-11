---
name: econ-theory-kb
description: >
  Thai systemic-liquidity economic theory KB. Load when proposing, screening, or
  reviewing economic rationales for why an indicator X might lead Thai broad money /
  system liquidity (Y): candidate proposal with pre-registered hypotheses, analyst
  screening of quant scores against a mechanism, stress-testing across crises, or
  reviewer verification of causal claims, signs, and lags about Thai M2.
---

# econ-theory-kb router

## When to load what

| Task | Read |
|---|---|
| Propose candidates + pre-register hypothesis | mechanism-map.json + reasoning-protocol.md + series-mapping.md |
| Write/critique a causal rationale | mechanism-map.md + theory-selector.md + reasoning-protocol.md |
| Check a claimed sign or lag | mechanism-map.json (query, see below) |
| Institutional facts (BOT ops, FX regime, FIDF, fiscal calendar, publication lags) | thailand-institutions.md |
| External/NFA candidates (flows, Fed, trade, tourism) | external-sector.md |
| Fiscal candidates (deposits, disbursement, issuance) | fiscal-channel.md |
| Credit candidates (lending, property, household debt) | credit-channel.md |
| Map node → catalog series families | series-mapping.md |

## Reasoning protocol (summary — full version in reasoning-protocol.md)

1. Write the causal chain X → … → Y with mechanism-map node ids; name the counterpart
   (NFA / nca_gov / claims_private / OIN) it flows through.
2. Assign a lag per link (cite map lags or mark to_verify); effective lead =
   total statistical lead − publication lag of X.
3. Name the framework predicting each link (theory-selector.md).
4. Name the rival framework and the observable that discriminates.
5. State the strongest reason the lead could fail; run the six-item fallacy checklist
   (reverse causality, common cause, definitional overlap with Y, valuation artifact,
   data mining, publication-lag illusion).
6. Declare regime windows where the lead should hold vs fail (crisis list in project
   brief; regime conditions on each map edge).

## The mechanism map

`mechanism-map.json` is a causal graph: 44 nodes (target, components, drivers, boundary),
52 edges, each with sign, channel, typical_lag_months, regime_conditions, confidence,
source, and to_verify_against_data. Identity edges (`type: identity`) are accounting
(M2 ≈ NFA + net claims on gov + claims on private − OIN) and are never hypotheses.
Query it mechanically: filter edges by `from`/`to` to validate a proposed chain link;
any chain link absent from the graph must be flagged NEW-EDGE with a full schema entry.
`anti_edges` lists documented fallacies — reject rationales that use them.
`meta.key_sources` maps citation keys to URLs. Edges with `to_verify_against_data: true`
are the standing test queue for the quant stage.

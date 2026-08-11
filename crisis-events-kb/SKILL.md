---
name: crisis-events-kb
description: >
  Thai crisis registry, narratives, and Y-spike episode layer. Load when
  stress-testing leading-indicator candidates over crises or spike episodes,
  contextualizing quant results against crisis history (GFC, 2011 floods/deposit
  shift, COVID, 2022-23 inflation stall), classifying crisis vs spike leads, or
  checking how Thai liquidity behaved in a dated window.
---

# crisis-events-kb router

## Files

| Task | Read |
|---|---|
| Which crises exist, exact windows/phases (machine-readable) | crisis-registry.json |
| What happened in a crisis + which mechanism-map branches were active | crisis-narratives.md |
| Episode definition, linking rules, three cases, argument template, hit-rate check | episode-method.md |
| Detected Y episodes + crisis links (current Y = real broad money) | episodes/episodes-broad-money.json |
| Detection parameters (FROZEN — never modify at run time) | detect_config.json |
| Rerun detection on a new Y series | spike_detect.py + detect_config.json |

## 5-line protocol

1. Pull the candidate's pre-registered hypothesis (sign, horizon, regime) — the test
   is of THAT claim, not a new story.
2. For each linked episode, apply the argument template (episode-method.md); check X's
   path in the pre-episode window via extract.py.
3. Cross-check the claimed mechanism against the crisis narrative's active branches
   (crisis-narratives.md → econ-theory-kb node ids); inactive branch ⇒ fail regardless
   of correlation.
4. Compute the event-study hit count separately for deflator-driven vs flow-driven
   episodes; report counts, not percentages (n=5).
5. Verdict per candidate: crisis lead / spike lead / neither, with the strongest
   counter-example named.

Registry windows are user-authored context (real broad money basis); episodes are the
unit of analysis. Never edit detect_config.json.

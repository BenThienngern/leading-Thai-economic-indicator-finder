---
name: quant-interpretation-kb
description: >
  How to read and explain the quantitative scores from the X-leads-Y test battery
  (Thai liquidity leading-indicator pipeline). Load when interpreting quant results,
  applying the deterministic threshold gate, writing plain-language explanations of
  scores for reports, or judging whether scores support a pre-registered hypothesis.
---

# quant-interpretation-kb router

## Files

| Task | Read |
|---|---|
| Grade a score / apply the step-4 deterministic gate | thresholds.json (single source of truth — never restate its numbers) |
| Understand what a score means, its caveats, its plain-language template | scores-reference.md |
| Sanity-check a suspicious result / write the caveat section | pitfalls.md |
| Workflow order + which tests were deliberately eliminated | scores-reference.md (header + last section) |

## 5-line protocol

1. Grade each score against thresholds.json bands (strong/moderate/weak/fail); the
   deterministic gate and this judgment must BOTH agree to pass a candidate.
2. Check stability: rolling_stability share and bai_perron verdict; clustered or
   episode-driven passes ⇒ regime-conditional lead, cross-reference crisis-events-kb.
3. Check agreement with the pre-registered hypothesis (sign, horizon k, regime);
   a strong score at the WRONG lag/sign is a failed hypothesis, not a discovery.
4. Render each reported score through its template in scores-reference.md
   (plain language, non-technical reader).
5. State the strongest caveat from pitfalls.md; run the too-good-to-be-true
   definitional-overlap check before accepting exceptional scores.

Notes: multiple_testing is batch-level — apply after the candidate set is scored.
Publication lag is flagged, never a rejection reason. All threshold bands are
user-approved (sign-off record at bottom of thresholds.json, 2026-07-10).

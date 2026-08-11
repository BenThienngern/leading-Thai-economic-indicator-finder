# B1 discrepancy report — user regime sheet vs. checks

Inputs parsed programmatically (`_work/build_registry.py`): 14 periods, 4 crisis
episodes, 244 monthly rows (2006-01→2026-04).

## Integrity (all clean)
- No overlapping or gapped period windows; periods tile the full range contiguously.
- No duplicate/missing months in the monthly file; period and monthly category/episode
  labels agree everywhere.
- All 4 crises verified to exist against sources (Phase B2 citations).

## Flags for user awareness (no action taken)

1. **Units**: regimes are defined on **real** (CPI-deflated) broad money YoY. The
   pipeline brief defines Y = broad money (nominal unless stated). Registry preserves
   the user's real basis and says so in `_note`. If spike detection should run on
   nominal Y instead, say so at the B3 calibration step.
2. **Brief's stress list vs sheet**: the brief (§2 step 5) names 1997 AFC and 2013
   taper tantrum; the sheet omits both. AFC pre-dates the data start (2006-01). The
   taper episode (May–Sep 2013) sits inside the floods episode's recovery phase
   (2013-01→2015-12). **Candidates the sheet omits — listed only, adding is your
   call**: 1997 AFC (would need pre-2006 data), 2013 taper tantrum, 2014 coup
   (mentioned in your own rationale text but not a separate episode), 2015-16 China
   devaluation scare.
3. **floods_depositshift_2011 has no crisis_pre phase** — per your rationale ("money
   moved before the flood event"). Registry preserves this; the linking layer (B4)
   should expect a spike that *precedes* the flood trigger.
4. **Composite episode**: "Deposit-shift boom + Great Floods" bundles QE inflows, the
   Aug-2011 deposit-insurance cap cut, and the floods into one macro window. Kept as
   one registry entry (your structure); B2 narrative separates the three strands.
5. Two windows are back-to-back (gfc_2008 recovery ends 2010-09; floods boom starts
   2010-10): contiguous by design, not overlapping — fine.
6. Current baseline (2025-07→2026-04) labels the Apr-26 dip a single-month wiggle;
   detection calibration (B3) will show whether the default rule agrees.

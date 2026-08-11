# Verification report — KB3 (Phase B5) + KB2 close-out

Caveat: run in the same session as the build (user authorized proceeding); a fresh-
session re-check remains cheap insurance.

## Programmatic checks (all pass)

- **Reproducibility**: rerunning `spike_detect.py` with frozen `detect_config.json` on
  the user's monthly series reproduces the linking file's 5 episodes exactly
  (byte-identical episode blocks).
- **Schemas**: crisis-registry.json — 4 crises, all required fields present;
  episodes-broad-money.json — all entries carry episode/linked_crises/link_note/case;
  every linked crisis_id resolves; config echo matches frozen config.
- **User data preserved verbatim**: all crisis phase rows (start/end/category/
  rationale) match the user's regime_periods CSV exactly, set-equal.
- **thresholds.json**: 16 scores, 0 still `proposed`, sign-off record `approved`
  (user-delegated, 2026-07-10).
- **Budgets**: every file ≤ ~1.9k tokens (limit ~4–5k); SKILL.md files ≤ ~350.

## md/JSON consistency

- episode-method.md references detect_config.json without restating parameter values;
  narrative text matches registry windows; scores-reference.md restates no numeric
  bands (checked: only score *names* appear).
- Fixed during pass: KB2 SKILL.md said bands were "pending sign-off" — stale after
  user approval; updated.

## Decisions applied this session (user-directed)

1. Calibration approved → `detect_config.json` frozen (global_mad, k=2.0, min_sep=3,
   min_mag=2.0pp, min_len=2). The rolling-MAD rule remains available but non-default
   (under-detects after large swings — documented in episode-method.md).
2. Threshold band proposals approved wholesale (user delegated); provenance of
   user-provided vs builder-proposed numbers retained per score in `rationale`.
3. Deposit-insurance dating corrected in crisis-narratives.md (phase-down Aug 2011,
   50M THB cap effective 11 Aug 2012); registry phases left verbatim with a note.

## Link-case coverage (registry expectation vs data)

5/5 episodes are `crisis_spike`, 1:1 links, zero ambiguous annotations;
`noncrisis_spike` and `crises_without_episode` are empty **in this Y/sample** — the
build prompt's "all three cases present" is satisfiable only by the data; the taxonomy,
evidence rules, and null-case list are implemented and will populate under other Y
variants or extended samples. Flagged, not fabricated.

## Remaining watch items

- Monthly CPI peak "~8%" (2022) is the user's figure; annual averages verified
  (6.08% 2022, 1.23% 2023) — verify monthly peak against the CPI family when data
  flows.
- Registry `trigger`/`transmission_channels`/`how_thai_markets_moved` fields are
  narrative-level in crisis-narratives.md but left null in the JSON (single source of
  narrative truth; populate JSON only if a downstream agent needs machine-readable
  channels — say the word and they'll be filled from the narratives).
- 1997 AFC and 2013 taper remain outside the registry (user's call, discrepancy
  report §2).

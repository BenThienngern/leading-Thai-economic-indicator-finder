"""Stage 4 — Analyst / screening agent (Sonnet; Opus arbitration for borderline).

Reads the quant scores against thresholds.json bands and the pre-registered
hypothesis; writes the plain-language quant explanation (non-technical reader);
classifies a preliminary lead type; notes publication lag (flag only); scores the
candidate 0-100 with a one-paragraph justification and a keep-recommendation.

Survival semantics are COMPARATIVE and applied by the orchestrator across the set;
the analyst supplies the per-candidate quality score + keep-lean + borderline flag.
"""
from __future__ import annotations

import json
from typing import Optional

from ..config import RunConfig
from ..kb.loader import kb_bundle
from ..llm.adapter import llm_call
from ..llm.budget import BudgetTracker
from ..llm.jsonio import extract_obj

_SYSTEM = """You are the ANALYST/SCREENING agent in a Thai liquidity leading-indicator pipeline.
You read quantitative scores for one candidate X vs target Y and judge them against
quant-interpretation-kb (thresholds.json bands, scores-reference, pitfalls) AND the candidate's
pre-registered hypothesis (expected sign, lead horizon, regime).

The candidate is scored on a PROFILE OF LEAD MODES (global / inflection / spike / directional /
window), each with a verdict (pass | fail | insufficient_events) and metrics. The lead type is
already COMPUTED for you (lead_type_computed) — do not re-decide it. Your job is prose.

Hard rules:
- Structure the quantitative explanation around the mode(s) that PASSED — explain, in plain
  language, what each passing mode measured and what it shows (e.g. "Out of N major turning
  points in Y, X turned first in a of them, on average m months earlier"). Then honestly name
  the modes that FAILED or had insufficient events — this is the "when the lead does NOT hold".
- Write for a NON-TECHNICAL reader: every number follows "The [metric] of [value] measures ...,
  which shows that ...". Describe OBSERVED behaviour; do NOT mention the "pre-registered
  hypothesis", the expected sign, or the hypothesized horizon (refer to observed lead/lag months).
- If the profile is exploratory (nothing passed), say plainly that no mode met its threshold and
  describe the closest near-miss honestly.

Return ONLY JSON:
{
  "quality_score": <0-100 int>,
  "lead_type": "perfect" | "partial" | "spike" | "crisis" | "none",
  "economic_rationale": "<3-5 sentence PLAIN-LANGUAGE explanation of WHY X is expected to lead Y: the economic mechanism in words a non-technical reader understands. Explain the causal story (what moves first, what it does, why Y follows), NOT just a chain of terms. Do NOT use internal node-ids or jargon, and do NOT mention the pre-registered lead horizon or expected sign — write it as the report's final economic rationale.>",
  "quant_explanation": "<plain-language paragraph(s); every score in the 'measures.../shows...' form>",
  "assessment": "<one paragraph justifying the quality score against thresholds + hypothesis>",
  "when_it_does_not_hold": "<honest statement of regimes/periods where the lead fails>",
  "publication_lag_note": "<flag only; never a rejection reason>",
  "keep_recommendation": true,
  "borderline": false,
  "reasons": ["<short reason>"]
}
Set "borderline" true if the scores and rationale disagree, or it is a middling case. Output PURE
JSON only: no comments, no trailing commas, no prose outside the JSON object."""


def _compact_scores(score: dict) -> dict:
    summary = score.get("agent_summary", {}) or {}
    tests = summary.get("tests", {}) or {}
    compact_tests = {}
    for name, t in tests.items() if isinstance(tests, dict) else []:
        if not isinstance(t, dict):
            continue
        compact_tests[name] = {
            "scores": t.get("scores"),
            "threshold": t.get("threshold"),
            "pass_relative_to_threshold": t.get("pass_relative_to_threshold"),
        }
    return {
        "lead_type_computed": score.get("lead_type"),
        "modes_passed": score.get("modes_passed", []),
        "modes": score.get("modes", {}),      # per-mode verdict + metrics (primary evidence)
        "signal_profile": summary.get("signal_profile", {}),
        "flags": summary.get("flags", []),
        "event_study": score.get("event_study", {}),
        "quant_error": score.get("quant_error"),
    }


def analyze(cfg: RunConfig, candidate: dict, score: dict, budget: BudgetTracker,
            arbitrate: bool = False) -> dict:
    """Analyze one candidate. If arbitrate=True, run the Opus arbitration pass."""
    role = "arbitration" if arbitrate else "analyst"
    model = cfg.model_for(role)
    hyp = candidate.get("hypothesis", {})
    compact = _compact_scores(score)

    user = f"""CANDIDATE X: {candidate['series_code']}  (name: {score.get('x_code')})
TARGET Y: {cfg.y_name} ({cfg.y_code})

PRE-REGISTERED HYPOTHESIS: {json.dumps(hyp)}

PROPOSER RATIONALE: {candidate.get('rationale','')}

QUANT SCORES (compact; grade against thresholds.json):
{json.dumps(compact, indent=1, default=str)}

{"This is an ARBITRATION pass (borderline case): weigh the evidence decisively and give a final keep/drop." if arbitrate else ""}
Return the JSON object only."""

    sysblocks = [{"type": "text", "text": _SYSTEM},
                 {"type": "text", "text": "QUANT-INTERPRETATION-KB (routed):\n" + kb_bundle("analyst")}]
    res = llm_call(
        role=role, model=model, system=sysblocks,
        messages=[{"role": "user", "content": user}],
        max_tokens=8000,   # headroom for adaptive thinking + the detailed JSON
        effort="high" if arbitrate else "medium",
        thinking=True, budget=budget,
    )
    parsed = extract_obj(res.text)
    logs = [res.as_log()]
    # Adaptive thinking can occasionally consume the whole budget before emitting the
    # JSON (stop_reason max_tokens). Retry once with thinking OFF so all tokens go to
    # the JSON — a guaranteed-parseable fallback.
    if not parsed and res.stop_reason == "max_tokens" and budget and budget.can_call_llm():
        res = llm_call(
            role=role, model=model, system=sysblocks,
            messages=[{"role": "user", "content": user
                       + "\n\nRespond with the JSON object ONLY — no preamble, no reasoning."}],
            max_tokens=8000, effort="low", thinking=False, budget=budget,
        )
        parsed = extract_obj(res.text)
        logs.append(res.as_log())

    out = _normalize(parsed or {}, arbitrate)
    out["parse_ok"] = bool(parsed)   # False => the LLM output did not yield usable JSON
    out["llm"] = logs if len(logs) > 1 else logs[0]
    (cfg.run_dir / "analysis" / f"{candidate['series_code']}.json").write_text(
        json.dumps(out, indent=2, default=str))
    return out


def _normalize(parsed: dict, arbitrate: bool) -> dict:
    def num(v, d):
        try:
            return int(v)
        except (TypeError, ValueError):
            return d
    return {
        "quality_score": max(0, min(100, num(parsed.get("quality_score"), 0))),
        "lead_type": str(parsed.get("lead_type", "none")),
        "economic_rationale": str(parsed.get("economic_rationale", "")),
        "quant_explanation": str(parsed.get("quant_explanation", "")),
        "assessment": str(parsed.get("assessment", "")),
        "when_it_does_not_hold": str(parsed.get("when_it_does_not_hold", "")),
        "publication_lag_note": str(parsed.get("publication_lag_note", "")),
        "keep_recommendation": bool(parsed.get("keep_recommendation", False)),
        "borderline": bool(parsed.get("borderline", False)) and not arbitrate,
        "reasons": parsed.get("reasons", []) if isinstance(parsed.get("reasons"), list) else [],
        "arbitrated": arbitrate,
    }

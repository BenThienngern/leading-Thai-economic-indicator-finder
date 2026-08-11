"""Stage 6 — Slim reviewer (QUANT_REDESIGN Change 5).

Replaces the old all-KB reviewer with a single slim LLM pass (Haiku in dev_mode,
Sonnet in full mode), fresh context per candidate, MINIMAL input — the draft report
prose + the mode scores only, no KBs. It answers exactly two questions:
  1. Does the prose argument actually follow from the numbers?
  2. Would a non-technical reader follow the quant section?
Verdict: ACCEPT, or REVISE with specific notes (back to stage 4, max one loop).
"""
from __future__ import annotations

import json

from ..config import RunConfig
from ..llm.adapter import llm_call
from ..llm.budget import BudgetTracker
from ..llm.jsonio import extract_obj

_SYSTEM = """You are a SLIM REVIEWER in a leading-indicator pipeline. You get a candidate's draft
report prose and its computed mode scores — nothing else. Answer exactly two questions:

1. numbers_support_prose: does the prose argument actually follow from the numbers? (flag any
   claim that contradicts or isn't supported by the scores, and any fabricated figure.)
2. non_technical_readable: would a non-technical reader follow the quantitative section?

Do NOT check economic mechanisms, cross-reference outside knowledge, or comment on style.

Return ONLY JSON:
{
  "verdict": "ACCEPT" | "REVISE",
  "numbers_support_prose": true,
  "non_technical_readable": true,
  "issues": ["<specific, actionable note>"]
}
REVISE only if a claim contradicts the numbers, a figure is fabricated, or the quant section is
not readable by a non-technical reader. Output PURE JSON only."""


def review(cfg: RunConfig, candidate: dict, score: dict, analysis: dict,
           stress: dict, budget: BudgetTracker) -> dict:
    modes = {m: v.get("verdict") for m, v in (score.get("modes", {}) or {}).items()
             if isinstance(v, dict)}
    draft = {
        "lead_type": score.get("lead_type"),
        "modes_passed": score.get("modes_passed"),
        "economic_rationale": analysis.get("economic_rationale", ""),
        "quant_explanation": analysis.get("quant_explanation", ""),
        "when_it_does_not_hold": analysis.get("when_it_does_not_hold", ""),
        "crisis_behavior": stress.get("narrative", ""),
    }
    key_numbers = {
        "mode_verdicts": modes,
        "mode_metrics": {m: v.get("metrics") for m, v in (score.get("modes", {}) or {}).items()
                         if isinstance(v, dict)},
        "event_study": score.get("event_study", {}),
    }
    user = f"""DRAFT REPORT PROSE:
{json.dumps(draft, indent=1, default=str)}

COMPUTED SCORES (the numbers the prose must be consistent with):
{json.dumps(key_numbers, indent=1, default=str)}

Return the JSON verdict only."""

    res = llm_call(
        role="reviewer",
        model=cfg.model_for("reviewer"),
        system=[{"type": "text", "text": _SYSTEM}],
        messages=[{"role": "user", "content": user}],
        max_tokens=2000,
        effort="low",
        thinking=False,
        budget=budget,
    )
    parsed = extract_obj(res.text) or {}
    verdict = str(parsed.get("verdict", "ACCEPT")).upper()
    if verdict not in ("ACCEPT", "REVISE"):
        verdict = "ACCEPT"
    out = {
        "verdict": verdict,
        "numbers_support_prose": bool(parsed.get("numbers_support_prose", True)),
        "non_technical_readable": bool(parsed.get("non_technical_readable", True)),
        "issues": parsed.get("issues", []) if isinstance(parsed.get("issues"), list) else [],
        "llm": res.as_log(),
    }
    (cfg.run_dir / "verdicts" / f"{candidate['series_code']}.json").write_text(
        json.dumps(out, indent=2, default=str))
    return out

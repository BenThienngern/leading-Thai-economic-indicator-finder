"""Stage 5 — Stress-test agent (Sonnet; spec §3).

Narrates episode behavior for a surviving candidate: for each episode where X led,
place it in its linked-crisis context; be explicit about episodes where the lead
failed. The three cases (crisis spike / non-crisis spike / crisis without spike)
are all reportable. Unit of analysis is the episode (crisis-events-kb).
"""
from __future__ import annotations

import json

from ..config import RunConfig
from ..kb.loader import kb_bundle
from ..llm.adapter import llm_call
from ..llm.budget import BudgetTracker
from ..llm.jsonio import extract_obj

_SYSTEM = """You are the STRESS-TEST agent in a Thai liquidity leading-indicator pipeline.
The unit of analysis is a detected spike EPISODE in Y (not a fixed crisis window). You receive
the candidate's pre-registered hypothesis and its per-episode event-study results, and you have
crisis-events-kb (registry, narratives, episode-method).

For each episode: apply the argument template "during episode E under crisis C, X moved [sign]
~[k] months before episode start". Cross-check the claimed mechanism against the crisis
narrative's active branches; be explicit about episodes where the lead FAILED. Report counts,
not just percentages (n is small). All three cases are informative: crisis spike, non-crisis
spike, crisis without spike (null case — disciplines the narrative).

Return ONLY JSON:
{
  "narrative": "<prose: episode-by-episode, crisis-contextualized, honest about failures>",
  "per_episode": [
    {"episode_start": "...", "crisis": "...", "led": true|false, "note": "..."}
  ],
  "verdict": "crisis lead" | "spike lead" | "neither",
  "strongest_counterexample": "<the episode/period that most undercuts the lead claim>"
}
Output PURE JSON only: no comments, no trailing commas, no prose outside the JSON object."""


def stress(cfg: RunConfig, candidate: dict, score: dict, episodes: dict,
           budget: BudgetTracker) -> dict:
    es = score.get("event_study", {})
    user = f"""CANDIDATE X: {candidate['series_code']}
TARGET Y: {cfg.y_name} ({cfg.y_code})
PRE-REGISTERED HYPOTHESIS: {json.dumps(candidate.get('hypothesis', {}))}

EPISODE EVENT-STUDY RESULTS:
{json.dumps(es, indent=1, default=str)}

DETECTED EPISODES (with crisis links):
{json.dumps(episodes.get('episodes', []), indent=1, default=str)}
Crises without a spike: {episodes.get('crises_without_spike')}

Return the JSON object only."""

    res = llm_call(
        role="stress",
        model=cfg.model_for("stress"),
        system=[{"type": "text", "text": _SYSTEM},
                {"type": "text", "text": "CRISIS-EVENTS-KB (routed):\n" + kb_bundle("stress")}],
        messages=[{"role": "user", "content": user}],
        max_tokens=6000,   # headroom for thinking + narrative JSON
        effort="medium",
        thinking=True,
        budget=budget,
    )
    parsed = extract_obj(res.text) or {}
    out = {
        "narrative": str(parsed.get("narrative", "")),
        "per_episode": parsed.get("per_episode", []) if isinstance(parsed.get("per_episode"), list) else [],
        "verdict": str(parsed.get("verdict", "neither")),
        "strongest_counterexample": str(parsed.get("strongest_counterexample", "")),
        "llm": res.as_log(),
    }
    (cfg.run_dir / "stress" / f"{candidate['series_code']}.json").write_text(
        json.dumps(out, indent=2, default=str))
    return out

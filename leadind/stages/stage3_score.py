"""Stage 3 — Quant scoring (no LLM; spec §3).

Runs pipeline.run_pair per X-Y pair over the run timeframe (the single source of
quantitative truth) and adds the deterministic episode event-study. Writes
run/<id>/scores/<x_code>.json.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from ..config import ALL_SERIES_CSV, SERIES_META_CSV, RunConfig
from .event_study import episode_event_study


def _run_pipeline(cfg: RunConfig, x_code: str, out_dir: Path) -> dict:
    import pipeline  # project-root module (single source of quantitative truth)
    from ..mpl_safe import MPL_LOCK
    # pipeline.run_pair draws plots with pyplot (global state); serialize across
    # worker threads so concurrent scoring can't corrupt matplotlib and segfault.
    with MPL_LOCK:
        result = pipeline.run_pair(
            str(ALL_SERIES_CSV),
            str(SERIES_META_CSV),
            x_code,
            cfg.y_code,
            out_dir=str(out_dir),
            start_date=cfg.start,
            end_date=cfg.end,
            as_of=cfg.as_of,
        )
    # run_pair returns paths; load the machine-readable agent_summary.json
    summary_path = result.get("agent_summary")
    summary = json.loads(Path(summary_path).read_text()) if summary_path else {}
    return {"paths": result, "agent_summary": summary}


def score_candidate(cfg: RunConfig, candidate: dict, episodes: list[dict]) -> dict:
    """Score one candidate. `candidate` carries the pre-registered hypothesis.

    Expected hypothesis fields (Stage 1): expected_sign (+1/-1), lead_months (int).
    """
    x_code = candidate["series_code"]
    hyp = candidate.get("hypothesis", {})
    expected_sign = int(hyp.get("expected_sign", 1))
    lead_months = int(hyp.get("lead_months", 6))

    pair_dir = cfg.run_dir / "scores" / f"{x_code}_pipeline"
    pair_dir.mkdir(parents=True, exist_ok=True)

    quant_error = None
    try:
        pipe = _run_pipeline(cfg, x_code, pair_dir)
    except Exception as e:  # graceful: record and continue
        pipe = {"paths": {}, "agent_summary": {}}
        quant_error = f"{type(e).__name__}: {e}"

    es = episode_event_study(x_code, episodes, expected_sign, lead_months)

    # QUANT_REDESIGN Change 1: score the pair on the five lead modes.
    from ..lead_modes import compute_modes, lead_type_from_modes, passed_modes
    modes = compute_modes(cfg, x_code, hyp, episodes, pipe["agent_summary"])

    out = {
        "x_code": x_code,
        "y_code": cfg.y_code,
        "timeframe": [cfg.start, cfg.end],
        "preregistered": {"sign": "-" if expected_sign < 0 else "+",
                          "horizon_months": lead_months, "regime": hyp.get("regime", "normal")},
        "hypothesis": hyp,
        "quant_error": quant_error,
        "pipeline_paths": pipe["paths"],
        "agent_summary": pipe["agent_summary"],
        "event_study": es,
        "modes": modes,
        "modes_passed": passed_modes(modes),
        "lead_type": lead_type_from_modes(modes),
    }
    (cfg.run_dir / "scores" / f"{x_code}.json").write_text(json.dumps(out, indent=2, default=str))
    return out

"""Stage 7 — Report compiler (deterministic; spec §3, §5, §7).

Assembles accepted candidates' JSON (scores + analysis + stress + verdict) into
the PDF report and writes reports/<y_id>/<x_code>/{<feature-slug>_report.pdf,
meta.json, artifacts.json}. Prose comes from the LLM stages; when those are absent (the
non-LLM build/test path) it falls back to numbers-grounded placeholder prose so
the layout and charts can be verified early.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ..config import RunConfig
from .. import data_io
from ..report import charts as chartmod
from ..report import render


def _sig(summary: dict) -> dict:
    return (summary or {}).get("signal_profile", {}) or {}


def _lead_type(event_study: dict, sig: dict) -> str:
    hr = (event_study or {}).get("hit_rate")
    crisis_hits = any(r.get("hit") and r.get("linked_crises")
                      for r in (event_study or {}).get("results", []))
    if crisis_hits:
        return "crisis lead"
    if hr is not None and hr >= 0.5 and (event_study or {}).get("n_evaluable"):
        return "spike lead"
    if sig.get("lead_direction") == "X_leads_Y":
        return "partial lead"
    return "weak / inconclusive"


def _publication_section(sig: dict, stage2: dict, cfg: RunConfig) -> str:
    lag_m = (stage2 or {}).get("publication_lag_months")
    if lag_m is None and sig.get("publication_gap_days") is not None:
        lag_m = round(sig["publication_gap_days"] / 30.44, 1)
    stat_lead = sig.get("approx_lead_time_human") or sig.get("lead_length_k_star")
    lead_periods = sig.get("approx_lead_time_periods")
    parts = []
    if lag_m is not None:
        parts.append(f"This series is published with roughly {lag_m} months of delay "
                     f"(last observation {stage2.get('last_obs','?')}, relative to {cfg.as_of}).")
    if lead_periods is not None and lag_m is not None:
        eff = round(lead_periods - lag_m, 1)
        if eff > 0:
            parts.append(f"Its statistical lead of about {lead_periods} months therefore gives "
                         f"roughly {eff} months of effective early warning.")
        else:
            parts.append(f"Its statistical lead of about {lead_periods} months is shorter than the "
                         f"publication delay, so the effective early warning is about {eff} months "
                         f"(≤ 0). This is reported honestly; the statistical lead, if real, still stands.")
    elif stat_lead:
        parts.append(f"Statistical lead estimate: {stat_lead}.")
    parts.append("Publication lag is informational only and is never a reason to reject the indicator.")
    return " ".join(parts)


def _lead_classification(analysis: dict, sig: dict, es: dict) -> str:
    """Report §3 — classify the lead using OBSERVED evidence (not the pre-registered
    hypothesis, which the reader doesn't need)."""
    lt = analysis.get("lead_type") or _lead_type(es, sig)
    parts = [f"Lead type: {lt}."]
    human = sig.get("approx_lead_time_human")
    k = sig.get("lead_length_k_star")
    if human:
        parts.append(f"Observed lead time: {human}.")
    elif isinstance(k, (int, float)) and k < 0:
        parts.append(f"Observed lead: X leads Y by about {abs(int(k))} months (cross-correlation peak).")
    hr = (es or {}).get("hit_rate")
    if hr is not None and (es or {}).get("n_evaluable"):
        parts.append(f"Across detected spike episodes, X moved ahead of Y in {es.get('n_hits')} "
                     f"of {es.get('n_evaluable')} cases.")
    wdnh = analysis.get("when_it_does_not_hold")
    if wdnh:
        parts.append(f"When it does not hold: {wdnh}")
    return " ".join(parts)


def _placeholder_prose(x_name, y_name, sig, event_study, hyp) -> dict:
    rho = sig.get("peak_ccf_rho")
    k = sig.get("lead_length_k_star")
    hr = (event_study or {}).get("hit_rate")
    return {
        "rationale": (f"{x_name} is proposed as a leading indicator of {y_name}. "
                      f"A plain-language economic rationale for this candidate was not available "
                      f"at compile time."),
        "quant": (f"[Draft] The pre-whitened cross-correlation peak of "
                  f"{rho:.2f} at lag k*={k} measures how strongly X's past moves line up with Y's "
                  f"later moves. A reader can read this as: when X moved, Y tended to move about "
                  f"{abs(k) if isinstance(k,(int,float)) else '?'} months later. The analyst stage "
                  f"rewrites every score in this plain-language form."
                  if isinstance(rho, (int, float)) else
                  "[Draft] Plain-language quant explanation is written by the analyst stage."),
        "crisis_behavior": (f"[Draft] Episode event-study hit-rate: {hr} "
                            f"({(event_study or {}).get('n_hits')}/"
                            f"{(event_study or {}).get('n_evaluable')} evaluable episodes). "
                            f"The stress-test stage narrates each episode in its crisis context."),
    }


def _lead_classification_modes(lead_type: str, modes: dict, analysis: dict) -> str:
    """Report §3 — classification driven by the computed mode profile (Change 4)."""
    parts = [f"Lead type: {lead_type}."]
    passed = [m for m, v in modes.items() if isinstance(v, dict) and v.get("verdict") == "pass"]
    if passed:
        parts.append("Passed lead mode(s): " + ", ".join(passed) + ".")
        for m in passed:
            mt = (modes[m].get("metrics", {}) or {})
            if m == "inflection" and mt.get("recall") is not None:
                parts.append(f"Around turning points, X anticipated {mt['recall']:.0%} of Y's major "
                             f"turns (false-signal rate {mt.get('false_signal_rate')}, median lead "
                             f"{mt.get('median_lead_months')} months).")
            elif m == "spike" and mt.get("hit_rate") is not None:
                parts.append(f"Around spikes, X moved first in {mt.get('n_hits')} of "
                             f"{mt.get('n_evaluable')} episodes (false-alarm {mt.get('false_alarm_rate')}).")
            elif m == "directional" and mt.get("uplift") is not None:
                parts.append(f"Directionally, X called Y's next move {mt.get('accuracy')} of the time "
                             f"vs a {mt.get('baseline')} persistence baseline (uplift {mt['uplift']}, n={mt.get('n')}).")
            elif m == "window" and mt.get("window_start"):
                parts.append(f"Over a sustained window {mt['window_start']}–{mt['window_end']} "
                             f"({mt.get('window_months')} months) the lead correlation held at "
                             f"{mt.get('mean_corr_inside')} (vs {mt.get('mean_corr_outside')} outside).")
            elif m == "global":
                parts.append("Globally, X leads across the full sample (near-universal lead).")
    else:
        parts.append("No lead mode met its threshold — this is exploratory, weak evidence.")
    wdnh = analysis.get("when_it_does_not_hold")
    if wdnh:
        parts.append(f"When it does not hold: {wdnh}")
    return " ".join(parts)


def _mode_key_numbers(modes: dict, es: dict) -> list:
    rows = [(f"{m} mode", (v.get('verdict') if isinstance(v, dict) else '?'))
            for m, v in modes.items()]
    if (es or {}).get("hit_rate") is not None:
        rows.append(("Episode event-study hit-rate",
                     f"{es['hit_rate']} ({es.get('n_hits')}/{es.get('n_evaluable')})"))
    return rows


def compile_report(cfg: RunConfig, score: dict, episodes: list[dict],
                   analysis: Optional[dict] = None, stress: Optional[dict] = None,
                   stage2: Optional[dict] = None, cached: bool = False,
                   candidate: Optional[dict] = None, exploratory: bool = False) -> dict:
    x_code = score["x_code"]
    x_name = data_io.series_name(x_code)
    y_name = data_io.series_name(cfg.y_code)
    summary = score.get("agent_summary", {})
    sig = _sig(summary)
    es = score.get("event_study", {})
    hyp = score.get("hypothesis", {})
    modes = score.get("modes", {}) or {}
    lead_type = score.get("lead_type") or _lead_type(es, sig)   # deterministic (Change 4)
    stage2 = stage2 or {}
    analysis = analysis or {}
    candidate = candidate or {}

    out_dir = cfg.reports_dir / x_code
    out_dir.mkdir(parents=True, exist_ok=True)

    # charts (real, deterministic) — highlight window chosen from the passed mode's best evidence
    overlay_png = out_dir / "overlay.png"
    highlight_png = out_dir / "highlight.png"
    chartmod.full_overlay_chart(cfg, x_code, episodes, overlay_png)
    _, hl_caption = chartmod.lead_highlight_chart(cfg, x_code, episodes, es, highlight_png,
                                                  modes=modes)

    dummy = not analysis and not stress
    ph = _placeholder_prose(x_name, y_name, sig, es, hyp)
    sections = {
        "rationale": (analysis.get("economic_rationale")
                      or candidate.get("rationale")
                      or ph["rationale"]),
        "quant": analysis.get("quant_explanation") or ph["quant"],
        "lead_classification": _lead_classification_modes(lead_type, modes, analysis),
        "crisis_behavior": (stress or {}).get("narrative") or ph["crisis_behavior"],
        "publication_lag": _publication_section(sig, stage2, cfg),
    }

    key_numbers = _mode_key_numbers(modes, es)
    model = {
        "meta": {
            "x_code": x_code, "x_name": x_name,
            "y_code": cfg.y_code, "y_name": y_name,
            "timeframe": f"{cfg.start} → {cfg.end}",
            "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "config_hash": cfg.config_hash(),
            "lead_type": lead_type,
            "exploratory": exploratory,
            "cached": cached,
            "dummy_prose": dummy,
        },
        "sections": sections,
        "key_numbers": key_numbers,
        "charts": {
            "overlay": str(overlay_png), "highlight": str(highlight_png),
            "highlight_caption": hl_caption,
        },
    }

    # Per-feature filename (never a generic report.pdf): <feature-slug>_report.pdf
    stem = f"{data_io.feature_slug(x_name or x_code)}_report"
    render_out = render.render_pdf(model, out_dir, stem=stem)

    meta = {
        "x_code": x_code, "x_name": x_name, "y_id": cfg.y_id, "y_code": cfg.y_code,
        "config_hash": cfg.config_hash(),
        "timeframe": {"start": cfg.start, "end": cfg.end},
        "generated": model["meta"]["generated"],
        "lead_type": model["meta"]["lead_type"],
        "exploratory": exploratory,
        "modes_passed": score.get("modes_passed", []),
        "cached": cached, "draft_prose": dummy,
        "render": render_out,
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    (out_dir / "artifacts.json").write_text(json.dumps({
        "score": score.get("pipeline_paths", {}),
        "event_study": es,
        "charts": {"overlay": str(overlay_png), "highlight": str(highlight_png)},
    }, indent=2, default=str))

    return {"out_dir": str(out_dir), "meta": meta, "render": render_out}


def _key_numbers(sig: dict, es: dict) -> list:
    rows = []
    if sig.get("peak_ccf_rho") is not None:
        rows.append(("Peak cross-correlation (|ρ|)", f"{sig['peak_ccf_rho']:.3f}"))
    if sig.get("lead_length_k_star") is not None:
        rows.append(("Lead length k* (months, negative ⇒ X leads)", sig["lead_length_k_star"]))
    if sig.get("approx_lead_time_human"):
        rows.append(("Approx. lead time", sig["approx_lead_time_human"]))
    if sig.get("oos_improvement_ratio") is not None:
        rows.append(("Out-of-sample RMSFE ratio vs AR baseline", f"{sig['oos_improvement_ratio']:.3f}"))
    if sig.get("directional_hit_rate") is not None:
        rows.append(("Directional hit-rate (Pesaran–Timmermann)", f"{sig['directional_hit_rate']:.2f}"))
    if es.get("hit_rate") is not None:
        rows.append(("Episode event-study hit-rate", f"{es['hit_rate']} ({es.get('n_hits')}/{es.get('n_evaluable')})"))
    if sig.get("publication_gap_days") is not None:
        rows.append(("Publication gap (days)", sig["publication_gap_days"]))
    return rows

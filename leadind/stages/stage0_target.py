"""Stage 0 — Target setup (spec §3).

Load Y over the run timeframe, run the FROZEN spike detector on it, and build the
per-run episode list linked to crises by month-window overlap. If Y is not the
default calibrated broad-money series, tag recalibration_recommended=true.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ..config import (CRISIS_KB, DEFAULT_Y_CODE, RunConfig)
from ..data_io import load_series_window, to_monthly, series_name
from ..spike_detect_bridge import load_spike_detect, frozen_config


def _y_yoy_monthly(cfg: RunConfig) -> pd.DataFrame:
    """Return a RangeIndex-ed frame with month strings + YoY% values for Y.

    If Y is already a YoY% series (default), use it directly; otherwise compute
    YoY via the detector's own yoy_from_level. Months are 'YYYY-MM' to match the
    crisis-events-kb episode convention.
    """
    mod = load_spike_detect()
    raw = load_series_window(cfg.y_code, cfg.start, cfg.end)
    monthly = to_monthly(raw, how="mean")           # collapse any daily rows
    if cfg.y_is_yoy:
        yoy = monthly
    else:
        yoy = mod.yoy_from_level(monthly).dropna()
    df = pd.DataFrame({
        "month": [d.strftime("%Y-%m") for d in yoy.index],
        "yoy": yoy.values.astype(float),
    }).reset_index(drop=True)
    return df


def _load_crises() -> list[dict]:
    reg = json.loads((CRISIS_KB / "crisis-registry.json").read_text())
    return reg.get("crises", [])


def _overlaps(ep_start: str, ep_end: str, win_start: str, win_end: str) -> bool:
    """Month-string range overlap ('YYYY-MM')."""
    return not (ep_end < win_start or ep_start > win_end)


def _link_episode(ep: dict, crises: list[dict]) -> tuple[list[str], str]:
    linked = []
    for c in crises:
        w = c.get("macro_window") or {}
        ws, we = w.get("start"), w.get("end")
        if ws and we and _overlaps(ep["start"], ep["end"], ws, we):
            linked.append(c["crisis_id"])
    case = "crisis_spike" if linked else "non_crisis_spike"
    return linked, case


def run_stage0(cfg: RunConfig) -> dict:
    """Produce the run's episode artifact. Writes run/<id>/episodes.json."""
    mod = load_spike_detect()
    fcfg = frozen_config()

    df = _y_yoy_monthly(cfg)
    dates, yoy = df["month"], df["yoy"]
    rule = mod.RULES[fcfg["rule"]]
    dev, mask = rule(yoy, fcfg)
    raw_eps = mod.episodes_from_mask(dates, yoy, dev, mask, fcfg)

    crises = _load_crises()
    episodes = []
    for ep in raw_eps:
        linked, case = _link_episode(ep, crises)
        episodes.append({"episode": ep, "linked_crises": linked, "link_note": "", "case": case})

    linked_ids = {cid for e in episodes for cid in e["linked_crises"]}
    crises_without_spike = [c["crisis_id"] for c in crises if c["crisis_id"] not in linked_ids]

    out = {
        "y_code": cfg.y_code,
        "y_name": series_name(cfg.y_code),
        "timeframe": {"start": cfg.start, "end": cfg.end},
        "detection": {k: v for k, v in fcfg.items() if not k.startswith("_")},
        "detection_config_source": fcfg.get("_config_source"),
        "n_months": int(len(df)),
        "recalibration_recommended": cfg.y_code != DEFAULT_Y_CODE,
        "episodes": episodes,
        "crises_without_spike": crises_without_spike,
    }

    ep_path = cfg.run_dir / "episodes.json"
    ep_path.parent.mkdir(parents=True, exist_ok=True)
    ep_path.write_text(json.dumps(out, indent=2))
    return out

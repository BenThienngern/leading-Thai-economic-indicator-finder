#!/usr/bin/env python3
"""Y-agnostic spike/episode detector for the Thai liquidity pipeline (KB3, Phase B3).

Input : CSV or JSON with a date column and either a level column (YoY computed here)
        or a precomputed YoY% column.
Rule  : deviation of YoY from its trailing rolling median beyond k * MAD
        (MAD over the same trailing window, scaled 1.4826). Swappable: implement
        another `detect_fn(yoy, cfg) -> bool mask` and pass via --rule.
Output: JSON {config, episodes: [{start, peak, end, direction, magnitude,
        yoy_path_summary}]}. Magnitude = peak |deviation| in percentage points.

Config precedence: detect_config.json (frozen, if present) > CLI flags > defaults.
Frozen config is NOT to be changed by run-time agents (Phase B3 calibration rule).
"""
import argparse, json, sys
import pandas as pd
import numpy as np

DEFAULTS = {"window": 24, "k": 2.0, "min_separation": 3, "min_magnitude": 2.0,
            "min_length": 2, "rule": "global_mad"}

def yoy_from_level(s): return s.pct_change(12) * 100.0

def rule_rolling_mad(yoy, cfg):
    """Deviation from trailing rolling median beyond k * rolling MAD (adaptive band)."""
    med = yoy.rolling(cfg["window"], min_periods=cfg["window"] // 2).median()
    mad = (yoy - med).abs().rolling(cfg["window"], min_periods=cfg["window"] // 2).median() * 1.4826
    dev = yoy - med
    return dev, (dev.abs() > cfg["k"] * mad) & mad.notna()

def rule_global_mad(yoy, cfg):
    """Deviation from full-sample median beyond k * full-sample MAD (fixed 'normal band',
    matching the user's band framing; `window` unused). Chosen as default in B3 first
    calibration: rolling variant under-detects after large swings (MAD inflation)."""
    med = yoy.median()
    mad = (yoy - med).abs().median() * 1.4826
    dev = yoy - med
    return dev, dev.abs() > cfg["k"] * mad

RULES = {"rolling_mad": rule_rolling_mad, "global_mad": rule_global_mad}

def episodes_from_mask(dates, yoy, dev, mask, cfg):
    idx = np.where(mask.fillna(False).values)[0]
    if len(idx) == 0: return []
    groups, cur = [], [idx[0]]
    for i in idx[1:]:
        if i - cur[-1] <= cfg["min_separation"]: cur.append(i)
        else: groups.append(cur); cur = [i]
    groups.append(cur)
    eps = []
    for g in groups:
        lo, hi = g[0], g[-1]
        seg_dev = dev.iloc[lo:hi + 1]
        peak_i = seg_dev.abs().idxmax()
        mag = float(abs(dev.loc[peak_i]))
        if mag < cfg["min_magnitude"] or (hi - lo + 1) < cfg["min_length"]: continue
        eps.append({
            "start": str(dates.iloc[lo]), "peak": str(dates.loc[peak_i]),
            "end": str(dates.iloc[hi]),
            "direction": "up" if dev.loc[peak_i] > 0 else "down",
            "magnitude_pp": round(mag, 2),
            "yoy_path_summary": {
                "yoy_at_start": round(float(yoy.iloc[lo]), 2),
                "yoy_at_peak": round(float(yoy.loc[peak_i]), 2),
                "yoy_at_end": round(float(yoy.iloc[hi]), 2),
                "months": int(hi - lo + 1)}})
    return eps

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--date-col", default="month")
    ap.add_argument("--level-col"); ap.add_argument("--yoy-col")
    ap.add_argument("--config", default="detect_config.json")
    ap.add_argument("--out", default="-")
    for k, v in DEFAULTS.items():
        ap.add_argument(f"--{k.replace('_','-')}", type=type(v), default=None)
    a = ap.parse_args()

    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.load(open(a.config))); cfg["_config_source"] = a.config
    except FileNotFoundError:
        cfg["_config_source"] = "defaults+cli"
    for k in DEFAULTS:
        v = getattr(a, k)
        if v is not None: cfg[k] = v

    df = pd.read_json(a.input) if a.input.endswith(".json") else pd.read_csv(a.input)
    dates = df[a.date_col].astype(str)
    if a.yoy_col: yoy = df[a.yoy_col].astype(float)
    elif a.level_col: yoy = yoy_from_level(df[a.level_col].astype(float))
    else: sys.exit("need --level-col or --yoy-col")

    dev, mask = RULES[cfg["rule"]](yoy, cfg)
    eps = episodes_from_mask(dates, yoy, dev, mask, cfg)
    out = {"config": {k: v for k, v in cfg.items() if not k.startswith("_")},
           "config_source": cfg["_config_source"],
           "n_obs": int(yoy.notna().sum()), "episodes": eps}
    s = json.dumps(out, indent=1)
    open(a.out, "w").write(s) if a.out != "-" else print(s)

if __name__ == "__main__":
    main()

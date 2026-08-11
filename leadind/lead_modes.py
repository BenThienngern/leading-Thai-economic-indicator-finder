"""Lead-mode scoring (QUANT_REDESIGN Change 1).

Scores an X-Y pair on five *modes* of leading behaviour instead of a single global
lead metric. Broad-money YoY is smooth and persistent, so a global AR baseline is
nearly unbeatable — but a series can still lead "in some way" (around turning points,
around spikes, directionally, over a sustained window). Each mode returns metrics,
an evidence count, and a deterministic verdict: pass | fail | insufficient_events.

Reuses data_io for monthly alignment and event_study for the spike hit-rate; the
`global` mode repackages pipeline.py's existing battery (its agent_summary). No
placebo / permutation testing (explicitly out of scope).
"""
from __future__ import annotations

import json
from typing import Optional

import numpy as np
import pandas as pd
from scipy.signal import find_peaks

from .config import (INFLECTION_PROMINENCE, INFLECTION_MIN_SEP, INFLECTION_TOLERANCE,
                     WINDOW_ROLL, THRESHOLDS_JSON, RunConfig)
from . import data_io
from .stages.event_study import episode_event_study


# --------------------------------------------------------------------------- #
# Bands (from thresholds.json → "modes"; numbers live only there)             #
# --------------------------------------------------------------------------- #
def _bands() -> dict:
    try:
        return json.loads(THRESHOLDS_JSON.read_text()).get("modes", {})
    except Exception:
        return {}


def _z(s: pd.Series) -> pd.Series:
    sd = s.std()
    return (s - s.mean()) / sd if sd and not np.isnan(sd) else s * 0.0


def _monthly_xy(cfg: RunConfig, x_code: str) -> tuple[pd.Series, pd.Series]:
    """Monthly X level and monthly Y (YoY%) aligned on a shared month index."""
    y = data_io.to_monthly(data_io.load_series_window(cfg.y_code, cfg.start, cfg.end), "mean")
    x = data_io.to_monthly(data_io.load_series_window(x_code, cfg.start, cfg.end), "mean")
    idx = y.index.intersection(x.index)
    return x.reindex(idx), y.reindex(idx)


def _turning_points(s: pd.Series) -> list[int]:
    """Positions of local maxima and minima of the z-scored series."""
    z = _z(s).values
    if len(z) < 2 * INFLECTION_MIN_SEP:
        return []
    hi, _ = find_peaks(z, prominence=INFLECTION_PROMINENCE, distance=INFLECTION_MIN_SEP)
    lo, _ = find_peaks(-z, prominence=INFLECTION_PROMINENCE, distance=INFLECTION_MIN_SEP)
    return sorted(int(i) for i in list(hi) + list(lo))


# --------------------------------------------------------------------------- #
# Modes                                                                        #
# --------------------------------------------------------------------------- #
def mode_global(agent_summary: dict) -> dict:
    """Repackage pipeline.py's existing battery as the global mode. Passing = a broad
    lead: at least 2 of 3 sub-criteria hold — meaningful pre-whitened CCF at a leading
    lag, Granger significance, out-of-sample gain over the AR baseline. (Loosened from
    all-3-required to 2-of-3 per the user-directed 2026-07-13 thresholds revision; see
    `modes.global._pass_rule` in thresholds.json.) Global stays the most demanding mode
    because it still claims a near-universal lead."""
    sp = (agent_summary or {}).get("signal_profile", {}) or {}
    rho = sp.get("peak_ccf_rho")
    k = sp.get("lead_length_k_star")
    leads = sp.get("lead_direction") == "X_leads_Y"
    oos = sp.get("oos_improvement_ratio")
    pv = (agent_summary or {}).get("headline_pvalues", {}) or {}
    granger_p = pv.get("ty_granger", pv.get("granger"))
    ccf_ok = bool(rho is not None and abs(rho) >= 0.30 and leads and (k is None or k < 0))
    granger_ok = bool(granger_p is not None and granger_p < 0.05)
    oos_ok = bool(oos is not None and oos < 1.0)
    n_pass = sum([ccf_ok, granger_ok, oos_ok])
    verdict = "pass" if n_pass >= 2 else "fail"
    return {"verdict": verdict, "metrics": {
        "peak_ccf_rho": rho, "lead_k": k, "granger_p": granger_p,
        "oos_rmsfe_ratio": oos, "ccf_ok": ccf_ok, "granger_ok": granger_ok, "oos_ok": oos_ok,
        "n_subcriteria_passed": n_pass, "n_subcriteria_required": 2}}


def mode_inflection(cfg, x, y, horizon: int, sign: int, b: dict) -> dict:
    """Do X's turning points anticipate Y's turning points? Needs both a good hit
    rate on Y turns (recall) AND a low false-signal rate (a series that turns
    constantly anticipates everything and must fail here)."""
    min_events = int(b.get("min_events", 4))
    win = horizon + INFLECTION_TOLERANCE
    yt, xt = _turning_points(y), _turning_points(x)
    n_y = len(yt)
    if n_y < min_events:
        return {"verdict": "insufficient_events", "metrics": {"n_y_turns": n_y},
                "events": []}
    anticipated, leads, events = 0, [], []
    for yi in yt:
        prior = [xi for xi in xt if 0 < (yi - xi) <= win]
        if prior:
            xi = max(prior)
            anticipated += 1
            leads.append(yi - xi)
            events.append({"y_turn": str(y.index[yi].date()),
                           "x_turn": str(x.index[xi].date()), "lead_months": yi - xi})
        else:
            events.append({"y_turn": str(y.index[yi].date()), "x_turn": None})
    recall = anticipated / n_y
    followed = sum(1 for xi in xt if any(0 < (yi - xi) <= win for yi in yt))
    false_signal = (len(xt) - followed) / len(xt) if xt else 0.0
    passed = recall >= b.get("recall_min", 0.5) and false_signal <= b.get("false_signal_max", 0.5)
    return {"verdict": "pass" if passed else "fail",
            "metrics": {"n_y_turns": n_y, "n_x_turns": len(xt),
                        "recall": round(recall, 3), "false_signal_rate": round(false_signal, 3),
                        "median_lead_months": float(np.median(leads)) if leads else None},
            "events": events}


def mode_spike(cfg, x, y, episodes: list, x_code: str, horizon: int, sign: int, b: dict) -> dict:
    """Episode event-study (reuses event_study) + a false-alarm rate: comparable X
    moves in quiet periods NOT followed by any episode."""
    min_events = int(b.get("min_events", 4))
    es = episode_event_study(x_code, episodes, sign, horizon)
    n_eval = es.get("n_evaluable", 0) or 0
    if not es.get("available") or n_eval < min_events:
        return {"verdict": "insufficient_events",
                "metrics": {"n_evaluable": n_eval, "hit_rate": es.get("hit_rate")},
                "episodes": es.get("results", [])}
    hit_rate = es.get("hit_rate") or 0.0
    # false alarm: X moves (in the hypothesized direction, comparable size) in months
    # far from any episode that were NOT followed by an episode start within horizon.
    dx = x.diff()
    thr = dx.abs().median() * 1.0
    ep_starts = [pd.Period(e["episode"]["start"], "M") for e in episodes]
    xm = x.copy(); xm.index = xm.index.to_period("M")
    dxm = xm.diff()
    signals, false_alarms = 0, 0
    for p, val in dxm.items():
        if pd.isna(val) or (val * sign) <= 0 or abs(val) < thr:
            continue
        near = any(0 <= (ep - p).n <= horizon for ep in ep_starts)
        signals += 1
        if not near:
            false_alarms += 1
    false_alarm = false_alarms / signals if signals else 0.0
    passed = hit_rate >= b.get("hit_rate_min", 0.6) and false_alarm <= b.get("false_alarm_max", 0.5)
    return {"verdict": "pass" if passed else "fail",
            "metrics": {"n_evaluable": n_eval, "n_hits": es.get("n_hits"),
                        "hit_rate": hit_rate, "false_alarm_rate": round(false_alarm, 3),
                        "n_signals": signals},
            "episodes": es.get("results", [])}


def mode_directional(cfg, x, y, k: int, sign: int, b: dict) -> dict:
    """At the pre-registered horizon k, does sign(ΔX_t) predict sign(ΔY_{t+k}) better
    than Y's own sign-persistence baseline (Y keeps doing what it did)? Judged only as
    uplift over persistence. Evaluated at the single pre-registered k — no scanning
    across lags (which would data-mine an uplift out of noise)."""
    min_n = int(b.get("min_n", 24))
    dx, dy = x.diff(), y.diff()
    pred = np.sign(dx.shift(k)) * sign          # X's move k months ago, oriented
    actual = np.sign(dy)
    base = np.sign(dy.shift(1))                  # persistence: Y keeps its last direction
    m = pd.DataFrame({"pred": pred, "actual": actual, "base": base}).dropna()
    m = m[m["actual"] != 0]
    n = len(m)
    if n < min_n:
        return {"verdict": "insufficient_events", "metrics": {"n": n, "min_n": min_n}}
    acc = float((m["pred"] == m["actual"]).mean())
    bacc = float((m["base"] == m["actual"]).mean())
    hit = int((m["pred"] == m["actual"]).sum())
    metrics = {"k": k, "accuracy": round(acc, 3), "baseline": round(bacc, 3),
               "uplift": round(acc - bacc, 3), "n": n, "hits": hit}
    return {"verdict": "pass" if (acc - bacc) >= b.get("uplift_min", 0.1) else "fail",
            "metrics": metrics}


def mode_window(cfg, x, y, k: int, sign: int, b: dict) -> dict:
    """Best sustained window where the rolling lead-correlation at lag k stays above
    the band with the hypothesized sign for >= min_months consecutive months."""
    min_months = int(b.get("min_months", WINDOW_ROLL))
    corr_min = float(b.get("corr_min", 0.3))
    xl = x.shift(k)
    roll = xl.rolling(WINDOW_ROLL).corr(y) * sign     # oriented so pass means correct sign
    good = (roll >= corr_min).fillna(False).values
    best_len, best_i, cur, cur_i = 0, None, 0, 0
    for i, g in enumerate(good):
        if g:
            cur = cur + 1 if cur else 1
            cur_i = i - cur + 1 if cur == 1 else cur_i
            if cur > best_len:
                best_len, best_i = cur, cur_i
        else:
            cur = 0
    if best_len < min_months or best_i is None:
        inside = roll[good].mean() if good.any() else None
        return {"verdict": "fail", "metrics": {"best_window_months": int(best_len),
                "mean_corr_in_best": None if inside is None or np.isnan(inside) else round(float(inside), 3)}}
    seg = roll.iloc[best_i:best_i + best_len]
    outside = roll.drop(seg.index)
    return {"verdict": "pass",
            "metrics": {"window_start": str(y.index[best_i].date()),
                        "window_end": str(y.index[best_i + best_len - 1].date()),
                        "window_months": int(best_len),
                        "mean_corr_inside": round(float(seg.mean()), 3),
                        "mean_corr_outside": round(float(outside.mean()), 3) if len(outside) else None}}


# --------------------------------------------------------------------------- #
# Assemble the profile                                                         #
# --------------------------------------------------------------------------- #
def compute_modes(cfg: RunConfig, x_code: str, hypothesis: dict, episodes: list,
                  agent_summary: dict) -> dict:
    sign = 1 if int(hypothesis.get("expected_sign", 1)) >= 0 else -1
    horizon = max(1, int(hypothesis.get("lead_months", 6)))
    b = _bands()
    out = {"global": mode_global(agent_summary)}
    try:
        x, y = _monthly_xy(cfg, x_code)
        if len(x.dropna()) < 12 or len(y.dropna()) < 12:
            raise ValueError("too few aligned monthly observations")
        out["inflection"] = mode_inflection(cfg, x, y, horizon, sign, b.get("inflection", {}))
        out["spike"] = mode_spike(cfg, x, y, episodes, x_code, horizon, sign, b.get("spike", {}))
        out["directional"] = mode_directional(cfg, x, y, horizon, sign, b.get("directional", {}))
        out["window"] = mode_window(cfg, x, y, horizon, sign, b.get("window", {}))
    except Exception as e:
        for m in ("inflection", "spike", "directional", "window"):
            out.setdefault(m, {"verdict": "insufficient_events",
                               "metrics": {"error": f"{type(e).__name__}: {e}"}})
    return out


# fixed regime -> primary modes mapping (Change 3 regime-first judgment)
REGIME_MODES = {
    "spike": ["spike"],
    "crisis": ["spike"],
    "normal": ["global", "directional", "window", "inflection"],
}


def passed_modes(modes: dict) -> list[str]:
    return [m for m, v in modes.items() if v.get("verdict") == "pass"]


def near_miss_margin(modes: dict) -> float:
    """How close the best mode came to passing (for the never-empty fallback ranking).
    0 = passed; higher = further from its band. Bands are read from thresholds.json so
    the ranking tracks the current (loosened) mode gates, not stale hardcoded numbers."""
    b = _bands()
    uplift_min = float(b.get("directional", {}).get("uplift_min", 0.05))
    hit_min = float(b.get("spike", {}).get("hit_rate_min", 0.5))
    recall_min = float(b.get("inflection", {}).get("recall_min", 0.33))
    corr_min = float(b.get("window", {}).get("corr_min", 0.25))
    gaps = []
    for m, v in modes.items():
        mt = v.get("metrics", {}) or {}
        if v.get("verdict") == "pass":
            return 0.0
        if m == "directional" and mt.get("uplift") is not None:
            gaps.append(max(0.0, uplift_min - mt["uplift"]))
        elif m == "spike" and mt.get("hit_rate") is not None:
            gaps.append(max(0.0, hit_min - mt["hit_rate"]))
        elif m == "inflection" and mt.get("recall") is not None:
            gaps.append(max(0.0, recall_min - mt["recall"]))
        elif m == "window" and mt.get("mean_corr_in_best") is not None:
            gaps.append(max(0.0, corr_min - (mt.get("mean_corr_in_best") or 0)))
    return min(gaps) if gaps else 1.0


def lead_type_from_modes(modes: dict, exploratory: bool = False) -> str:
    """Deterministic lead-type label from the mode profile (Change 4)."""
    if exploratory:
        return "no confirmed lead (exploratory)"
    p = passed_modes(modes)
    if not p:
        return "no confirmed lead (exploratory)"
    labels = []
    if "global" in p:
        labels.append("perfect/near-universal lead")
    if "spike" in p:
        eps = modes["spike"].get("episodes", [])
        hits = [e for e in eps if e.get("hit")]
        crisis_only = bool(hits) and all(e.get("linked_crises") for e in hits)
        labels.append("crisis lead" if crisis_only else "spike lead")
    if "inflection" in p:
        labels.append("inflection lead")
    if "window" in p:
        labels.append("partial lead (windowed)")
    if "directional" in p and not labels:
        labels.append("directional lead")
    return " + ".join(dict.fromkeys(labels)) if labels else "directional lead"

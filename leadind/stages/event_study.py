"""Deterministic episode event-study (spec §3, Stage 3 addition).

pipeline.py provides Pesaran-Timmermann directional hit-rate over the OOS window,
but NOT the per-episode "did X move in the pre-registered direction within its
hypothesized lead horizon before the episode start" check. That check is this
module — a simple pre/post directional test, not a reimplementation of any
pipeline statistic.

Hypothesis inputs used (from Stage 1 pre-registration):
  expected_sign : +1 if X co-moves with Y, -1 if X moves opposite to Y
  lead_months   : hypothesized lead horizon (months X leads Y)

For an episode with Y-direction d in {+1 up, -1 down}, the direction X should
have moved *ahead of* the episode is  expected_sign * d. We measure X's net
change over the `lead_months` window ending the month before episode start.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from ..data_io import load_series, to_monthly


def _monthly_x(x_code: str) -> pd.Series:
    s = load_series(x_code)
    m = to_monthly(s, how="mean")
    # index by 'YYYY-MM' period start for month arithmetic
    m.index = m.index.to_period("M")
    return m


def _net_change_before(xm: pd.Series, start_period: pd.Period, lead: int):
    """Net change of X over the `lead`-month window ending the month before start."""
    end = start_period - 1
    begin = end - (lead - 1)
    win = xm[(xm.index >= begin) & (xm.index <= end)]
    if len(win) < max(2, lead - 1):   # need enough coverage of the pre-window
        return None, None
    return float(win.iloc[-1] - win.iloc[0]), (str(begin), str(end))


def episode_event_study(
    x_code: str,
    episodes: list[dict],
    expected_sign: int,
    lead_months: int,
    min_move: float = 0.0,
) -> dict:
    """Run the per-episode directional check and aggregate a hit-rate.

    Returns per-episode results + counts (n=small, so we report counts not just %).
    """
    try:
        xm = _monthly_x(x_code)
    except KeyError:
        return {"available": False, "reason": f"{x_code} not loadable", "results": []}

    lead = max(1, int(lead_months))
    sign = 1 if expected_sign >= 0 else -1
    results, hits, evaluable = [], 0, 0

    for e in episodes:
        ep = e["episode"]
        d = 1 if ep["direction"] == "up" else -1
        expected_move = sign * d
        start_p = pd.Period(ep["start"], freq="M")
        change, win = _net_change_before(xm, start_p, lead)
        if change is None:
            results.append({
                "episode_start": ep["start"], "case": e.get("case"),
                "linked_crises": e.get("linked_crises", []),
                "evaluable": False, "reason": "insufficient pre-window X data",
            })
            continue
        evaluable += 1
        moved = 0 if abs(change) <= min_move else (1 if change > 0 else -1)
        hit = moved == expected_move and moved != 0
        hits += int(hit)
        results.append({
            "episode_start": ep["start"], "case": e.get("case"),
            "linked_crises": e.get("linked_crises", []),
            "evaluable": True,
            "pre_window": win,
            "x_net_change": round(change, 4),
            "expected_move_sign": expected_move,
            "observed_move_sign": moved,
            "hit": bool(hit),
        })

    hit_rate = round(hits / evaluable, 3) if evaluable else None
    return {
        "available": True,
        "x_code": x_code,
        "expected_sign": sign,
        "lead_months": lead,
        "n_episodes": len(episodes),
        "n_evaluable": evaluable,
        "n_hits": hits,
        "hit_rate": hit_rate,
        "results": results,
    }

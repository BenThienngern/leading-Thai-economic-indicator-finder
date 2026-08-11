"""Report charts (spec §5) — generated deterministically from data, never LLM-drawn.

1. Full-timeframe overlay: X and Y z-scored over the whole window, spike episodes
   lightly shaded, crises labeled.
2. Lead-highlight window: zoom into the episode with the clearest event-study hit
   (else the strongest rolling lead-correlation window); annotate X's move and Y's
   later move with a plain caption.

Clean modern styling: no gridline clutter, one accent color.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .. import mpl_safe  # noqa: F401  (ensures MPLBACKEND=Agg before matplotlib import)
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ..config import CRISIS_KB, RunConfig
from .. import data_io

ACCENT = "#c0392b"      # X (leading indicator)
YCOLOR = "#2c3e50"      # Y (target)
SHADE = "#f4d03f"       # episode shading

import json


def _z(s: pd.Series) -> pd.Series:
    sd = s.std()
    return (s - s.mean()) / sd if sd and not np.isnan(sd) else s * 0.0


def _y_monthly(cfg: RunConfig) -> pd.Series:
    raw = data_io.load_series_window(cfg.y_code, cfg.start, cfg.end)
    m = data_io.to_monthly(raw, how="mean")
    return m


def _x_monthly(cfg: RunConfig, x_code: str) -> pd.Series:
    raw = data_io.load_series_window(x_code, cfg.start, cfg.end)
    return data_io.to_monthly(raw, how="mean")


def _crises() -> list[dict]:
    reg = json.loads((CRISIS_KB / "crisis-registry.json").read_text())
    return reg.get("crises", [])


def _style(ax):
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.tick_params(length=0)
    ax.margins(x=0.01)


def full_overlay_chart(cfg: RunConfig, x_code: str, episodes: list[dict],
                       out_png: Path) -> Optional[Path]:
    y = _y_monthly(cfg)
    x = _x_monthly(cfg, x_code)
    if y.empty or x.empty:
        return None
    yz, xz = _z(y), _z(x)

    fig, ax = plt.subplots(figsize=(9, 3.6), dpi=160)
    ax.plot(yz.index, yz.values, color=YCOLOR, lw=1.8, label=f"{data_io.series_name(cfg.y_code)} (Y, z)")
    ax.plot(xz.index, xz.values, color=ACCENT, lw=1.6, label=f"{data_io.series_name(x_code)} (X, z)")

    for e in episodes:
        ep = e["episode"]
        s = pd.Timestamp(ep["start"] + "-01")
        en = pd.Timestamp(ep["end"] + "-01")
        ax.axvspan(s, en, color=SHADE, alpha=0.25, lw=0)

    ymin = min(yz.min(), xz.min())
    for c in _crises():
        w = c.get("macro_window") or {}
        if w.get("start"):
            cs = pd.Timestamp(w["start"] + "-01")
            if y.index.min() <= cs <= y.index.max():
                ax.axvline(cs, color="#95a5a6", lw=0.8, ls=":")
                ax.text(cs, ymin, " " + c.get("name", c["crisis_id"]).split("(")[0].strip(),
                        rotation=90, va="bottom", ha="left", fontsize=6, color="#7f8c8d")

    ax.axhline(0, color="#bdc3c7", lw=0.6)
    ax.set_title("Full-timeframe overlay (standardized) — episodes shaded, crises marked",
                 fontsize=10, loc="left")
    ax.legend(loc="upper left", fontsize=7, frameon=False, ncol=2)
    _style(ax)
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)
    return out_png


def _best_window(episodes: list[dict], event_study: dict) -> Optional[dict]:
    """Pick the episode with the clearest event-study hit (spec §5 rule)."""
    results = (event_study or {}).get("results", [])
    hits = [r for r in results if r.get("hit")]
    pool = hits or [r for r in results if r.get("evaluable")]
    if not pool:
        return None
    # prefer crisis-linked, then larger |x_net_change|
    pool.sort(key=lambda r: (bool(r.get("linked_crises")), abs(r.get("x_net_change") or 0)),
              reverse=True)
    chosen = pool[0]
    for e in episodes:
        if e["episode"]["start"] == chosen["episode_start"]:
            return {"episode": e, "study": chosen}
    return None


def lead_highlight_chart(cfg: RunConfig, x_code: str, episodes: list[dict],
                         event_study: dict, out_png: Path,
                         modes: Optional[dict] = None) -> tuple[Optional[Path], str]:
    """Returns (png_path, caption). Highlight window comes from the passed mode's best
    evidence (window-mode dates if it passed; else the best episode hit). Never
    fabricates a story: if none exists, says so and shows the best available."""
    y = _y_monthly(cfg)
    x = _x_monthly(cfg, x_code)
    if y.empty or x.empty:
        return None, "No data available for the lead-highlight window."

    # Prefer the window mode's dates if it passed (Change: mode-based highlight).
    wm = (modes or {}).get("window", {}) or {}
    if wm.get("verdict") == "pass" and (wm.get("metrics", {}) or {}).get("window_start"):
        mt = wm["metrics"]
        s = pd.Timestamp(mt["window_start"]) - pd.DateOffset(months=3)
        en = pd.Timestamp(mt["window_end"]) + pd.DateOffset(months=3)
        yz = _z(y[(y.index >= s) & (y.index <= en)])
        xz = _z(x[(x.index >= s) & (x.index <= en)])
        return _draw_highlight(yz, xz, None, out_png,
                               f"Sustained lead window {mt['window_start']}–{mt['window_end']}: "
                               f"X and Y track with the hypothesized lead (mean correlation "
                               f"{mt.get('mean_corr_inside')}).")

    pick = _best_window(episodes, event_study)
    if pick is None:
        # fall back to the whole series with a candid caption
        s, en = y.index.min(), y.index.max()
        caption = ("No episode produced a clear event-study hit for this candidate; "
                   "showing the full window as the best available view.")
        center = None
    else:
        ep = pick["episode"]["episode"]
        center = pd.Timestamp(ep["start"] + "-01")
        s = center - pd.DateOffset(months=int((event_study or {}).get("lead_months", 6)) + 6)
        en = pd.Timestamp(ep["end"] + "-01") + pd.DateOffset(months=3)
        hit = pick["study"].get("hit")
        k = (event_study or {}).get("lead_months", "?")
        verb = "led" if hit else "did not clearly lead"
        caption = (f"Around the {ep['start']} episode, X {verb} Y: X moved "
                   f"{'up' if (pick['study'].get('x_net_change') or 0) > 0 else 'down'} "
                   f"~{k} months before Y's {ep['direction']} move.")

    yz = _z(y[(y.index >= s) & (y.index <= en)])
    xz = _z(x[(x.index >= s) & (x.index <= en)])
    return _draw_highlight(yz, xz, center, out_png, caption)


def _draw_highlight(yz, xz, center, out_png: Path, caption: str) -> tuple[Optional[Path], str]:
    fig, ax = plt.subplots(figsize=(9, 3.4), dpi=160)
    ax.plot(yz.index, yz.values, color=YCOLOR, lw=2.0, label="Y (z)")
    ax.plot(xz.index, xz.values, color=ACCENT, lw=1.8, label="X (z)")
    if center is not None:
        ax.axvline(center, color="#95a5a6", lw=1.0, ls="--")
        ax.annotate("Y episode start", xy=(center, yz.max() if len(yz) else 0),
                    fontsize=7, color="#7f8c8d", ha="center", va="bottom")
    ax.axhline(0, color="#bdc3c7", lw=0.6)
    ax.set_title("Lead-highlight window", fontsize=10, loc="left")
    ax.legend(loc="upper left", fontsize=7, frameon=False, ncol=2)
    _style(ax)
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)
    return out_png, caption

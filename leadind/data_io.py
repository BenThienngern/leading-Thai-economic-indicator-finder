"""Data access helpers over the project's wide CSV (data/all_series.csv).

The pipeline's statistics live in pipeline.py; this module only *loads and shapes*
series for Stage 0 (target/episodes) and the deterministic event-study. It never
computes lead-lag statistics.
"""
from __future__ import annotations

import functools
import re
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd

from .config import ALL_SERIES_CSV, SERIES_META_CSV


@functools.lru_cache(maxsize=1)
def _header_columns() -> list[str]:
    return list(pd.read_csv(ALL_SERIES_CSV, nrows=0).columns)


def series_exists(code: str) -> bool:
    return code in _header_columns()


@functools.lru_cache(maxsize=256)
def load_series(code: str) -> pd.Series:
    """Load one series as a date-indexed float Series with NaNs dropped.

    Raises KeyError if the code is not a column in all_series.csv.
    """
    if not series_exists(code):
        raise KeyError(f"{code!r} not found in {ALL_SERIES_CSV.name}")
    df = pd.read_csv(ALL_SERIES_CSV, usecols=["date", code], parse_dates=["date"])
    s = df.dropna(subset=[code]).set_index("date")[code].astype(float)
    s.name = code
    return s


def load_series_window(code: str, start: Optional[str], end: Optional[str]) -> pd.Series:
    s = load_series(code)
    if start:
        s = s[s.index >= pd.Timestamp(start)]
    if end:
        s = s[s.index <= pd.Timestamp(end)]
    return s


def last_obs_date(code: str) -> Optional[str]:
    """Last available observation date (ISO) for a series — for publication lag."""
    try:
        s = load_series(code)
    except KeyError:
        return None
    if s.empty:
        return None
    return s.index.max().date().isoformat()


def publication_lag_months(code: str, as_of: Optional[str] = None) -> Optional[float]:
    """Rough publication lag in months = (as_of - last_obs) / 30.44."""
    last = last_obs_date(code)
    if last is None:
        return None
    ref = pd.Timestamp(as_of) if as_of else pd.Timestamp(date.today())
    days = (ref - pd.Timestamp(last)).days
    return round(days / 30.44, 1)


@functools.lru_cache(maxsize=1)
def _metadata() -> pd.DataFrame:
    return pd.read_csv(SERIES_META_CSV)


def series_name(code: str) -> str:
    """Human-readable series name from metadata (falls back to the code)."""
    meta = _metadata()
    key = "series_code" if "series_code" in meta.columns else meta.columns[0]
    row = meta[meta[key] == code]
    if row.empty:
        return code
    for col in ("series_name_eng", "name_eng", "series_name", "name"):
        if col in row.columns and pd.notna(row.iloc[0].get(col)):
            return str(row.iloc[0][col])
    return code


def feature_slug(name_or_code: str, fallback: str = "feature") -> str:
    """Filesystem-safe slug for naming a per-feature report file (no generic
    'report.pdf'). Collapses runs of non-alphanumerics to single underscores and
    caps length so report filenames stay readable and portable."""
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(name_or_code or "")).strip("_")
    return s[:60].strip("_") or fallback


def to_monthly(s: pd.Series, how: str = "last") -> pd.Series:
    """Collapse a (possibly daily) series to month-start frequency.

    `how`: 'last' (end-of-period stock), 'mean' (rate/ratio), 'sum' (flow).
    Kept deliberately simple — pipeline.py owns the rigorous reconciliation;
    this is only for the event-study's pre/post move checks.
    """
    if how == "mean":
        m = s.resample("MS").mean()
    elif how == "sum":
        m = s.resample("MS").sum(min_count=1)
    else:
        m = s.resample("MS").last()
    return m.dropna()

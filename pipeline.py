"""
pipeline.py — Leading-Indicator Score Extraction Pipeline (X -> Y)
==================================================================

Given a daily-indexed CSV of many time series plus a metadata table, and a
chosen (X, Y) pair, this module runs a battery of leading-indicator statistical
tests and extracts a *score* from each. The scores let a human (or a downstream
agent) judge whether feature X is a leading economic indicator of Y.

This file is a plain statistical *script* — no AI / no LLM calls, no network.
ALL pipeline logic lives here. The UI (app.py) only orchestrates and renders.

Single entry point:
    run_pair(data_path, meta_path, x_code, y_code, out_dir=None, seed=...) -> dict
The dict maps {"score_report", "calculation_backlog", "agent_summary"} to file
paths.

Test map (the "#n" tags appear in comments at each implementing stage):
    #1  ADF stationarity                         (Stage 2)
    #2  Integration order (d_X, d_Y, d_max)      (Stage 2)
    #3  Cross-correlation, pre-whitened (CCF)     (Stage 3)
    #4  VAR impulse response (IRF)                (Stage 3)
    #5  Granger causality (standard, REFERENCE)   (Stage 4)  <- #5 unassigned in
                                                                 spec; we slot the
                                                                 "reference-only"
                                                                 grangercausalitytests
                                                                 here.
    #6  Toda-Yamamoto Granger (manual)            (Stage 4)
    #7  Transfer entropy (gated on nonlinearity)  (Stage 4)
    #8  Spectral Granger (Breitung-Candelon)      (Stage 4)
    #9  Johansen cointegration                    (Stage 5)
    #10 VECM error-correction term (ECT)          (Stage 5)
    #11 Relative RMSFE (out-of-sample)            (Stage 6)
    #12 Clark-West                                (Stage 6)
    #13 Pesaran-Timmermann                        (Stage 6)
    #14 Bai-Perron-style breaks (ruptures)        (Stage 7)
    #15 Rolling-window robustness                 (Stage 7)
    #16 Multiple-testing / FDR (batch level)      (Stage 7)

Every stage function returns (a) its computed scores/values and (b) one or more
structured "step record" dicts (inputs, formula as LaTeX, outputs,
assumptions/decisions, notes). Step records feed File 2. Nothing is printed.
Any single failing test degrades to a recorded "could not compute + reason"
rather than crashing the run.
"""

from __future__ import annotations

import os
import sys
import json
import math
import argparse
import datetime as _dt
import io
import base64
import pathlib
import shutil
import signal
import subprocess
import tempfile
import time
import traceback
import warnings
import html as _html
from typing import Any, Optional, Callable

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")  # statsmodels/scipy emit many benign warnings

# --------------------------------------------------------------------------- #
# Optional libraries — degrade gracefully and record the gap in the backlog.   #
# --------------------------------------------------------------------------- #
_LIB_GAPS: list[str] = []

try:
    import scipy.stats as sps
    from scipy import linalg as sla
    HAVE_SCIPY = True
except Exception:  # pragma: no cover
    HAVE_SCIPY = False
    _LIB_GAPS.append("scipy not available — ADF p-values, chi-sq/normal p-values degraded")

try:
    from statsmodels.tsa.stattools import adfuller, grangercausalitytests
    HAVE_SM = True
except Exception:  # pragma: no cover
    HAVE_SM = False
    _LIB_GAPS.append("statsmodels not available — ADF/Granger/VAR/Johansen/VECM disabled")

try:
    from statsmodels.tsa.stattools import bds as _bds
    HAVE_BDS = True
except Exception:
    HAVE_BDS = False

try:
    from statsmodels.tsa.ar_model import ar_select_order
    HAVE_ARSELECT = True
except Exception:
    HAVE_ARSELECT = False

try:
    from statsmodels.tsa.vector_ar.var_model import VAR
    HAVE_VAR = True
except Exception:
    HAVE_VAR = False

try:
    from statsmodels.tsa.vector_ar.vecm import coint_johansen, VECM
    HAVE_VECM = True
except Exception:
    HAVE_VECM = False

try:
    import ruptures as rpt
    HAVE_RUPTURES = True
except Exception:
    HAVE_RUPTURES = False
    _LIB_GAPS.append("ruptures not available — Bai-Perron break detection (#14) disabled")

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    HAVE_MPL = True
except Exception:
    HAVE_MPL = False
    _LIB_GAPS.append("matplotlib not available — File 1 plot disabled")

try:
    # Pure-Python LaTeX -> MathML so the backlog renders math natively (no JS, no
    # network) in browsers and in the Chrome PDF export.
    from latex2mathml.converter import convert as _latex2mathml
    HAVE_L2MML = True
except Exception:
    HAVE_L2MML = False
    _LIB_GAPS.append("latex2mathml not available — backlog formulas shown as raw LaTeX")


# --------------------------------------------------------------------------- #
# Constants & registries                                                       #
# --------------------------------------------------------------------------- #
SCHEMA_VERSION = "1.0.0"
DEFAULT_SEED = 12345

# Frequency ordering (coarser = larger rank). "daily" is finest.
FREQ_ORDER = {
    "daily": 0, "weekly": 1, "fortnightly": 2,
    "monthly": 3, "quarterly": 4, "yearly": 5,
}
# pandas resample rule per target frequency (period-end anchored).
FREQ_RULE = {
    "daily": "D", "weekly": "W", "fortnightly": "2W",
    "monthly": "ME", "quarterly": "QE", "yearly": "YE",
}
FREQ_PER_YEAR = {
    "daily": 252, "weekly": 52, "fortnightly": 26,
    "monthly": 12, "quarterly": 4, "yearly": 1,
}
# Approx days between observations, used to infer frequency from spacing.
FREQ_DAYS = {
    "daily": 1.0, "weekly": 7.0, "fortnightly": 14.0,
    "monthly": 30.44, "quarterly": 91.31, "yearly": 365.25,
}

# 5 substantive families + a preliminary "routing" group.
FAMILIES = {
    "stationarity": "Stationarity & Routing (preliminary)",
    "leadlag": "Family 1 — Lead-Lag Structure",
    "causality": "Family 2 — Predictive Content / Causality",
    "longrun": "Family 3 — Long-Run / Cointegration",
    "oos": "Family 4 — Out-of-Sample Forecasting",
    "stability": "Family 5 — Stability & Robustness",
}

# Static per-test descriptors (display order follows family then test number).
TESTS: dict[int, dict[str, str]] = {
    1:  {"name": "ADF stationarity", "family": "stationarity",
         "measures": "Unit root / stationarity of each series",
         "threshold": "p < 0.05 => stationary"},
    2:  {"name": "Integration order (d)", "family": "stationarity",
         "measures": "Number of differences needed for stationarity",
         "threshold": "d from repeated ADF; d_max routes the rest"},
    3:  {"name": "Pre-whitened cross-correlation (CCF)", "family": "leadlag",
         "measures": "Strength & direction of lead/lag association",
         "threshold": "|rho| >= 0.30 at k < 0 (X leads); grades: strong >=0.45 / moderate >=0.30 / weak >=0.15"},
    4:  {"name": "VAR impulse response (IRF)", "family": "leadlag",
         "measures": "Dynamic response of Y to a 1-SD X shock",
         "threshold": "peak at h>0, stable sign, bands exclude 0"},
    5:  {"name": "Granger causality (standard, reference)", "family": "causality",
         "measures": "Classical Granger predictive test (reference only)",
         "threshold": "p < 0.05 (reference only — see Toda-Yamamoto)"},
    6:  {"name": "Toda-Yamamoto Granger", "family": "causality",
         "measures": "Level-robust Granger causality X -> Y",
         "threshold": "p < 0.05"},
    7:  {"name": "Transfer entropy", "family": "causality",
         "measures": "Nonlinear information flow X -> Y (gated)",
         "threshold": "TE > 0 & surrogate p < 0.05 (only if nonlinearity fires)"},
    8:  {"name": "Spectral Granger (Breitung-Candelon)", "family": "causality",
         "measures": "Frequency-localized causality X -> Y",
         "threshold": "significant within business-cycle band"},
    9:  {"name": "Johansen cointegration", "family": "longrun",
         "measures": "Long-run equilibrium relationship rank r",
         "threshold": "trace > crit => r >= 1"},
    10: {"name": "VECM error-correction term (ECT)", "family": "longrun",
         "measures": "Speed Y reverts to long-run equilibrium",
         "threshold": "ECT correct sign (-) & p < 0.05"},
    11: {"name": "Relative RMSFE", "family": "oos",
         "measures": "OOS forecast accuracy of (Y+X) vs Y-only",
         "threshold": "<= 0.95 (strong <= 0.90; weak grade ties the AR baseline, <= 1.00)"},
    12: {"name": "Clark-West", "family": "oos",
         "measures": "Significance of nested OOS improvement",
         "threshold": "p < 0.05"},
    13: {"name": "Pesaran-Timmermann", "family": "oos",
         "measures": "Directional (sign) forecast accuracy",
         "threshold": "hit >= 60% & p < 0.05"},
    14: {"name": "Bai-Perron-style breaks", "family": "stability",
         "measures": "Structural breaks in the joint X,Y dynamics",
         "threshold": "0 breaks or <= 1 explainable"},
    15: {"name": "Rolling-window robustness", "family": "stability",
         "measures": "Consistency of causality & OOS gain over time",
         "threshold": ">= 70% windows Granger & >= 60% beat baseline"},
    16: {"name": "Multiple-testing (FDR)", "family": "stability",
         "measures": "False-discovery control across many X's",
         "threshold": "survives FDR q=0.05 (applies at BATCH level)"},
}

# Minimum effective-sample gates (below these a test self-reports small_sample).
MIN_T_ADF = 12
MIN_T_VAR = 24
MIN_T_JOHANSEN = 24
MIN_T_OOS = 28
MIN_T_ROLLING_WINDOW = 24

# Absolute caps so the (intended monthly/quarterly) frequency-scaled windows do
# not explode on long daily samples — keeps runtime bounded regardless of T.
MAX_LAGS = 24            # VAR order search / AR pre-whitening filter
MAX_CCF_LAGS = 60        # cross-correlation lag window
MAX_IRF_HORIZON = 24     # IRF horizon
MAX_OOS_ORIGINS = 300    # cap recursive forecast origins (keeps OOS ~ O(T*k^2))
MAX_BOOT_REPL = 400      # IRF bootstrap replications


# --------------------------------------------------------------------------- #
# Step-record plumbing                                                         #
# --------------------------------------------------------------------------- #
def step_record(stage: str, test_number: Optional[int], name: str, *,
                family: Optional[str] = None, status: str = "ok",
                inputs: Optional[dict] = None, formula: Optional[str] = None,
                outputs: Optional[dict] = None, assumptions: Optional[list] = None,
                notes: Optional[str] = None, error: Optional[str] = None) -> dict:
    """Build one structured, validatable step record (feeds File 2)."""
    return {
        "stage": stage,
        "test_number": test_number,
        "name": name,
        "family": family,
        "family_label": FAMILIES.get(family, family),
        "status": status,                # "ok" | "could_not_compute" | "skipped"
        "inputs": inputs or {},
        "formula": formula or "",        # plain-text / LaTeX
        "outputs": outputs or {},
        "assumptions": assumptions or [],
        "notes": notes or "",
        "error": error,
    }


def _jsonable(x: Any) -> Any:
    """Make numpy/pandas scalars & containers JSON-serialisable."""
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating,)):
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, np.ndarray):
        return _jsonable(x.tolist())
    if isinstance(x, (pd.Timestamp, _dt.date, _dt.datetime)):
        return pd.Timestamp(x).strftime("%Y-%m-%d")
    if isinstance(x, float):
        return None if (math.isnan(x) or math.isinf(x)) else x
    return x


# --------------------------------------------------------------------------- #
# Small statistical helpers (shared)                                           #
# --------------------------------------------------------------------------- #
def _norm_sf(z: float) -> float:
    """One-sided upper-tail standard-normal p-value (scipy or erfc fallback)."""
    if HAVE_SCIPY:
        return float(sps.norm.sf(z))
    return float(0.5 * math.erfc(z / math.sqrt(2.0)))


def _chi2_sf(stat: float, df: int) -> float:
    """Upper-tail chi-square p-value (scipy or series fallback)."""
    if df <= 0 or stat <= 0:
        return float("nan")
    if HAVE_SCIPY:
        return float(sps.chi2.sf(stat, df))
    # crude regularized-gamma fallback (rarely used; scipy is normally present)
    return float(math.exp(-stat / 2.0))


def _skew(x: np.ndarray) -> float:
    if HAVE_SCIPY:
        return float(sps.skew(x, nan_policy="omit"))
    x = x[~np.isnan(x)]
    if x.size < 3:
        return 0.0
    m = x.mean(); s = x.std()
    return 0.0 if s == 0 else float(np.mean(((x - m) / s) ** 3))


def _ols(y: np.ndarray, X: np.ndarray):
    """Plain OLS via lstsq. Returns (beta, resid, XtX_inv, sigma2, dof)."""
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    n, k = X.shape
    dof = max(n - k, 1)
    sigma2 = float(resid @ resid) / dof
    XtX_inv = np.linalg.pinv(X.T @ X)
    return beta, resid, XtX_inv, sigma2, dof


# --------------------------------------------------------------------------- #
# STAGE 0 — Ingest & registry                                                  #
# --------------------------------------------------------------------------- #
def load_metadata(meta_path: str) -> pd.DataFrame:
    """Load metadata; index by series_code; normalise frequency/type casing."""
    m = pd.read_csv(meta_path, dtype=str)
    m = m.set_index("series_code")
    return m


def load_pair_data(data_path: str, x_code: str, y_code: str) -> pd.DataFrame:
    """Load only the two needed columns + date index from the wide data CSV."""
    header = pd.read_csv(data_path, nrows=0).columns.tolist()
    date_col = header[0]
    for c in (x_code, y_code):
        if c not in header:
            raise KeyError(f"series_code '{c}' not found as a column in {data_path}")
    usecols = [date_col] + list(dict.fromkeys([x_code, y_code]))
    df = pd.read_csv(data_path, usecols=usecols)
    # Coerce the date column explicitly (do NOT rely on parse_dates — it can
    # silently leave strings on some pandas versions/platforms, which then breaks
    # date arithmetic downstream). Drop rows whose date could not be parsed.
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df = df.dropna(subset=[date_col]).set_index(date_col).sort_index()
    df.index.name = "date"
    return df


def list_series(meta_path: str) -> pd.DataFrame:
    """For the UI: code + human label + freq + type (sorted by name)."""
    m = load_metadata(meta_path).reset_index()
    label_col = "series_name_en" if "series_name_en" in m.columns else m.columns[-1]
    cols = ["series_code", label_col, "frequency", "series_type", "category"]
    cols = [c for c in cols if c in m.columns]
    out = m[cols].copy()
    out = out.rename(columns={label_col: "series_name"})
    return out.sort_values("series_name").reset_index(drop=True)


def _infer_freq_from_spacing(real_dates) -> tuple[Optional[str], Optional[float]]:
    """Cross-check native frequency by modal day-spacing of real observations."""
    if len(real_dates) < 3:
        return None, None
    # Be robust if a non-datetime index ever reaches here (e.g. string dates).
    real_dates = pd.DatetimeIndex(pd.to_datetime(real_dates, errors="coerce")).dropna()
    if len(real_dates) < 3:
        return None, None
    diffs = np.diff(real_dates.values).astype("timedelta64[D]").astype(float)
    diffs = diffs[diffs > 0]
    if diffs.size == 0:
        return None, None
    modal = float(np.median(diffs))
    best = min(FREQ_DAYS, key=lambda f: abs(FREQ_DAYS[f] - modal))
    return best, modal


def build_registry_entry(code: str, series: pd.Series, meta_row: pd.Series) -> dict:
    """Per-series registry entry (Stage 0)."""
    real = series.dropna()
    freq_meta = str(meta_row.get("frequency", "")).strip().lower()
    stype = str(meta_row.get("series_type", "")).strip().lower()
    unit = str(meta_row.get("unit_eng", "")).strip()
    inferred, modal_days = _infer_freq_from_spacing(real.index)
    mismatch = bool(inferred and freq_meta and inferred != freq_meta)
    last_update = pd.to_datetime(meta_row.get("last_update_date"), errors="coerce")
    last_real = real.index.max() if len(real) else pd.NaT
    staleness_days = None
    if pd.notna(last_update) and pd.notna(last_real):
        staleness_days = int((last_update - last_real).days)
    return {
        "series_code": code,
        "series_name": str(meta_row.get("series_name_en", code)),
        "category": str(meta_row.get("category", "")),
        "frequency_meta": freq_meta,
        "frequency_inferred": inferred,
        "frequency_modal_days": modal_days,
        "frequency_mismatch": mismatch,
        "series_type": stype,
        "unit": unit,
        "n_real_obs": int(len(real)),
        "first_real_date": None if pd.isna(last_real) else real.index.min(),
        "last_real_date": None if pd.isna(last_real) else last_real,
        "last_update_date": None if pd.isna(last_update) else last_update,
        "staleness_days": staleness_days,
    }


def stage0_ingest(df: pd.DataFrame, meta: pd.DataFrame,
                  x_code: str, y_code: str) -> tuple[dict, list]:
    """Build the per-series registry for X and Y; emit a step record."""
    reg = {}
    for code in (x_code, y_code):
        if code not in meta.index:
            raise KeyError(f"series_code '{code}' missing from metadata")
        reg[code] = build_registry_entry(code, df[code], meta.loc[code])

    rec = step_record(
        "Stage 0 — Ingest & registry", None, "Per-series registry",
        family="stationarity",
        inputs={"x_code": x_code, "y_code": y_code,
                "data_rows": int(df.shape[0])},
        formula="modal_spacing = median(diff(real_obs_dates));  "
                "freq_inferred = argmin_f |days(f) - modal_spacing|",
        outputs={"registry": {k: _jsonable(v) for k, v in reg.items()}},
        assumptions=[
            "Native frequency trusts metadata; modal day-spacing is a cross-check.",
            "NaNs on the daily grid are non-observations, never data.",
        ],
        notes="frequency_mismatch=True flags where inferred != metadata frequency.",
    )
    return reg, [rec]


# --------------------------------------------------------------------------- #
# STAGE 1 — Per-pair frequency reconciliation                                  #
# --------------------------------------------------------------------------- #
def _agg_method(series_type: str, unit: str) -> tuple[str, str]:
    """Pick a down-aggregation method from series_type (+unit). Returns
    (pandas-agg-name, human reason)."""
    st = series_type.lower()
    u = unit.lower()
    is_percentish = ("percent" in u) or ("rate" == st) or ("ratio" == st)
    if st == "flow":
        return "sum", "flow -> SUM within each coarse bucket"
    if st == "stock":
        if "percent" in u:
            return "mean", ("stock & unit=percent (average-type concept) "
                            "-> period AVERAGE")
        return "last", "stock -> END-OF-PERIOD (last real obs in bucket)"
    if st == "rate":
        return "mean", "rate -> period AVERAGE (rates are average-over-period concepts)"
    if st == "ratio":
        return "mean", "ratio -> period AVERAGE"
    if st == "index":
        return "mean", "index (no unit) -> period AVERAGE (index is a level-average concept)"
    # default
    return ("mean" if is_percentish else "last"), f"unknown series_type '{series_type}' -> default"


def _aggregate_to(real: pd.Series, target_freq: str, method: str) -> pd.Series:
    """Resample real (NaN-free) observations down to the coarse grid."""
    rule = FREQ_RULE[target_freq]
    g = real.resample(rule)
    out = g.agg(method)
    counts = g.count()
    out = out[counts > 0]          # drop empty buckets (no real obs)
    return out.dropna()


def stage1_reconcile(df: pd.DataFrame, reg: dict,
                     x_code: str, y_code: str,
                     window: Optional[tuple] = None) -> tuple[dict, list]:
    """Reconcile frequencies onto the coarser grid; trim to overlap. (#freq)

    window = (start, end) optionally restricts the analysis timeframe; either
    bound may be None. Defaults to the full overlapping span.
    """
    rx, ry = reg[x_code], reg[y_code]
    fx = rx["frequency_meta"] or rx["frequency_inferred"] or "monthly"
    fy = ry["frequency_meta"] or ry["frequency_inferred"] or "monthly"
    # Target = COARSER of the two (never interpolate a coarse series up).
    target = fx if FREQ_ORDER.get(fx, 3) >= FREQ_ORDER.get(fy, 3) else fy

    mx, why_x = _agg_method(rx["series_type"], rx["unit"])
    my, why_y = _agg_method(ry["series_type"], ry["unit"])

    real_x = df[x_code].dropna()
    real_y = df[y_code].dropna()
    # Respect last_update staleness: do not use obs after each series' last_update.
    for real, r in ((real_x, rx), (real_y, ry)):
        lu = r["last_update_date"]
        if lu is not None and not pd.isna(lu):
            real.drop(real.index[real.index > pd.Timestamp(lu)], inplace=True)

    ax = _aggregate_to(real_x, target, mx)
    ay = _aggregate_to(real_y, target, my)

    joined = pd.concat([ax.rename("X"), ay.rename("Y")], axis=1, join="inner").dropna()
    full_start = joined.index.min() if len(joined) else None
    full_end = joined.index.max() if len(joined) else None

    # Optional user-specified analysis window (never widens beyond real data).
    win_start = win_end = None
    if window:
        win_start, win_end = window
        if win_start is not None:
            joined = joined[joined.index >= pd.Timestamp(win_start)]
        if win_end is not None:
            joined = joined[joined.index <= pd.Timestamp(win_end)]
    overlap_start = joined.index.min() if len(joined) else None
    overlap_end = joined.index.max() if len(joined) else None

    out = {
        "target_frequency": target,
        "freq_x": fx, "freq_y": fy,
        "agg_method_x": mx, "agg_method_y": my,
        "joined": joined,
        "T": int(len(joined)),
        "overlap_start": overlap_start,
        "overlap_end": overlap_end,
        "full_overlap_start": full_start,
        "full_overlap_end": full_end,
        "window_requested": [_jsonable(win_start), _jsonable(win_end)] if window else None,
        "periods_per_year": FREQ_PER_YEAR.get(target, 12),
    }
    rec = step_record(
        "Stage 1 — Frequency reconciliation", None, "Coarser-grid alignment",
        family="stationarity",
        inputs={"freq_x": fx, "freq_y": fy,
                "n_real_x": int(len(real_x)), "n_real_y": int(len(real_y)),
                "window_requested": out["window_requested"],
                "full_overlap": [_jsonable(full_start), _jsonable(full_end)]},
        formula="target = coarser(freq_X, freq_Y);  "
                "finer series aggregated into target buckets by series_type;  "
                "inner-join on shared period-end grid over the analysis window.",
        outputs={"target_frequency": target, "T_overlap": int(len(joined)),
                 "overlap_start": _jsonable(overlap_start),
                 "overlap_end": _jsonable(overlap_end)},
        assumptions=[f"X: {why_x}", f"Y: {why_y}",
                     "Trimmed each side to obs <= its last_update_date (staleness).",
                     ("Analysis window applied (subset of full overlap)."
                      if window and (win_start is not None or win_end is not None)
                      else "No user window — used full overlapping span.")],
        notes="Coarse series resampled onto its own grid (one obs/bucket -> identity).",
    )
    return out, [rec]


# --------------------------------------------------------------------------- #
# STAGE 2 — Cleaning, transforms, stationarity (ROUTES the rest)               #
# --------------------------------------------------------------------------- #
def _decide_transform(series: pd.Series, unit: str, series_type: str) -> tuple[str, str]:
    """Choose 'log', 'logit', or 'none'. Returns (transform, reason)."""
    u = unit.lower()
    x = series.values.astype(float)
    is_percent = ("percent" in u)
    is_levelish = any(t in u for t in ("baht", "usd", "satang", "unit",
                                       "transaction", "square meters")) or \
                  (series_type.lower() in ("stock", "flow") and not is_percent)

    if is_percent:
        lo, hi = np.nanmin(x), np.nanmax(x)
        # bounded percent pressed near 0/100 -> logit on the 0..1 proportion
        if 0.0 <= lo and hi <= 100.0 and (lo < 5.0 or hi > 95.0):
            return "logit", ("unit=percent, bounded in [0,100] and pressed near a "
                             "bound -> logit on p/100")
        return "none", "unit=percent but not pressed near bounds -> no transform"

    if is_levelish and np.nanmin(x) > 0 and _skew(x) > 1.0:
        return "log", "unit=level, strictly positive and right-skewed (skew>1) -> log"

    return "none", "no transform criterion met -> identity"


def _apply_transform(series: pd.Series, transform: str) -> pd.Series:
    if transform == "log":
        return np.log(series)
    if transform == "logit":
        p = (series / 100.0).clip(1e-6, 1 - 1e-6)
        return np.log(p / (1.0 - p))
    return series.copy()


def _adf_pvalue(x: np.ndarray) -> tuple[float, dict]:
    """ADF test (#1). Returns (p-value, detail dict)."""
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if not HAVE_SM or x.size < MIN_T_ADF:
        return float("nan"), {"nobs": int(x.size), "reason": "insufficient/no statsmodels"}
    stat, p, usedlag, nobs, crit, _ = adfuller(x, autolag="AIC")
    return float(p), {"adf_stat": float(stat), "usedlag": int(usedlag),
                      "nobs": int(nobs), "crit_5pct": float(crit["5%"])}


def _integration_order(series: pd.Series, max_d: int = 2) -> tuple[int, list]:
    """Difference until ADF passes (#2). Returns (d, list of per-d p-values)."""
    pvals = []
    s = series.copy()
    for d in range(max_d + 1):
        p, _ = _adf_pvalue(s.values)
        pvals.append((d, p))
        if not math.isnan(p) and p < 0.05:
            return d, pvals
        s = s.diff().dropna()
    return max_d, pvals  # treat as I(max_d) if never stationary


def stage2_transforms_stationarity(joined: pd.DataFrame, reg: dict,
                                   x_code: str, y_code: str) -> tuple[dict, list]:
    """Transforms, ADF (#1), integration order (#2), modeling-space routing."""
    recs = []
    rx, ry = reg[x_code], reg[y_code]

    tx, why_tx = _decide_transform(joined["X"], rx["unit"], rx["series_type"])
    ty, why_ty = _decide_transform(joined["Y"], ry["unit"], ry["series_type"])
    x_lvl = _apply_transform(joined["X"], tx)
    y_lvl = _apply_transform(joined["Y"], ty)

    # --- #1 ADF on (transformed) levels --------------------------------------
    px, dx_detail = _adf_pvalue(x_lvl.values)
    py, dy_detail = _adf_pvalue(y_lvl.values)
    recs.append(step_record(
        "Stage 2 — ADF stationarity", 1, TESTS[1]["name"], family="stationarity",
        inputs={"x_transform": tx, "y_transform": ty,
                "T": int(len(joined))},
        formula=r"ADF: \Delta y_t = \alpha + \beta t + \gamma y_{t-1} "
                r"+ \sum_{i=1}^{p} \delta_i \Delta y_{t-i} + \varepsilon_t;\ "
                r"H_0:\gamma=0\ (\text{unit root})",
        outputs={"adf_p_x": _jsonable(px), "adf_p_y": _jsonable(py),
                 "x_detail": _jsonable(dx_detail), "y_detail": _jsonable(dy_detail),
                 "x_stationary_level": bool(px < 0.05) if not math.isnan(px) else None,
                 "y_stationary_level": bool(py < 0.05) if not math.isnan(py) else None},
        assumptions=[f"X transform: {why_tx}", f"Y transform: {why_ty}",
                     "autolag='AIC'; constant included."],
    ))

    # --- #2 Integration order ------------------------------------------------
    dx, dx_path = _integration_order(x_lvl)
    dy, dy_path = _integration_order(y_lvl)
    d_max = max(dx, dy)
    recs.append(step_record(
        "Stage 2 — Integration order", 2, TESTS[2]["name"], family="stationarity",
        inputs={"x_transform": tx, "y_transform": ty},
        formula=r"d = \min\{k\ge 0 : \text{ADF}(\Delta^{k} z) \text{ rejects at }5\%\},"
                r"\ d_{\max}=\max(d_X,d_Y)",
        outputs={"d_X": dx, "d_Y": dy, "d_max": d_max,
                 "adf_path_x": _jsonable(dx_path), "adf_path_y": _jsonable(dy_path)},
        assumptions=["Capped at d=2.", f"d_max={d_max} sets Toda-Yamamoto augmentation."],
    ))

    # --- Modeling-space routing ----------------------------------------------
    if dx == 0 and dy == 0:
        space = "both_I0_levels"
        johansen_eligible = False
    elif dx == 1 and dy == 1:
        space = "both_I1"
        johansen_eligible = True
    else:
        space = "mixed_order"
        johansen_eligible = False

    # Stationary modeling arrays = differenced by d_max (aligned, same length).
    x_stat = x_lvl.copy()
    y_stat = y_lvl.copy()
    for _ in range(d_max):
        x_stat = x_stat.diff()
        y_stat = y_stat.diff()
    stat = pd.concat([x_stat.rename("X"), y_stat.rename("Y")], axis=1).dropna()

    recs.append(step_record(
        "Stage 2 — Modeling-space routing", None, "Branch / route", family="stationarity",
        inputs={"d_X": dx, "d_Y": dy},
        formula="route = both_I0 -> levels | both_I1 -> diff (lead-lag) + levels "
                "(long-run, Johansen eligible) | mixed -> Johansen/VECM N/A",
        outputs={"modeling_space": space, "johansen_eligible": johansen_eligible,
                 "T_levels": int(len(joined)), "T_stationary": int(len(stat))},
        assumptions=[f"Stationary arrays = series differenced {d_max}x (by d_max)."],
    ))

    out = {
        "x_transform": tx, "y_transform": ty,
        "x_levels": x_lvl, "y_levels": y_lvl,
        "levels": pd.concat([x_lvl.rename("X"), y_lvl.rename("Y")], axis=1).dropna(),
        "stationary": stat,
        "adf_p_x": px, "adf_p_y": py,
        "d_X": dx, "d_Y": dy, "d_max": d_max,
        "modeling_space": space, "johansen_eligible": johansen_eligible,
    }
    return out, recs


# --------------------------------------------------------------------------- #
# Shared VAR-via-OLS engine (used by #6 Toda-Yamamoto and #8 Breitung-Candelon)#
# --------------------------------------------------------------------------- #
def _build_var_design(Y2: np.ndarray, p: int):
    """Stack a 2-variable VAR(p) OLS design.

    Y2 columns are [X, Y]. Equation regressors per lag are ordered [X_lag, Y_lag].
    Returns (Z, targets, col_index) where col_index['x'][j] is the design column
    of X at lag j (1-based), etc. Column 0 is the constant.
    """
    T = Y2.shape[0]
    Teff = T - p
    rows_y = Y2[p:, :]                         # contemporaneous targets
    cols = [np.ones(Teff)]
    col_index = {"const": 0, "x": {}, "y": {}}
    c = 1
    for lag in range(1, p + 1):
        col_index["x"][lag] = c
        cols.append(Y2[p - lag: T - lag, 0]); c += 1
        col_index["y"][lag] = c
        cols.append(Y2[p - lag: T - lag, 1]); c += 1
    Z = np.column_stack(cols)
    return Z, rows_y, col_index, Teff


def _var_ols_equation(Z: np.ndarray, y: np.ndarray):
    """OLS for one VAR equation. Returns (beta, cov_beta, resid, sigma2)."""
    beta, resid, XtX_inv, sigma2, dof = _ols(y, Z)
    cov_beta = sigma2 * XtX_inv
    return beta, cov_beta, resid, sigma2


def _wald(beta: np.ndarray, cov: np.ndarray, idx: list[int]) -> tuple[float, int]:
    """Wald statistic that the coefficients at positions `idx` are jointly zero."""
    b = beta[idx]
    V = cov[np.ix_(idx, idx)]
    stat = float(b @ np.linalg.pinv(V) @ b)
    return stat, len(idx)


# --------------------------------------------------------------------------- #
# STAGE 3 — Lead-lag profiling                                                 #
# --------------------------------------------------------------------------- #
def _ar_filter_coeffs(x: np.ndarray, max_p: int) -> np.ndarray:
    """Fit an AR(p) (order by AIC) and return [phi_1..phi_p] (mean removed)."""
    x = x - np.nanmean(x)
    if HAVE_ARSELECT and x.size > max_p + 5:
        try:
            sel = ar_select_order(x, maxlag=max_p, trend="n", old_names=False)
            lags = sel.ar_lags or []
            p = max(lags) if lags else 1
        except Exception:
            p = min(2, max_p)
    else:
        p = min(2, max_p)
    p = max(1, int(p))
    # Yule-Walker-ish OLS estimate of phi
    T = x.size
    if T <= p + 2:
        return np.zeros(0)
    Xd = np.column_stack([x[p - i - 1: T - i - 1] for i in range(p)])
    yd = x[p:]
    phi, *_ = np.linalg.lstsq(Xd, yd, rcond=None)
    return phi


def _prewhiten(z: np.ndarray, phi: np.ndarray) -> np.ndarray:
    """Apply AR filter (1 - sum phi_i L^i) to a mean-removed series."""
    z = z - np.nanmean(z)
    p = phi.size
    if p == 0:
        return z
    T = z.size
    # whitened_t = z_t - sum_i phi_i * z_{t-i}, for t >= p
    out = np.array([z[t] - sum(phi[i] * z[t - i - 1] for i in range(p))
                    for t in range(p, T)])
    return out


def stage3_ccf(s2: dict, freq: str) -> tuple[dict, list]:
    """#3 Pre-whitened cross-correlation. Negative lag k* => X leads Y."""
    stat = s2["stationary"]
    x = stat["X"].values.astype(float)
    y = stat["Y"].values.astype(float)
    n = x.size
    ppy = FREQ_PER_YEAR.get(freq, 12)
    K = int(min(max(ppy * 1.5, 6), max(n // 4, 4), MAX_CCF_LAGS))  # ~1.5y, capped
    max_p = min(int(ppy), max(2, n // 5), MAX_LAGS)

    phi = _ar_filter_coeffs(x, max_p)
    xw = _prewhiten(x, phi)
    yw = _prewhiten(y, phi)
    m = min(xw.size, yw.size)
    xw, yw = xw[-m:], yw[-m:]
    xw = xw - xw.mean(); yw = yw - yw.mean()
    denom = math.sqrt(float(xw @ xw) * float(yw @ yw))

    lags = list(range(-K, K + 1))
    rhos = {}
    if denom > 0 and n >= MIN_T_VAR and m >= max(3 * K, 12):
        for k in lags:
            # rho(k) = corr(X_{t+k}, Y_t): k<0 => past X vs current Y => X leads
            if k < 0:
                a, b = xw[:m + k], yw[-k:]
            elif k > 0:
                a, b = xw[k:], yw[:m - k]
            else:
                a, b = xw, yw
            rhos[k] = float(np.dot(a - a.mean(), b - b.mean()) /
                            (math.sqrt(((a - a.mean()) ** 2).sum() *
                                       ((b - b.mean()) ** 2).sum()) + 1e-12))
        k_star = max(rhos, key=lambda k: abs(rhos[k]))
        peak = rhos[k_star]
        se = 1.0 / math.sqrt(m)
        status, err = "ok", None
    else:
        k_star, peak, se = None, float("nan"), float("nan")
        status, err = "could_not_compute", "insufficient overlap after pre-whitening"

    out = {"k_star": k_star, "peak_rho": peak, "se": se, "K": K,
           "x_leads": (k_star is not None and k_star < 0),
           "rhos": rhos, "ar_order": int(phi.size)}
    rec = step_record(
        "Stage 3 — Cross-correlation (pre-whitened)", 3, TESTS[3]["name"],
        family="leadlag", status=status, error=err,
        inputs={"n_stationary": int(n), "lag_window_K": K, "ar_filter_order": int(phi.size)},
        formula=r"Pre-whiten X by AR(p): \tilde x_t=x_t-\sum\phi_i x_{t-i};\ "
                r"apply same filter to Y;\ "
                r"\rho(k)=\mathrm{corr}(\tilde x_{t+k},\tilde y_t),\ k\in[-K,K];\ "
                r"k^*=\arg\max_k|\rho(k)|\ (k<0\Rightarrow X\text{ leads})",
        outputs={"k_star": k_star, "peak_rho": _jsonable(peak),
                 "approx_se": _jsonable(se), "x_leads": out["x_leads"]},
        assumptions=[f"Both series differenced by d_max before CCF.",
                     f"Lag window K={K} (~1.5y, capped at n/4).",
                     "Pre-whitening AR order chosen by AIC."],
        notes="approx 95% band ~ +/-1.96/sqrt(n).",
    )
    return out, [rec]


def stage3_irf(s2: dict, freq: str, seed: int) -> tuple[dict, list]:
    """#4 VAR impulse response; Cholesky X-first; Y response to 1-SD X shock."""
    stat = s2["stationary"]
    n = len(stat)
    ppy = FREQ_PER_YEAR.get(freq, 12)
    H = int(min(max(ppy, 6), MAX_IRF_HORIZON))
    maxlags = max(1, min(int(ppy), n // 8, MAX_LAGS))

    if not HAVE_VAR or n < MIN_T_VAR:
        rec = step_record(
            "Stage 3 — Impulse response (VAR)", 4, TESTS[4]["name"], family="leadlag",
            status="could_not_compute",
            error=f"need statsmodels VAR and T>={MIN_T_VAR} (T={n})",
            inputs={"T_stationary": int(n)},
            formula="VAR(p) -> orthogonalized IRF (Cholesky, X ordered first)",
            assumptions=["X ordered first in Cholesky decomposition."],
        )
        return {"available": False}, [rec]

    data = stat[["X", "Y"]].values
    try:
        model = VAR(data)
        sel = model.select_order(maxlags=maxlags)
        p = int(getattr(sel, "aic", maxlags) or 1)
        p = max(1, min(p, maxlags))
        res = model.fit(p)
        irf = res.irf(H)
        orth = irf.orth_irfs                       # (H+1, 2, 2)
        resp = orth[:, 1, 0]                        # Y(1) response to X(0) shock
        sd_y = float(np.std(stat["Y"].values, ddof=1)) or 1.0
        resp_std = resp / sd_y                      # standardized (per SD of Y)
        repl = MAX_BOOT_REPL if n < 1000 else 200
        try:
            lower, upper = irf.errband_mc(orth=True, repl=repl, signif=0.05, seed=seed)
            lo = lower[:, 1, 0] / sd_y
            hi = upper[:, 1, 0] / sd_y
        except Exception:
            stderr = irf.stderr(orth=True)[:, 1, 0] / sd_y
            lo = resp_std - 1.96 * stderr
            hi = resp_std + 1.96 * stderr
        h_peak = int(np.argmax(np.abs(resp_std[1:])) + 1)  # exclude impact h=0
        peak_val = float(resp_std[h_peak])
        excl_zero = bool((lo[h_peak] > 0) or (hi[h_peak] < 0))
        out = {"available": True, "var_order": p, "horizon": H,
               "peak_horizon": h_peak, "peak_response_sd": peak_val,
               "peak_sign": int(np.sign(peak_val)),
               "bands_exclude_zero_at_peak": excl_zero,
               "response_sd": resp_std.tolist(),
               "band_lo": lo.tolist(), "band_hi": hi.tolist()}
        rec = step_record(
            "Stage 3 — Impulse response (VAR)", 4, TESTS[4]["name"], family="leadlag",
            inputs={"T_stationary": int(n), "var_order_p": p, "horizon_H": H, "seed": seed},
            formula=r"VAR(p):\ Y_t=\nu+\sum_{i=1}^{p}A_iY_{t-i}+u_t;\ "
                    r"\Theta_h=\Phi_h P\ (P=\text{Cholesky},X\text{ first});\ "
                    r"\text{report }\Theta_h[Y\leftarrow X]/\mathrm{SD}(Y)",
            outputs={"peak_horizon": h_peak, "peak_response_sd": _jsonable(peak_val),
                     "peak_sign": out["peak_sign"],
                     "bands_exclude_zero_at_peak": excl_zero},
            assumptions=["Order by AIC.", "X ordered first (Cholesky).",
                         "Response standardized: divided by SD(Y).",
                         f"Bootstrap error bands ({repl} reps, fixed seed)."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record(
            "Stage 3 — Impulse response (VAR)", 4, TESTS[4]["name"], family="leadlag",
            status="could_not_compute", error=f"{type(e).__name__}: {e}",
            inputs={"T_stationary": int(n)},
            formula="VAR(p) -> orthogonalized IRF (Cholesky, X first)",
        )
        return {"available": False}, [rec]


# --------------------------------------------------------------------------- #
# STAGE 4 — Predictive content / causality                                     #
# --------------------------------------------------------------------------- #
def _select_var_order(data: np.ndarray, maxlags: int) -> int:
    if HAVE_VAR and data.shape[0] > 5 * maxlags:
        try:
            sel = VAR(data).select_order(maxlags=maxlags)
            return max(1, min(int(getattr(sel, "aic", 1) or 1), maxlags))
        except Exception:
            pass
    return max(1, min(2, maxlags))


def stage4_granger_reference(s2: dict, freq: str) -> tuple[dict, list]:
    """#5 Standard Granger causality (REFERENCE ONLY)."""
    stat = s2["stationary"]
    n = len(stat)
    ppy = FREQ_PER_YEAR.get(freq, 12)
    maxlag = max(1, min(int(ppy), n // 6, MAX_LAGS))
    if not HAVE_SM or n < MIN_T_VAR:
        rec = step_record("Stage 4 — Granger (reference)", 5, TESTS[5]["name"],
                          family="causality", status="could_not_compute",
                          error=f"need statsmodels and T>={MIN_T_VAR} (T={n})",
                          inputs={"T": int(n)},
                          formula="grangercausalitytests([Y,X], maxlag) -> ssr F-test")
        return {"available": False}, [rec]
    try:
        # column order [Y, X]: tests whether X (2nd col) Granger-causes Y (1st).
        arr = stat[["Y", "X"]].values
        res = grangercausalitytests(arr, maxlag=maxlag, verbose=False)
        best_k = min(res.keys(), key=lambda k: res[k][0]["ssr_ftest"][1])
        p = float(res[best_k][0]["ssr_ftest"][1])
        F = float(res[best_k][0]["ssr_ftest"][0])
        out = {"available": True, "lag": int(best_k), "F": F, "p_value": p}
        rec = step_record(
            "Stage 4 — Granger (reference)", 5, TESTS[5]["name"], family="causality",
            inputs={"T": int(n), "maxlag": maxlag},
            formula=r"F\text{-test on }H_0:\text{X lags add no SSR reduction in Y eq.}",
            outputs={"lag_min_p": int(best_k), "F": _jsonable(F), "p_value": _jsonable(p)},
            assumptions=["REFERENCE ONLY — Toda-Yamamoto (#6) is the level-robust test.",
                         "Reported at lag minimising p across 1..maxlag (ssr_ftest)."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 4 — Granger (reference)", 5, TESTS[5]["name"],
                          family="causality", status="could_not_compute",
                          error=f"{type(e).__name__}: {e}", inputs={"T": int(n)})
        return {"available": False}, [rec]


def stage4_toda_yamamoto(s2: dict, freq: str) -> tuple[dict, list]:
    """#6 Toda-Yamamoto: VAR in LEVELS with (k + d_max) lags; Wald on first k
    X-lags in the Y equation. Implemented manually (no grangercausalitytests)."""
    levels = s2["levels"]
    d_max = s2["d_max"]
    n = len(levels)
    ppy = FREQ_PER_YEAR.get(freq, 12)
    maxlags = max(1, min(int(ppy), n // 8, MAX_LAGS))
    Y2 = levels[["X", "Y"]].values

    if n < MIN_T_VAR:
        rec = step_record("Stage 4 — Toda-Yamamoto", 6, TESTS[6]["name"],
                          family="causality", status="could_not_compute",
                          error=f"need T>={MIN_T_VAR} (T={n})", inputs={"T": int(n)})
        return {"available": False}, [rec]
    try:
        k = _select_var_order(Y2, maxlags)             # base lag order by AIC
        p = k + d_max                                  # augmented total lags
        Z, rows_y, col_index, Teff = _build_var_design(Y2, p)
        if Teff <= Z.shape[1] + 2:
            raise ValueError(f"insufficient T_eff={Teff} for {Z.shape[1]} params")
        y_eq = rows_y[:, 1]                            # Y equation target
        beta, cov, resid, sigma2 = _var_ols_equation(Z, y_eq)
        idx = [col_index["x"][lag] for lag in range(1, k + 1)]  # FIRST k X-lags only
        stat_val, df = _wald(beta, cov, idx)
        p_value = _chi2_sf(stat_val, df)
        out = {"available": True, "k": int(k), "d_max": int(d_max),
               "total_lags": int(p), "wald_chi2": float(stat_val),
               "df": int(df), "p_value": float(p_value)}
        rec = step_record(
            "Stage 4 — Toda-Yamamoto", 6, TESTS[6]["name"], family="causality",
            inputs={"T_levels": int(n), "k_base": int(k), "d_max": int(d_max),
                    "total_lags_p": int(p), "T_eff": int(Teff)},
            formula=r"VAR in levels, order (k+d_{\max});\ Y_t=\nu+\sum_{i=1}^{k+d_{\max}}"
                    r"(a_iX_{t-i}+b_iY_{t-i})+u_t;\ "
                    r"Wald: H_0: a_1=\dots=a_k=0\ \sim\ \chi^2_k\ "
                    r"(\text{augmentation lags }k{+}1..k{+}d_{\max}\text{ left untested})",
            outputs={"wald_chi2": _jsonable(stat_val), "df": int(df),
                     "p_value": _jsonable(p_value)},
            assumptions=[f"Base order k={k} by AIC; {d_max} extra augmentation lag(s).",
                         "Wald uses OLS coeff covariance sigma^2 (Z'Z)^-1.",
                         "Only the FIRST k X-lags are tested (Toda-Yamamoto)."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 4 — Toda-Yamamoto", 6, TESTS[6]["name"],
                          family="causality", status="could_not_compute",
                          error=f"{type(e).__name__}: {e}", inputs={"T": int(n)})
        return {"available": False}, [rec]


def _discretize(v: np.ndarray, bins: int) -> np.ndarray:
    """Equiprobable binning into integer symbols."""
    qs = np.quantile(v, np.linspace(0, 1, bins + 1))
    qs[0] -= 1e-9; qs[-1] += 1e-9
    return np.clip(np.digitize(v, qs[1:-1]), 0, bins - 1)


def _transfer_entropy(x: np.ndarray, y: np.ndarray, bins: int = 4) -> float:
    """TE_{X->Y} in bits via plug-in histogram estimator, lag 1.
       TE = sum p(y1,y0,x0) log2[ p(y1|y0,x0) / p(y1|y0) ]."""
    y1 = _discretize(y[1:], bins)
    y0 = _discretize(y[:-1], bins)
    x0 = _discretize(x[:-1], bins)
    n = y1.size
    from collections import Counter
    c_y1y0x0 = Counter(zip(y1, y0, x0))
    c_y0x0 = Counter(zip(y0, x0))
    c_y1y0 = Counter(zip(y1, y0))
    c_y0 = Counter(y0)
    te = 0.0
    for (a, b, c), nabc in c_y1y0x0.items():
        p_abc = nabc / n
        p_a_given_bc = nabc / c_y0x0[(b, c)]
        p_a_given_b = c_y1y0[(a, b)] / c_y0[b]
        if p_a_given_bc > 0 and p_a_given_b > 0:
            te += p_abc * math.log2(p_a_given_bc / p_a_given_b)
    return max(te, 0.0)


def stage4_transfer_entropy(s2: dict, seed: int) -> tuple[dict, list]:
    """#7 Transfer entropy — gated on a nonlinearity check (BDS)."""
    stat = s2["stationary"]
    x = stat["X"].values.astype(float)
    y = stat["Y"].values.astype(float)
    n = x.size
    # --- nonlinearity gate (BDS on Y residual proxy) -------------------------
    triggered, bds_p = False, None
    if HAVE_BDS and n >= 40:
        try:
            res = _bds(y, max_dim=2)
            bds_p = float(np.ravel(res[1])[-1])
            triggered = bds_p < 0.05
        except Exception:
            triggered = False
    if not triggered:
        rec = step_record(
            "Stage 4 — Transfer entropy", 7, TESTS[7]["name"], family="causality",
            status="skipped",
            inputs={"T": int(n), "bds_p": _jsonable(bds_p)},
            formula="Gate: run only if BDS nonlinearity test rejects linearity (p<0.05).",
            outputs={"triggered": False},
            assumptions=["Nonlinearity gate did not fire -> TE not triggered (by design)."],
            notes="By spec, TE runs ONLY when a nonlinearity check fires.",
        )
        return {"available": False, "triggered": False, "bds_p": bds_p}, [rec]
    try:
        bins = 4
        te = _transfer_entropy(x, y, bins)
        rng = np.random.default_rng(seed)
        nsur = 300
        surr = np.empty(nsur)
        for i in range(nsur):
            xs = rng.permutation(x)
            surr[i] = _transfer_entropy(xs, y, bins)
        p = float((1 + np.sum(surr >= te)) / (1 + nsur))
        out = {"available": True, "triggered": True, "te_bits": float(te),
               "surrogate_p": p, "bds_p": bds_p, "bins": bins}
        rec = step_record(
            "Stage 4 — Transfer entropy", 7, TESTS[7]["name"], family="causality",
            inputs={"T": int(n), "bins": bins, "surrogates": nsur, "seed": seed,
                    "bds_p": _jsonable(bds_p)},
            formula=r"TE_{X\to Y}=\sum p(y_{t+1},y_t,x_t)\log_2"
                    r"\frac{p(y_{t+1}|y_t,x_t)}{p(y_{t+1}|y_t)};\ "
                    r"surrogate p from "+str(nsur)+r" X-shuffles",
            outputs={"te_bits": _jsonable(te), "surrogate_p": _jsonable(p)},
            assumptions=["Equiprobable 4-bin discretization, lag 1.",
                         "Surrogates: permute X, recompute TE (fixed seed)."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 4 — Transfer entropy", 7, TESTS[7]["name"],
                          family="causality", status="could_not_compute",
                          error=f"{type(e).__name__}: {e}", inputs={"T": int(n)})
        return {"available": False, "triggered": True}, [rec]


def stage4_spectral_granger(s2: dict, freq: str) -> tuple[dict, list]:
    """#8 Breitung-Candelon spectral Granger: Wald on cos/sin combos of X-lag
    coefficients across frequencies; flag significance in business-cycle band."""
    stat = s2["stationary"]
    n = len(stat)
    ppy = FREQ_PER_YEAR.get(freq, 12)
    maxlags = max(2, min(int(ppy), n // 8, MAX_LAGS))
    Y2 = stat[["X", "Y"]].values
    if n < MIN_T_VAR:
        rec = step_record("Stage 4 — Spectral Granger", 8, TESTS[8]["name"],
                          family="causality", status="skipped",
                          error=f"need T>={MIN_T_VAR} (T={n})", inputs={"T": int(n)},
                          formula="Breitung-Candelon frequency-domain causality")
        return {"available": False}, [rec]
    try:
        k = max(2, _select_var_order(Y2, maxlags))
        Z, rows_y, col_index, Teff = _build_var_design(Y2, k)
        y_eq = rows_y[:, 1]
        beta, cov, resid, sigma2 = _var_ols_equation(Z, y_eq)
        xidx = [col_index["x"][lag] for lag in range(1, k + 1)]
        a = beta[xidx]
        Va = cov[np.ix_(xidx, xidx)]
        # business-cycle band: periods 1.5y..8y -> angular freq grid
        omegas = np.linspace(0.01, math.pi - 0.01, 64)
        bc_lo, bc_hi = 1.5 * ppy, 8.0 * ppy           # period bounds in periods
        sig_in_band, pmin_band, freqs_out = 0, 1.0, []
        for w in omegas:
            C = np.array([[math.cos(j * w) for j in range(1, k + 1)],
                          [math.sin(j * w) for j in range(1, k + 1)]])
            Rb = C @ a
            RVR = C @ Va @ C.T
            stat_w = float(Rb @ np.linalg.pinv(RVR) @ Rb)
            pw = _chi2_sf(stat_w, 2)
            period = (2 * math.pi / w) if w > 0 else float("inf")
            in_band = bc_lo <= period <= bc_hi
            if in_band:
                sig_in_band += int(pw < 0.05)
                pmin_band = min(pmin_band, pw)
            freqs_out.append({"omega": float(w), "period": float(period),
                              "p": float(pw), "in_bc_band": bool(in_band)})
        n_band = sum(1 for f in freqs_out if f["in_bc_band"])
        out = {"available": True, "k": int(k), "min_p_in_band": float(pmin_band),
               "frac_sig_in_band": (sig_in_band / n_band) if n_band else float("nan"),
               "significant_in_bc_band": bool(pmin_band < 0.05),
               "n_freqs_in_band": int(n_band)}
        rec = step_record(
            "Stage 4 — Spectral Granger", 8, TESTS[8]["name"], family="causality",
            inputs={"T": int(n), "var_order_k": int(k),
                    "bc_band_periods": [bc_lo, bc_hi]},
            formula=r"Breitung-Candelon: at freq \omega test "
                    r"R(\omega)a=0,\ R(\omega)=\begin{bmatrix}\cos\!j\omega\\\sin\!j\omega"
                    r"\end{bmatrix};\ \mathrm{Wald}\sim\chi^2_2",
            outputs={"min_p_in_band": _jsonable(pmin_band),
                     "significant_in_bc_band": out["significant_in_bc_band"],
                     "frac_sig_in_band": _jsonable(out["frac_sig_in_band"])},
            assumptions=["Business-cycle band = periods 1.5y..8y.",
                         "a = X-lag coeffs in Y equation; Va their OLS covariance."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 4 — Spectral Granger", 8, TESTS[8]["name"],
                          family="causality", status="could_not_compute",
                          error=f"{type(e).__name__}: {e}", inputs={"T": int(n)})
        return {"available": False}, [rec]


# --------------------------------------------------------------------------- #
# STAGE 5 — Long-run (only if both I(1))                                        #
# --------------------------------------------------------------------------- #
def stage5_johansen(s2: dict, freq: str) -> tuple[dict, list]:
    """#9 Johansen cointegration (trace + max-eig vs 95% crit) -> rank r."""
    if not s2["johansen_eligible"]:
        rec = step_record("Stage 5 — Johansen", 9, TESTS[9]["name"], family="longrun",
                          status="skipped",
                          inputs={"modeling_space": s2["modeling_space"]},
                          formula="Johansen trace / max-eigenvalue test",
                          assumptions=["N/A — both series must be I(1) "
                                       f"(space={s2['modeling_space']})."])
        return {"available": False, "rank": 0}, [rec]
    levels = s2["levels"]
    n = len(levels)
    if not HAVE_VECM or n < MIN_T_JOHANSEN:
        rec = step_record("Stage 5 — Johansen", 9, TESTS[9]["name"], family="longrun",
                          status="could_not_compute",
                          error=f"need statsmodels VECM and T>={MIN_T_JOHANSEN} (T={n})",
                          inputs={"T": int(n)})
        return {"available": False, "rank": 0}, [rec]
    try:
        ppy = FREQ_PER_YEAR.get(freq, 12)
        k_ar_diff = max(1, min(int(ppy) // 2, n // 10, 4))
        jres = coint_johansen(levels[["X", "Y"]].values, det_order=0, k_ar_diff=k_ar_diff)
        trace = jres.lr1.tolist()
        maxeig = jres.lr2.tolist()
        trace_crit = jres.cvt[:, 1].tolist()           # 95%
        maxeig_crit = jres.cvm[:, 1].tolist()
        rank = int(sum(1 for i in range(len(trace)) if trace[i] > trace_crit[i]))
        out = {"available": True, "rank": rank, "k_ar_diff": int(k_ar_diff),
               "trace_stat": trace, "trace_crit_5pct": trace_crit,
               "maxeig_stat": maxeig, "maxeig_crit_5pct": maxeig_crit}
        rec = step_record(
            "Stage 5 — Johansen", 9, TESTS[9]["name"], family="longrun",
            inputs={"T": int(n), "k_ar_diff": int(k_ar_diff)},
            formula=r"\text{trace}(r)=-T\sum_{i=r+1}^{n}\ln(1-\hat\lambda_i);\ "
                    r"r=\#\{i:\text{trace}_i>\text{crit}_{95\%}\}",
            outputs={"rank": rank, "trace_stat": _jsonable(trace),
                     "trace_crit_5pct": _jsonable(trace_crit),
                     "maxeig_stat": _jsonable(maxeig)},
            assumptions=["det_order=0 (constant in CE).",
                         f"k_ar_diff={k_ar_diff}.", "Rank by trace vs 95% crit."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 5 — Johansen", 9, TESTS[9]["name"], family="longrun",
                          status="could_not_compute", error=f"{type(e).__name__}: {e}",
                          inputs={"T": len(levels)})
        return {"available": False, "rank": 0}, [rec]


def stage5_vecm_ect(s2: dict, johansen: dict, freq: str) -> tuple[dict, list]:
    """#10 VECM error-correction term on Y's equation: sign + significance."""
    if s2["modeling_space"] == "mixed_order":
        rec = step_record("Stage 5 — VECM ECT", 10, TESTS[10]["name"], family="longrun",
                          status="skipped",
                          inputs={"modeling_space": s2["modeling_space"]},
                          formula="VECM adjustment coefficient (alpha) on Y equation",
                          assumptions=["N/A — mixed integration order."])
        return {"available": False}, [rec]
    rank = johansen.get("rank", 0)
    if rank < 1:
        rec = step_record("Stage 5 — VECM ECT", 10, TESTS[10]["name"], family="longrun",
                          status="skipped", inputs={"johansen_rank": rank},
                          formula="VECM adjustment coefficient (alpha) on Y equation",
                          assumptions=["No cointegration (rank=0) -> ECT not estimated."])
        return {"available": False}, [rec]
    levels = s2["levels"]
    try:
        ppy = FREQ_PER_YEAR.get(freq, 12)
        k_ar_diff = max(1, min(int(ppy) // 2, len(levels) // 10, 4))
        model = VECM(levels[["X", "Y"]].values, k_ar_diff=k_ar_diff,
                     coint_rank=1, deterministic="ci")
        res = model.fit()
        alpha = np.ravel(res.alpha)
        alpha_y = float(alpha[1])                       # Y equation adjustment
        try:
            p_y = float(np.ravel(res.pvalues_alpha)[1])
        except Exception:
            t_y = float(np.ravel(res.tvalues_alpha)[1])
            p_y = 2 * _norm_sf(abs(t_y))
        out = {"available": True, "ect_coeff_y": alpha_y, "ect_p_y": p_y,
               "correct_sign": bool(alpha_y < 0), "k_ar_diff": int(k_ar_diff)}
        rec = step_record(
            "Stage 5 — VECM ECT", 10, TESTS[10]["name"], family="longrun",
            inputs={"johansen_rank": rank, "k_ar_diff": int(k_ar_diff)},
            formula=r"\Delta Y_t=\alpha_Y(\beta'Z_{t-1})+\sum\Gamma_i\Delta Z_{t-i}"
                    r"+\varepsilon_t;\ \text{reverting}\Leftrightarrow\alpha_Y<0",
            outputs={"ect_coeff_y": _jsonable(alpha_y), "ect_p_y": _jsonable(p_y),
                     "correct_sign": out["correct_sign"]},
            assumptions=["coint_rank=1, deterministic='ci'.",
                         "Correct sign = negative alpha on Y eq (mean reversion)."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 5 — VECM ECT", 10, TESTS[10]["name"], family="longrun",
                          status="could_not_compute", error=f"{type(e).__name__}: {e}")
        return {"available": False}, [rec]


# --------------------------------------------------------------------------- #
# STAGE 6 — Out-of-sample                                                       #
# --------------------------------------------------------------------------- #
def _oos_forecasts(x: np.ndarray, y: np.ndarray, p: int, min_train: int):
    """Recursive (expanding-origin) 1-step forecasts.
    Baseline = Y-only AR(p); Alt = AR(p) + X lags 1..p. Returns aligned arrays.

    Design matrices are built ONCE (vectorized); each origin is an O(t*k^2)
    lstsq. The number of evaluation origins is capped at MAX_OOS_ORIGINS so
    runtime stays bounded on very long (e.g. daily) samples."""
    T = y.size
    N = T - p                                  # number of usable target rows
    if N <= 0:
        return np.array([]), np.array([]), np.array([])
    # row r -> target time t = p + r; regressors are lags y[t-1..t-p], x[t-1..t-p]
    ys = y[p:]
    Ly = np.column_stack([y[p - i: T - i] for i in range(1, p + 1)])   # (N, p)
    Lx = np.column_stack([x[p - i: T - i] for i in range(1, p + 1)])   # (N, p)
    ones = np.ones((N, 1))
    Zb = np.hstack([ones, Ly])                 # baseline design
    Za = np.hstack([ones, Ly, Lx])             # alt design
    r0 = max(min_train - p, Za.shape[1] + 2)   # first forecastable row
    r0 = max(r0, N - MAX_OOS_ORIGINS)          # cap number of origins
    actual, base_fc, alt_fc = [], [], []
    for r in range(r0, N):
        bb, *_ = np.linalg.lstsq(Zb[:r], ys[:r], rcond=None)
        ba, *_ = np.linalg.lstsq(Za[:r], ys[:r], rcond=None)
        actual.append(ys[r])
        base_fc.append(float(Zb[r] @ bb))
        alt_fc.append(float(Za[r] @ ba))
    return np.asarray(actual), np.asarray(base_fc), np.asarray(alt_fc)


def stage6_oos(s2: dict, freq: str) -> tuple[dict, list]:
    """#11 relative RMSFE, #12 Clark-West, #13 Pesaran-Timmermann."""
    stat = s2["stationary"]
    x = stat["X"].values.astype(float)
    y = stat["Y"].values.astype(float)
    n = y.size
    ppy = FREQ_PER_YEAR.get(freq, 12)
    p = max(1, min(int(ppy) // 3 or 1, 6, n // 8))
    min_train = max(MIN_T_OOS // 2 + p, p + 8, n // 2)

    recs = []
    if n < MIN_T_OOS:
        for tn in (11, 12, 13):
            recs.append(step_record(f"Stage 6 — {TESTS[tn]['name']}", tn,
                        TESTS[tn]["name"], family="oos", status="could_not_compute",
                        error=f"need T>={MIN_T_OOS} (T={n})", inputs={"T": int(n)}))
        return {"available": False}, recs
    try:
        actual, base_fc, alt_fc = _oos_forecasts(x, y, p, min_train)
        if actual.size < 5:
            raise ValueError(f"only {actual.size} OOS points")
        e_b = actual - base_fc
        e_a = actual - alt_fc
        rmse_b = math.sqrt(float(np.mean(e_b ** 2)))
        rmse_a = math.sqrt(float(np.mean(e_a ** 2)))
        ratio = (rmse_a / rmse_b) if rmse_b > 0 else float("nan")

        # --- #12 Clark-West --------------------------------------------------
        f_cw = e_b ** 2 - (e_a ** 2 - (base_fc - alt_fc) ** 2)
        cw_mean = float(np.mean(f_cw))
        cw_se = float(np.std(f_cw, ddof=1) / math.sqrt(f_cw.size))
        cw_stat = cw_mean / cw_se if cw_se > 0 else float("nan")
        cw_p = _norm_sf(cw_stat) if not math.isnan(cw_stat) else float("nan")

        # --- #13 Pesaran-Timmermann -----------------------------------------
        a_sign = (actual > 0).astype(float)
        p_sign = (alt_fc > 0).astype(float)
        hit = float(np.mean((a_sign == p_sign).astype(float)))
        m = actual.size
        Py = float(np.mean(a_sign)); Px = float(np.mean(p_sign))
        Pstar = Py * Px + (1 - Py) * (1 - Px)
        var_p = Pstar * (1 - Pstar) / m
        var_pstar = (((2 * Py - 1) ** 2) * Px * (1 - Px) +
                     ((2 * Px - 1) ** 2) * Py * (1 - Py) +
                     4 * Py * Px * (1 - Py) * (1 - Px) / m) / m
        denom = var_p - var_pstar
        pt_stat = (hit - Pstar) / math.sqrt(denom) if denom > 1e-12 else float("nan")
        pt_p = _norm_sf(pt_stat) if not math.isnan(pt_stat) else float("nan")

        out = {"available": True, "n_oos": int(actual.size), "ar_order": int(p),
               "rmsfe_base": rmse_b, "rmsfe_alt": rmse_a, "rmsfe_ratio": ratio,
               "cw_stat": cw_stat, "cw_p": cw_p,
               "pt_hit_rate": hit, "pt_stat": pt_stat, "pt_p": pt_p}

        recs.append(step_record(
            "Stage 6 — Relative RMSFE", 11, TESTS[11]["name"], family="oos",
            inputs={"T": int(n), "ar_order_p": int(p), "n_oos": int(actual.size),
                    "min_train": int(min_train)},
            formula=r"\text{ratio}=\sqrt{\frac{\sum e^2_{alt}}{\sum e^2_{base}}};\ "
                    r"\text{base}=AR(p),\ \text{alt}=AR(p)+X_{t-1..t-p}",
            outputs={"rmsfe_ratio": _jsonable(ratio), "rmsfe_base": _jsonable(rmse_b),
                     "rmsfe_alt": _jsonable(rmse_a)},
            assumptions=["Recursive (expanding) origin, 1-step ahead.",
                         "Reported as a RATIO so units cancel across pairs.",
                         "Forecasting done in the stationary (d_max-differenced) space."],
        ))
        recs.append(step_record(
            "Stage 6 — Clark-West", 12, TESTS[12]["name"], family="oos",
            inputs={"n_oos": int(actual.size)},
            formula=r"f_t=e^2_{base,t}-\big(e^2_{alt,t}-(\hat y_{base}-\hat y_{alt})^2\big);"
                    r"\ CW=\bar f/\mathrm{se}(\bar f)\ (\text{one-sided})",
            outputs={"cw_stat": _jsonable(cw_stat), "cw_p": _jsonable(cw_p)},
            assumptions=["Nested-model adjustment term added back (Clark-West 2007)."],
        ))
        recs.append(step_record(
            "Stage 6 — Pesaran-Timmermann", 13, TESTS[13]["name"], family="oos",
            inputs={"n_oos": int(actual.size)},
            formula=r"PT=\dfrac{\hat P-\hat P^*}{\sqrt{\widehat{\mathrm{var}}(\hat P)"
                    r"-\widehat{\mathrm{var}}(\hat P^*)}}\sim N(0,1)",
            outputs={"hit_rate": _jsonable(hit), "pt_stat": _jsonable(pt_stat),
                     "pt_p": _jsonable(pt_p)},
            assumptions=["Directional accuracy of alt-model sign vs realised sign."],
        ))
        return out, recs
    except Exception as e:
        for tn in (11, 12, 13):
            recs.append(step_record(f"Stage 6 — {TESTS[tn]['name']}", tn,
                        TESTS[tn]["name"], family="oos", status="could_not_compute",
                        error=f"{type(e).__name__}: {e}", inputs={"T": int(n)}))
        return {"available": False}, recs


# --------------------------------------------------------------------------- #
# STAGE 7 — Stability & robustness                                             #
# --------------------------------------------------------------------------- #
def stage7_breaks(s2: dict) -> tuple[dict, list]:
    """#14 Bai-Perron-style breaks on the joint (standardized) X,Y dynamics."""
    stat = s2["stationary"]
    n = len(stat)
    if not HAVE_RUPTURES or n < MIN_T_VAR:
        rec = step_record("Stage 7 — Bai-Perron breaks", 14, TESTS[14]["name"],
                          family="stability", status="could_not_compute",
                          error=("ruptures unavailable" if not HAVE_RUPTURES
                                 else f"need T>={MIN_T_VAR} (T={n})"),
                          inputs={"T": int(n)},
                          formula="ruptures PELT (l2) on standardized [X,Y] signal")
        return {"available": False, "n_breaks": None}, [rec]
    try:
        sig = stat[["X", "Y"]].values.astype(float)
        sig = (sig - sig.mean(axis=0)) / (sig.std(axis=0) + 1e-12)
        pen = 2.0 * sig.shape[1] * math.log(n)          # BIC-like penalty
        algo = rpt.Pelt(model="l2", min_size=max(5, n // 12)).fit(sig)
        bkps = algo.predict(pen=pen)
        bkps = [b for b in bkps if b < n]               # drop the trailing endpoint
        dates = [stat.index[b].strftime("%Y-%m-%d") for b in bkps if 0 <= b < n]
        out = {"available": True, "n_breaks": len(dates), "break_dates": dates,
               "penalty": pen}
        rec = step_record(
            "Stage 7 — Bai-Perron breaks", 14, TESTS[14]["name"], family="stability",
            inputs={"T": int(n), "penalty": _jsonable(pen)},
            formula=r"\min_{\{\tau\}}\sum_{\text{segments}}\|z-\bar z_{seg}\|^2"
                    r"+\text{pen}\cdot(\#\text{breaks}),\ \text{pen}=2K\ln T",
            outputs={"n_breaks": len(dates), "break_dates": dates},
            assumptions=["Signal = standardized stationary [X,Y] (mean-shift model l2).",
                         "PELT with BIC-style penalty; min segment ~ T/12."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 7 — Bai-Perron breaks", 14, TESTS[14]["name"],
                          family="stability", status="could_not_compute",
                          error=f"{type(e).__name__}: {e}", inputs={"T": int(n)})
        return {"available": False, "n_breaks": None}, [rec]


def stage7_rolling(s2: dict, freq: str) -> tuple[dict, list]:
    """#15 Rolling-window: re-run T-Y (#6) and RMSFE ratio (#11) over windows."""
    levels = s2["levels"]
    stat = s2["stationary"]
    n = len(stat)
    ppy = FREQ_PER_YEAR.get(freq, 12)
    win = int(max(MIN_T_ROLLING_WINDOW, min(n // 2, ppy * 5)))
    step = max(1, win // 4)
    if n < win + step or win < MIN_T_ROLLING_WINDOW:
        rec = step_record("Stage 7 — Rolling-window", 15, TESTS[15]["name"],
                          family="stability", status="could_not_compute",
                          error=f"insufficient T for windowing (T={n}, win={win})",
                          inputs={"T": int(n)})
        return {"available": False}, [rec]
    try:
        ty_p, rmsfe_r, starts = [], [], []
        d_max = s2["d_max"]
        for start in range(0, n - win + 1, step):
            sub_stat = stat.iloc[start:start + win]
            sub_lvl = levels.iloc[max(0, start):start + win]
            # T-Y on this window
            sub_s2 = {"levels": sub_lvl, "stationary": sub_stat, "d_max": d_max,
                      "modeling_space": s2["modeling_space"],
                      "johansen_eligible": s2["johansen_eligible"]}
            ty_out, _ = stage4_toda_yamamoto(sub_s2, freq)
            oos_out, _ = stage6_oos(sub_s2, freq)
            if ty_out.get("available"):
                ty_p.append(ty_out["p_value"])
            if oos_out.get("available"):
                rmsfe_r.append(oos_out["rmsfe_ratio"])
            starts.append(sub_stat.index[0].strftime("%Y-%m-%d"))
        n_win = len(starts)
        pct_granger = (100.0 * np.mean([p < 0.05 for p in ty_p])) if ty_p else float("nan")
        pct_beat = (100.0 * np.mean([r < 1.0 for r in rmsfe_r])) if rmsfe_r else float("nan")
        out = {"available": True, "n_windows": n_win, "window_len": win, "step": step,
               "pct_windows_granger_sig": pct_granger,
               "pct_windows_beat_baseline": pct_beat,
               "n_ty": len(ty_p), "n_rmsfe": len(rmsfe_r)}
        rec = step_record(
            "Stage 7 — Rolling-window", 15, TESTS[15]["name"], family="stability",
            inputs={"T": int(n), "window_len": win, "step": step, "n_windows": n_win},
            formula="For each window: T-Y p-value (#6) and RMSFE ratio (#11); "
                    "report % windows with p<0.05 and % with ratio<1.",
            outputs={"pct_windows_granger_sig": _jsonable(pct_granger),
                     "pct_windows_beat_baseline": _jsonable(pct_beat),
                     "n_windows_evaluated": n_win},
            assumptions=[f"Window={win} periods, step={step}.",
                         "Sub-windows may individually be small-sample."],
        )
        return out, [rec]
    except Exception as e:
        rec = step_record("Stage 7 — Rolling-window", 15, TESTS[15]["name"],
                          family="stability", status="could_not_compute",
                          error=f"{type(e).__name__}: {e}", inputs={"T": int(n)})
        return {"available": False}, [rec]


def stage7_fdr_note(headline_pvalues: dict) -> tuple[dict, list]:
    """#16 Multiple-testing — single pair: store headline p's, mark batch-level."""
    out = {"available": True, "applies_at": "batch_level",
           "headline_pvalues": {k: _jsonable(v) for k, v in headline_pvalues.items()
                                if v is not None and not (isinstance(v, float) and math.isnan(v))}}
    rec = step_record(
        "Stage 7 — Multiple-testing (FDR)", 16, TESTS[16]["name"], family="stability",
        status="ok",
        inputs={"n_headline_p": len(out["headline_pvalues"])},
        formula=r"Benjamini-Hochberg: reject (i) where p_{(i)}\le \frac{i}{m}q;\ "
                r"Romano-Wolf if X's cross-correlated.",
        outputs={"headline_pvalues": out["headline_pvalues"],
                 "applies_at": "batch_level"},
        assumptions=["FDR is meaningful only across MANY X's tested on one Y.",
                     "Single pair -> store raw p's; use batch_fdr() across pairs."],
        notes="See module function batch_fdr(...) / romano_wolf_adjust(...).",
    )
    return out, [rec]


# --------------------------------------------------------------------------- #
# Batch-mode helpers (exposed for multi-X FDR control, test #16)               #
# --------------------------------------------------------------------------- #
def batch_fdr(pvalues: dict[str, float], q: float = 0.05) -> dict:
    """Benjamini-Hochberg across a set of pairs/tests. pvalues: {key: p}."""
    items = [(k, v) for k, v in pvalues.items()
             if v is not None and not (isinstance(v, float) and math.isnan(v))]
    m = len(items)
    if m == 0:
        return {"method": "benjamini_hochberg", "q": q, "rejected": {}, "m": 0}
    items.sort(key=lambda kv: kv[1])
    rejected, thresh = {}, 0
    for i, (k, p) in enumerate(items, start=1):
        if p <= (i / m) * q:
            thresh = i
    crit = items[thresh - 1][1] if thresh > 0 else 0.0
    for k, p in items:
        rejected[k] = bool(p <= crit)
    return {"method": "benjamini_hochberg", "q": q, "m": m,
            "critical_p": crit, "rejected": rejected}


def romano_wolf_adjust(pvalues: dict[str, float], boot_pmatrix: Optional[np.ndarray] = None,
                       q: float = 0.05) -> dict:
    """Romano-Wolf stepdown (use when X's are cross-correlated). If a bootstrap
    null p-matrix is not supplied, falls back to Holm (a valid FWER control)."""
    items = [(k, v) for k, v in pvalues.items()
             if v is not None and not (isinstance(v, float) and math.isnan(v))]
    m = len(items)
    if m == 0:
        return {"method": "holm_fallback", "q": q, "rejected": {}, "m": 0}
    items.sort(key=lambda kv: kv[1])
    rejected = {}
    for i, (k, p) in enumerate(items, start=1):
        rejected[k] = bool(p <= q / (m - i + 1))
    # enforce stepdown monotonicity
    seen_fail = False
    for k, _ in items:
        if seen_fail:
            rejected[k] = False
        elif not rejected[k]:
            seen_fail = True
    return {"method": "romano_wolf(holm_fallback)" if boot_pmatrix is None
            else "romano_wolf", "q": q, "m": m, "rejected": rejected}


# --------------------------------------------------------------------------- #
# STAGE 8a — Approximate lead time & real-time actionability                    #
# --------------------------------------------------------------------------- #
def _humanize_days(d: Optional[float]) -> str:
    if d is None:
        return "—"
    d = float(d)
    if d >= 330:
        return f"~{d / 365.25:.1f} year(s) (~{int(round(d))} days)"
    if d >= 50:
        return f"~{d / 30.44:.0f} month(s) (~{int(round(d))} days)"
    if d >= 12:
        return f"~{d / 7:.0f} week(s) (~{int(round(d))} days)"
    return f"~{int(round(d))} days"


def stage8_lead_time(ccf: dict, irf: dict, freq: str, reg: dict, x_code: str,
                     as_of=None) -> tuple[dict, list]:
    """Approximate the time by which X leads Y and test real-time usability.

    Lead time is read from the pre-whitened cross-correlation peak lag k* (test
    #3): k* < 0 => X leads by |k*| periods. It is corroborated by (or, if the CCF
    gives no clear lead, falls back to) the VAR impulse-response peak horizon
    (test #4). The lead in periods is converted to calendar time via the target
    frequency.

    Actionability: X's freshest observation is `gap` days old (today - last obs).
    If lead_time > gap, then X's latest reading still points to a Y move that has
    not yet occurred — X remains a usable leading indicator AFTER its publication
    lag is accounted for.
    """
    days_per = FREQ_DAYS.get(freq, 30.44)
    as_of = (pd.Timestamp(as_of) if as_of is not None
             else pd.Timestamp.today().normalize())

    k_star = ccf.get("k_star")
    peak = ccf.get("peak_rho")
    se = ccf.get("se")
    rhos = ccf.get("rhos") or {}
    irf_ok = bool(irf.get("available"))
    irf_h = irf.get("peak_horizon") if irf_ok else None

    # --- pick the lead estimate & judge whether it is meaningful -------------
    lead_periods, basis, meaningful = None, None, False
    if k_star is not None and k_star < 0:
        lead_periods = -int(k_star)
        basis = "pre-whitened CCF peak lag k*"
        meaningful = peak is not None and abs(peak) >= 0.30
    elif k_star is None and irf_h is not None and irf_h > 0:
        lead_periods = int(irf_h)
        basis = "VAR IRF peak horizon (CCF gave no clear lead)"
        meaningful = bool(irf.get("bands_exclude_zero_at_peak"))

    lead_days = (lead_periods * days_per) if lead_periods else None

    # approximate band: negative lags whose |rho| is within ~1 SE of the peak
    band = None
    if lead_periods and rhos and se and peak is not None:
        thr = abs(peak) - se
        near = [-k for k, r in rhos.items() if k < 0 and abs(r) >= thr]
        if near:
            band = [min(near), max(near)]

    corroborated = (irf_h is not None and lead_periods is not None
                    and abs(irf_h - lead_periods) <= max(1, 0.5 * lead_periods))

    # --- publication-lag gap on X (the predictor we would act on) ------------
    last_obs = reg[x_code].get("last_real_date")
    gap_days = None
    if last_obs is not None and not pd.isna(last_obs):
        gap_days = max(0, int((as_of - pd.Timestamp(last_obs)).days))

    exceeds = (lead_days is not None and gap_days is not None and lead_days > gap_days)
    actionable = bool(meaningful and exceeds)

    out = {
        "available": lead_periods is not None,
        "lead_periods": lead_periods,
        "lead_days": lead_days,
        "lead_human": _humanize_days(lead_days) if lead_days else
                      "no clear lead (X does not lead Y)",
        "lead_band_periods": band,
        "basis": basis,
        "peak_rho": _jsonable(peak),
        "meaningful_lead": meaningful,
        "irf_peak_horizon": irf_h,
        "irf_corroborated": bool(corroborated),
        "last_obs_date": _jsonable(last_obs),
        "as_of_date": as_of.strftime("%Y-%m-%d"),
        "publication_gap_days": gap_days,
        "lead_exceeds_publication_gap": bool(exceeds),
        "actionable_leading_indicator": actionable,
    }
    rec = step_record(
        "Stage 8 — Lead time & real-time actionability", None,
        "Approximate lead time", family="leadlag",
        status="ok" if out["available"] else "skipped",
        inputs={"ccf_k_star": k_star, "ccf_peak_rho": _jsonable(peak),
                "irf_peak_horizon": irf_h, "target_frequency": freq,
                "days_per_period": round(days_per, 2),
                "x_last_obs": _jsonable(last_obs), "as_of": out["as_of_date"]},
        formula=r"\text{lead}=|k^*|\ \text{periods}\times \text{days/period};\ "
                r"\text{actionable} \Leftrightarrow \text{lead}_{days} > "
                r"(\text{today}-\text{last obs}_X)",
        outputs={"lead_periods": lead_periods, "lead_days": _jsonable(lead_days),
                 "lead_human": out["lead_human"], "lead_band_periods": band,
                 "publication_gap_days": gap_days,
                 "lead_exceeds_publication_gap": out["lead_exceeds_publication_gap"],
                 "actionable_leading_indicator": actionable},
        assumptions=[
            f"Lead basis: {basis or 'none — X does not lead'}.",
            "Meaningful lead requires |rho|>=0.30 (CCF) or IRF bands excluding 0.",
            "Publication gap uses X's last real observation vs today (as_of).",
            "Compares X's lead against ITS OWN data staleness (the signal we act on)."],
        notes="Derived (not a new estimator): reuses CCF #3 and IRF #4. Negative "
              "k* = X leads. Actionable = the lead outlives X's publication lag.",
    )
    return out, [rec]


# --------------------------------------------------------------------------- #
# Mechanical threshold comparisons (File 3 only — NOT a verdict)               #
# --------------------------------------------------------------------------- #
def _pass(test_number: int, res: dict, ccf: dict = None) -> Optional[bool]:
    """Mechanical pass_relative_to_threshold (bool) — pure comparison, no verdict."""
    try:
        if test_number == 1:
            return None  # ADF reported per series in routing, not a single bool
        if test_number == 3:
            return bool(res.get("x_leads") and abs(res.get("peak_rho", 0)) >= 0.30)
        if test_number == 4:
            return bool(res.get("peak_horizon", 0) > 0 and
                        res.get("bands_exclude_zero_at_peak"))
        if test_number == 5:
            return bool(res.get("p_value", 1) < 0.05)
        if test_number == 6:
            return bool(res.get("p_value", 1) < 0.05)
        if test_number == 7:
            return bool(res.get("triggered") and res.get("te_bits", 0) > 0 and
                        res.get("surrogate_p", 1) < 0.05)
        if test_number == 8:
            return bool(res.get("significant_in_bc_band"))
        if test_number == 9:
            return bool(res.get("rank", 0) >= 1)
        if test_number == 10:
            return bool(res.get("correct_sign") and res.get("ect_p_y", 1) < 0.05)
        if test_number == 11:
            r = res.get("rmsfe_ratio")
            return bool(r is not None and not math.isnan(r) and r <= 0.95)
        if test_number == 12:
            return bool(res.get("cw_p", 1) < 0.05)
        if test_number == 13:
            return bool(res.get("pt_hit_rate", 0) >= 0.60 and res.get("pt_p", 1) < 0.05)
        if test_number == 14:
            nb = res.get("n_breaks")
            return bool(nb is not None and nb <= 1)
        if test_number == 15:
            return bool(res.get("pct_windows_granger_sig", 0) >= 70 and
                        res.get("pct_windows_beat_baseline", 0) >= 60)
        if test_number == 16:
            return None  # batch-level
    except Exception:
        return None
    return None


# --------------------------------------------------------------------------- #
# Plot for File 1                                                              #
# --------------------------------------------------------------------------- #
def _plot_pair_png(joined: pd.DataFrame, reg: dict, x_code: str, y_code: str) -> Optional[str]:
    """Dual-axis raw + z-scored overlay of the aligned pair -> base64 PNG."""
    if not HAVE_MPL or len(joined) == 0:
        return None
    try:
        rx, ry = reg[x_code], reg[y_code]
        idx = joined.index
        fig, (ax1, ax3) = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
        # (top) dual-axis raw
        ax1.plot(idx, joined["X"], color="#1f77b4", lw=1.6, label=f"X: {x_code}")
        ax1.set_ylabel(f"X — {rx['unit'] or 'level'}", color="#1f77b4", fontsize=9)
        ax1.tick_params(axis="y", labelcolor="#1f77b4")
        ax2 = ax1.twinx()
        ax2.plot(idx, joined["Y"], color="#d62728", lw=1.6, label=f"Y: {y_code}")
        ax2.set_ylabel(f"Y — {ry['unit'] or 'level'}", color="#d62728", fontsize=9)
        ax2.tick_params(axis="y", labelcolor="#d62728")
        ax1.set_title(f"Aligned series (dual axis)\n"
                      f"X: {rx['series_name'][:55]}\nY: {ry['series_name'][:55]}",
                      fontsize=9, loc="left")
        ax1.grid(True, alpha=0.25)
        # (bottom) z-scored overlay (lead-lag visible on one scale)
        zx = (joined["X"] - joined["X"].mean()) / (joined["X"].std() + 1e-12)
        zy = (joined["Y"] - joined["Y"].mean()) / (joined["Y"].std() + 1e-12)
        ax3.plot(idx, zx, color="#1f77b4", lw=1.4, label="X (z-score)")
        ax3.plot(idx, zy, color="#d62728", lw=1.4, label="Y (z-score)")
        ax3.axhline(0, color="0.6", lw=0.8)
        ax3.set_ylabel("z-score", fontsize=9)
        ax3.set_title("Standardized overlay (comparable scale)", fontsize=9, loc="left")
        ax3.grid(True, alpha=0.25)
        ax3.legend(loc="upper left", fontsize=8, ncol=2)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
        plt.close(fig)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# HTML -> PDF export (final step). Uses any installed Chromium-family browser  #
# (Chrome / Chromium / Edge) headlessly to render the CSS, the embedded plot   #
# and the native MathML. Cross-platform: on Windows this finds the pre-installed#
# Microsoft Edge, so NO install / extension / permission change is needed.     #
# If no browser is found, the HTML reports are still written (Print->Save-as-  #
# PDF from any browser reproduces the PDF).                                     #
# --------------------------------------------------------------------------- #
def _chrome_candidates() -> list:
    """Candidate browser executables across macOS / Windows / Linux."""
    cands = [os.environ.get("CHROME_BIN")]
    # macOS
    cands += [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    # Windows — Edge ships with Windows 10/11, so PDF works out of the box
    for root in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("LOCALAPPDATA", "")):
        if not root:
            continue
        cands.append(os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"))
        cands.append(os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"))
    # anything on PATH (Linux and otherwise)
    cands += ["google-chrome", "google-chrome-stable", "chromium",
              "chromium-browser", "microsoft-edge", "msedge", "chrome",
              "chrome.exe", "msedge.exe"]
    return cands


def _find_chrome() -> Optional[str]:
    for c in _chrome_candidates():
        if not c:
            continue
        if os.path.isabs(c) and os.path.exists(c):
            return c
        w = shutil.which(c)
        if w:
            return w
    return None


def _html_to_pdf(html_path: str, pdf_path: str) -> tuple[Optional[str], Optional[str]]:
    """Convert an HTML file to PDF. Returns (pdf_path|None, engine|None).

    Robust against headless-Chrome's habit of finishing the PDF write slightly
    after the process returns: we poll for a stable output file and clean up any
    orphaned render process.
    """
    chrome = _find_chrome()
    if chrome:
        tmp = tempfile.mkdtemp(prefix="li_pdf_")
        proc = None
        try:
            if os.path.exists(pdf_path):
                try:
                    os.remove(pdf_path)
                except OSError:
                    pass
            # Content is fully static (MathML + embedded PNG) so Chrome can print
            # on the load event — no virtual-time-budget (which hangs on any
            # pending network) and no CDN dependency.
            file_uri = pathlib.Path(os.path.abspath(html_path)).as_uri()  # win-safe
            cmd = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
                   "--no-first-run", "--no-default-browser-check",
                   "--no-pdf-header-footer", f"--user-data-dir={tmp}",
                   f"--print-to-pdf={pdf_path}", file_uri]
            popen_kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            if os.name == "posix":                 # own process group (POSIX only)
                popen_kw["start_new_session"] = True
            proc = subprocess.Popen(cmd, **popen_kw)
            # Chrome often does NOT exit after --print-to-pdf, so don't wait on it:
            # poll for the output file to appear and stop growing, then move on.
            last, stable = -1, 0
            deadline = time.time() + 40
            while time.time() < deadline:
                exited = proc.poll() is not None
                if os.path.exists(pdf_path):
                    sz = os.path.getsize(pdf_path)
                    if sz > 800 and sz == last:
                        stable += 1
                        if stable >= 3 or exited:   # size steady ~1s -> done
                            break
                    else:
                        stable, last = 0, sz
                elif exited:                        # process gone, no file -> fail
                    break
                time.sleep(0.3)
            if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 800:
                return pdf_path, os.path.basename(chrome)
        except Exception:
            pass
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    if os.name == "posix" and hasattr(os, "killpg"):
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    else:                          # Windows / no process groups
                        proc.kill()
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            shutil.rmtree(tmp, ignore_errors=True)
    try:                                    # offline fallback (no JS -> raw LaTeX)
        from weasyprint import HTML as _WPHTML
        _WPHTML(filename=html_path).write_pdf(pdf_path)
        if os.path.exists(pdf_path):
            return pdf_path, "weasyprint"
    except Exception:
        pass
    return None, None


# --------------------------------------------------------------------------- #
# Output assembly (Stage 8)                                                    #
# --------------------------------------------------------------------------- #
def _fmt(v, nd=4):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        if math.isnan(v):
            return "—"
        if abs(v) >= 1e4 or (abs(v) < 1e-3 and v != 0):
            return f"{v:.3e}"
        return f"{v:.{nd}f}"
    return str(v)


def _scores_for(test_number: int, results: dict) -> str:
    """Human label of scores for File 1's score column."""
    r = results
    tn = test_number
    if tn == 1:
        return (f"ADF p(X)={_fmt(r['s2']['adf_p_x'])}, "
                f"p(Y)={_fmt(r['s2']['adf_p_y'])}")
    if tn == 2:
        return f"d_X={r['s2']['d_X']}, d_Y={r['s2']['d_Y']}, d_max={r['s2']['d_max']}"
    if tn == 3:
        c = r["ccf"]
        if c.get("k_star") is None:
            return "could not compute"
        return f"|ρ|={_fmt(abs(c['peak_rho']),3)} at k*={c['k_star']} ({'X leads' if c['x_leads'] else 'X lags/contemp'})"
    if tn == 4:
        i = r["irf"]
        if not i.get("available"):
            return "could not compute"
        return (f"peak {_fmt(i['peak_response_sd'],3)} SD at h={i['peak_horizon']}, "
                f"bands exclude 0: {_fmt(i['bands_exclude_zero_at_peak'])}")
    if tn == 5:
        g = r["granger_ref"]
        return "could not compute" if not g.get("available") else \
            f"F={_fmt(g['F'],3)}, p={_fmt(g['p_value'])} (lag {g['lag']})"
    if tn == 6:
        t = r["ty"]
        return "could not compute" if not t.get("available") else \
            f"χ²={_fmt(t['wald_chi2'],3)}, df={t['df']}, p={_fmt(t['p_value'])}"
    if tn == 7:
        t = r["te"]
        if not t.get("triggered"):
            return "not triggered (linear)"
        return "could not compute" if not t.get("available") else \
            f"TE={_fmt(t['te_bits'],4)} bits, surrogate p={_fmt(t['surrogate_p'])}"
    if tn == 8:
        s = r["spectral"]
        return "skipped/NA" if not s.get("available") else \
            f"min p in BC band={_fmt(s['min_p_in_band'])}, sig={_fmt(s['significant_in_bc_band'])}"
    if tn == 9:
        j = r["johansen"]
        return "N/A (not both I(1))" if not j.get("available") else \
            f"rank r={j['rank']}, trace={[_fmt(t,2) for t in j['trace_stat']]} vs crit {[_fmt(t,2) for t in j['trace_crit_5pct']]}"
    if tn == 10:
        v = r["vecm"]
        return "N/A" if not v.get("available") else \
            f"α_Y={_fmt(v['ect_coeff_y'],4)} (sign {'-' if v['correct_sign'] else '+'}), p={_fmt(v['ect_p_y'])}"
    if tn == 11:
        o = r["oos"]
        return "could not compute" if not o.get("available") else \
            f"ratio={_fmt(o['rmsfe_ratio'],3)} (alt {_fmt(o['rmsfe_alt'],3)} / base {_fmt(o['rmsfe_base'],3)})"
    if tn == 12:
        o = r["oos"]
        return "could not compute" if not o.get("available") else \
            f"CW={_fmt(o['cw_stat'],3)}, p={_fmt(o['cw_p'])}"
    if tn == 13:
        o = r["oos"]
        return "could not compute" if not o.get("available") else \
            f"hit={_fmt(100*o['pt_hit_rate'],1)}%, PT p={_fmt(o['pt_p'])}"
    if tn == 14:
        b = r["breaks"]
        return "could not compute" if not b.get("available") else \
            f"{b['n_breaks']} break(s)" + (f": {', '.join(b['break_dates'])}" if b['break_dates'] else "")
    if tn == 15:
        w = r["rolling"]
        return "could not compute" if not w.get("available") else \
            f"{_fmt(w['pct_windows_granger_sig'],0)}% Granger sig, {_fmt(w['pct_windows_beat_baseline'],0)}% beat baseline ({w['n_windows']} win)"
    if tn == 16:
        return "applies at batch level (store p's; use batch_fdr across X's)"
    return "—"


def _build_score_report_html(meta_hdr: dict, results: dict, flags: list,
                             reg: dict, plot_b64: Optional[str]) -> str:
    esc = _html.escape
    fams_order = ["stationarity", "leadlag", "causality", "longrun", "oos", "stability"]
    rows_by_fam: dict[str, list] = {f: [] for f in fams_order}
    for tn in sorted(TESTS):
        t = TESTS[tn]
        rows_by_fam[t["family"]].append(
            f"<tr><td>#{tn} {esc(t['name'])}</td><td>{esc(t['measures'])}</td>"
            f"<td>{esc(_scores_for(tn, results))}</td><td>{esc(t['threshold'])}</td></tr>")
    tables = []
    for f in fams_order:
        body = "\n".join(rows_by_fam[f])
        tables.append(
            f"<h3>{esc(FAMILIES[f])}</h3>"
            f"<table><colgroup><col class='c1'><col class='c2'><col class='c3'>"
            f"<col class='c4'></colgroup>"
            f"<thead><tr><th>Test</th><th>What it measures</th>"
            f"<th>Score(s)</th><th>Reference threshold</th></tr></thead>"
            f"<tbody>{body}</tbody></table>")
    flag_html = ("<span class='flag'>" +
                 "</span> <span class='flag'>".join(esc(f) for f in flags) +
                 "</span>") if flags else "<em>none</em>"
    # Task 3: explain what each raised flag means.
    if flags:
        _items = "".join(f"<li><span class='flag'>{esc(f)}</span> "
                         f"{esc(explain_flag(f))}</li>" for f in flags)
        flag_expl_html = (f"<div class='flagbox'><b>What these flags mean</b>"
                          f"<ul>{_items}</ul></div>")
    else:
        flag_expl_html = ""
    # Approximate lead time & real-time actionability block
    lt = results.get("lead_time", {})
    if lt.get("available"):
        act = lt.get("actionable_leading_indicator")
        verdict = ("<span class='yes'>YES — still usable in real time</span>"
                   if act else
                   "<span class='no'>no — lead does not outlast X's publication lag</span>")
        band = lt.get("lead_band_periods")
        band_txt = (f" (approx {band[0]}–{band[1]} periods)"
                    if band and band[0] != band[1] else "")
        corr = ", corroborated by IRF" if lt.get("irf_corroborated") else ""
        lead_html = (
            "<div class='leadbox'>"
            f"<div><b>Approximate lead time:</b> {esc(lt['lead_human'])}"
            f"{esc(band_txt)} <span class='sub2'>· basis: "
            f"{esc(str(lt.get('basis')))}{esc(corr)}</span></div>"
            f"<div><b>X publication lag:</b> {lt.get('publication_gap_days')} days "
            f"(last obs {esc(str(lt.get('last_obs_date')))} → today "
            f"{esc(str(lt.get('as_of_date')))})</div>"
            f"<div><b>Leading indicator after removing publication lag:</b> "
            f"{verdict}</div></div>")
    else:
        lead_html = ("<div class='leadbox'><b>Approximate lead time:</b> "
                     "no clear lead detected (X does not lead Y).</div>")
    H = {k: (esc(v) if isinstance(v, str) else v) for k, v in meta_hdr.items()}
    meta_hdr = H
    img_html = (f"<img src='data:image/png;base64,{plot_b64}' style='max-width:100%'/>"
                if plot_b64 else "<em>plot unavailable</em>")
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Leading-Indicator Score Report</title>
<style>
 html,body{{margin:0;background:#fafbfc;}}
 *{{-webkit-print-color-adjust:exact;print-color-adjust:exact;}}
 body{{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1a1a1a;}}
 .wrap{{max-width:1150px;margin:0 auto;padding:24px 28px 48px;}}
 h1{{font-size:21px;margin:0 0 4px;}} h3{{margin-top:26px;color:#222;border-bottom:2px solid #eee;padding-bottom:4px;}}
 table{{border-collapse:collapse;width:100%;margin-top:8px;font-size:13px;table-layout:fixed;}}
 th,td{{border:1px solid #ddd;padding:6px 9px;text-align:left;vertical-align:top;
   overflow-wrap:anywhere;word-break:break-word;}}
 th{{background:#f4f6f8;}}
 /* column widths: Test | measures | scores | threshold */
 col.c1{{width:21%;}} col.c2{{width:26%;}} col.c3{{width:31%;}} col.c4{{width:22%;}}
 /* highlight the Score(s) column so it stands out from the rest */
 thead th:nth-child(3){{background:#ede9fe;color:#5b21b6;}}
 tbody td:nth-child(3){{background:#f5f3ff;font-weight:600;color:#4c1d95;
   box-shadow:inset 3px 0 0 #7c3aed,inset -3px 0 0 #7c3aed;}}
 .hdr{{background:#f9fafb;border:1px solid #e3e6e8;border-radius:8px;padding:12px 16px;font-size:13px;}}
 .hdr > div{{margin:3px 0;}}
 .hdr b{{display:inline-block;min-width:160px;color:#444;}}
 .flag{{display:inline-block;background:#fde68a;color:#7a5b00;border-radius:4px;padding:2px 8px;margin:2px;font-size:12px;font-weight:600;}}
 .flagbox{{background:#fffdf5;border:1px solid #f5e6b8;border-radius:8px;padding:10px 16px;margin-top:10px;font-size:13px;}}
 .flagbox ul{{margin:6px 0 0;padding-left:18px;}} .flagbox li{{margin:4px 0;}}
 .leadbox{{background:#f5f3ff;border:1px solid #ddd6fe;border-left:4px solid #7c3aed;border-radius:8px;padding:10px 16px;margin-top:12px;font-size:13px;}}
 .leadbox > div{{margin:3px 0;}} .leadbox .sub2{{color:#6b7280;font-size:12px;}}
 .leadbox .yes{{color:#166534;font-weight:700;}} .leadbox .no{{color:#9a3412;font-weight:700;}}
 img{{max-width:100%;height:auto;border:1px solid #eee;border-radius:6px;}}
 .note{{color:#666;font-size:12px;margin-top:18px;}}
</style></head><body><div class="wrap">
<h1>Leading-Indicator Score Report</h1>
<p class="note">No pass/fail verdict is computed here, and a candidate does <b>not</b> need to clear
 every threshold. These reference thresholds <b>grade the strength</b> of each score (strong / moderate /
 weak); whether the series qualifies as a leading indicator is decided separately by the permissive
 lead-mode gate, which a candidate can pass on partial evidence — the global mode needs only <b>2 of its
 3</b> criteria, and the inflection / spike / directional / window modes each stand alone. Thresholds
 reflect the 2026-07-13 calibration (loosened).</p>
<div class="hdr">
 <div><b>X (candidate leader):</b> {meta_hdr['x_code']} — {meta_hdr['x_name']}</div>
 <div><b>Y (target):</b> {meta_hdr['y_code']} — {meta_hdr['y_name']}</div>
 <div><b>Target frequency:</b> {meta_hdr['target_frequency']}</div>
 <div><b>Aggregation:</b> X={meta_hdr['agg_x']}, Y={meta_hdr['agg_y']}</div>
 <div><b>Sample T:</b> {meta_hdr['T']} ({meta_hdr['overlap_start']} → {meta_hdr['overlap_end']})</div>
 <div><b>Transforms:</b> X={meta_hdr['tx']}, Y={meta_hdr['ty']}</div>
 <div><b>Integration:</b> d_X={meta_hdr['d_X']}, d_Y={meta_hdr['d_Y']}, d_max={meta_hdr['d_max']}</div>
 <div><b>Modeling space:</b> {meta_hdr['modeling_space']}</div>
 <div><b>Flags:</b> {flag_html}</div>
 <div><b>Random seed:</b> {meta_hdr['seed']}</div>
</div>
{flag_expl_html}
<h3>Lead time &amp; real-time actionability</h3>
{lead_html}
<h3>Pair plot</h3>
{img_html}
{''.join(tables)}
<p class="note">Generated {meta_hdr['generated']} · schema {SCHEMA_VERSION}. Negative CCF lag k* ⇒ X leads Y.</p>
</div></body></html>"""


def _looks_like_latex(s: str) -> bool:
    """Heuristic: backslash commands / TeX markers => render as math."""
    return ("\\" in s) or ("^" in s) or ("_{" in s)


def _fmt_g(v) -> str:
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return "—"
        return f"{v:.6g}"
    return str(v)


def _kv_table(d: dict) -> str:
    """Render a flat-ish dict as a readable key/value HTML table."""
    if not d:
        return "<p class='muted'>—</p>"
    rows = []
    for k, v in d.items():
        if isinstance(v, bool):
            val = "yes" if v else "no"
        elif isinstance(v, (dict, list, tuple)):
            val = f"<code>{_html.escape(json.dumps(_jsonable(v)))}</code>"
        elif isinstance(v, float):
            val = _html.escape(_fmt_g(v))
        else:
            val = _html.escape(str(v))
        rows.append(f"<tr><th>{_html.escape(str(k))}</th><td>{val}</td></tr>")
    return "<table class='kv'>" + "".join(rows) + "</table>"


def _formula_html(formula: str) -> str:
    """Render a formula as native MathML (LaTeX ones) or plain monospace text.
    MathML needs no JavaScript or network — it prints correctly straight to PDF."""
    if _looks_like_latex(formula) and HAVE_L2MML:
        try:
            return f"<div class='formula math'>{_latex2mathml(formula)}</div>"
        except Exception:
            pass                            # fall through to readable raw text
    return f"<div class='formula plain'>{_html.escape(formula)}</div>"


# --------------------------------------------------------------------------- #
# Flag explanations (Task 3) — one plain sentence per flag                      #
# --------------------------------------------------------------------------- #
FLAG_EXPLANATIONS = {
    "small_sample":
        "Fewer than 40 aligned observations — every test has low statistical "
        "power here, so treat the scores as indicative rather than conclusive.",
    "mixed_order":
        "X and Y have different integration orders, so the long-run "
        "cointegration tests (Johansen #9, VECM #10) do not apply and are "
        "marked N/A.",
    "TE_not_triggered":
        "The nonlinearity pre-check (BDS) did not fire, so transfer entropy "
        "(#7) was deliberately skipped — by design it only runs when the "
        "relationship looks nonlinear.",
    "no_overlap":
        "X and Y share no dates with real observations, so no test could be "
        "computed for this pair.",
    "freq_mismatch":
        "The series' actual observation spacing does not match the frequency "
        "declared in its metadata, so that declared frequency (and any "
        "aggregation based on it) may be unreliable.",
    "actionable_leading_indicator":
        "X's estimated lead over Y is longer than the gap between X's most "
        "recent observation and today — so even after X's publication lag, X "
        "still points to a not-yet-realised move in Y (usable in real time).",
}


def explain_flag(flag: str) -> str:
    """Human-readable meaning of a raised flag (handles the [CODE] suffix)."""
    base = flag.split("[")[0]
    return FLAG_EXPLANATIONS.get(base, "No description available for this flag.")


# --------------------------------------------------------------------------- #
# Per-step pseudo-code (how the data that goes IN becomes the score) and the    #
# rationale for reading each score (Task 2). Keyed by test number, or by a      #
# short stage key for the non-test stage steps.                                 #
# --------------------------------------------------------------------------- #
PSEUDOCODE = {
    "registry":
        "for each of X, Y:\n"
        "    real = series.dropna()                 # NaNs are non-observations\n"
        "    modal = median(diff(real.dates)) in days\n"
        "    freq_inferred = nearest_bucket(modal)   # daily..yearly\n"
        "    mismatch if freq_inferred != metadata.frequency\n"
        "    record n_obs, first/last date, staleness = last_update - last_obs",
    "reconcile":
        "target_freq = coarser(freq_X, freq_Y)       # never upsample coarse side\n"
        "for the finer series: group into target periods, aggregate by type\n"
        "    flow->SUM  stock->LAST  rate/ratio/index->MEAN  stock%->MEAN\n"
        "trim each side to dates <= last_update_date  # staleness\n"
        "apply user analysis window [start,end] if given\n"
        "joined = inner_join(X_agg, Y_agg) on the shared period-end grid",
    1:  "z = transform(series)             # log/logit/none, decided this stage\n"
        "stat, p = ADF(z, autolag='AIC')   # H0: unit root (non-stationary)\n"
        "stationary := p < 0.05",
    2:  "d = 0;  z = level\n"
        "while ADF(z).p >= 0.05 and d < 2:\n"
        "    z = diff(z);  d += 1\n"
        "compute d_X, d_Y independently;  d_max = max(d_X, d_Y)",
    "routing":
        "if d_X==0 and d_Y==0:      space = levels\n"
        "elif d_X==1 and d_Y==1:    space = both_I1   (Johansen eligible)\n"
        "else:                      space = mixed     (Johansen/VECM N/A)\n"
        "stationary_arrays = difference each series d_max times",
    3:  "fit AR(p*) to X (order by AIC) -> filter coefficients phi\n"
        "xw = whiten(X, phi);  yw = whiten(Y, phi)    # SAME filter both sides\n"
        "for k in [-K .. K]:\n"
        "    rho[k] = corr(xw shifted by k, yw)\n"
        "k* = argmax_k |rho[k]|;   X leads Y  <=>  k* < 0",
    4:  "fit VAR(p) on [X, Y] (order by AIC)\n"
        "orthogonalize (Cholesky) with X ordered FIRST\n"
        "trace Y's response to a +1 SD shock in X over horizons 0..H\n"
        "standardize: response / SD(Y);  bootstrap 500 reps -> 95% bands\n"
        "peak = argmax over h>0 of |response|;  significant if bands exclude 0",
    5:  "for lag in 1..maxlag:\n"
        "    grangercausalitytests([Y, X], lag) -> ssr F-test p\n"
        "report the lag with the smallest p        # REFERENCE only (see #6)",
    6:  "k = VAR order by AIC on the LEVELS\n"
        "fit VAR(k + d_max) on levels [X, Y] by OLS\n"
        "Wald: are the FIRST k X-lag coeffs in the Y equation jointly 0?\n"
        "    (the d_max augmentation lags are included but NOT tested)\n"
        "chi2 with df=k  ->  p   (p<0.05 => X Granger-causes Y)",
    7:  "if BDS(Y).p >= 0.05:  skip  # relationship is linear -> gate off\n"
        "else:\n"
        "    discretize X, Y into 4 equiprobable bins\n"
        "    TE = sum p(y1,y0,x0) * log2[ p(y1|y0,x0) / p(y1|y0) ]\n"
        "    surrogate p from 300 shuffles of X",
    8:  "fit VAR(k) on stationary [X, Y];  a = X-lag coeffs in the Y equation\n"
        "for angular frequency omega in grid:\n"
        "    R(omega) = [cos(j*omega); sin(j*omega)] for j=1..k\n"
        "    Wald( R(omega) a = 0 ) ~ chi2(2)  ->  p(omega)\n"
        "flag significant if min p over business-cycle band (1.5-8y) < 0.05",
    9:  "require both series I(1)\n"
        "coint_johansen(levels, det_order=0, k_ar_diff)\n"
        "rank r = number of trace stats exceeding the 95% critical value",
    10: "require cointegration rank r >= 1\n"
        "fit VECM(levels, coint_rank=r)\n"
        "alpha_Y = adjustment coefficient on the Y equation\n"
        "Y mean-reverts to equilibrium  <=>  alpha_Y < 0 and significant",
    11: "work in the stationary space;  AR order p\n"
        "recursive expanding origin, 1-step-ahead:\n"
        "    base_fc = AR(p) on Y only\n"
        "    alt_fc  = AR(p) on Y + lags of X\n"
        "ratio = RMSFE(alt) / RMSFE(base)      # < 1 => X improves forecasts",
    12: "per period: f = e_base^2 - ( e_alt^2 - (base_fc - alt_fc)^2 )\n"
        "CW = mean(f) / se(mean(f))            # one-sided normal test",
    13: "hit = mean( sign(alt_fc) == sign(actual) )\n"
        "PT = (hit - hit_expected_if_independent) / sqrt(var-diff) ~ N(0,1)",
    14: "signal = standardized stationary [X, Y]\n"
        "PELT (L2 cost) with BIC-style penalty 2*K*ln(T)\n"
        "-> number of structural breaks + their dates",
    15: "slide a ~5y window across the sample (step = window/4)\n"
        "in each window: rerun T-Y (#6) and the RMSFE ratio (#11)\n"
        "report % windows Granger-significant and % beating the baseline",
    16: "single pair: store the raw headline p-values (nothing to correct yet)\n"
        "across many X on one Y: batch_fdr = Benjamini-Hochberg at level q\n"
        "    (use Romano-Wolf when the X's are cross-correlated)",
    "leadtime":
        "lead_periods = |k*| from CCF (#3)   # or IRF peak horizon if CCF blank\n"
        "lead_days = lead_periods * days_per_period(target_freq)\n"
        "gap_days = today(as_of) - X.last_observation_date   # publication lag\n"
        "meaningful = (|rho| >= 0.30) or (IRF bands exclude 0)\n"
        "actionable = meaningful AND (lead_days > gap_days)",
}

INTERPRETATION = {
    "registry":
        "Fixes each series' true frequency, type and coverage so the later "
        "aggregation and staleness handling are correct — a wrong frequency "
        "here would corrupt every downstream score.",
    "reconcile":
        "Puts X and Y on the same clock WITHOUT ever inventing data for the "
        "coarser series; this aligned, overlap-only sample is the basis for "
        "every comparison that follows.",
    "routing":
        "Integration orders decide which models are even valid — mixing "
        "stationary and non-stationary series would produce spurious scores, "
        "so this branch protects the whole battery.",
    1:  "A low ADF p (<0.05) means no unit root, so the series can be modeled "
        "in levels; otherwise it must be differenced first (see #2).",
    2:  "d is how many differences make a series stationary; d_max sets the "
        "valid model space and adds the Toda-Yamamoto augmentation lags.",
    3:  "A large |rho| at a NEGATIVE lag k* is direct evidence X moves before "
        "Y by |k*| periods — the core leading-indicator signal. A peak at "
        "k>=0 means X does not lead.",
    4:  "If Y's response to an X shock peaks at a horizon > 0 with bands "
        "excluding zero, X's movements propagate into Y over time — behaviour "
        "consistent with a leading indicator.",
    5:  "Reference only: a standard Granger p<0.05 hints X helps predict Y, "
        "but it is not robust to unit roots — trust Toda-Yamamoto (#6).",
    6:  "A T-Y p<0.05 means X's past adds predictive information about Y even "
        "after accounting for Y's own past and integration order — this is the "
        "robust causality-direction evidence X->Y.",
    7:  "Positive transfer entropy with a low surrogate p means information "
        "flows X->Y beyond linear structure; only meaningful once the "
        "nonlinearity gate has fired.",
    8:  "Significance inside the business-cycle band means the X->Y link sits "
        "at the cyclical frequencies (1.5-8y) where a macro leading indicator "
        "should operate.",
    9:  "A cointegration rank >=1 means X and Y share a stable long-run "
        "equilibrium, so deviations should be corrected over time (see #10).",
    10: "A negative, significant error-correction coefficient on Y means Y "
        "moves back toward its long-run relationship with X — X anchors "
        "Y's level.",
    11: "A relative RMSFE below 1 (ideally <=0.95) means adding X genuinely "
        "improves out-of-sample forecasts of Y versus a Y-only model — the "
        "practical pay-off test of a leading indicator.",
    12: "A significant Clark-West statistic confirms the forecast gain from X "
        "is statistically real, not sampling noise, correcting for the extra "
        "parameters the alt model uses.",
    13: "A directional hit rate >=60% with low p means X helps predict the "
        "SIGN of Y's next move — useful even when the magnitude is noisy.",
    14: "Few or no breaks means the X,Y dynamics are stable through time; many "
        "breaks warn that any leading relationship may be regime-dependent.",
    15: "A high share of windows that are Granger-significant AND beat the "
        "baseline means the relationship holds across sub-periods, not just on "
        "the full sample — the anti-overfitting check.",
    16: "FDR matters only when screening many candidate X's against one Y; it "
        "flags which headline results survive correction for multiple testing.",
    "leadtime":
        "The lead time is how far in advance X moves before Y (from the CCF "
        "peak). It only becomes a *usable* signal today if it is longer than "
        "X's publication lag — otherwise, by the time X's data arrives, the Y "
        "move it predicted has already happened. 'Actionable' means the lead "
        "outlives that lag.",
}


def _step_key(rec: dict):
    """Map a step record to its PSEUDOCODE / INTERPRETATION key."""
    if rec["test_number"]:
        return rec["test_number"]
    s = rec["stage"].lower()
    if "registry" in s or "ingest" in s:
        return "registry"
    if "reconcil" in s:
        return "reconcile"
    if "routing" in s:
        return "routing"
    if "lead time" in s or "actionability" in s:
        return "leadtime"
    return None


def _sample_rows(df: Optional[pd.DataFrame], head: int = 6, tail: int = 6) -> dict:
    """Head+tail sample of a date-indexed frame -> {columns, rows, n}."""
    if df is None or len(df) == 0:
        return {"columns": [], "rows": [], "n": 0}
    show = df if len(df) <= head + tail else pd.concat([df.head(head), df.tail(tail)])
    rows = []
    for idx, row in show.iterrows():
        r = {"date": pd.Timestamp(idx).strftime("%Y-%m-%d")}
        for c in df.columns:
            v = row[c]
            r[str(c)] = None if pd.isna(v) else round(float(v), 6)
        rows.append(r)
    return {"columns": ["date"] + [str(c) for c in df.columns],
            "rows": rows, "n": int(len(df))}


def _build_data_samples(s1: dict, s2: dict) -> dict:
    """Sample columns of the ACTUAL data used, at each transformation stage."""
    return {
        "raw_aligned": _sample_rows(s1.get("joined")),
        "transformed": _sample_rows(s2.get("levels")),
        "stationary": _sample_rows(s2.get("stationary")),
        "transform_x": s2.get("x_transform", "none"),
        "transform_y": s2.get("y_transform", "none"),
        "d_max": s2.get("d_max", 0),
    }


def _data_table_html(sample: dict) -> str:
    if not sample or not sample.get("rows"):
        return "<p class='muted'>—</p>"
    cols = sample["columns"]
    thead = "".join(f"<th>{_html.escape(c)}</th>" for c in cols)
    body = ""
    for r in sample["rows"]:
        cells = ""
        for c in cols:
            v = r.get(c)
            cells += f"<td>{_html.escape(v) if isinstance(v, str) else _fmt_g(v)}</td>"
        body += f"<tr>{cells}</tr>"
    note = f"<span class='muted'>(first 6 &amp; last 6 of {sample['n']} rows)</span>"
    return (f"<table class='kv data'><thead><tr>{thead}</tr></thead>"
            f"<tbody>{body}</tbody></table>{note}")


def _samples_section_html(ds: dict) -> str:
    if not ds:
        return ""
    dx = ds.get("d_max", 0)
    diff_lbl = "levels (no differencing)" if dx == 0 else f"differenced {dx}×"
    return (
        "<section class='card data-card'>"
        "<h3>0. Data used — sample columns</h3>"
        "<div class='fam'>The exact aligned series fed into the tests, at each "
        "transformation stage. Every downstream number traces back to these.</div>"
        "<div class='lbl'>Raw aligned pair (coarse grid, before transforms)</div>"
        + _data_table_html(ds["raw_aligned"]) +
        f"<div class='lbl'>Transformed levels (X: {_html.escape(ds['transform_x'])}, "
        f"Y: {_html.escape(ds['transform_y'])})</div>"
        + _data_table_html(ds["transformed"]) +
        f"<div class='lbl'>Stationary modelling arrays ({diff_lbl})</div>"
        + _data_table_html(ds["stationary"]) +
        "</section>")


def _flags_section_html(flags: list) -> str:
    if not flags:
        return ("<section class='card'><h3>Flags</h3>"
                "<p class='note'>No flags raised for this pair.</p></section>")
    items = "".join(
        f"<li><span class='flagchip'>{_html.escape(f)}</span> "
        f"{_html.escape(explain_flag(f))}</li>" for f in flags)
    return (f"<section class='card'><h3>Flags raised ({len(flags)})</h3>"
            f"<ul class='flags'>{items}</ul></section>")


def _build_backlog_html(meta_hdr: dict, step_records: list,
                        data_samples: Optional[dict] = None,
                        flags: Optional[list] = None) -> str:
    """File 2 — a styled, human-readable, fully traceable HTML ledger. Formulas
    render as native MathML (no JS/network); each step also shows the actual
    data sample, pseudo-code (data -> outcome), and how to read the score."""
    esc = _html.escape
    badge_color = {"ok": "#1a7f37", "could_not_compute": "#b35900", "skipped": "#6e7781"}
    toc, sections = [], []
    for i, rec in enumerate(step_records, start=1):
        tag = f" · test #{rec['test_number']}" if rec["test_number"] else ""
        anchor = f"step{i}"
        title = f"{i}. {esc(rec['stage'])}{tag}"
        color = badge_color.get(rec["status"], "#6e7781")
        toc.append(f"<li><a href='#{anchor}'>{title}</a> "
                   f"<span class='dot' style='background:{color}'></span></li>")
        parts = [f"<section id='{anchor}' class='card'>"]
        parts.append(f"<h3>{title} "
                     f"<span class='badge' style='background:{color}'>"
                     f"{esc(rec['status'])}</span></h3>")
        if rec["family_label"]:
            parts.append(f"<div class='fam'>{esc(rec['family_label'])}</div>")
        if rec["error"]:
            parts.append(f"<div class='err'>{esc(str(rec['error']))}</div>")
        key = _step_key(rec)
        parts.append("<div class='lbl'>Input</div>" + _kv_table(rec["inputs"]))
        pc = PSEUDOCODE.get(key)
        if pc:
            parts.append("<div class='lbl'>Pseudo-code — how this data becomes the "
                         f"result</div><pre class='pseudo'>{esc(pc)}</pre>")
        if rec["formula"]:
            parts.append("<div class='lbl'>Formula</div>" + _formula_html(rec["formula"]))
        parts.append("<div class='lbl'>Output</div>" + _kv_table(rec["outputs"]))
        interp = INTERPRETATION.get(key)
        if interp:
            parts.append("<div class='lbl'>How to read this score — rationale</div>"
                         f"<p class='interp'>{esc(interp)}</p>")
        if rec["assumptions"]:
            items = "".join(f"<li>{esc(a)}</li>" for a in rec["assumptions"])
            parts.append("<div class='lbl'>Assumptions / Decisions</div>"
                         f"<ul class='asm'>{items}</ul>")
        if rec["notes"]:
            parts.append(f"<div class='lbl'>Notes</div><p class='note'>{esc(rec['notes'])}</p>")
        parts.append("</section>")
        sections.append("\n".join(parts))

    data_section = _samples_section_html(data_samples) if data_samples else ""
    flags_section = _flags_section_html(flags or [])

    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Calculation Backlog — {esc(meta_hdr['x_code'])} → {esc(meta_hdr['y_code'])}</title>
<style>
 *{{-webkit-print-color-adjust:exact;print-color-adjust:exact;}}
 body{{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;margin:0;
   color:#1a1a1a;background:#fafbfc;}}
 .wrap{{max-width:1100px;margin:0 auto;padding:28px 32px 60px;}}
 h1{{font-size:22px;margin:0 0 4px;}}
 .sub{{color:#555;font-size:13px;margin-bottom:18px;}}
 .sub code{{background:#eef1f4;padding:1px 5px;border-radius:4px;}}
 .toc{{background:#fff;border:1px solid #e3e6e8;border-radius:10px;padding:12px 18px;
   columns:2;column-gap:32px;font-size:13px;margin-bottom:26px;}}
 .toc ul{{margin:0;padding-left:18px;}} .toc li{{margin:3px 0;}}
 .toc a{{color:#0a58ca;text-decoration:none;}} .toc a:hover{{text-decoration:underline;}}
 .dot{{display:inline-block;width:8px;height:8px;border-radius:50%;vertical-align:middle;}}
 .card{{background:#fff;border:1px solid #e3e6e8;border-radius:10px;padding:16px 20px;
   margin-bottom:18px;box-shadow:0 1px 2px rgba(0,0,0,.03);}}
 .card h3{{margin:0 0 6px;font-size:15px;}}
 .badge{{color:#fff;font-size:11px;font-weight:700;border-radius:5px;padding:2px 8px;
   margin-left:6px;vertical-align:middle;letter-spacing:.02em;}}
 .fam{{color:#6e7781;font-size:12px;margin-bottom:10px;}}
 .err{{background:#fff3cd;border:1px solid #ffe69c;color:#7a5b00;border-radius:6px;
   padding:6px 10px;font-size:12px;margin:6px 0;font-family:ui-monospace,Menlo,monospace;
   white-space:pre-wrap;}}
 .lbl{{font-weight:700;font-size:12px;text-transform:uppercase;letter-spacing:.04em;
   color:#57606a;margin:14px 0 4px;}}
 table.kv{{border-collapse:collapse;width:100%;font-size:13px;}}
 table.kv th,table.kv td{{border:1px solid #e9ecef;padding:5px 9px;text-align:left;
   vertical-align:top;}}
 table.kv th{{background:#f6f8fa;width:230px;font-weight:600;color:#333;}}
 table.kv code{{font-size:12px;word-break:break-word;}}
 .formula{{border:1px solid #e3e6e8;border-left:3px solid #7c3aed;border-radius:6px;
   padding:10px 14px;background:#fcfdff;overflow-x:auto;}}
 .formula.math math{{font-size:1.15em;}}
 .formula.plain{{font-family:ui-monospace,Menlo,monospace;font-size:13px;
   white-space:pre-wrap;color:#1f2937;}}
 ul.asm{{margin:4px 0;font-size:13px;}} ul.asm li{{margin:2px 0;}}
 .note{{font-size:13px;color:#444;background:#f6f8fa;border-radius:6px;padding:6px 10px;}}
 .muted{{color:#8a929b;font-size:12px;}}
 pre.pseudo{{background:#0f172a;color:#e2e8f0;border-radius:6px;padding:11px 14px;
   font-family:ui-monospace,Menlo,monospace;font-size:12.5px;line-height:1.5;
   overflow-x:auto;white-space:pre;margin:2px 0;}}
 p.interp{{font-size:13px;color:#33333a;background:#f5f3ff;border-left:3px solid #7c3aed;
   border-radius:0 6px 6px 0;padding:8px 12px;margin:2px 0;}}
 .data-card{{border-left:4px solid #0a58ca;}}
 table.kv.data th{{width:auto;text-align:right;background:#eef2ff;}}
 table.kv.data td{{text-align:right;font-family:ui-monospace,Menlo,monospace;font-size:12px;}}
 table.kv.data td:first-child,table.kv.data th:first-child{{text-align:left;}}
 ul.flags{{margin:4px 0;font-size:13px;padding-left:18px;}} ul.flags li{{margin:5px 0;}}
 .flagchip{{display:inline-block;background:#fde68a;color:#7a5b00;border-radius:4px;
   padding:1px 7px;font-size:12px;font-weight:700;margin-right:4px;}}
</style></head><body><div class="wrap">
<h1>Calculation Backlog</h1>
<div class="sub">Step-by-step validatable ledger · every number is reproducible from the
 listed inputs, data sample &amp; formula.<br>
 <b>X:</b> <code>{esc(meta_hdr['x_code'])}</code> {esc(str(meta_hdr['x_name']))} &nbsp;→&nbsp;
 <b>Y:</b> <code>{esc(meta_hdr['y_code'])}</code> {esc(str(meta_hdr['y_name']))}<br>
 <b>Target frequency:</b> {esc(meta_hdr['target_frequency'])} ·
 <b>T:</b> {meta_hdr['T']} · <b>seed:</b> {meta_hdr['seed']} ·
 <b>generated:</b> {esc(meta_hdr['generated'])}</div>
<div class="toc"><ul>{''.join(toc)}</ul></div>
{flags_section}
{data_section}
{''.join(sections)}
</div></body></html>"""


def _build_agent_json(meta_hdr: dict, results: dict, flags: list, reg: dict,
                      headline_pvalues: dict) -> dict:
    s2 = results["s2"]
    per_test = {}
    # map test_number -> its result subdict
    res_map = {
        3: ("ccf", results["ccf"]), 4: ("irf", results["irf"]),
        5: ("granger_ref", results["granger_ref"]), 6: ("ty", results["ty"]),
        7: ("te", results["te"]), 8: ("spectral", results["spectral"]),
        9: ("johansen", results["johansen"]), 10: ("vecm", results["vecm"]),
        14: ("breaks", results["breaks"]), 15: ("rolling", results["rolling"]),
    }
    oos = results["oos"]
    for tn, t in TESTS.items():
        entry = {"name": t["name"], "stage": t.get("family"), "family": t["family"],
                 "family_label": FAMILIES[t["family"]], "threshold": t["threshold"]}
        if tn in (11, 12, 13):
            entry["scores"] = _jsonable(oos) if oos.get("available") else {"available": False}
            entry["pass_relative_to_threshold"] = _pass(tn, oos)
        elif tn in res_map:
            _, sub = res_map[tn]
            entry["scores"] = _jsonable(sub)
            entry["pass_relative_to_threshold"] = _pass(tn, sub)
        elif tn == 1:
            entry["scores"] = {"adf_p_x": _jsonable(s2["adf_p_x"]),
                               "adf_p_y": _jsonable(s2["adf_p_y"])}
            entry["pass_relative_to_threshold"] = None
        elif tn == 2:
            entry["scores"] = {"d_X": s2["d_X"], "d_Y": s2["d_Y"], "d_max": s2["d_max"]}
            entry["pass_relative_to_threshold"] = None
        elif tn == 16:
            entry["scores"] = _jsonable(results["fdr"])
            entry["pass_relative_to_threshold"] = None
        per_test[f"test_{tn}"] = entry

    ccf = results["ccf"]
    lt = results.get("lead_time", {})
    signal_profile = {
        "lead_direction": ("X_leads_Y" if ccf.get("x_leads")
                           else ("X_lags_or_contemp" if ccf.get("k_star") is not None
                                 else None)),
        "lead_length_k_star": ccf.get("k_star"),
        "approx_lead_time_periods": lt.get("lead_periods"),
        "approx_lead_time_days": _jsonable(lt.get("lead_days")),
        "approx_lead_time_human": lt.get("lead_human"),
        "publication_gap_days": lt.get("publication_gap_days"),
        "lead_exceeds_publication_gap": lt.get("lead_exceeds_publication_gap"),
        "actionable_leading_indicator": lt.get("actionable_leading_indicator"),
        "peak_ccf_rho": _jsonable(ccf.get("peak_rho")),
        "oos_improvement_ratio": _jsonable(oos.get("rmsfe_ratio")) if oos.get("available") else None,
        "directional_hit_rate": _jsonable(oos.get("pt_hit_rate")) if oos.get("available") else None,
        "stability_pct_windows_granger_sig": _jsonable(
            results["rolling"].get("pct_windows_granger_sig")) if results["rolling"].get("available") else None,
        "stability_pct_windows_beat_baseline": _jsonable(
            results["rolling"].get("pct_windows_beat_baseline")) if results["rolling"].get("available") else None,
        "n_structural_breaks": results["breaks"].get("n_breaks"),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "generated": meta_hdr["generated"],
        "seed": meta_hdr["seed"],
        "pair": {
            "x_code": meta_hdr["x_code"], "x_name": meta_hdr["x_name"],
            "y_code": meta_hdr["y_code"], "y_name": meta_hdr["y_name"],
            "x_meta": _jsonable(reg[meta_hdr["x_code"]]),
            "y_meta": _jsonable(reg[meta_hdr["y_code"]]),
        },
        "routing": {
            "target_frequency": meta_hdr["target_frequency"],
            "agg_method_x": meta_hdr["agg_x"], "agg_method_y": meta_hdr["agg_y"],
            "transform_x": meta_hdr["tx"], "transform_y": meta_hdr["ty"],
            "T": meta_hdr["T"], "overlap_start": meta_hdr["overlap_start"],
            "overlap_end": meta_hdr["overlap_end"],
            "d_X": s2["d_X"], "d_Y": s2["d_Y"], "d_max": s2["d_max"],
            "modeling_space": s2["modeling_space"],
            "johansen_eligible": s2["johansen_eligible"],
            "cointegration_rank": results["johansen"].get("rank"),
        },
        "flags": flags,
        "flags_explained": {f: explain_flag(f) for f in flags},
        "tests": per_test,
        "lead_time": _jsonable(results.get("lead_time", {})),
        "signal_profile": signal_profile,
        "headline_pvalues": {k: _jsonable(v) for k, v in headline_pvalues.items()},
        "fdr": _jsonable(results["fdr"]),
        "library_gaps": _LIB_GAPS,
        "note": "pass_relative_to_threshold is a MECHANICAL comparison, not a verdict.",
    }


# --------------------------------------------------------------------------- #
# Entry point                                                                  #
# --------------------------------------------------------------------------- #
def run_pair(data_path: str, meta_path: str, x_code: str, y_code: str,
             out_dir: Optional[str] = None, seed: int = DEFAULT_SEED,
             start_date=None, end_date=None, as_of=None) -> dict:
    """Run the full X->Y leading-indicator battery and write the output files.

    start_date / end_date optionally restrict the analysis timeframe (either may
    be None; default is the full overlapping span).

    Returns a dict of file paths:
        {"score_report": <pdf|html>, "calculation_backlog": <pdf|html>,
         "agent_summary": <json>,
         "html": {...}, "pdf": {...}}          # explicit per-format paths
    The top-level score_report / calculation_backlog point to the PDF when it
    could be produced, else to the HTML.
    """
    np.random.seed(seed)
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(data_path)) or ".",
                                       "outputs", f"{x_code}__{y_code}")
    os.makedirs(out_dir, exist_ok=True)

    meta = load_metadata(meta_path)
    df = load_pair_data(data_path, x_code, y_code)

    step_records: list[dict] = []
    flags: list[str] = []

    # Stage 0
    reg, recs = stage0_ingest(df, meta, x_code, y_code)
    step_records += recs
    for code in (x_code, y_code):
        if reg[code]["frequency_mismatch"]:
            flags.append(f"freq_mismatch[{code}]")

    # Stage 1
    window = (start_date, end_date) if (start_date or end_date) else None
    s1, recs = stage1_reconcile(df, reg, x_code, y_code, window=window)
    step_records += recs
    T = s1["T"]
    if T == 0:
        # No overlap at all — emit minimal outputs and stop gracefully.
        flags.append("no_overlap")
    freq = s1["target_frequency"]
    if 0 < T < 40:
        flags.append("small_sample")

    # Stage 2
    if T > 0:
        s2, recs = stage2_transforms_stationarity(s1["joined"], reg, x_code, y_code)
        step_records += recs
        if s2["modeling_space"] == "mixed_order":
            flags.append("mixed_order")
    else:
        # build an empty-ish s2 so downstream skips cleanly
        s2 = {"x_transform": "none", "y_transform": "none",
              "levels": pd.DataFrame(columns=["X", "Y"]),
              "stationary": pd.DataFrame(columns=["X", "Y"]),
              "adf_p_x": float("nan"), "adf_p_y": float("nan"),
              "d_X": 0, "d_Y": 0, "d_max": 0,
              "modeling_space": "no_overlap", "johansen_eligible": False}

    def _run(fn, *a):
        try:
            return fn(*a)
        except Exception as e:           # belt-and-braces; stages also self-guard
            return ({"available": False},
                    [step_record("Stage (wrapper)", None, fn.__name__,
                                 status="could_not_compute",
                                 error=f"{type(e).__name__}: {e}\n" +
                                       traceback.format_exc(limit=2))])

    # Stage 3
    ccf, recs = _run(stage3_ccf, s2, freq); step_records += recs
    irf, recs = _run(stage3_irf, s2, freq, seed); step_records += recs
    # Stage 4
    granger_ref, recs = _run(stage4_granger_reference, s2, freq); step_records += recs
    ty, recs = _run(stage4_toda_yamamoto, s2, freq); step_records += recs
    te, recs = _run(stage4_transfer_entropy, s2, seed); step_records += recs
    if not te.get("triggered"):
        flags.append("TE_not_triggered")
    spectral, recs = _run(stage4_spectral_granger, s2, freq); step_records += recs
    # Stage 5
    johansen, recs = _run(stage5_johansen, s2, freq); step_records += recs
    vecm, recs = _run(stage5_vecm_ect, s2, johansen, freq); step_records += recs
    # Stage 6
    oos, recs = _run(stage6_oos, s2, freq); step_records += recs
    # Stage 7
    breaks, recs = _run(stage7_breaks, s2); step_records += recs
    rolling, recs = _run(stage7_rolling, s2, freq); step_records += recs

    headline_pvalues = {
        "granger_ref_p": granger_ref.get("p_value"),
        "toda_yamamoto_p": ty.get("p_value"),
        "spectral_min_p_bc": spectral.get("min_p_in_band"),
        "vecm_ect_p": vecm.get("ect_p_y"),
        "clark_west_p": oos.get("cw_p"),
        "pesaran_timmermann_p": oos.get("pt_p"),
        "transfer_entropy_surrogate_p": te.get("surrogate_p"),
    }
    fdr, recs = _run(stage7_fdr_note, headline_pvalues); step_records += recs

    # Stage 8a — approximate lead time & real-time actionability (derived)
    lead_time, recs = _run(stage8_lead_time, ccf, irf, freq, reg, x_code, as_of)
    step_records += recs
    if lead_time.get("actionable_leading_indicator"):
        flags.append("actionable_leading_indicator")

    results = {
        "s2": s2, "ccf": ccf, "irf": irf, "granger_ref": granger_ref, "ty": ty,
        "te": te, "spectral": spectral, "johansen": johansen, "vecm": vecm,
        "oos": oos, "breaks": breaks, "rolling": rolling, "fdr": fdr,
        "lead_time": lead_time,
    }

    meta_hdr = {
        "x_code": x_code, "x_name": reg[x_code]["series_name"],
        "y_code": y_code, "y_name": reg[y_code]["series_name"],
        "target_frequency": freq, "agg_x": s1["agg_method_x"], "agg_y": s1["agg_method_y"],
        "T": T, "overlap_start": _jsonable(s1["overlap_start"]),
        "overlap_end": _jsonable(s1["overlap_end"]),
        "tx": s2["x_transform"], "ty": s2["y_transform"],
        "d_X": s2["d_X"], "d_Y": s2["d_Y"], "d_max": s2["d_max"],
        "modeling_space": s2["modeling_space"], "seed": seed,
        "generated": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    # ---- Stage 8: assemble & write the three files --------------------------
    plot_b64 = _plot_pair_png(s1["joined"], reg, x_code, y_code) if T > 0 else None
    html = _build_score_report_html(meta_hdr, results, flags, reg, plot_b64)
    data_samples = _build_data_samples(s1, s2)
    backlog = _build_backlog_html(meta_hdr, step_records, data_samples, flags)
    agent = _build_agent_json(meta_hdr, results, flags, reg, headline_pvalues)

    p_html = os.path.join(out_dir, "score_report.html")
    p_backlog = os.path.join(out_dir, "calculation_backlog.html")
    p_json = os.path.join(out_dir, "agent_summary.json")
    with open(p_html, "w", encoding="utf-8") as f:
        f.write(html)
    with open(p_backlog, "w", encoding="utf-8") as f:
        f.write(backlog)
    with open(p_json, "w", encoding="utf-8") as f:
        json.dump(agent, f, indent=2)

    # ---- Final step: HTML -> PDF --------------------------------------------
    p_score_pdf, _ = _html_to_pdf(p_html, os.path.join(out_dir, "score_report.pdf"))
    p_backlog_pdf, _ = _html_to_pdf(p_backlog,
                                    os.path.join(out_dir, "calculation_backlog.pdf"))

    return {
        "score_report": p_score_pdf or p_html,
        "calculation_backlog": p_backlog_pdf or p_backlog,
        "agent_summary": p_json,
        "html": {"score_report": p_html, "calculation_backlog": p_backlog},
        "pdf": {"score_report": p_score_pdf, "calculation_backlog": p_backlog_pdf},
    }


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #
def _main(argv=None):
    ap = argparse.ArgumentParser(
        description="Leading-Indicator Score Extraction Pipeline (X -> Y).")
    ap.add_argument("--data", default="./data.csv", help="path to wide data CSV")
    ap.add_argument("--meta", default="./metadata.csv", help="path to metadata CSV")
    ap.add_argument("--x", required=True, help="X series_code (candidate leader)")
    ap.add_argument("--y", required=True, help="Y series_code (target)")
    ap.add_argument("--out", default=None, help="output directory")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--start", default=None, help="analysis window start (YYYY-MM-DD)")
    ap.add_argument("--end", default=None, help="analysis window end (YYYY-MM-DD)")
    ap.add_argument("--as-of", default=None, dest="as_of",
                    help="'today' for the publication-lag check (default: now)")
    args = ap.parse_args(argv)
    paths = run_pair(args.data, args.meta, args.x, args.y, out_dir=args.out,
                     seed=args.seed, start_date=args.start, end_date=args.end,
                     as_of=args.as_of)
    print("Wrote:")
    for k in ("score_report", "calculation_backlog", "agent_summary"):
        print(f"  {k:20s} {paths[k]}")
    if not paths["pdf"]["score_report"]:
        print("  (PDF export unavailable — no Chrome/Chromium/Edge or weasyprint found; "
              "HTML kept.)")
    return paths


if __name__ == "__main__":
    _main()

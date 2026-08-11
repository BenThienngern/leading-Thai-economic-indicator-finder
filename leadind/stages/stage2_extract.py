"""Stage 2 — Data extraction (no LLM; spec §3).

For each candidate X: use data/all_series.csv if present; otherwise fetch via
extract.py exactly as its README documents. Record the last observation date
(for publication lag) and mark candidates whose data can't be fetched or is too
short as data_unavailable — reported, never silently dropped.
"""
from __future__ import annotations

import threading
from typing import Optional

from ..config import RunConfig
from .. import data_io

MIN_OBS_IN_WINDOW = 24  # need at least ~2y of monthly overlap to score a pair

# extract.py's all_series.csv / series_metadata.csv upsert is read-the-whole-file,
# merge, write-the-whole-file-back — NOT safe under concurrent writers. Phase A runs
# candidates concurrently (ThreadPoolExecutor), so two simultaneous fetches can race:
# thread B reads the CSV before thread A's write lands, then B's write clobbers A's
# newly-added column (a lost update) even though extract_series() reported success
# for both. Verified 2026-07-14 (reproduced the race; confirmed against real runs —
# it silently downgraded genuinely-available series like EIRPPIM00090 to
# data_unavailable). Serialize every fetch call in-process to close it.
_FETCH_LOCK = threading.Lock()


def _window_obs(code: str, cfg: RunConfig) -> int:
    try:
        s = data_io.load_series_window(code, cfg.start, cfg.end)
    except KeyError:
        return 0
    return int(len(s))


def _coverage(code: str) -> Optional[tuple[str, str, int]]:
    """Full-history coverage (first_iso, last_iso, n_obs) for a series, or None."""
    try:
        s = data_io.load_series(code)
    except KeyError:
        return None
    if s.empty:
        return None
    return (s.index.min().date().isoformat(), s.index.max().date().isoformat(), int(len(s)))


def ensure_series(x_code: str, cfg: RunConfig, allow_fetch: bool = True) -> dict:
    """Ensure X is available locally; fetch via extract.py if needed.

    Returns a status dict: source in {local, fetched, unavailable}.
    """
    # invalidate the cached loader view if we fetch mid-run
    if data_io.series_exists(x_code):
        n = _window_obs(x_code, cfg)
        if n >= MIN_OBS_IN_WINDOW:
            return _ok(x_code, "local", cfg, n)
        # present but too short over the window -> still report what we have

    if not allow_fetch:
        n = _window_obs(x_code, cfg)
        if n >= MIN_OBS_IN_WINDOW:
            return _ok(x_code, "local", cfg, n)
        return _unavailable(x_code, f"only {n} obs in window; fetch disabled")

    # Attempt a fetch via extract.py (needs BOT_CLIENT_ID).
    try:
        import extract  # project-root module
    except Exception as e:  # pragma: no cover
        return _unavailable(x_code, f"extract.py import failed: {e}")

    # Fetch the series' FULL available history (not just the run window) so that
    # (a) the column is reusable for any window and (b) a coverage gap can be
    # diagnosed precisely instead of masquerading as a fetch failure. Locked: see
    # _FETCH_LOCK above — the CSV upsert inside extract_series is not concurrency-safe.
    try:
        with _FETCH_LOCK:
            summary = extract.extract_series([x_code], start=None, end=cfg.end)
    except Exception as e:
        return _unavailable(x_code, f"extract_series raised: {e}")

    # bust the wide-CSV caches so the freshly written column is visible
    _reset_data_caches()

    if x_code in (summary.get("failed") or {}):
        # Empty across the entire history, or an API/network/auth error — a genuine
        # fetch failure (not a windowing artefact).
        return _unavailable(x_code, f"BOT fetch failed: {summary['failed'][x_code]}")

    n = _window_obs(x_code, cfg)
    if n >= MIN_OBS_IN_WINDOW:
        return _ok(x_code, "fetched", cfg, n)

    # Real data came back, but too little of it falls inside the run window. Report
    # the series' actual coverage so a discontinued/renamed series is legible — this
    # is NOT a fetch failure, the fetch worked.
    cov = _coverage(x_code)
    if cov:
        first, last, total = cov
        return _unavailable(
            x_code,
            f"fetch OK ({total} obs, {first}..{last}) but only {n} fall in the run "
            f"window {cfg.start}..{cfg.end} — series does not cover the window "
            f"(likely discontinued or renamed)")
    return _unavailable(x_code, f"fetch OK but only {n} obs in the run window "
                                f"{cfg.start}..{cfg.end}")


def _reset_data_caches() -> None:
    data_io._header_columns.cache_clear()
    data_io.load_series.cache_clear()
    data_io._metadata.cache_clear()


def _ok(code: str, source: str, cfg: RunConfig, n: int) -> dict:
    return {
        "x_code": code,
        "available": True,
        "source": source,
        "n_obs_in_window": n,
        "last_obs": data_io.last_obs_date(code),
        "publication_lag_months": data_io.publication_lag_months(code, cfg.as_of),
        "name": data_io.series_name(code),
    }


def _unavailable(code: str, reason: str) -> dict:
    return {
        "x_code": code,
        "available": False,
        "source": "unavailable",
        "reason": reason,
        "last_obs": data_io.last_obs_date(code),
    }

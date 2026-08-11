#!/usr/bin/env python3
"""
extract.py — on-demand Bank of Thailand (BOT) series fetcher.

Self-contained (only needs: requests, pandas; python-dotenv optional). Copy this
file next to your three data files:
    all_series.csv                  (wide table: date index, one column/series)
    series_metadata.csv             (one row per series, all descriptive columns)
    series_index_full_catalog.csv   (lookup of every BOT series_code -> name/freq/category)

Given a list of series codes and a date range, it calls the BOT observations API,
fetches each series' full history in the window (paging around BOT's 120-points-
per-response cap), and then:
  * all_series.csv     — adds the series as a new column, or, if it already exists,
                         updates it (fresh data wins, so revisions and newer dates
                         are merged in; older history outside the window is kept).
  * series_metadata.csv — adds a full metadata row if the series_code is new;
                         for an existing code it refreshes coverage (obs_start/end,
                         n_obs, last_update_date).

Auth: set BOT_CLIENT_ID in the environment (see EXTRACT_USAGE.md). The new BOT
portal gateway is https://gateway.api.bot.or.th and authenticates via the
Authorization header; the client id is also sent as X-IBM-Client-Id for
compatibility.

Two ways to use it:
  Python:  from extract import extract_series
           extract_series(["FICBARSM00294"], start="2010-01-01")
  CLI:     python extract.py FICBARSM00294 MFDC00SV00M00065 --start 2010-01-01
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

try:  # optional; harmless if not installed
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # pragma: no cover
    pass

# --------------------------------------------------------------------------- #
# Configuration (env-overridable)
# --------------------------------------------------------------------------- #
CLIENT_ID = os.getenv("BOT_CLIENT_ID", "").strip()
API_BASE = os.getenv("BOT_API_BASE", "https://gateway.api.bot.or.th").rstrip("/")
AUTH_HEADER = os.getenv("BOT_AUTH_HEADER", "Authorization").strip()
DEFAULT_START = os.getenv("BOT_START_PERIOD", "2000-01-01").strip()
SLEEP = float(os.getenv("BOT_SLEEP", "0.3"))
RETRIES = int(os.getenv("BOT_RETRIES", "4"))
TIMEOUT = int(os.getenv("BOT_TIMEOUT", "60"))
PAGE_SIZE = int(os.getenv("BOT_PAGE_SIZE", "120"))   # BOT per-response cap
MAX_PAGES = int(os.getenv("BOT_MAX_PAGES", "500"))

URL_OBSERVATIONS = f"{API_BASE}/observations/"

# Data files default to sitting next to this script; override via env if needed.
_BASE = Path(os.getenv("BOT_DATA_DIR", str(Path(__file__).resolve().parent)))
ALL_SERIES_CSV = os.getenv("BOT_ALL_SERIES_CSV", str(_BASE / "all_series.csv"))
METADATA_CSV = os.getenv("BOT_METADATA_CSV", str(_BASE / "series_metadata.csv"))
CATALOG_CSV = os.getenv("BOT_CATALOG_CSV", str(_BASE / "series_index_full_catalog.csv"))

DATE_KEYS = ("period_start", "period", "date", "time_period", "period_end")
VALUE_KEYS = ("value", "val", "amount", "obs_value")
FREQ_LETTER = {"D": "Daily", "W": "Weekly", "M": "Monthly", "Q": "Quarterly",
               "Y": "Annual", "A": "Annual", "S": "Semi-annual", "H": "Semi-annual"}
NA_TOKENS = {"", "-", "--", "n.a.", "na", "n/a", "null", "none", "..", ". .", "x"}
_SESSION = requests.Session()


class AuthError(Exception):
    """401/403 from the gateway — stop and surface a clear message."""


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #
def _first(d, keys):
    if not isinstance(d, dict):
        return None
    low = {k.lower(): v for k, v in d.items()}
    for k in keys:
        v = low.get(k.lower())
        if v not in (None, ""):
            return v
    return None


def infer_frequency(code: str) -> str:
    m = re.search(r"([A-Za-z])\d+$", str(code))
    return FREQ_LETTER.get(m.group(1).upper(), "") if m else ""


def normalize_value(v):
    if v is None:
        return None
    s = str(v).strip()
    if s.lower() in NA_TOKENS:
        return None
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def normalize_date(s):
    if s is None:
        return None
    raw = str(s).strip()
    if not raw:
        return None
    dt = pd.to_datetime(raw, errors="coerce")
    if pd.isna(dt):
        m = re.match(r"^(\d{4})[-/ ]?Q([1-4])$", raw, re.IGNORECASE)
        if m:
            dt = pd.Timestamp(int(m.group(1)), (int(m.group(2)) - 1) * 3 + 1, 1)
        else:
            return raw
    if dt.year > 2300:            # guard Buddhist-era years (CE + 543)
        try:
            dt = dt.replace(year=dt.year - 543)
        except ValueError:
            pass
    return dt.strftime("%Y-%m-%d")


def _flatten(d, parent=""):
    out = {}
    if not isinstance(d, dict):
        return out
    for k, v in d.items():
        key = f"{parent}_{k}" if parent else str(k)
        if isinstance(v, dict):
            out.update(_flatten(v, key))
        elif isinstance(v, list):
            if all(not isinstance(x, (dict, list)) for x in v):
                out[key] = "|".join("" if x is None else str(x) for x in v)
            else:
                out[key] = json.dumps(v, ensure_ascii=False)
        else:
            out[key] = v
    return out


def parse_observations(payload):
    """Return (rows, meta) from a BOT observations payload.

    Handles both response layouts: series objects wrapping an observation array,
    and a flat data_detail list of period/value records."""
    result = payload.get("result", payload)
    header_meta = {}
    candidates = []
    series = result.get("series") if isinstance(result, dict) else None
    if series is not None:
        candidates = series if isinstance(series, list) else [series]
    elif isinstance(result.get("data"), dict):
        data = result["data"]
        header_meta = data.get("data_header") or {}
        detail = data.get("data_detail")
        candidates = detail if isinstance(detail, list) else ([detail] if isinstance(detail, dict) else [])
    elif isinstance(result.get("data"), list):
        candidates = result["data"]

    obs, obj_meta = [], {}
    first = candidates[0] if candidates and isinstance(candidates[0], dict) else {}
    nested_key = next((k for k in ("observations", "observation", "data_detail", "obs")
                       if isinstance(first.get(k), (list, dict))), None)
    if nested_key:
        nested = first[nested_key]
        obs = nested if isinstance(nested, list) else [nested]
        obj_meta = {k: v for k, v in first.items() if k != nested_key}
    elif candidates:
        obs = candidates

    rows = []
    for o in obs:
        if not isinstance(o, dict):
            continue
        dt = _first(o, DATE_KEYS)
        val = _first(o, VALUE_KEYS)
        if val is None:
            extras = {k: v for k, v in o.items()
                      if k.lower() not in [x.lower() for x in DATE_KEYS]}
            if extras:
                val = next(iter(extras.values()))
        rows.append((normalize_date(dt), normalize_value(val)))

    meta = {}
    meta.update(_flatten(header_meta))
    meta.update(_flatten(obj_meta))
    return rows, meta


# --------------------------------------------------------------------------- #
# HTTP layer
# --------------------------------------------------------------------------- #
def _headers():
    h = {"accept": "application/json"}
    if CLIENT_ID:
        h[AUTH_HEADER] = CLIENT_ID
        h.setdefault("X-IBM-Client-Id", CLIENT_ID)
    return h


def _error_of(payload):
    if not isinstance(payload, dict):
        return "non-JSON response"
    result = payload.get("result", payload)
    err = result.get("error") if isinstance(result, dict) else None
    if not err:
        return None
    if isinstance(err, dict):
        code = str(err.get("code", "")).strip()
        msg = str(err.get("message", "") or err.get("messageEng", "")).strip()
        if msg or (code and code not in ("", "0", "200", "success")):
            return msg or f"error code {code}"
        return None
    return err.strip() if isinstance(err, str) and err.strip() else None


def _retryable(msg):
    return any(t in (msg or "").lower()
               for t in ("limit", "rate", "exceed", "timeout", "too many", "busy", "try again"))


def _api_get(params):
    last = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = _SESSION.get(URL_OBSERVATIONS, params=params, headers=_headers(), timeout=TIMEOUT)
        except requests.RequestException as e:
            last = f"network error: {e}"
            if attempt < RETRIES:
                time.sleep(min(2.0 ** (attempt - 1), 30))
            continue
        if r.status_code in (401, 403):
            raise AuthError(f"HTTP {r.status_code}: gateway rejected the credential. "
                            f"Check BOT_CLIENT_ID / subscription / BOT_AUTH_HEADER. {r.text[:200]}")
        # BOT intermittently returns HTTP 400 {"message":"technical error"} under
        # load — it is transient, so retry it with backoff like a 5xx/429.
        transient_400 = r.status_code == 400 and "technical error" in r.text.lower()
        if r.status_code in (429, 500, 502, 503, 504) or transient_400:
            last = f"HTTP {r.status_code}" + (" technical error" if transient_400 else "")
            if attempt < RETRIES:
                time.sleep(min(2.0 ** (attempt - 1), 30))
            continue
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}: {r.text[:200]}"
        try:
            payload = r.json()
        except ValueError:
            last = "non-JSON response"
            if attempt < RETRIES:
                time.sleep(min(2.0 ** (attempt - 1), 30))
            continue
        err = _error_of(payload)
        if err:
            if _retryable(err) and attempt < RETRIES:
                last = err
                time.sleep(min(2.0 ** (attempt - 1), 30))
                continue
            return None, f"API error: {err}"
        return payload, None
    return None, last or "unknown error"


def _fetch_full(code, start, end):
    """Fetch a series' full history in [start, end], paging past the 120 cap.
    Returns (rows, meta, error)."""
    all_rows, meta, cur, prev = [], {}, start, None
    for _ in range(MAX_PAGES):
        payload, err = _api_get({"series_code": code, "start_period": cur,
                                 "end_period": end, "sort_by": "asc"})
        if err:
            return (all_rows or None), meta, err
        rows, page_meta = parse_observations(payload)
        if page_meta and not meta:
            meta = page_meta
        if not rows:
            break
        all_rows.extend(rows)
        if len(rows) < PAGE_SIZE:
            break
        last_dt = pd.to_datetime(rows[-1][0], errors="coerce")
        if pd.isna(last_dt):
            break
        nxt = (last_dt + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        if nxt == prev:
            break
        prev = cur = nxt
        time.sleep(SLEEP)
    return all_rows, meta, None


# --------------------------------------------------------------------------- #
# Data-file helpers
# --------------------------------------------------------------------------- #
def _load_catalog():
    if not os.path.exists(CATALOG_CSV):
        return {}
    df = pd.read_csv(CATALOG_CSV, dtype=str).fillna("")
    return {r["series_code"]: r.to_dict() for _, r in df.iterrows()}


def _rows_to_series(rows):
    s = {}
    for d, v in rows:
        if d:
            s[d] = v            # later pages overwrite (dedup, keep last)
    return pd.Series(s, dtype="float64").dropna().sort_index()


def search_catalog(query, limit=40):
    """Convenience for agents: find series codes by description substring.
    Returns a list of {series_code, description, frequency, category}."""
    if not os.path.exists(CATALOG_CSV):
        return []
    df = pd.read_csv(CATALOG_CSV, dtype=str).fillna("")
    hit = df[df["description"].str.contains(str(query), case=False, na=False)]
    cols = [c for c in ("series_code", "description", "frequency", "category") if c in hit.columns]
    return hit[cols].head(limit).to_dict("records")


def _upsert_all_series(fetched: dict):
    """Merge fetched {code: Series} into all_series.csv (fresh values win)."""
    if os.path.exists(ALL_SERIES_CSV):
        existing = pd.read_csv(ALL_SERIES_CSV, index_col=0)
        existing.index = existing.index.astype(str)
    else:
        existing = pd.DataFrame()
    added = [c for c in fetched if c not in existing.columns]
    updated = [c for c in fetched if c in existing.columns]

    fetched_df = pd.DataFrame(fetched)
    fetched_df.index = fetched_df.index.astype(str)
    combined = fetched_df.combine_first(existing)     # fetched wins where present
    # keep existing column order, append genuinely-new columns at the end
    ordered = [c for c in existing.columns if c in combined.columns]
    ordered += [c for c in fetched_df.columns if c not in existing.columns]
    combined = combined.reindex(columns=ordered).sort_index()
    combined.index.name = "date"
    combined.to_csv(ALL_SERIES_CSV)
    return added, updated, combined.shape


def _upsert_metadata(fetched: dict, metas: dict, catalog: dict):
    """Add a full metadata row for new codes; refresh coverage for existing ones."""
    if os.path.exists(METADATA_CSV):
        meta_df = pd.read_csv(METADATA_CSV, dtype=str).fillna("")
    else:
        meta_df = pd.DataFrame(columns=["series_code"])
    cols = list(meta_df.columns) or ["series_code"]
    by_code = {r["series_code"]: i for i, r in meta_df.iterrows()}

    added, refreshed = [], []
    new_rows = []
    for code, series in fetched.items():
        obs_meta = metas.get(code, {})
        cat = catalog.get(code, {})
        coverage = {
            "obs_start": series.index.min() if len(series) else "",
            "obs_end": series.index.max() if len(series) else "",
            "n_obs": str(len(series)),
            "last_update_date": obs_meta.get("last_update_date", ""),
        }
        if code in by_code:                             # existing -> refresh coverage
            i = by_code[code]
            for k, v in coverage.items():
                if k in meta_df.columns and v != "":
                    meta_df.at[i, k] = v
            refreshed.append(code)
            continue
        # new -> populate every existing column we can
        vals = {
            "series_code": code,
            "series_name_en": cat.get("description", "") or obs_meta.get("series_name_eng", ""),
            "series_name_eng": obs_meta.get("series_name_eng", ""),
            "series_name_th": obs_meta.get("series_name_th", ""),
            "category": cat.get("category", ""),
            "frequency": cat.get("frequency", "") or obs_meta.get("frequency", "") or infer_frequency(code),
            "series_type": obs_meta.get("series_type", ""),
            "unit_eng": obs_meta.get("unit_eng", ""),
            "unit_th": obs_meta.get("unit_th", ""),
            **coverage,
        }
        # don't drop any extra header fields that happen to be columns
        for k, v in obs_meta.items():
            if k in cols and k not in vals:
                vals[k] = v
        new_rows.append({c: vals.get(c, "") for c in cols})
        added.append(code)

    if new_rows:
        meta_df = pd.concat([meta_df, pd.DataFrame(new_rows)], ignore_index=True)
    if "series_code" in meta_df.columns:
        meta_df = meta_df.sort_values("series_code")
    meta_df.to_csv(METADATA_CSV, index=False)
    return added, refreshed


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def extract_series(series_codes, start=None, end=None):
    """Fetch the given BOT series for [start, end] and upsert them into
    all_series.csv and series_metadata.csv.

    Args:
        series_codes: a series_code string or a list of them.
        start: 'YYYY-MM-DD' (default BOT_START_PERIOD / 2000-01-01).
        end:   'YYYY-MM-DD' (default today).

    Returns a summary dict (JSON-serializable)."""
    if not CLIENT_ID:
        raise RuntimeError("BOT_CLIENT_ID is not set. Add it to this project's .env "
                           "or environment before calling extract.py.")
    if isinstance(series_codes, str):
        series_codes = [series_codes]
    codes = [str(c).strip() for c in series_codes if str(c).strip()]
    start = (start or DEFAULT_START).strip()
    end = (end or date.today().isoformat()).strip()

    catalog = _load_catalog()
    fetched, metas, failed = {}, {}, {}
    for i, code in enumerate(codes, 1):
        try:
            rows, meta, err = _fetch_full(code, start, end)
        except AuthError as e:
            raise RuntimeError(str(e)) from e
        time.sleep(SLEEP)
        if err:
            failed[code] = err
            print(f"[{i}/{len(codes)}] {code}: FAIL -> {err}")
            continue
        series = _rows_to_series(rows or [])
        if series.empty:
            failed[code] = "no observations returned in range"
            print(f"[{i}/{len(codes)}] {code}: no data in {start}..{end}")
            continue
        fetched[code] = series
        metas[code] = meta
        print(f"[{i}/{len(codes)}] {code}: {len(series)} obs "
              f"({series.index.min()}..{series.index.max()})")

    added_cols, updated_cols, shape = ([], [], None)
    meta_added, meta_refreshed = ([], [])
    if fetched:
        added_cols, updated_cols, shape = _upsert_all_series(fetched)
        meta_added, meta_refreshed = _upsert_metadata(fetched, metas, catalog)

    summary = {
        "requested": len(codes),
        "succeeded": list(fetched.keys()),
        "failed": failed,
        "all_series_added": added_cols,
        "all_series_updated": updated_cols,
        "metadata_added": meta_added,
        "metadata_refreshed": meta_refreshed,
        "start": start,
        "end": end,
        "all_series_shape": list(shape) if shape else None,
    }
    print(f"\nDone: {len(fetched)} ok, {len(failed)} failed | "
          f"all_series +{len(added_cols)} new / {len(updated_cols)} updated | "
          f"metadata +{len(meta_added)} new")
    return summary


def _cli():
    ap = argparse.ArgumentParser(description="Fetch BOT series into all_series.csv / series_metadata.csv.")
    ap.add_argument("codes", nargs="*", help="one or more BOT series_code")
    ap.add_argument("--start", help="start date YYYY-MM-DD (default 2000-01-01)")
    ap.add_argument("--end", help="end date YYYY-MM-DD (default today)")
    ap.add_argument("--search", help="instead of fetching, print catalog matches for this keyword")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON (for agents)")
    args = ap.parse_args()

    if args.search:
        print(json.dumps(search_catalog(args.search), ensure_ascii=False, indent=2))
        return
    if not args.codes:
        ap.error("provide at least one series_code (or use --search)")
    summary = extract_series(args.codes, start=args.start, end=args.end)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    try:
        _cli()
    except RuntimeError as e:
        sys.exit(f"ERROR: {e}")

"""Catalog retriever — search the full 30,368-series BOT catalog (spec: reach beyond
the ~600 already-downloaded series).

Deterministic and free (no LLM, no network). The proposer's SCOUT phase emits
retrieval *requests* (family_ids + search_terms grounded in the mechanism map);
this module turns them into a compact, ranked shortlist of concrete series codes
drawn from `series_index_full_catalog.csv`, using the 250-family index
(`series_families.json`) as the router. Codes not already in all_series.csv are
flagged so Stage 2 fetches them.

Ranking favours the practical candidate pool: Monthly first (then Quarterly),
head/aggregate rows over deep cross-tab cells (FDI-by-country×sector etc.), and
collapses the catalog's known duplicate twins (US$ vs THB, vintage/ISIC pairs).
No matplotlib, no heavy deps — safe to import anywhere.
"""
from __future__ import annotations

import functools
import json
import re
from typing import Optional

import pandas as pd

from ..config import SERIES_CATALOG_CSV, SERIES_FAMILIES_JSON
from .. import data_io

# Frequencies that make sense as monthly leading indicators (user: Monthly + Quarterly).
DEFAULT_POOL_FREQS = ("Monthly", "Quarterly")
_FREQ_WEIGHT = {"Monthly": 1.0, "Quarterly": 0.6, "Weekly": 0.9, "Daily": 0.8,
                "Semi-annual": 0.3, "Annual": 0.2, "": 0.4}

# Disaggregation markers -> mild rank penalty (prefer head/aggregate rows).
_NOISE_KW = {"classified by": 0.5, "by country": 0.7, "by province": 0.7,
             "province": 0.4, "region": 0.3, "northern": 0.3, "southern": 0.3,
             "northeastern": 0.3, "peer group": 0.4, "isic": 0.2, "by sector": 0.4}
# Tokens stripped to form a de-dup "base key" (collapses currency/vintage/ISIC twins).
_DEDUP_STRIP = [r"\(us\$\)", r"\bus\$\b", r"\(2002 present\)", r"\(2005 present\)",
                r"\bisic rev [0-9]+( [0-9]+)?\b", r"\brev [0-9]+\b",
                r"\(seasonally adjusted\)", r"\bsa\b"]


def _norm(s) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$ ]", " ", str(s).lower())).strip()


@functools.lru_cache(maxsize=1)
def _catalog() -> pd.DataFrame:
    """The full catalog with normalized description/category columns (read-only)."""
    df = pd.read_csv(SERIES_CATALOG_CSV, dtype=str).fillna("")
    df["ndesc"] = df["description"].map(_norm)
    df["ncat"] = df["category"].map(_norm)
    return df


@functools.lru_cache(maxsize=1)
def _families() -> dict:
    try:
        blob = json.loads(SERIES_FAMILIES_JSON.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return {f["family_id"]: f for f in blob.get("families", [])}


def catalog_available() -> bool:
    return SERIES_CATALOG_CSV.exists()


def _base_key(ndesc: str) -> str:
    k = ndesc
    for pat in _DEDUP_STRIP:
        k = re.sub(pat, " ", k)
    return re.sub(r"\s+", " ", k).strip()


def _noise_penalty(ndesc: str) -> float:
    pen = sum(w for kw, w in _NOISE_KW.items() if kw in ndesc)
    pen += 0.2 * (len(ndesc.split()) > 12) + 0.3 * (ndesc.count(":") >= 1)
    return pen


def _row_weight(freq: str, ndesc: str, local: bool) -> float:
    """Frequency preference − disaggregation penalty + a small local tie-break boost."""
    return _FREQ_WEIGHT.get(freq, 0.4) - _noise_penalty(ndesc) + (0.15 if local else 0.0)


def expand_family(family_id: str) -> pd.DataFrame:
    """All catalog rows belonging to a family (join on category ↔ member_tables,
    substring either direction so merged/suffixed table names still match). Falls
    back to the family's example_codes if the category join finds nothing."""
    fam = _families().get(family_id)
    if not fam:
        return _catalog().iloc[0:0]
    df = _catalog()
    mts = [_norm(m) for m in fam.get("member_tables", []) if str(m).strip()]
    if mts:
        mask = df["ncat"].apply(lambda c: any(mt in c or c in mt for mt in mts))
        rows = df[mask]
        if len(rows):
            return rows
    ex = [c for c in fam.get("example_codes", []) if c]
    return df[df["series_code"].isin(ex)]


def keyword_search(term: str, pool_freqs=DEFAULT_POOL_FREQS, limit: int = 40) -> pd.DataFrame:
    """Token-scored description search over the full catalog for one query term."""
    df = _catalog()
    toks = [t for t in _norm(term).split() if len(t) > 2]
    if not toks:
        return df.iloc[0:0]
    score = pd.Series(0.0, index=df.index)
    for t in toks:
        score = score + df["ndesc"].str.contains(t, regex=False).astype(float)
    phrase = _norm(term)
    if " " in phrase:
        score = score + 2.0 * df["ndesc"].str.contains(phrase, regex=False).astype(float)
    hit = df[score > 0].copy()
    hit["_match"] = score[score > 0]
    hit = hit[hit["frequency"].isin(set(pool_freqs))]
    return hit.sort_values("_match", ascending=False).head(limit * 3)


def _add(pool: dict, code: str, description: str, frequency: str, category: str,
         base: float) -> None:
    ndesc = _norm(description)
    local = data_io.series_exists(code)
    score = base + _row_weight(frequency, ndesc, local)
    prev = pool.get(code)
    if prev is None or score > prev["_score"]:
        pool[code] = {"series_code": code, "description": description,
                      "frequency": frequency, "category": category,
                      "local": local, "_base_key": _base_key(ndesc), "_score": score}


def _dedup(items: list[dict]) -> list[dict]:
    """Keep the best-scored row per de-dup base key (collapses US$/vintage/ISIC twins)."""
    best: dict[str, dict] = {}
    for v in items:
        k = v["_base_key"]
        if k not in best or v["_score"] > best[k]["_score"]:
            best[k] = v
    return list(best.values())


def retrieve(requests: list[dict], pool_freqs=DEFAULT_POOL_FREQS,
             per_concept: int = 15, total_cap: int = 250, exclude=None) -> dict:
    """Turn SCOUT retrieval requests into a ranked, de-duplicated shortlist of
    concrete catalog codes grouped by concept. Each code is assigned to a single
    (its best-scoring) concept so the selector sees a clean, non-overlapping menu.
    `exclude` codes (already tested in a prior run) are dropped entirely."""
    pool_freqs = tuple(pool_freqs)
    fset = set(pool_freqs)
    concepts = []
    used: set[str] = set(exclude or ())
    for req in requests or []:
        if not isinstance(req, dict):
            continue
        pool: dict[str, dict] = {}
        for fid in (req.get("family_ids") or []):
            rows = expand_family(str(fid))
            for _, r in rows.iterrows():
                if r["frequency"] in fset:
                    _add(pool, r["series_code"], r["description"], r["frequency"],
                         r["category"], base=1.0)
        for term in (req.get("search_terms") or []):
            hits = keyword_search(str(term), pool_freqs, limit=per_concept)
            for _, r in hits.iterrows():
                _add(pool, r["series_code"], r["description"], r["frequency"],
                     r["category"], base=float(r["_match"]))
        items = _dedup([v for v in pool.values() if v["series_code"] not in used])
        items.sort(key=lambda v: v["_score"], reverse=True)
        picked = items[:per_concept]
        for v in picked:
            used.add(v["series_code"])
        concepts.append({
            "concept": str(req.get("concept", "")).strip() or "(unnamed)",
            "expected_sign": req.get("expected_sign", 1),
            "lead_months": req.get("lead_months", 6),
            "mechanism": str(req.get("mechanism", "")).strip(),
            "regime": str(req.get("regime", "normal")).strip() or "normal",
            "rival": str(req.get("rival", "")).strip(),
            "failure_mode": str(req.get("failure_mode", "")).strip(),
            "codes": [{k: v[k] for k in ("series_code", "description", "frequency",
                                         "category", "local")} for v in picked],
        })
    _enforce_cap(concepts, total_cap)
    flat = [c["series_code"] for con in concepts for c in con["codes"]]
    return {"concepts": concepts, "n_codes": len(flat),
            "n_local": sum(1 for con in concepts for c in con["codes"] if c["local"]),
            "n_concepts": len(concepts)}


def _enforce_cap(concepts: list[dict], total_cap: int) -> None:
    """Trim the largest concepts' tails until the total is within cap."""
    total = sum(len(c["codes"]) for c in concepts)
    while total > total_cap and concepts:
        biggest = max(concepts, key=lambda c: len(c["codes"]))
        if not biggest["codes"]:
            break
        biggest["codes"].pop()
        total -= 1


def format_shortlist(retrieved: dict) -> str:
    """Compact, LLM-facing shortlist grouped by concept (code | desc | freq | category)."""
    lines = [f"RETRIEVED CANDIDATE SHORTLIST from the {len(_catalog())}-series catalog "
             f"({retrieved['n_codes']} codes across {retrieved['n_concepts']} concepts; "
             f"{retrieved['n_local']} already downloaded, the rest will be fetched):", ""]
    for con in retrieved["concepts"]:
        lines.append(f"### {con['concept']}  (expected_sign {con['expected_sign']}, "
                     f"lead {con['lead_months']}m, mechanism: {con['mechanism'] or '—'}, "
                     f"regime {con['regime']})")
        if con.get("rival") or con.get("failure_mode"):
            lines.append(f"    rival: {con.get('rival') or '—'} · fails if: "
                         f"{con.get('failure_mode') or '—'}")
        for c in con["codes"]:
            loc = " | LOCAL" if c["local"] else " | fetch"
            lines.append(f"{c['series_code']} | {c['description'][:82]} | "
                         f"{c['frequency']} | {c['category'][:42]}{loc}")
        lines.append("")
    return "\n".join(lines)


def clear_caches() -> None:
    _catalog.cache_clear()
    _families.cache_clear()

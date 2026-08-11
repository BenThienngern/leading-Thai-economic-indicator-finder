"""Load exactly the KB files each agent's task needs (spec §2: routed per SKILL.md,
never all three KBs wholesale, never KB content duplicated by hand).

Each agent gets: a stable role instruction block + a KB bundle block. Both are
stable across candidates within a stage, so the adapter's cache_control on the
last system block caches the whole prefix.
"""
from __future__ import annotations

import functools
from pathlib import Path

import pandas as pd

from ..config import (ECON_KB, QUANT_KB, CRISIS_KB, SERIES_META_CSV)

# Files each role loads, per the SKILL.md routing tables.
ROLE_KB = {
    "proposer": [
        ECON_KB / "mechanism-map.json",
        ECON_KB / "reasoning-protocol.md",
        ECON_KB / "series-mapping.md",
        ECON_KB / "_work" / "series_families_summary.md",
    ],
    "analyst": [
        QUANT_KB / "scores-reference.md",
        QUANT_KB / "thresholds.json",
        QUANT_KB / "pitfalls.md",
    ],
    "arbitration": [   # same as analyst; Opus arbitration reads the same evidence
        QUANT_KB / "scores-reference.md",
        QUANT_KB / "thresholds.json",
        QUANT_KB / "pitfalls.md",
    ],
    "stress": [
        CRISIS_KB / "crisis-registry.json",
        CRISIS_KB / "crisis-narratives.md",
        CRISIS_KB / "episode-method.md",
    ],
    "reviewer": [   # ALL three KBs per routing (spec §3 stage 6)
        ECON_KB / "mechanism-map.md",
        ECON_KB / "mechanism-map.json",
        ECON_KB / "reasoning-protocol.md",
        QUANT_KB / "scores-reference.md",
        QUANT_KB / "thresholds.json",
        QUANT_KB / "pitfalls.md",
        CRISIS_KB / "crisis-narratives.md",
        CRISIS_KB / "episode-method.md",
    ],
}


@functools.lru_cache(maxsize=8)
def kb_bundle(role: str) -> str:
    """Concatenate the routed KB files for a role, with file headers."""
    files = ROLE_KB.get(role, [])
    chunks = []
    for f in files:
        try:
            chunks.append(f"===== {f.name} =====\n{Path(f).read_text()}")
        except FileNotFoundError:
            chunks.append(f"===== {f.name} (MISSING) =====")
    return "\n\n".join(chunks)


@functools.lru_cache(maxsize=1)
def local_series_catalog() -> str:
    """Compact list of series already in data/ (code | name | freq | coverage).

    This grounds the proposer in real, already-downloaded codes (no fetch needed
    in dev). It is the local subset, not the raw 30k catalog.
    """
    meta = pd.read_csv(SERIES_META_CSV)
    code_col = "series_code" if "series_code" in meta.columns else meta.columns[0]
    name_col = next((c for c in ("series_name_eng", "name_eng", "series_name", "name")
                     if c in meta.columns), None)
    freq_col = "frequency" if "frequency" in meta.columns else None
    lines = []
    for _, r in meta.iterrows():
        code = str(r[code_col])
        name = str(r[name_col]) if name_col else ""
        freq = str(r[freq_col]) if freq_col else ""
        lines.append(f"{code} | {name[:70]} | {freq}")
    return "\n".join(lines)


def clear_caches() -> None:
    kb_bundle.cache_clear()
    local_series_catalog.cache_clear()

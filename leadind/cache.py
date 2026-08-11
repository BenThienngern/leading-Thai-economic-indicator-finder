"""Report cache — the filesystem IS the registry (spec §6).

Cache key: (x_series_code, y_id). If reports/<y_id>/<x_code>/<feature>_report.pdf
exists -> return it as-is (mark cached), never rerun that X. If the PDF was deleted
-> full rerun. If the config hash differs -> still return the cached report but badge
"config changed — delete the PDF to force a rerun".

Report files are named per-feature (<feature-slug>_report.pdf), never a generic
report.pdf; `find_report_pdf` locates it by glob and still honours the legacy
report.pdf name so older caches keep resolving.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .config import RunConfig, REPORTS_ROOT


def report_dir(cfg: RunConfig, x_code: str) -> Path:
    return cfg.reports_dir / x_code


def find_report_pdf(d: Path) -> Optional[Path]:
    """The published report PDF in a report dir, or None. Matches the per-feature
    <slug>_report.pdf (excluding *_rejected_report.pdf) and the legacy report.pdf."""
    if not d.is_dir():
        return None
    cands = sorted(p for p in d.glob("*_report.pdf")
                   if not p.name.endswith("_rejected_report.pdf"))
    if cands:
        return cands[0]
    legacy = d / "report.pdf"
    return legacy if legacy.exists() else None


def report_pdf(cfg: RunConfig, x_code: str) -> Path:
    """Path to the published report PDF (existing per-feature file if present, else
    the legacy report.pdf path — which may not exist)."""
    found = find_report_pdf(report_dir(cfg, x_code))
    return found if found is not None else report_dir(cfg, x_code) / "report.pdf"


def is_cached(cfg: RunConfig, x_code: str) -> bool:
    """Cache hit = a published report PDF exists for this (x_code, y_id)."""
    return find_report_pdf(report_dir(cfg, x_code)) is not None


def cached_codes(cfg: RunConfig) -> list[str]:
    """All x_codes that already have a published report PDF for this Y."""
    base = cfg.reports_dir
    if not base.exists():
        return []
    return sorted(d.name for d in base.iterdir()
                  if d.is_dir() and find_report_pdf(d) is not None)


def load_meta(cfg: RunConfig, x_code: str) -> Optional[dict]:
    p = report_dir(cfg, x_code) / "meta.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        return None


def config_changed(cfg: RunConfig, x_code: str) -> bool:
    """True if the cached report's config hash differs from the current run."""
    meta = load_meta(cfg, x_code)
    if not meta:
        return False
    return meta.get("config_hash") != cfg.config_hash()


def cache_entry(cfg: RunConfig, x_code: str) -> dict:
    """UI-facing description of a cached report."""
    meta = load_meta(cfg, x_code) or {}
    return {
        "x_code": x_code,
        "cached": True,
        "config_changed": config_changed(cfg, x_code),
        "lead_type": meta.get("lead_type"),
        "pdf": str(report_pdf(cfg, x_code)),
        "generated": meta.get("generated"),
        "draft_prose": meta.get("draft_prose", False),
    }


def list_all_reports() -> list[dict]:
    """Everything under reports/ (for the UI report library)."""
    out = []
    if not REPORTS_ROOT.exists():
        return out
    for y_dir in sorted(REPORTS_ROOT.iterdir()):
        if not y_dir.is_dir():
            continue
        for x_dir in sorted(y_dir.iterdir()):
            pdf = find_report_pdf(x_dir)
            if pdf is not None:
                meta = {}
                mp = x_dir / "meta.json"
                if mp.exists():
                    try:
                        meta = json.loads(mp.read_text())
                    except json.JSONDecodeError:
                        pass
                out.append({
                    "y_id": y_dir.name, "x_code": x_dir.name,
                    "pdf": str(pdf), "dir": str(x_dir),
                    "lead_type": meta.get("lead_type"),
                    "generated": meta.get("generated"),
                    "draft_prose": meta.get("draft_prose", False),
                })
    return out

"""Outcome tracking that accumulates across runs (no LLM, no matplotlib).

Three deliverables, all append-only:
  1. Two Excel sheets in `leading indicator compile.xlsx`:
       - "Passed"     — one row per feature that passed a lead-mode test (rationale + chain).
       - "All Tested" — one row per feature ever tested, incl. rejected, with why.
  2. Per-Y report folders renamed to the series NAME, each holding exactly two files:
       <name-slug>_report.pdf  and  score_report.pdf  (nothing else).
  3. `reports/tested_candidates.csv` — the exclusion registry the proposer reads so a
       later run never re-proposes a series already tested. Manually editable: delete a
       row to allow that series to be proposed again.

Safe to import anywhere (pure-Python + openpyxl).
"""
from __future__ import annotations

import csv
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill

from .config import (RunConfig, REPORTS_ROOT, RUN_ROOT, TRACKER_XLSX,
                     TESTED_REGISTRY_CSV)
from .data_io import feature_slug, series_name

# --------------------------------------------------------------------------- #
# Sheet / registry schemas                                                     #
# --------------------------------------------------------------------------- #
PASSED_SHEET = "Passed"
ALL_SHEET = "All Tested"
PASSED_HEADERS = ["Leading Candidate", "AI gen rational", "Causation chain",
                  "Timeframe under consideration", "Lead type",
                  "Full report", "Quantitative scores"]
ALL_HEADERS = ["Leading Candidate", "AI gen rational", "Causation chain",
               "Timeframe under consideration", "Lead type", "Outcome",
               "Why rejected / notes", "Full report", "Quantitative scores"]
REGISTRY_HEADERS = ["series_code", "name", "name_slug", "y_id", "outcome",
                    "lead_type", "chain", "timeframe", "first_run", "last_run", "last_date"]

_FONT = "Arial"
_LINK_BLUE = "0563C1"
# outcome ranking for de-duping a code seen across several historical runs (best wins)
_OUTCOME_RANK = {"accepted": 6, "rejected": 5, "dropped_survival": 4,
                 "skipped_budget": 3, "data_unavailable": 2, "error": 1, "cached": 6}


# --------------------------------------------------------------------------- #
# Small helpers                                                                #
# --------------------------------------------------------------------------- #
def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _timeframe(start: str, end: str) -> str:
    return f"{str(start)[:4]}-{str(end)[:4]}"


def _nkey(name: str) -> str:
    return re.sub(r"\s+", " ", str(name or "").strip().lower())


def parse_chain(rationale: str, mechanism: str = "") -> str:
    """Extract the causal chain in `a->b->c->m2` form. Tries the proposer rationale
    (which starts 'Chain: gov_deposits_bot →(-,identity[0m]) nca_gov → … m2, …') then
    the mechanism field (which may itself be 'Chain : credit_demand->…->m2')."""
    for src in (rationale, mechanism):
        if not src:
            continue
        # 'Chain:' or 'Chain (credit branch):' etc. — allow a label up to the colon
        m = re.search(r"[Cc]hain[^:]*:\s*(.+?\bm2\b)", src)
        seg = m.group(1) if m else src
        seg = re.sub(r"^\s*[Cc]hain[^:]*:\s*", "", seg)   # strip a leading 'Chain …:' label
        seg = re.sub(r"\([^)]*\)", "", seg)               # drop (sign,lag) annotations
        seg = seg.replace("→", "->").split(". ")[0]
        parts = [p.strip() for p in seg.split("->") if p.strip()]
        if len(parts) >= 2:
            return "->".join(parts)
    return str(mechanism or "").strip()


def _rel(path) -> str:
    """Path relative to the workbook (project root) for portable hyperlinks."""
    if not path:
        return ""
    try:
        return str(Path(path).resolve().relative_to(TRACKER_XLSX.parent.resolve()))
    except ValueError:
        return str(path)


# --------------------------------------------------------------------------- #
# Exclusion registry (reports/tested_candidates.csv)                           #
# --------------------------------------------------------------------------- #
def _load_registry() -> dict:
    rows: dict[str, dict] = {}
    if not TESTED_REGISTRY_CSV.exists():
        return rows
    with open(TESTED_REGISTRY_CSV, newline="") as f:
        for r in csv.DictReader(f):
            code = (r.get("series_code") or "").strip()
            if code:
                rows[code] = r
    return rows


def _write_registry(rows: dict) -> None:
    TESTED_REGISTRY_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(TESTED_REGISTRY_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REGISTRY_HEADERS)
        w.writeheader()
        for code in sorted(rows):
            w.writerow({k: rows[code].get(k, "") for k in REGISTRY_HEADERS})


def tested_codes(cfg: RunConfig) -> set[str]:
    """Series already tested for this Y (proposer excludes these)."""
    return {code for code, r in _load_registry().items()
            if (r.get("y_id") or "") == cfg.y_id}


def record_tested(cfg: RunConfig, ledger: list[dict]) -> None:
    """Upsert one registry row per proposed candidate in this run."""
    reg = _load_registry()
    for e in ledger:
        code = e.get("series_code")
        if not code or e.get("outcome") == "not_processed":
            continue
        name = e.get("name") or code
        prev = reg.get(code, {})
        run_id = e.get("run_id") or cfg.run_id
        reg[code] = {
            "series_code": code,
            "name": name,
            "name_slug": feature_slug(name),
            "y_id": e.get("y_id") or cfg.y_id,
            "outcome": e.get("outcome", ""),
            "lead_type": e.get("lead_type") or "",
            "chain": parse_chain(e.get("selection_rationale", ""),
                                 (e.get("hypothesis", {}) or {}).get("mechanism", "")),
            "timeframe": e.get("timeframe") or _timeframe(cfg.start, cfg.end),
            "first_run": prev.get("first_run") or run_id,
            "last_run": run_id,
            "last_date": _today(),
        }
    _write_registry(reg)


def registry_slug_owners() -> dict:
    """{name_slug: series_code} from the registry, for folder-name collision checks."""
    return {r["name_slug"]: code for code, r in _load_registry().items() if r.get("name_slug")}


# --------------------------------------------------------------------------- #
# Report-folder finalization (name-based folder, only two PDFs)                #
# --------------------------------------------------------------------------- #
def find_score_report(code: str) -> Optional[Path]:
    """Newest run/<id>/scores/<code>_pipeline/score_report.pdf, or None."""
    cands = list(RUN_ROOT.glob(f"*/scores/{code}_pipeline/score_report.pdf"))
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_mtime)


def _dedup_slug(base: str, code: str, owners: dict) -> str:
    owner = owners.get(base)
    if owner in (None, code):
        return base
    return f"{base}__{code[-6:]}"


def finalize_report_folder(reports_dir: Path, code: str, name: str,
                           score_src: Optional[Path], owners: dict) -> dict:
    """Turn reports_dir/<code>/ (as stage7 wrote it) into reports_dir/<name-slug>/
    containing only <name-slug>_report.pdf + score_report.pdf. Idempotent."""
    base = feature_slug(name)
    slug = _dedup_slug(base, code, owners)
    owners[slug] = code
    dest = reports_dir / slug
    src = reports_dir / code

    # locate the report pdf in the source (or already-migrated dest)
    def _find_report(d: Path) -> Optional[Path]:
        if not d.is_dir():
            return None
        pdfs = sorted(p for p in d.glob("*_report.pdf")
                      if not p.name.endswith("_rejected_report.pdf"))
        if pdfs:
            return pdfs[0]
        legacy = d / "report.pdf"
        return legacy if legacy.exists() else None

    report_pdf = _find_report(src) or _find_report(dest)
    dest.mkdir(parents=True, exist_ok=True)
    new_report = dest / f"{slug}_report.pdf"
    if report_pdf and report_pdf.resolve() != new_report.resolve():
        shutil.copy2(report_pdf, new_report)

    new_score = dest / "score_report.pdf"
    score_src = score_src or find_score_report(code)
    if score_src and Path(score_src).exists() and Path(score_src).resolve() != new_score.resolve():
        shutil.copy2(score_src, new_score)

    # drop the old code-named folder, then prune dest to exactly the two PDFs
    if src.is_dir() and src.resolve() != dest.resolve():
        shutil.rmtree(src)
    keep = {f"{slug}_report.pdf", "score_report.pdf"}
    for f in dest.iterdir():
        if f.name not in keep:
            f.unlink() if f.is_file() else shutil.rmtree(f)

    return {"folder": dest, "slug": slug,
            "report_pdf": new_report if new_report.exists() else None,
            "score_report_pdf": new_score if new_score.exists() else None}


def existing_report_links(reports_dir: Path, name: str) -> dict:
    """Report/score links from the name-based folder (independent of any meta.json,
    which the two-PDF layout deletes)."""
    slug = feature_slug(name)
    rep = reports_dir / slug / f"{slug}_report.pdf"
    sco = reports_dir / slug / "score_report.pdf"
    return {"report_pdf": str(rep) if rep.exists() else "",
            "score_report_pdf": str(sco) if sco.exists() else ""}


def finalize_run_reports(cfg: RunConfig, ledger: list[dict]) -> None:
    """After a run: rename each accepted report's folder to the series name, copy in
    that run's score_report.pdf, prune extras, and rewrite the ledger's links."""
    owners = registry_slug_owners()
    for e in ledger:
        if e.get("outcome") != "accepted":
            continue
        code = e["series_code"]
        score_src = cfg.run_dir / "scores" / f"{code}_pipeline" / "score_report.pdf"
        res = finalize_report_folder(cfg.reports_dir, code, e.get("name") or code,
                                     score_src if score_src.exists() else None, owners)
        if res["report_pdf"]:
            e["report_pdf"] = str(res["report_pdf"])
        e["score_report_pdf"] = str(res["score_report_pdf"]) if res["score_report_pdf"] else ""
        e["report_folder"] = str(res["folder"])


# --------------------------------------------------------------------------- #
# Excel trackers                                                               #
# --------------------------------------------------------------------------- #
def _ensure_sheet(wb, title: str, headers: list[str], rename_from: Optional[str]):
    if title in wb.sheetnames:
        ws = wb[title]
    elif rename_from and rename_from in wb.sheetnames:
        ws = wb[rename_from]
        ws.title = title
    else:
        ws = wb.create_sheet(title)
    # write/refresh the header row
    if ws.max_row < 1 or all(c.value is None for c in ws[1]):
        for j, h in enumerate(headers, 1):
            ws.cell(row=1, column=j, value=h)
    for j, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=j)
        if cell.value in (None, ""):
            cell.value = h
        cell.font = Font(name=_FONT, bold=True)
        cell.fill = PatternFill("solid", fgColor="D9E1F2")
    return ws


def _existing_names(ws) -> set[str]:
    return {_nkey(ws.cell(row=r, column=1).value)
            for r in range(2, ws.max_row + 1) if ws.cell(row=r, column=1).value}


def _set_cell(ws, r, c, value, wrap=False):
    cell = ws.cell(row=r, column=c, value=value)
    cell.font = Font(name=_FONT)
    if wrap:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    return cell


def _set_link(ws, r, c, path):
    cell = ws.cell(row=r, column=c)
    rel = _rel(path)
    if rel and Path(TRACKER_XLSX.parent / rel).exists():
        cell.value = Path(rel).name
        cell.hyperlink = rel
        cell.font = Font(name=_FONT, color=_LINK_BLUE, underline="single")
    else:
        cell.value = ""
        cell.font = Font(name=_FONT)
    return cell


def _backfill_links(ws, name_to_links: dict) -> None:
    """Fill empty Full-report / Quant-scores cells on existing rows by matching name."""
    hdr = [ws.cell(row=1, column=j).value for j in range(1, ws.max_column + 1)]
    try:
        fr = hdr.index("Full report") + 1
        qs = hdr.index("Quantitative scores") + 1
    except ValueError:
        return
    for r in range(2, ws.max_row + 1):
        nm = _nkey(ws.cell(row=r, column=1).value)
        links = _match_links(nm, name_to_links)
        if not links:
            continue
        if not ws.cell(row=r, column=fr).value and links.get("report"):
            _set_link(ws, r, fr, links["report"])
        if not ws.cell(row=r, column=qs).value and links.get("score"):
            _set_link(ws, r, qs, links["score"])


def _match_links(nkey: str, name_to_links: dict) -> Optional[dict]:
    if not nkey:
        return None
    if nkey in name_to_links:
        return name_to_links[nkey]
    for k, v in name_to_links.items():          # tolerant containment match
        if k and (k.startswith(nkey) or nkey.startswith(k) or nkey in k or k in nkey):
            return v
    return None


def update_trackers(cfg: RunConfig, ledger: list[dict], append_passed: bool = True) -> dict:
    """Append this run's outcomes to the Passed and All-Tested sheets (dedup by name).
    Existing rows are preserved; only empty link cells on them are backfilled.
    `append_passed=False` (backfill) leaves the hand-curated Passed rows untouched
    apart from link backfill."""
    if TRACKER_XLSX.exists():
        wb = openpyxl.load_workbook(TRACKER_XLSX)
    else:
        wb = openpyxl.Workbook()
        wb.active.title = PASSED_SHEET
    passed = _ensure_sheet(wb, PASSED_SHEET, PASSED_HEADERS, rename_from="Sheet1")
    alltab = _ensure_sheet(wb, ALL_SHEET, ALL_HEADERS, rename_from="Sheet2")

    name_to_links = {_nkey(e.get("name") or e["series_code"]):
                     {"report": e.get("report_pdf"), "score": e.get("score_report_pdf")}
                     for e in ledger}
    _backfill_links(passed, name_to_links)
    _backfill_links(alltab, name_to_links)

    have_passed = _existing_names(passed)
    have_all = _existing_names(alltab)
    added_p = added_a = 0
    for e in ledger:
        name = e.get("name") or e["series_code"]
        nk = _nkey(name)
        rational = e.get("selection_rationale") or ""
        chain = parse_chain(rational, (e.get("hypothesis", {}) or {}).get("mechanism", ""))
        tf = e.get("timeframe") or _timeframe(cfg.start, cfg.end)
        lt = e.get("lead_type") or ""
        rep, sco = e.get("report_pdf"), e.get("score_report_pdf")

        if nk and nk not in have_all:
            r = alltab.max_row + 1
            _set_cell(alltab, r, 1, name); _set_cell(alltab, r, 2, rational, wrap=True)
            _set_cell(alltab, r, 3, chain); _set_cell(alltab, r, 4, tf)
            _set_cell(alltab, r, 5, lt); _set_cell(alltab, r, 6, e.get("outcome", ""))
            _set_cell(alltab, r, 7, e.get("reason", ""), wrap=True)
            _set_link(alltab, r, 8, rep); _set_link(alltab, r, 9, sco)
            have_all.add(nk); added_a += 1

        if append_passed and e.get("modes_passed") and nk and nk not in have_passed:
            r = passed.max_row + 1
            _set_cell(passed, r, 1, name); _set_cell(passed, r, 2, rational, wrap=True)
            _set_cell(passed, r, 3, chain); _set_cell(passed, r, 4, tf)
            _set_cell(passed, r, 5, lt)
            _set_link(passed, r, 6, rep); _set_link(passed, r, 7, sco)
            have_passed.add(nk); added_p += 1

    _tidy_columns(passed, PASSED_HEADERS)
    _tidy_columns(alltab, ALL_HEADERS)
    wb.save(TRACKER_XLSX)
    return {"passed_added": added_p, "all_added": added_a}


def _tidy_columns(ws, headers: list[str]) -> None:
    widths = {"Leading Candidate": 34, "AI gen rational": 60, "Causation chain": 34,
              "Timeframe under consideration": 16, "Lead type": 26, "Outcome": 18,
              "Why rejected / notes": 46, "Full report": 26, "Quantitative scores": 22}
    for j, h in enumerate(headers, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(j)].width = widths.get(h, 20)


# --------------------------------------------------------------------------- #
# Per-run entry point (called by the orchestrator)                             #
# --------------------------------------------------------------------------- #
def track_run(cfg: RunConfig, ledger: list[dict]) -> dict:
    """Finalize report folders, append to the trackers, and record the registry."""
    finalize_run_reports(cfg, ledger)
    stats = update_trackers(cfg, ledger)
    record_tested(cfg, ledger)
    return stats


# --------------------------------------------------------------------------- #
# One-shot backfill + migration of everything that ran before this system     #
# --------------------------------------------------------------------------- #
def backfill_and_migrate(y_id: str = "broad-money") -> dict:
    """Reconstruct the trackers + registry from historical runs and migrate the
    existing report folders to the name-based, two-PDF layout. Idempotent."""
    import json

    reports_dir = REPORTS_ROOT / y_id

    # 0. durable fallbacks from the existing registry (meta.json is deleted by the
    #    two-PDF layout, so the registry preserves timeframe/lead_type across re-runs).
    reg_meta = {code: r for code, r in _load_registry().items()
                if (r.get("y_id") or "") == y_id}

    # 1. merge every historical ledger entry for this Y (best outcome per code wins)
    merged: dict[str, dict] = {}
    for p in sorted(RUN_ROOT.glob("*/run_summary.json")):
        try:
            s = json.loads(p.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if s.get("y_id") != y_id or not s.get("candidate_ledger"):
            continue
        for e in s["candidate_ledger"]:
            code = e.get("series_code")
            if not code:
                continue
            e = dict(e); e["run_id"] = s.get("run_id", "")
            cur = merged.get(code)
            if cur is None or _OUTCOME_RANK.get(e.get("outcome"), 0) > _OUTCOME_RANK.get(cur.get("outcome"), 0):
                if cur:                       # keep any links already gathered
                    for k in ("report_pdf", "score_report_pdf"):
                        e.setdefault(k, cur.get(k))
                merged[code] = e

    # 2. read existing report metas (names, timeframe) and ensure represented
    metas: dict[str, dict] = {}
    if reports_dir.exists():
        for d in reports_dir.iterdir():
            mp = d / "meta.json"
            if mp.is_file():
                try:
                    metas[json.loads(mp.read_text())["x_code"]] = json.loads(mp.read_text())
                except (json.JSONDecodeError, OSError, KeyError):
                    continue

    # 3. migrate each report folder to the name-based, two-PDF layout
    owners = registry_slug_owners()
    finalized: dict[str, dict] = {}
    for code, m in metas.items():
        finalized[code] = finalize_report_folder(reports_dir, code, m.get("x_name") or code,
                                                  None, owners)

    # 4. enrich from meta.json (present only on the first, pre-migration pass) and
    #    ensure every reported series is represented as a tested entry
    for code, m in metas.items():
        e = merged.get(code) or {"series_code": code, "outcome": "accepted",
                                 "run_id": m.get("generated", "")[:10]}
        e.setdefault("name", m.get("x_name") or code)
        if not e.get("lead_type"):
            e["lead_type"] = m.get("lead_type")
        if not e.get("modes_passed"):
            e["modes_passed"] = m.get("modes_passed")
        tf = m.get("timeframe") or {}
        if isinstance(tf, dict) and tf.get("start"):
            e["timeframe"] = _timeframe(tf["start"], tf["end"])
        merged[code] = e

    # 5. apply registry fallbacks + attach links from the (now name-based) folders
    for code, e in merged.items():
        e.setdefault("y_id", y_id)
        r = reg_meta.get(code, {})
        if not e.get("timeframe") and r.get("timeframe"):
            e["timeframe"] = r["timeframe"]
        if not e.get("lead_type") and r.get("lead_type"):
            e["lead_type"] = r["lead_type"]
        links = existing_report_links(reports_dir, e.get("name") or code)
        if links["report_pdf"]:
            e["report_pdf"] = links["report_pdf"]
            e["score_report_pdf"] = links["score_report_pdf"]

    entries = list(merged.values())

    # 5. write registry + trackers (do not append to the hand-curated Passed rows)
    cfg = RunConfig(y_id=y_id, run_id="backfill", dev_mode=True)
    record_tested(cfg, entries)
    stats = update_trackers(cfg, entries, append_passed=False)
    return {"y_id": y_id, "historical_codes": len(entries),
            "folders_migrated": len(finalized), **stats}


if __name__ == "__main__":     # python -m leadind.tracking [y_id]
    import sys
    yid = sys.argv[1] if len(sys.argv) > 1 else "broad-money"
    print(backfill_and_migrate(yid))

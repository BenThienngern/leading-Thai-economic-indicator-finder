"""Pipeline orchestrator (spec §3, §4, §7).

Coordinates the stages with modest parallelism, per-stage checkpointing (resume
without repeating work), budget stops, comparative survival, and a status file
the UI polls. All LLM spend flows through the BudgetTracker in the adapter.

Phases:
  A. per fresh candidate: extract (2) -> score (3) -> analyst (4)   [checkpointed]
  B. comparative survival + Opus arbitration of borderline cases
  C. per survivor: stress (5) -> review (6, one revise loop) -> compile (7)
Cached candidates skip A-C and return their existing report.
"""
from __future__ import annotations

import json
import math
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from .config import RunConfig, ensure_run_dirs
from .llm.budget import BudgetTracker, BudgetStop
from .mpl_safe import MPL_LOCK
from . import cache
from . import tracking
from .data_io import series_name, feature_slug
from .lead_modes import _bands
from .report import render
from .stages.stage0_target import run_stage0
from .stages.stage1_propose import propose
from .stages.stage2_extract import ensure_series
from .stages.stage3_score import score_candidate
from .stages.stage4_analyst import analyze
from .stages.stage5_stress import stress
from .stages.stage6_review import review
from .stages.stage7_compile import compile_report


class Status:
    """Writes run/<id>/status.json for the UI to poll."""

    def __init__(self, cfg: RunConfig, budget: BudgetTracker, on_update: Optional[Callable] = None):
        self.cfg = cfg
        self.budget = budget
        self.on_update = on_update
        self.state = {
            "run_id": cfg.run_id, "y_code": cfg.y_code, "y_id": cfg.y_id,
            "phase": "starting", "started": datetime.now(timezone.utc).isoformat(),
            "notices": [], "candidates": {}, "budget": budget.snapshot(), "done": False,
        }

    def notice(self, msg: str):
        if msg not in self.state["notices"]:
            self.state["notices"].append(msg)

    def cand(self, code: str, **kw):
        self.state["candidates"].setdefault(code, {"x_code": code})
        self.state["candidates"][code].update(kw)

    def set(self, **kw):
        self.state.update(kw)

    def flush(self):
        self.state["budget"] = self.budget.snapshot()
        self.state["updated"] = datetime.now(timezone.utc).isoformat()
        (self.cfg.run_dir / "status.json").write_text(json.dumps(self.state, indent=2, default=str))
        if self.on_update:
            try:
                self.on_update(self.state)
            except Exception:
                pass


def _load_json(p: Path):
    try:
        return json.loads(p.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def run_pipeline(cfg: RunConfig, on_update: Optional[Callable] = None) -> dict:
    ensure_run_dirs(cfg)
    budget = BudgetTracker(budget_path=cfg.run_dir / "budget.json", config=cfg.budget)
    st = Status(cfg, budget, on_update)

    # ---- Stage 0: target + episodes (resume if present) ---------------------
    st.set(phase="stage0-target"); st.flush()
    episodes = _load_json(cfg.run_dir / "episodes.json") or run_stage0(cfg)
    if episodes.get("recalibration_recommended"):
        st.notice("recalibration_recommended: Y is not the calibrated broad-money series; "
                  "episode detection re-run with the frozen config but should be recalibrated.")
    st.set(episodes={"n": len(episodes.get("episodes", [])),
                     "crises_without_spike": episodes.get("crises_without_spike", [])})

    # ---- exclusion registry: never re-propose an already-tested series ------
    tested = tracking.tested_codes(cfg)

    # ---- Stage 1: propose (resume if present) -------------------------------
    st.set(phase="stage1-propose"); st.flush()
    existing = _load_json(cfg.run_dir / "candidates.json")
    if existing and existing.get("candidates"):
        candidates = existing["candidates"]
    else:
        candidates = propose(cfg, episodes, budget, exclude_codes=tested)
    for c in candidates:
        c["cached"] = False   # cached-report reuse is replaced by the tested-registry exclusion
        st.cand(c["series_code"], stage="proposed", hypothesis=c.get("hypothesis"))
    st.flush()

    fresh = [c for c in candidates if not c["cached"]]
    cached_cands = [c for c in candidates if c["cached"]]

    # ---- Phase A: extract + score + lead-modes (deterministic, NO LLM) ------
    st.set(phase="phaseA-score"); st.flush()
    a_results: dict[str, dict] = {}   # EVERY fresh candidate's phase-A outcome

    def phase_a(cand: dict) -> dict:
        code = cand["series_code"]
        try:
            stage2 = ensure_series(code, cfg, allow_fetch=cfg.allow_fetch)
            st.cand(code, stage="extracted", available=stage2["available"],
                    source=stage2.get("source"))
            if not stage2["available"]:
                st.cand(code, stage="data_unavailable", reason=stage2.get("reason"))
                return {"cand": cand, "stage2": stage2, "outcome": "data_unavailable",
                        "reason": stage2.get("reason")}
            score = _load_json(cfg.run_dir / "scores" / f"{code}.json") \
                or score_candidate(cfg, cand, episodes.get("episodes", []))
            st.cand(code, stage="scored", lead_type=score.get("lead_type"),
                    modes_passed=score.get("modes_passed"))
            st.flush()
            return {"cand": cand, "stage2": stage2, "score": score, "outcome": "scored"}
        except Exception as e:
            st.cand(code, stage="error", error=f"{type(e).__name__}: {e}")
            (cfg.run_dir / "logs" / f"{code}.err").write_text(traceback.format_exc())
            return {"cand": cand, "outcome": "error", "reason": f"{type(e).__name__}: {e}"}

    with ThreadPoolExecutor(max_workers=max(1, cfg.concurrency)) as ex:
        for fut in as_completed([ex.submit(phase_a, c) for c in fresh]):
            r = fut.result()
            a_results[r["cand"]["series_code"]] = r
    scored: dict[str, dict] = {k: r for k, r in a_results.items() if r["outcome"] == "scored"}
    st.flush()

    # ---- Phase B: deterministic mode-based survival (no LLM; NEVER empty) ---
    st.set(phase="phaseB-survival"); st.flush()
    survivors, exploratory = _survive_modes(list(scored.values()))
    surv_codes = {r["cand"]["series_code"] for r in survivors}
    if exploratory:
        st.notice("No candidate met a lead-mode threshold; surfacing the best few as "
                  "WEAK EVIDENCE — EXPLORATORY (QUANT_REDESIGN Change 3).")
    for code, r in scored.items():
        st.cand(code, stage="survived" if code in surv_codes else "dropped",
                lead_type=r["score"].get("lead_type"))
    st.flush()

    # ---- Phase C: analyst + stress + slim review + compile (survivors) -----
    st.set(phase="phaseC-report"); st.flush()
    c_results: dict[str, dict] = {}

    def phase_c(r: dict) -> dict:
        cand, score = r["cand"], r["score"]
        code = cand["series_code"]
        try:
            if not budget.can_call_llm():
                return {"code": code, "outcome": "skipped_budget",
                        "reason": "budget hard-stop before this report was written"}
            analysis = _load_json(cfg.run_dir / "analysis" / f"{code}.json") \
                or analyze(cfg, cand, score, budget)
            strs = _load_json(cfg.run_dir / "stress" / f"{code}.json") \
                or (stress(cfg, cand, score, episodes, budget) if budget.can_call_llm() else {"narrative": "", "verdict": "n/a"})
            verdict = review(cfg, cand, score, analysis, strs, budget) if budget.can_call_llm() \
                else {"verdict": "ACCEPT", "issues": ["budget hard-stop: review skipped"]}
            # ONE revise loop: regenerate the flagged prose and re-review. Not force-accept.
            revised = False
            if verdict["verdict"] == "REVISE" and budget.can_call_llm():
                revised = True
                analysis = analyze(cfg, cand, score, budget)
                strs = stress(cfg, cand, score, episodes, budget) if budget.can_call_llm() else strs
                verdict = review(cfg, cand, score, analysis, strs, budget)
            st.cand(code, stage=f"reviewed:{verdict['verdict']}")
            if verdict["verdict"] != "ACCEPT":
                return {"code": code, "outcome": "rejected", "verdict": verdict,
                        "reason": ("reviewer did not accept"
                                   + (" after one revision" if revised else "")
                                   + ": " + "; ".join((verdict.get("issues") or ["unspecified"])[:2]))}
            with MPL_LOCK:   # charts use pyplot global state; serialize across threads
                rep = compile_report(cfg, score, episodes.get("episodes", []),
                                     analysis=analysis, stress=strs, stage2=r["stage2"],
                                     candidate=cand, exploratory=r.get("exploratory", False))
            st.cand(code, stage="report", pdf=rep["render"].get("pdf"),
                    lead_type=rep["meta"]["lead_type"])
            st.flush()
            return {"code": code, "outcome": "accepted", "report": rep, "verdict": verdict}
        except BudgetStop:
            st.cand(code, stage="skipped-budget")
            return {"code": code, "outcome": "skipped_budget",
                    "reason": "budget hard-stop hit before this report was compiled"}
        except Exception as e:
            st.cand(code, stage="error", error=f"{type(e).__name__}: {e}")
            (cfg.run_dir / "logs" / f"{code}.err").write_text(traceback.format_exc())
            return {"code": code, "outcome": "error", "reason": f"{type(e).__name__}: {e}"}

    with ThreadPoolExecutor(max_workers=max(1, cfg.concurrency)) as ex:
        for fut in as_completed([ex.submit(phase_c, r) for r in survivors]):
            res = fut.result()
            c_results[res["code"]] = res
    accepted = [c for c, r in c_results.items() if r["outcome"] == "accepted"]
    rejected = [c for c, r in c_results.items() if r["outcome"] == "rejected"]

    # ---- per-candidate ledger (never return empty-handed) ------------------
    ledger = _build_ledger(cfg, candidates, a_results, scored, surv_codes,
                           c_results, cached_cands, exploratory)

    # ---- per-feature rejection reports (concise reason + why-rejected) ------
    st.set(phase="rejection-reports"); st.flush()
    rejected_reports = _write_rejection_reports(cfg, ledger, scored)
    if rejected_reports:
        st.notice(f"Wrote {len(rejected_reports)} rejected-feature report(s) under run/rejected/.")

    # ---- accumulate outcomes: name-based report folders + trackers + registry
    st.set(phase="tracking"); st.flush()
    try:
        tstats = tracking.track_run(cfg, ledger)
        st.notice(f"Trackers updated (+{tstats['passed_added']} passed, "
                  f"+{tstats['all_added']} all-tested); registry recorded.")
    except Exception as e:
        st.notice(f"tracking step failed (non-fatal): {type(e).__name__}: {e}")
        (cfg.run_dir / "logs" / "tracking.err").write_text(traceback.format_exc())

    # ---- run summary + human-readable digest -------------------------------
    summary = _summary(cfg, candidates, accepted, rejected, cached_cands, budget,
                       ledger, exploratory, rejected_reports)
    (cfg.run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    (cfg.run_dir / "run_digest.md").write_text(_render_digest(cfg, summary))
    st.set(phase="done", done=True, summary=summary); st.flush()
    return summary


def _survive_modes(rows: list[dict]) -> tuple[list[dict], bool]:
    """Deterministic mode-based survival (QUANT_REDESIGN Change 3).

    Survive = at least one lead mode passes. Rank survivors by how many modes passed
    (then how far past the band). NEVER empty: if zero pass, surface the best few by
    near-miss margin as EXPLORATORY. Returns (survivors, exploratory_flag).
    """
    from .lead_modes import near_miss_margin
    if not rows:
        return [], False
    passers = [r for r in rows if r["score"].get("modes_passed")]
    if passers:
        passers.sort(key=lambda r: (-len(r["score"]["modes_passed"]),
                                    near_miss_margin(r["score"].get("modes", {}))))
        for r in passers:
            r["exploratory"] = False
        return passers[:12], False
    ranked = sorted(rows, key=lambda r: near_miss_margin(r["score"].get("modes", {})))
    survivors = ranked[:5]
    for r in survivors:
        r["exploratory"] = True
    return survivors, True


def _mode_verdicts(score: dict) -> dict:
    m = score.get("modes", {}) or {}
    return {k: (m.get(k, {}) or {}).get("verdict") for k in
            ("global", "inflection", "spike", "directional", "window") if m.get(k)}


def _build_ledger(cfg, candidates, a_results, scored, surv_codes, c_results,
                  cached_cands, exploratory) -> list[dict]:
    """One record per proposed candidate: why selected, its mode verdicts, and its
    outcome + why. Guarantees a run is never empty-handed."""
    cached_codes = {cc["series_code"] for cc in cached_cands}
    ledger = []
    for c in candidates:
        code = c["series_code"]
        score = (scored.get(code, {}) or {}).get("score", {}) or {}
        entry = {
            "series_code": code, "name": series_name(code),
            "selection_rationale": c.get("rationale", ""),
            "hypothesis": c.get("hypothesis", {}),
            "lead_type": score.get("lead_type"),
            "modes_passed": score.get("modes_passed", []),
            "mode_verdicts": _mode_verdicts(score),
        }
        if code in cached_codes:
            entry["outcome"] = "cached"
            entry["reason"] = "A report already exists for this X–Y pair; reused as-is."
            entry["report_pdf"] = str(cache.report_pdf(cfg, code))
        elif code in c_results:
            cr = c_results[code]
            entry["outcome"] = cr["outcome"]
            if cr["outcome"] == "accepted":
                entry["reason"] = (f"Published — {score.get('lead_type', 'lead')}"
                                   + (" [EXPLORATORY: no mode met its threshold]" if exploratory else "") + ".")
                entry["report_pdf"] = cr["report"]["render"].get("pdf")
            else:
                entry["reason"] = cr.get("reason", cr["outcome"])
        elif code in scored and code not in surv_codes:
            entry["outcome"] = "dropped_survival"
            entry["reason"] = ("No lead mode met its threshold and this candidate was not "
                               "among the best few surfaced as exploratory.")
        elif code in a_results:
            ar = a_results[code]
            entry["outcome"] = ar["outcome"]     # data_unavailable / error / skipped_budget
            entry["reason"] = ar.get("reason", ar["outcome"])
        else:
            entry["outcome"] = "not_processed"
            entry["reason"] = "Not processed."
        ledger.append(entry)
    return ledger


# --------------------------------------------------------------------------- #
# Rejected-feature reports (deterministic; concise reason + why-rejected)      #
# --------------------------------------------------------------------------- #
# Outcomes that mean "proposed but not published" -> get a rejection report.
_REJECT_OUTCOMES = {"rejected", "dropped_survival", "data_unavailable",
                    "error", "skipped_budget"}
_OUTCOME_LABELS = {
    "rejected": "REJECTED — reviewer did not accept",
    "dropped_survival": "REJECTED — no lead mode met its threshold",
    "data_unavailable": "NOT TESTED — data unavailable",
    "error": "NOT TESTED — processing error",
    "skipped_budget": "NOT TESTED — budget hard-stop",
}


def _fmt(v) -> str:
    return "—" if v is None else (f"{v:.3g}" if isinstance(v, float) else str(v))


def _reject_diagnostics(modes: dict, bands: dict) -> list[tuple]:
    """Per-mode (name, verdict, detail-vs-band) for the rejection report. Cites the
    current (loosened) bands so the reader sees exactly what the feature missed."""
    if not modes:
        return []
    ib = bands.get("inflection", {}); sb = bands.get("spike", {})
    db = bands.get("directional", {}); wb = bands.get("window", {})
    rows = []
    for name in ("global", "inflection", "spike", "directional", "window"):
        v = modes.get(name)
        if not isinstance(v, dict):
            continue
        vd = v.get("verdict"); mt = v.get("metrics", {}) or {}
        if name == "global":
            n = mt.get("n_subcriteria_passed")
            if n is None:
                n = sum(bool(mt.get(k)) for k in ("ccf_ok", "granger_ok", "oos_ok"))
            detail = (f"{n} of 3 sub-criteria held (needs 2) — CCF {mt.get('ccf_ok')}, "
                      f"Granger {mt.get('granger_ok')}, OOS {mt.get('oos_ok')}")
        elif name == "inflection":
            if vd == "insufficient_events":
                detail = (f"only {_fmt(mt.get('n_y_turns'))} major Y turning points "
                          f"(needs ≥{ib.get('min_events', 4)} to judge)")
            else:
                detail = (f"recall {_fmt(mt.get('recall'))} of Y's turns "
                          f"(needs ≥{ib.get('recall_min', 0.33)}); false-signal "
                          f"{_fmt(mt.get('false_signal_rate'))} (needs ≤{ib.get('false_signal_max', 0.6)})")
        elif name == "spike":
            if vd == "insufficient_events":
                detail = (f"only {_fmt(mt.get('n_evaluable'))} evaluable episodes "
                          f"(needs ≥{sb.get('min_events', 4)} to judge)")
            else:
                detail = (f"hit-rate {_fmt(mt.get('hit_rate'))} (needs ≥{sb.get('hit_rate_min', 0.5)}); "
                          f"false-alarm {_fmt(mt.get('false_alarm_rate'))} (needs ≤{sb.get('false_alarm_max', 0.6)})")
        elif name == "directional":
            if vd == "insufficient_events":
                detail = (f"only n={_fmt(mt.get('n'))} usable months "
                          f"(needs ≥{db.get('min_n', 24)} to judge)")
            else:
                detail = (f"uplift {_fmt(mt.get('uplift'))} over Y's persistence baseline "
                          f"(needs ≥{db.get('uplift_min', 0.05)}; accuracy {_fmt(mt.get('accuracy'))} "
                          f"vs {_fmt(mt.get('baseline'))})")
        elif name == "window":
            win_m = mt.get("window_months", mt.get("best_window_months"))
            detail = (f"best sustained sign-consistent window {_fmt(win_m)} months "
                      f"(needs ≥{wb.get('min_months', 18)} at corr ≥{wb.get('corr_min', 0.25)})")
        rows.append((name, vd, detail))
    return rows


def _write_rejection_reports(cfg, ledger, scored) -> list[dict]:
    """Render a deterministic per-feature report for every proposed feature that was
    not published, explaining concisely why it was rejected. Writes under
    run/<id>/rejected/<feature-slug>_rejected_report.pdf and records the path back on
    the ledger entry. Returns a compact list for the run summary."""
    out_dir = cfg.run_dir / "rejected"
    bands = _bands()
    y_name = series_name(cfg.y_code)
    results = []
    for e in ledger:
        if e.get("outcome") not in _REJECT_OUTCOMES:
            continue
        code = e["series_code"]
        x_name = e.get("name") or code
        modes = ((scored.get(code, {}) or {}).get("score", {}) or {}).get("modes", {}) or {}
        model = {
            "meta": {
                "x_code": code, "x_name": x_name,
                "y_code": cfg.y_code, "y_name": y_name,
                "timeframe": f"{cfg.start} → {cfg.end}",
                "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "config_hash": cfg.config_hash(),
                "outcome": e["outcome"],
            },
            "outcome_label": _OUTCOME_LABELS.get(e["outcome"], "REJECTED"),
            "reason": e.get("reason", ""),
            "selection_rationale": e.get("selection_rationale", ""),
            "hypothesis": e.get("hypothesis", {}),
            "diagnostics": _reject_diagnostics(modes, bands),
        }
        stem = f"{feature_slug(x_name or code)}_rejected_report"
        try:
            r = render.render_rejection_pdf(model, out_dir, stem)
            path = r.get("pdf") or r.get("html")
        except Exception as ex:  # never let a rejection report sink the run
            path = None
            (cfg.run_dir / "logs" / f"{code}.reject.err").write_text(f"{type(ex).__name__}: {ex}")
        e["rejection_report_pdf"] = path
        results.append({"series_code": code, "name": x_name,
                        "outcome": e["outcome"], "reason": e.get("reason", ""),
                        "report_pdf": path})
    return results


def _summary(cfg, candidates, accepted, rejected, cached_cands, budget,
             ledger, exploratory, rejected_reports=None) -> dict:
    from collections import Counter
    oc = Counter(e["outcome"] for e in ledger)

    def codes_with(o):
        return [e["series_code"] for e in ledger if e["outcome"] == o]

    return {
        "run_id": cfg.run_id, "y_code": cfg.y_code, "y_id": cfg.y_id,
        "config_hash": cfg.config_hash(),
        "exploratory": exploratory,
        "counts": {
            "proposed": len(candidates),
            "cached": oc.get("cached", 0),
            "accepted": oc.get("accepted", 0),
            "rejected": oc.get("rejected", 0),
            "dropped_survival": oc.get("dropped_survival", 0),
            "data_unavailable": oc.get("data_unavailable", 0),
            "skipped_budget": oc.get("skipped_budget", 0),
            "error": oc.get("error", 0),
        },
        "accepted": accepted, "rejected": rejected,
        "dropped_survival": codes_with("dropped_survival"),
        "data_unavailable": codes_with("data_unavailable"),
        "skipped_budget": codes_with("skipped_budget"),
        "candidate_ledger": ledger,
        "rejected_reports": rejected_reports or [],
        "cached_reports": [cache.cache_entry(cfg, c["series_code"]) for c in cached_cands],
        "budget": budget.snapshot(),
    }


def _render_digest(cfg, summary: dict) -> str:
    """Human-readable per-candidate digest — always written, so a run is never empty-handed."""
    c = summary["counts"]
    L = [f"# Run digest — {summary['run_id']}",
         f"Target Y: {series_name(cfg.y_code)} (`{cfg.y_code}`) · window {cfg.start} → {cfg.end}",
         "",
         (f"Proposed **{c['proposed']}** · published **{c['accepted']}** · "
          f"dropped **{c['dropped_survival']}** · data-unavailable **{c['data_unavailable']}** · "
          f"cached **{c['cached']}**"), ""]
    if summary.get("exploratory"):
        L += ["> **WEAK EVIDENCE — EXPLORATORY:** no candidate met a lead-mode threshold this "
              "run; the best few are shown as exploratory.", ""]
    for e in summary["candidate_ledger"]:
        L.append(f"## {e['name']} (`{e['series_code']}`) — {e['outcome'].replace('_', ' ').upper()}")
        L.append(f"- **Why proposed:** {e.get('selection_rationale', '') or '(none recorded)'}")
        if e.get("mode_verdicts"):
            L.append(f"- **Lead modes:** {e['mode_verdicts']}  ·  passed: {e.get('modes_passed') or 'none'}")
        L.append(f"- **Lead type:** {e.get('lead_type')}")
        L.append(f"- **Outcome — {e['outcome']}:** {e.get('reason', '')}")
        if e.get("report_pdf"):
            L.append(f"- **Report PDF:** {e['report_pdf']}")
        if e.get("rejection_report_pdf"):
            L.append(f"- **Rejected-feature report:** {e['rejection_report_pdf']}")
        L.append("")
    rr = summary.get("rejected_reports") or []
    if rr:
        L.append("## Rejected proposed features (why each was not published)")
        for r in rr:
            L.append(f"- **{r['name']}** (`{r['series_code']}`) — {r['outcome']}: "
                     f"{r.get('reason', '')}")
            if r.get("report_pdf"):
                L.append(f"  - report: {r['report_pdf']}")
        L.append("")
    return "\n".join(L)

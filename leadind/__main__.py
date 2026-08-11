"""Headless CLI for the leading-indicator pipeline.

Examples
--------
  # dev_mode smoke run (Sonnet, 3 candidates, $5 cap)
  python -m leadind --dev --candidates 3 --cap 5

  # full run (Opus proposer + arbitration, Sonnet elsewhere, 20 candidates, $10 cap)
  python -m leadind --candidates 20 --cap 10

  # a different Y or timeframe
  python -m leadind --y ECMFDC00M000065 --start 2010-01-01 --end 2026-01-01
"""
from __future__ import annotations

from . import mpl_safe  # noqa: F401  (force Agg backend before matplotlib imports)

import argparse
import json

from .config import RunConfig, BudgetConfig, DEFAULT_Y_CODE, DEFAULT_START, DEFAULT_END
from .data_io import series_name
from .orchestrator import run_pipeline


def main():
    ap = argparse.ArgumentParser(description="Thai liquidity leading-indicator pipeline")
    ap.add_argument("--y", default=DEFAULT_Y_CODE, help="target Y series code")
    ap.add_argument("--start", default=DEFAULT_START)
    ap.add_argument("--end", default=DEFAULT_END)
    ap.add_argument("--dev", action="store_true", help="dev_mode: all roles on Sonnet")
    ap.add_argument("--smoke", action="store_true", help="smoke: all roles on Haiku")
    ap.add_argument("--candidates", type=int, default=None)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--cap", type=float, default=10.0, help="budget hard cap ($)")
    ap.add_argument("--fetch", action="store_true", help="fetch missing series via BOT API")
    ap.add_argument("--run-id", default=None)
    args = ap.parse_args()

    # Clamp the requested window to the dates actually available for Y.
    start, end = args.start, args.end
    try:
        from .data_io import load_series
        idx = load_series(args.y).index
        first, last = idx.min().date().isoformat(), idx.max().date().isoformat()
        if start < first:
            print(f"Start {start} precedes available data; using {first}."); start = first
        if end > last:
            print(f"End {end} exceeds available data; using {last}."); end = last
    except Exception as e:
        print(f"(could not check {args.y} coverage: {e}; using dates as given)")

    y_id = "broad-money" if args.y == DEFAULT_Y_CODE else args.y.lower()
    cfg = RunConfig(
        y_code=args.y, y_id=y_id, y_name=series_name(args.y),
        y_is_yoy=("YOY" in args.y.upper()),
        start=start, end=end,
        dev_mode=args.dev, smoke=args.smoke,
        n_candidates=args.candidates, concurrency=args.concurrency,
        allow_fetch=args.fetch, run_id=args.run_id or "",
        budget=BudgetConfig(hard_cap=args.cap,
                            soft_stop=max(0.1, args.cap - 1.5),
                            hard_stop=max(0.2, args.cap - 0.5)),
    )
    print(f"Run {cfg.run_id} | Y={cfg.y_code} | "
          f"{'dev' if cfg.dev_mode else 'smoke' if cfg.smoke else 'FULL'} mode | "
          f"{cfg.n_candidates} candidates | cap ${args.cap}")
    summary = run_pipeline(cfg)
    print("\n=== RUN SUMMARY ===")
    print(json.dumps(summary["counts"], indent=2))
    print("budget: $%.3f / $%.2f" % (summary["budget"]["total"], args.cap))

    # Per-candidate ledger — never return empty-handed.
    ledger = summary.get("candidate_ledger", [])
    if summary["counts"]["accepted"] == 0 and summary["counts"]["cached"] == 0:
        print("\nNo reports were published — no candidate demonstrated a clear lead.")
        print("Here is every candidate, why it was proposed, and why it was dropped:")
    print("\n=== CANDIDATE LEDGER ===")
    for e in ledger:
        h = e.get("hypothesis", {})
        print(f"\n• {e['name']} ({e['series_code']}) — {e['outcome'].replace('_',' ').upper()}")
        print(f"    why proposed : {_wrap(e.get('selection_rationale',''))}")
        print(f"    hypothesis   : sign {h.get('expected_sign')}, lead {h.get('lead_months')}m, "
              f"mechanism {h.get('mechanism','')}, regime {h.get('regime','')}")
        if e.get("quality_score") is not None:
            print(f"    analyst      : quality {e.get('quality_score')}/100, lead-type {e.get('lead_type')}")
        print(f"    outcome      : {e.get('reason','')}")
        if e.get("report_pdf"):
            print(f"    report       : {e['report_pdf']}")
        if e.get("rejection_report_pdf"):
            print(f"    reject report: {e['rejection_report_pdf']}")
    if summary.get("rejected_reports"):
        print(f"\nrejected-feature reports ({len(summary['rejected_reports'])}) in : "
              f"{cfg.run_dir / 'rejected'}")
    print(f"\nreports in : {cfg.reports_dir}")
    print(f"full digest: {cfg.run_dir / 'run_digest.md'}")


def _wrap(text: str, width: int = 88) -> str:
    import textwrap
    text = " ".join(str(text).split())
    return ("\n" + " " * 19).join(textwrap.wrap(text, width)) if text else "(none)"


if __name__ == "__main__":
    main()

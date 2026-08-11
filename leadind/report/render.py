"""Report renderer — assemble the report HTML and convert to PDF (spec §5, §7).

Deterministic layout (no LLM). Charts are embedded as base64 data-URIs so the PDF
is self-contained. HTML->PDF reuses pipeline._html_to_pdf (headless Chrome/Edge,
weasyprint fallback) so we don't reinvent conversion.
"""
from __future__ import annotations

import base64
import html
from datetime import datetime
from pathlib import Path
from typing import Optional

_CSS = """
* { box-sizing: border-box; }
body { font-family: -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif;
       color: #1c2833; line-height: 1.5; max-width: 900px; margin: 0 auto;
       padding: 32px 40px; font-size: 13.5px; }
h1 { font-size: 22px; margin: 0 0 2px; }
h2 { font-size: 15px; margin: 26px 0 6px; padding-bottom: 4px;
     border-bottom: 2px solid #c0392b; color: #922b21; }
.sub { color: #5d6d7e; font-size: 12px; margin-bottom: 4px; }
.badges { margin: 10px 0 4px; }
.badge { display: inline-block; background: #c0392b; color: #fff; border-radius: 12px;
         padding: 2px 11px; font-size: 11px; font-weight: 600; margin-right: 6px; }
.badge.alt { background: #2c3e50; }
.badge.muted { background: #7f8c8d; }
table.kv { border-collapse: collapse; width: 100%; margin: 8px 0 4px; }
table.kv td { padding: 4px 8px; border-bottom: 1px solid #ecf0f1; font-size: 12.5px; }
table.kv td.k { color: #5d6d7e; width: 42%; }
img.chart { width: 100%; margin: 6px 0 2px; border: 1px solid #ecf0f1; border-radius: 4px; }
.caption { font-size: 11.5px; color: #5d6d7e; margin: 0 0 8px; font-style: italic; }
.note { background: #fef9e7; border-left: 3px solid #f1c40f; padding: 8px 12px;
        font-size: 12px; margin: 8px 0; }
.dummy { color: #b03a2e; font-size: 11px; text-transform: uppercase; letter-spacing: .5px; }
footer { margin-top: 28px; color: #95a5a6; font-size: 10.5px; border-top: 1px solid #ecf0f1;
         padding-top: 8px; }
p { margin: 6px 0; }
"""


def _img_data_uri(png_path: Optional[str]) -> Optional[str]:
    if not png_path or not Path(png_path).exists():
        return None
    b = Path(png_path).read_bytes()
    return "data:image/png;base64," + base64.b64encode(b).decode()


def _kv_table(rows: list[tuple[str, str]]) -> str:
    trs = "".join(
        f"<tr><td class='k'>{html.escape(str(k))}</td><td>{html.escape(str(v))}</td></tr>"
        for k, v in rows
    )
    return f"<table class='kv'>{trs}</table>"


def _p(text: str) -> str:
    # allow pre-escaped section prose; wrap paragraphs
    parts = [html.escape(t).replace("\n", "<br>") for t in str(text).split("\n\n")]
    return "".join(f"<p>{t}</p>" for t in parts if t.strip())


def build_html(model: dict) -> str:
    m = model["meta"]
    sec = model["sections"]
    charts = model.get("charts", {})
    key = model.get("key_numbers", [])

    badges = [f"<span class='badge'>{html.escape(m.get('lead_type','—'))}</span>"]
    if m.get("cached"):
        badges.append("<span class='badge muted'>cached</span>")
    if m.get("dummy_prose"):
        badges.append("<span class='badge alt'>DRAFT PROSE</span>")
    banner = ("<div class='note' style='border-left-color:#c0392b;background:#fdecea'>"
              "<b>WEAK EVIDENCE — EXPLORATORY.</b> No lead mode met its threshold this run; "
              "this candidate is shown as the best available, not a confirmed lead.</div>"
              if m.get("exploratory") else "")

    overlay = _img_data_uri(charts.get("overlay"))
    highlight = _img_data_uri(charts.get("highlight"))

    def dummy_tag(name):
        return (f"<div class='dummy'>[placeholder — {name} written by the LLM stage]</div>"
                if m.get("dummy_prose") else "")

    body = f"""
<h1>{html.escape(m['x_name'])} → {html.escape(m['y_name'])}</h1>
<div class='sub'>Leading-indicator report · X = <code>{html.escape(m['x_code'])}</code> ·
   Y = <code>{html.escape(m['y_code'])}</code> · window {html.escape(m['timeframe'])}</div>
<div class='badges'>{''.join(badges)}</div>
{banner}

<h2>1 · Economic rationale</h2>
{dummy_tag('rationale')}{_p(sec.get('rationale',''))}

<h2>2 · Quantitative evidence (plain language)</h2>
{dummy_tag('quant explanation')}{_p(sec.get('quant',''))}
{_kv_table(key) if key else ''}

<h2>3 · Lead-type classification</h2>
{dummy_tag('classification')}{_p(sec.get('lead_classification',''))}

<h2>4 · Crisis / episode behavior</h2>
{dummy_tag('stress narrative')}{_p(sec.get('crisis_behavior',''))}

<h2>5 · Publication lag &amp; effective early warning</h2>
{_p(sec.get('publication_lag',''))}

<h2>6 · Charts</h2>
{("<img class='chart' src='%s'/>" % overlay) if overlay else "<p>(overlay chart unavailable)</p>"}
<div class='caption'>{html.escape(charts.get('overlay_caption','Full-timeframe standardized overlay.'))}</div>
{("<img class='chart' src='%s'/>" % highlight) if highlight else "<p>(lead-highlight chart unavailable)</p>"}
<div class='caption'>{html.escape(charts.get('highlight_caption',''))}</div>

<footer>Generated {html.escape(m.get('generated',''))} · config {html.escape(m.get('config_hash',''))}
 · quantitative scores from pipeline.py (single source of truth) · charts rendered deterministically.</footer>
"""
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{_CSS}</style></head><body>{body}</body></html>"


def _html_to_pdf_paths(html_str: str, out_dir: Path, stem: str) -> dict:
    """Write <stem>.html and convert to <stem>.pdf. Returns paths + engine info."""
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / f"{stem}.html"
    pdf_path = out_dir / f"{stem}.pdf"
    html_path.write_text(html_str)

    engine, err = None, None
    try:
        from pipeline import _html_to_pdf
        pdf_out, engine = _html_to_pdf(str(html_path), str(pdf_path))
        if not pdf_out:
            err = "no PDF engine (Chrome/Edge/weasyprint) available; HTML kept"
    except Exception as e:  # pragma: no cover
        err = f"{type(e).__name__}: {e}"

    return {
        "html": str(html_path),
        "pdf": str(pdf_path) if pdf_path.exists() else None,
        "engine": engine,
        "error": err,
    }


def render_pdf(model: dict, out_dir: Path, stem: str = "report") -> dict:
    """Write <stem>.html and convert to <stem>.pdf (default stem 'report' for
    backward compatibility; callers pass '<feature-slug>_report'). Returns paths."""
    return _html_to_pdf_paths(build_html(model), out_dir, stem)


def build_rejection_html(model: dict) -> str:
    """Deterministic one-page report explaining why a proposed feature was rejected
    (no LLM). `model` carries the feature identity, hypothesis, outcome, the concise
    reason, and the per-mode diagnostics assembled by the orchestrator."""
    m = model["meta"]
    reason = model.get("reason", "")
    diag = model.get("diagnostics", [])       # list of (mode, verdict, detail)
    hyp = model.get("hypothesis", {}) or {}
    rationale = model.get("selection_rationale", "")
    outcome_label = model.get("outcome_label", m.get("outcome", "rejected"))

    verdict_class = {"pass": "vpass", "fail": "vfail",
                     "insufficient_events": "vskip"}
    diag_rows = "".join(
        f"<tr><td>{html.escape(str(md))}</td>"
        f"<td class='{verdict_class.get(vd, 'vskip')}'>{html.escape(str(vd or '—'))}</td>"
        f"<td>{html.escape(str(detail))}</td></tr>"
        for md, vd, detail in diag) or \
        "<tr><td colspan='3'><em>No lead-mode diagnostics available (candidate was not scored).</em></td></tr>"

    hyp_bits = []
    if hyp.get("expected_sign") is not None:
        hyp_bits.append(f"expected sign {'+' if int(hyp.get('expected_sign', 1)) >= 0 else '−'}")
    if hyp.get("lead_months") is not None:
        hyp_bits.append(f"hypothesized lead ≈ {hyp.get('lead_months')} months")
    if hyp.get("mechanism"):
        hyp_bits.append(str(hyp.get("mechanism")))
    hyp_txt = "; ".join(hyp_bits) if hyp_bits else "—"

    body = f"""
<h1>{html.escape(m['x_name'])} → {html.escape(m['y_name'])}</h1>
<div class='sub'>Rejected-feature report · X = <code>{html.escape(m['x_code'])}</code> ·
   Y = <code>{html.escape(m['y_code'])}</code> · window {html.escape(m.get('timeframe',''))}</div>
<div class='badges'><span class='badge rej'>{html.escape(outcome_label)}</span></div>
<div class='note rejnote'><b>Why it was rejected:</b> {html.escape(str(reason))}</div>

<h2>1 · Why it was proposed</h2>
{_p(rationale or '(no selection rationale recorded)')}
<table class='kv'><tr><td class='k'>Pre-registered hypothesis</td><td>{html.escape(hyp_txt)}</td></tr></table>

<h2>2 · Lead-mode evidence (why it did not qualify)</h2>
<p>A feature qualifies as a leading indicator if it passes <b>any one</b> lead mode (the global mode
 needs 2 of its 3 sub-criteria). Below is how this feature scored against each mode and the loosened
 2026-07-13 bands it needed to clear.</p>
<table class='diag'><thead><tr><th>Lead mode</th><th>Verdict</th><th>Detail vs. the band</th></tr></thead>
<tbody>{diag_rows}</tbody></table>

<footer>Generated {html.escape(m.get('generated',''))} · config {html.escape(m.get('config_hash',''))}
 · deterministic rejection report · quantitative scores from pipeline.py (single source of truth).</footer>
"""
    css = _CSS + """
.badge.rej { background:#7f8c8d; }
.rejnote { background:#fdecea; border-left-color:#c0392b; }
table.diag { border-collapse:collapse; width:100%; margin:8px 0; font-size:12.5px; }
table.diag th, table.diag td { border:1px solid #ecf0f1; padding:5px 8px; text-align:left; vertical-align:top; }
table.diag th { background:#f4f6f8; }
.vpass { color:#166534; font-weight:700; } .vfail { color:#9a3412; font-weight:700; }
.vskip { color:#7f8c8d; font-weight:600; }
"""
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>"


def render_rejection_pdf(model: dict, out_dir: Path, stem: str) -> dict:
    """Write <stem>.html and convert to <stem>.pdf for a rejected feature."""
    return _html_to_pdf_paths(build_rejection_html(model), out_dir, stem)

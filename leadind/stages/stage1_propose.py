"""Stage 1 — Proposer agent (Opus in full mode; spec §3).

Two-phase, so proposals reach the whole 30,368-series catalog rather than only the
~600 already downloaded:

  SCOUT   (LLM, cheap)   -> retrieval requests: the concepts/families/keywords that
                           could lead Y, grounded in the mechanism map + family index.
  RETRIEVE (deterministic) -> ranked shortlist of concrete catalog codes (kb.catalog_search).
  SELECT  (LLM)          -> final N candidates with rationale + pre-registered hypothesis,
                           choosing EXACT codes from the shortlist (or the local catalog).

Codes not already in all_series.csv are fetched by Stage 2. Falls back to the old
single-call, local-catalog-grounded path if the full catalog/family index is absent.
"""
from __future__ import annotations

import json
from typing import Optional

from ..config import RunConfig
from ..kb.loader import kb_bundle, local_series_catalog
from ..kb import catalog_search
from ..llm.adapter import llm_call
from ..llm.budget import BudgetTracker
from ..llm.jsonio import extract_json

# --------------------------------------------------------------------------- #
# Phase 1 — SCOUT: choose what to retrieve from the full catalog              #
# --------------------------------------------------------------------------- #
_SCOUT_SYSTEM = """You are the SCOUT stage of a Thai systemic-liquidity leading-indicator pipeline.
Your job is NOT to pick final series yet — it is to decide WHAT to search for in the full
30,368-series BOT catalog so the next stage has concrete candidates to choose from.

Using the econ-theory-kb mechanism map, reasoning protocol, series-mapping.md and the
series-family index, emit one retrieval REQUEST per candidate concept that could plausibly
PRECEDE movements in the target liquidity series Y. Diversify across mechanism branches
(external/NFA, fiscal, credit, rates, payments, property, sentiment). For each concept give
the family ids that serve it (F### from series-mapping.md / the family index) AND concrete
search keywords (as they would appear in a catalog series description), plus a pre-registered
hypothesis and the reasons it could fail.

Return ONLY JSON: a list of objects, each:
{
  "concept": "<short name of the candidate driver>",
  "family_ids": ["F012", "F013"],
  "search_terms": ["credit to household", "claims on private sector"],
  "expected_sign": 1,
  "lead_months": 6,
  "mechanism": "<mechanism-map node/edge ids or short name>",
  "regime": "normal",
  "rival": "<the strongest rival interpretation>",
  "failure_mode": "<the single strongest reason this lead could fail>"
}
Give BOTH family_ids and search_terms where you can (either may be empty if truly N/A).
expected_sign is +1 if the driver co-moves with Y or -1 if it moves opposite; lead_months is a
positive integer; regime is one of normal/spike/crisis. Output PURE JSON only: no comments, no
trailing commas, no prose outside the JSON array."""

# --------------------------------------------------------------------------- #
# Phase 2 — SELECT: pick the final candidates from the retrieved shortlist    #
# --------------------------------------------------------------------------- #
_SELECT_SYSTEM = """You are the PROPOSER agent in a Thai systemic-liquidity leading-indicator pipeline.
Your job: from the RETRIEVED CANDIDATE SHORTLIST (already drawn from the full 30,368-series BOT
catalog by an earlier search step), choose the strongest candidate indicator series X whose
movements plausibly PRECEDE movements in the target liquidity series Y, and pre-register a
falsifiable hypothesis for each.

Follow the econ-theory-kb reasoning protocol: write the causal chain X -> ... -> Y using
mechanism-map node ids and the counterpart it flows through (NFA / net claims on gov /
claims on private / OIN); assign a lag per link; name the framework; name the rival view;
state the strongest reason the lead could fail. Components of Y are allowed if they plausibly
move earlier.

Grounding rules:
- Use EXACT series_code values as written in the shortlist. Codes marked "fetch" will be
  downloaded automatically; codes marked "LOCAL" are already available.
- You MAY also use a code from the LOCAL SERIES CATALOG if it is clearly better than anything
  retrieved, but PREFER the retrieved shortlist — reaching new series is the point.
- Diversify across mechanism branches; do not propose several near-duplicate series.

Return ONLY JSON: a list of objects, each:
{
  "series_code": "<exact code from the shortlist or local catalog>",
  "rationale": "<one thoughtful paragraph: chain -> timing per link -> framework -> rival -> strongest failure reason>",
  "hypothesis": {
    "expected_sign": 1,
    "lead_months": 6,
    "mechanism": "<mechanism-map node/edge ids or short name>",
    "regime": "normal"
  }
}
expected_sign is +1 if X co-moves with Y or -1 if X moves opposite; lead_months is a positive
integer; regime is one of normal/spike/crisis. Output PURE JSON only: no comments, no trailing
commas, no prose outside the JSON array."""


def _episode_summary(episodes: dict) -> str:
    eps = episodes.get("episodes", [])
    lines = [f"Detected {len(eps)} spike episode(s) in Y over the window; "
             f"crises without a spike: {episodes.get('crises_without_spike')}."]
    for e in eps:
        ep = e["episode"]
        lines.append(f"- {ep['start']}..{ep['end']} ({ep['direction']}, mag {ep['magnitude_pp']}pp) "
                     f"case={e['case']} crises={e['linked_crises']}")
    return "\n".join(lines)


def _n_scout_requests(n_candidates: int) -> int:
    """Give the selector room: a few more concepts than final picks, bounded."""
    return int(min(16, max(8, n_candidates + 5)))


def _scout(cfg: RunConfig, episodes: dict, budget: BudgetTracker) -> tuple[list[dict], dict]:
    """Phase 1: emit retrieval requests. Returns (requests, llm_log)."""
    k = _n_scout_requests(cfg.n_candidates)
    user = f"""TARGET Y: {cfg.y_name} (code {cfg.y_code}), YoY% over {cfg.start} to {cfg.end}.

EPISODE SUMMARY:
{_episode_summary(episodes)}

Emit about {k} retrieval requests (one per candidate concept), diversified across mechanism
branches. Return the JSON array only."""
    system = [
        {"type": "text", "text": _SCOUT_SYSTEM},
        {"type": "text", "text": "ECON-THEORY-KB (routed):\n" + kb_bundle("proposer")},
    ]
    res = llm_call(
        role="proposer", model=cfg.model_for("proposer"), system=system,
        messages=[{"role": "user", "content": user}],
        max_tokens=5000, effort="low", thinking=False, budget=budget,
    )
    try:
        (cfg.run_dir / "logs").mkdir(parents=True, exist_ok=True)
        (cfg.run_dir / "logs" / "scout_raw.txt").write_text(res.text)
    except OSError:
        pass
    reqs = extract_json(res.text) or []
    if isinstance(reqs, dict):
        reqs = reqs.get("requests", []) or reqs.get("concepts", [])
    reqs = [r for r in reqs if isinstance(r, dict)]
    return reqs, res.as_log()


def _select(cfg: RunConfig, episodes: dict, shortlist_text: str,
            budget: BudgetTracker) -> tuple[list[dict], dict]:
    """Phase 2: pick final candidates from the retrieved shortlist. Returns (parsed, llm_log).
    The shortlist is already free of previously-tested series."""
    n = cfg.n_candidates
    user = f"""TARGET Y: {cfg.y_name} (code {cfg.y_code}), YoY% over {cfg.start} to {cfg.end}.

EPISODE SUMMARY:
{_episode_summary(episodes)}

Propose {n} candidate X series chosen from the shortlist below (diversify across mechanism
branches: external/NFA, fiscal, credit, rates, payments, property). Every code in the shortlist
is new (not tested before). Return the JSON array only."""
    system = [
        {"type": "text", "text": _SELECT_SYSTEM},
        {"type": "text", "text": "ECON-THEORY-KB (routed):\n" + kb_bundle("proposer")},
        {"type": "text", "text": "LOCAL SERIES CATALOG (already downloaded; code | name | freq):\n"
                                 + local_series_catalog()},
        {"type": "text", "text": shortlist_text},
    ]
    res = llm_call(
        role="proposer", model=cfg.model_for("proposer"), system=system,
        messages=[{"role": "user", "content": user}],
        max_tokens=12000, effort="high", thinking=True, budget=budget,
    )
    try:
        (cfg.run_dir / "logs").mkdir(parents=True, exist_ok=True)
        (cfg.run_dir / "logs" / "proposer_raw.txt").write_text(res.text)
    except OSError:
        pass
    return (extract_json(res.text) or []), res.as_log()


def propose(cfg: RunConfig, episodes: dict, budget: BudgetTracker,
            exclude_codes: Optional[set] = None) -> list[dict]:
    """Return the proposed candidates list and write candidates.json.

    `exclude_codes` are series already tested in a prior run — they are dropped from
    the retrieval shortlist and filtered from the final list so a run never re-proposes
    a candidate. Two-phase catalog-wide proposal when the full catalog + family index
    are present; otherwise the legacy single-call, local-catalog-grounded proposal."""
    exclude = set(exclude_codes or ())

    # Catalog-wide search only when fetching is enabled — otherwise proposing
    # fetch-required codes would just produce data_unavailable outcomes. With
    # --fetch off we stay grounded in the already-downloaded local catalog.
    if cfg.allow_fetch and catalog_search.catalog_available():
        requests, scout_log = _scout(cfg, episodes, budget)
        retrieved = catalog_search.retrieve(
            requests, pool_freqs=catalog_search.DEFAULT_POOL_FREQS,
            per_concept=12, total_cap=220, exclude=exclude) if requests else {
                "concepts": [], "n_codes": 0, "n_local": 0, "n_concepts": 0}
        if retrieved["n_codes"] > 0:
            shortlist_text = catalog_search.format_shortlist(retrieved)
            parsed, select_log = _select(cfg, episodes, shortlist_text, budget)
            candidates = _normalize(parsed, cfg, exclude)
            _write_candidates(cfg, candidates, llm={"scout": scout_log, "select": select_log},
                              retrieval={"n_requests": len(requests), "n_codes": retrieved["n_codes"],
                                         "n_local": retrieved["n_local"], "n_concepts": retrieved["n_concepts"],
                                         "n_excluded": len(exclude)})
            if candidates:
                return candidates
        # scout/retrieve produced nothing usable -> fall through to legacy path

    candidates, llm_log = _propose_local(cfg, episodes, budget, exclude)
    _write_candidates(cfg, candidates, llm=llm_log, retrieval={"n_excluded": len(exclude)})
    return candidates


def _propose_local(cfg: RunConfig, episodes: dict, budget: BudgetTracker,
                   exclude: set) -> tuple[list[dict], dict]:
    """Legacy single-call proposal grounded in the local (~600) catalog only."""
    n = cfg.n_candidates
    already = sorted(exclude)
    user = f"""TARGET Y: {cfg.y_name} (code {cfg.y_code}), YoY% over {cfg.start} to {cfg.end}.

EPISODE SUMMARY:
{_episode_summary(episodes)}

ALREADY TESTED in previous runs — do NOT propose any of these codes again:
{already or 'none'}

Propose {n} candidate X series. Diversify across mechanism branches (external/NFA, fiscal,
credit, rates, payments). Return the JSON array only."""
    system = [
        {"type": "text", "text": _SELECT_SYSTEM},
        {"type": "text", "text": "ECON-THEORY-KB (routed):\n" + kb_bundle("proposer")},
        {"type": "text", "text": "LOCAL SERIES CATALOG (code | name | freq):\n" + local_series_catalog()},
    ]
    res = llm_call(
        role="proposer", model=cfg.model_for("proposer"), system=system,
        messages=[{"role": "user", "content": user}],
        max_tokens=12000, effort="high", thinking=True, budget=budget,
    )
    try:
        (cfg.run_dir / "logs").mkdir(parents=True, exist_ok=True)
        (cfg.run_dir / "logs" / "proposer_raw.txt").write_text(res.text)
    except OSError:
        pass
    parsed = extract_json(res.text) or []
    return _normalize(parsed, cfg, exclude), res.as_log()


def _write_candidates(cfg: RunConfig, candidates: list[dict], llm, retrieval) -> None:
    (cfg.run_dir / "candidates.json").write_text(json.dumps({
        "y_code": cfg.y_code, "n_requested": cfg.n_candidates,
        "llm": llm, "retrieval": retrieval, "candidates": candidates,
    }, indent=2))


def _normalize(parsed, cfg: RunConfig, exclude: set) -> list[dict]:
    items = parsed if isinstance(parsed, list) else parsed.get("candidates", []) if isinstance(parsed, dict) else []
    exclude = set(exclude or ())
    out = []
    seen = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        code = str(it.get("series_code", "")).strip()
        if not code or code in seen or code in exclude:   # never re-propose a tested series
            continue
        seen.add(code)
        hyp = it.get("hypothesis", {}) or {}
        try:
            sign = 1 if int(hyp.get("expected_sign", 1)) >= 0 else -1
        except (TypeError, ValueError):
            sign = 1
        try:
            lead = int(hyp.get("lead_months", 6))
        except (TypeError, ValueError):
            lead = 6
        out.append({
            "series_code": code,
            "rationale": str(it.get("rationale", "")).strip(),
            "hypothesis": {
                "expected_sign": sign,
                "lead_months": max(1, lead),
                "mechanism": str(hyp.get("mechanism", "")).strip(),
                "regime": str(hyp.get("regime", "normal")).strip() or "normal",
            },
            "cached": False,
        })
    return out

"""Central configuration: paths, model routing, budget thresholds, run config.

Everything path-related is derived from PROJECT_ROOT so the package is portable.
Model routing is resolved through `model_for(role, mode)` so the dev_mode /
full-mode / smoke distinction lives in exactly one place (spec §7).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Optional

# --------------------------------------------------------------------------- #
# Paths                                                                        #
# --------------------------------------------------------------------------- #
PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
ALL_SERIES_CSV = DATA_DIR / "all_series.csv"
SERIES_META_CSV = DATA_DIR / "series_metadata.csv"
SERIES_CATALOG_CSV = DATA_DIR / "series_index_full_catalog.csv"

ECON_KB = PROJECT_ROOT / "econ-theory-kb"
QUANT_KB = PROJECT_ROOT / "quant-interpretation-kb"
CRISIS_KB = PROJECT_ROOT / "crisis-events-kb"

# 250-family index over the 30,368-series catalog (mechanism-node -> family map
# lives in econ-theory-kb/series-mapping.md); used to search the full catalog.
SERIES_FAMILIES_JSON = ECON_KB / "_work" / "series_families.json"

THRESHOLDS_JSON = QUANT_KB / "thresholds.json"
DETECT_CONFIG_JSON = CRISIS_KB / "detect_config.json"
SPIKE_DETECT_PY = CRISIS_KB / "spike_detect.py"

RUN_ROOT = PROJECT_ROOT / "run"
REPORTS_ROOT = PROJECT_ROOT / "reports"

# Outcome tracking (accumulates across runs).
TRACKER_XLSX = PROJECT_ROOT / "leading indicator compile.xlsx"   # two sheets: Passed / All Tested
TESTED_REGISTRY_CSV = REPORTS_ROOT / "tested_candidates.csv"      # exclusion list; manually editable

PRICES_JSON = Path(__file__).resolve().parent / "llm" / "prices.json"

# --------------------------------------------------------------------------- #
# Defaults (spec: broad money YoY%, 2006-01-01 -> 2026-01-01)                  #
# --------------------------------------------------------------------------- #
DEFAULT_Y_CODE = "BROAD_MONEY_PCT_YOY"
DEFAULT_Y_ID = "broad-money"           # used in reports/<y_id>/... paths
DEFAULT_Y_NAME = "Broad Money (% YoY)"
DEFAULT_Y_IS_YOY = True                # already a YoY% series -> spike_detect --yoy-col
DEFAULT_START = "2006-01-01"
DEFAULT_END = "2026-01-01"

DEFAULT_N_CANDIDATES = 20
DEV_MODE_N_CANDIDATES = 3
DEFAULT_CONCURRENCY = 3                 # spec §4: 2-3 concurrent

# --------------------------------------------------------------------------- #
# Lead-mode detection parameters (QUANT_REDESIGN Change 1).                    #
# Pass/fail BANDS live in quant-interpretation-kb/thresholds.json; these are   #
# only the signal-detection knobs.                                             #
# --------------------------------------------------------------------------- #
INFLECTION_PROMINENCE = 0.5   # min turning-point prominence, in z-score (std) units
INFLECTION_MIN_SEP = 6        # min months between detected turning points
INFLECTION_TOLERANCE = 2      # extra months of grace on the pre-registered horizon
WINDOW_ROLL = 24             # rolling-correlation window length (months)
MODES_VERSION = "leadmodes-v1"  # bumped into the config hash so cached reports re-badge

# --------------------------------------------------------------------------- #
# Models & routing (spec §7)                                                   #
# --------------------------------------------------------------------------- #
OPUS = "claude-opus-4-8"
SONNET = "claude-sonnet-5"
HAIKU = "claude-haiku-4-5"

# Full-mode routing: Opus only for the proposer + borderline arbitration.
_FULL_ROUTING = {
    "proposer": OPUS,
    "arbitration": OPUS,
    "analyst": SONNET,
    "stress": SONNET,
    "reviewer": SONNET,
    "glue": SONNET,
}


def model_for(role: str, dev_mode: bool = False, smoke: bool = False) -> str:
    """Resolve the model id for an agent role given the run mode.

    dev_mode -> Sonnet; smoke -> Haiku (spec §7). The slim reviewer (QUANT_REDESIGN
    Change 5) runs on Haiku in dev_mode, Sonnet in full mode.
    """
    if smoke:
        return HAIKU
    if role == "reviewer":
        return HAIKU if dev_mode else SONNET
    if dev_mode:
        return SONNET
    return _FULL_ROUTING.get(role, SONNET)


# --------------------------------------------------------------------------- #
# Budget thresholds (spec §7 — hard requirements)                             #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class BudgetConfig:
    hard_cap: float = 10.00       # never exceed
    soft_stop: float = 8.50       # stop launching NEW candidates; finish in-flight
    hard_stop: float = 9.50       # stop ALL llm calls; compile what exists
    cache_ttl: str = "5m"         # ephemeral cache TTL used by the adapter


# --------------------------------------------------------------------------- #
# Run configuration                                                            #
# --------------------------------------------------------------------------- #
@dataclass
class RunConfig:
    y_code: str = DEFAULT_Y_CODE
    y_id: str = DEFAULT_Y_ID
    y_name: str = DEFAULT_Y_NAME
    y_is_yoy: bool = DEFAULT_Y_IS_YOY
    start: str = DEFAULT_START
    end: str = DEFAULT_END
    dev_mode: bool = True          # build/test in dev_mode; user flips to full
    smoke: bool = False
    n_candidates: Optional[int] = None   # resolved in __post_init__
    concurrency: int = DEFAULT_CONCURRENCY
    allow_fetch: bool = True       # fetch missing series via extract.py (needs BOT_CLIENT_ID)
    run_id: str = ""
    as_of: Optional[str] = None    # "today" for publication-lag; default = real today
    budget: BudgetConfig = field(default_factory=BudgetConfig)

    def __post_init__(self):
        if self.n_candidates is None:
            self.n_candidates = (
                DEV_MODE_N_CANDIDATES if (self.dev_mode or self.smoke)
                else DEFAULT_N_CANDIDATES
            )
        if not self.run_id:
            self.run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        if self.as_of is None:
            self.as_of = date.today().isoformat()

    # ----- derived paths ----- #
    @property
    def run_dir(self) -> Path:
        return RUN_ROOT / self.run_id

    @property
    def reports_dir(self) -> Path:
        return REPORTS_ROOT / self.y_id

    def model_for(self, role: str) -> str:
        return model_for(role, dev_mode=self.dev_mode, smoke=self.smoke)

    # ----- cache key / config hash (spec §6) ----- #
    def config_hash(self) -> str:
        """Stable hash of the run configuration that affects report validity.

        Timeframe + Y + detection config + thresholds version. Stored in each
        report's meta.json so a cached report can be badged "config changed".
        """
        payload = {
            "y_code": self.y_code,
            "start": self.start,
            "end": self.end,
            "detect_config": _file_hash(DETECT_CONFIG_JSON),
            "thresholds": _file_hash(THRESHOLDS_JSON),
            "modes_version": MODES_VERSION,   # bump to re-badge cached reports (redesign)
        }
        blob = json.dumps(payload, sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()[:16]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["budget"] = asdict(self.budget)
        d["config_hash"] = self.config_hash()
        return d


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except FileNotFoundError:
        return "missing"


def ensure_run_dirs(cfg: RunConfig) -> None:
    """Create the per-run artifact subdirectories (spec §2 layout)."""
    for sub in ("", "scores", "analysis", "stress", "verdicts", "logs"):
        (cfg.run_dir / sub).mkdir(parents=True, exist_ok=True)

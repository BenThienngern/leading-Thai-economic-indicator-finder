"""Budget tracker — the single source of $-spend truth for a run.

Lives inside the model-adapter layer: every LLM response's real token usage is
priced from prices.json and accumulated here, persisted to budget.json, and
checked against the spec's three caps (soft 8.50 / hard 9.50 / ceiling 10.00).

Design goals:
  - Never exceed the ceiling: a call that WOULD push spend over hard_cap is
    refused before it is made (we can't know exact output cost in advance, so
    the hard_stop < hard_cap margin absorbs the last in-flight call).
  - Deterministic, offline-testable math (no network needed to unit-test).
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..config import BudgetConfig, PRICES_JSON


class BudgetStop(Exception):
    """Raised when an LLM call is refused because a budget cap is hit."""


@dataclass
class Usage:
    """Normalized token usage, independent of the SDK object shape."""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    @classmethod
    def from_sdk(cls, usage: Any) -> "Usage":
        """Build from an anthropic Usage object or a plain dict."""
        def g(name: str) -> int:
            if isinstance(usage, dict):
                v = usage.get(name, 0)
            else:
                v = getattr(usage, name, 0)
            return int(v or 0)
        return cls(
            input_tokens=g("input_tokens"),
            output_tokens=g("output_tokens"),
            cache_creation_input_tokens=g("cache_creation_input_tokens"),
            cache_read_input_tokens=g("cache_read_input_tokens"),
        )


def load_prices(path: Path = PRICES_JSON) -> dict:
    data = json.loads(Path(path).read_text())
    return data["models"]


def cost_usd(model: str, usage: Usage, prices: dict, cache_ttl: str = "5m") -> float:
    """Price one call's usage in USD from a per-MTok price table.

    input_tokens here is the UNCACHED remainder (the SDK already splits cache
    reads/writes into their own fields), so the four buckets are additive.
    """
    if model not in prices:
        raise KeyError(
            f"No price entry for model {model!r} in prices.json. "
            f"Add it (per-MTok input/output/cache rates) before running."
        )
    rates = prices[model]
    write_key = "cache_write_1h" if cache_ttl == "1h" else "cache_write_5m"
    per_mtok = (
        usage.input_tokens * rates["input"]
        + usage.output_tokens * rates["output"]
        + usage.cache_creation_input_tokens * rates[write_key]
        + usage.cache_read_input_tokens * rates["cache_read"]
    )
    return per_mtok / 1_000_000.0


@dataclass
class BudgetTracker:
    budget_path: Optional[Path] = None
    config: BudgetConfig = field(default_factory=BudgetConfig)
    prices: dict = field(default_factory=load_prices)
    total: float = 0.0
    n_calls: int = 0
    by_model: dict = field(default_factory=dict)   # model -> {"cost","calls",tokens...}
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self):
        # Resume a persisted total if the budget file already exists.
        if self.budget_path and Path(self.budget_path).exists():
            try:
                saved = json.loads(Path(self.budget_path).read_text())
                self.total = float(saved.get("total", 0.0))
                self.n_calls = int(saved.get("n_calls", 0))
                self.by_model = saved.get("by_model", {}) or {}
            except (json.JSONDecodeError, ValueError):
                pass

    # ------------------------------------------------------------------ #
    # Gates (spec §7)                                                     #
    # ------------------------------------------------------------------ #
    @property
    def remaining(self) -> float:
        return self.config.hard_cap - self.total

    def can_launch_candidate(self) -> bool:
        """At/over soft_stop: stop launching NEW candidates, finish in-flight."""
        return self.total < self.config.soft_stop

    def can_call_llm(self) -> bool:
        """At/over hard_stop: stop ALL llm calls; compile what exists."""
        return self.total < self.config.hard_stop

    def check_can_call(self, role: str = "") -> None:
        if not self.can_call_llm():
            raise BudgetStop(
                f"Budget hard-stop reached (${self.total:.2f} >= "
                f"${self.config.hard_stop:.2f}); refusing {role or 'LLM'} call."
            )

    # ------------------------------------------------------------------ #
    # Recording                                                          #
    # ------------------------------------------------------------------ #
    def record(self, model: str, usage: Any) -> float:
        """Price and accumulate one call's usage. Returns the call's cost."""
        u = usage if isinstance(usage, Usage) else Usage.from_sdk(usage)
        cost = cost_usd(model, u, self.prices, self.config.cache_ttl)
        with self._lock:
            self.total += cost
            self.n_calls += 1
            slot = self.by_model.setdefault(
                model,
                {"cost": 0.0, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                 "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
            )
            slot["cost"] += cost
            slot["calls"] += 1
            slot["input_tokens"] += u.input_tokens
            slot["output_tokens"] += u.output_tokens
            slot["cache_creation_input_tokens"] += u.cache_creation_input_tokens
            slot["cache_read_input_tokens"] += u.cache_read_input_tokens
            self._persist()
        return cost

    def _persist(self) -> None:
        if not self.budget_path:
            return
        Path(self.budget_path).parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "total": round(self.total, 6),
            "n_calls": self.n_calls,
            "remaining": round(self.remaining, 6),
            "caps": {
                "soft_stop": self.config.soft_stop,
                "hard_stop": self.config.hard_stop,
                "hard_cap": self.config.hard_cap,
            },
            "by_model": {
                m: {**v, "cost": round(v["cost"], 6)} for m, v in self.by_model.items()
            },
            "updated": datetime.now(timezone.utc).isoformat(),
        }
        Path(self.budget_path).write_text(json.dumps(payload, indent=2))

    def snapshot(self) -> dict:
        """Small dict for the UI budget meter."""
        return {
            "total": round(self.total, 4),
            "remaining": round(self.remaining, 4),
            "hard_cap": self.config.hard_cap,
            "soft_stop": self.config.soft_stop,
            "hard_stop": self.config.hard_stop,
            "n_calls": self.n_calls,
            "launching_new": self.can_launch_candidate(),
            "llm_allowed": self.can_call_llm(),
        }

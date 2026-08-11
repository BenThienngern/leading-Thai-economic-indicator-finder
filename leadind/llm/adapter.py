"""Model-adapter layer — the one thin interface every agent call goes through.

`llm_call(...)` wraps the Anthropic Messages API so a different provider could be
swapped in by editing this one file (spec §2). It also:
  - prompt-caches the stable system blocks (KB contents) via cache_control,
  - records real token usage into the BudgetTracker,
  - enforces the budget hard-stop before spending,
  - returns text + usage + cost in a provider-neutral dict.

Model behavior notes (current Claude family):
  - Opus 4.8 / Sonnet 5 / Haiku 4.5 take adaptive thinking only; `budget_tokens`,
    `temperature`, `top_p`, `top_k` all 400. We pass `thinking={"type":"adaptive"}`
    (or disabled) and control depth with `output_config.effort`.
  - We always stream and call get_final_message() so large max_tokens can't trip
    the SDK's non-streaming timeout guard, and usage (incl. cache tokens) is on
    the final message.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Optional

from dotenv import load_dotenv

from .budget import BudgetTracker, Usage

load_dotenv(override=False)  # pick up ANTHROPIC_API_KEY from .env (never logged)

# Model capability flags. `effort` and adaptive thinking are 4.6+-family features:
# Opus 4.8 and Sonnet 5 support both; Haiku 4.5 supports neither (both 400).
_EFFORT_MODELS = {"claude-opus-4-8", "claude-sonnet-5"}
_ADAPTIVE_THINKING_MODELS = {"claude-opus-4-8", "claude-sonnet-5"}

_CLIENT = None


def _client():
    global _CLIENT
    if _CLIENT is None:
        import anthropic
        _CLIENT = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
    return _CLIENT


@dataclass
class LLMResult:
    text: str
    model: str
    role: str
    usage: Usage
    cost: float
    stop_reason: Optional[str]
    refused: bool = False

    def as_log(self) -> dict:
        return {
            "role": self.role,
            "model": self.model,
            "cost": round(self.cost, 6),
            "stop_reason": self.stop_reason,
            "refused": self.refused,
            "tokens": {
                "input": self.usage.input_tokens,
                "output": self.usage.output_tokens,
                "cache_write": self.usage.cache_creation_input_tokens,
                "cache_read": self.usage.cache_read_input_tokens,
            },
        }


def _system_blocks(system: Any, cache_ttl: str) -> list:
    """Normalize `system` to a list of text blocks and cache the last one.

    Caching the last stable system block caches the whole (tools+)system prefix
    (spec §2: prompt-cache the KB contents, identical across calls in a stage).
    """
    if system is None:
        return []
    if isinstance(system, str):
        blocks = [{"type": "text", "text": system}]
    else:
        blocks = [
            b if isinstance(b, dict) else {"type": "text", "text": str(b)}
            for b in system
        ]
    if blocks:
        cc = {"type": "ephemeral"}
        if cache_ttl == "1h":
            cc["ttl"] = "1h"
        blocks[-1] = {**blocks[-1], "cache_control": cc}
    return blocks


def llm_call(
    role: str,
    messages: list,
    model: str,
    *,
    system: Any = None,
    max_tokens: int = 8000,
    effort: str = "medium",
    thinking: bool = True,
    budget: Optional[BudgetTracker] = None,
    json_schema: Optional[dict] = None,
) -> LLMResult:
    """Single entry point for all agent LLM calls.

    Args:
      role: agent role label (proposer/analyst/stress/reviewer/arbitration/glue).
      messages: Messages API `messages` list.
      model: resolved model id (config.model_for(...)).
      system: str or list of system blocks (KB content) — cached automatically.
      max_tokens: hard per-response output cap.
      effort: output_config effort — low|medium|high|xhigh|max.
      thinking: True -> adaptive thinking; False -> disabled (cheaper glue calls).
      budget: BudgetTracker; if given, the hard-stop is enforced before the call
              and usage is recorded after.
      json_schema: optional JSON schema -> output_config.format (guaranteed JSON).
    """
    if budget is not None:
        budget.check_can_call(role)

    cache_ttl = budget.config.cache_ttl if budget else "5m"
    kwargs: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": messages,
    }

    # effort — only on models that support it (Haiku 4.5 400s on it).
    output_config: dict = {}
    if model in _EFFORT_MODELS:
        output_config["effort"] = effort
    if json_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": json_schema}
    if output_config:
        kwargs["output_config"] = output_config

    # thinking — adaptive only where supported; elsewhere disabled (smoke tier).
    if thinking and model in _ADAPTIVE_THINKING_MODELS:
        kwargs["thinking"] = {"type": "adaptive"}
    else:
        kwargs["thinking"] = {"type": "disabled"}

    sysblocks = _system_blocks(system, cache_ttl)
    if sysblocks:
        kwargs["system"] = sysblocks

    with _client().messages.stream(**kwargs) as stream:
        msg = stream.get_final_message()

    text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    usage = Usage.from_sdk(msg.usage)
    cost = budget.record(model, usage) if budget else 0.0
    refused = msg.stop_reason == "refusal"

    return LLMResult(
        text=text,
        model=model,
        role=role,
        usage=usage,
        cost=cost,
        stop_reason=msg.stop_reason,
        refused=refused,
    )


def api_key_present() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))

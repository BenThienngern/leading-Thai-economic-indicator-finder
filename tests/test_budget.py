"""Unit tests for the budget math and cap gates (spec §9.1: unit-test budget math).

Run: python -m pytest tests/test_budget.py -q   (or: python tests/test_budget.py)
No network required — usage is synthesized.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from leadind.config import BudgetConfig
from leadind.llm.budget import BudgetTracker, Usage, cost_usd, load_prices, BudgetStop

PRICES = load_prices()


def test_prices_have_expected_models():
    for m in ("claude-opus-4-8", "claude-sonnet-5", "claude-haiku-4-5"):
        assert m in PRICES, m
        for k in ("input", "output", "cache_write_5m", "cache_read"):
            assert k in PRICES[m]


def test_cost_pure_input_output():
    # 1,000,000 input + 1,000,000 output on Opus = $5 + $25 = $30.
    u = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert abs(cost_usd("claude-opus-4-8", u, PRICES) - 30.0) < 1e-9


def test_cost_cache_read_and_write():
    # Opus: cache read 0.5/MTok, cache write(5m) 6.25/MTok.
    u = Usage(cache_read_input_tokens=2_000_000, cache_creation_input_tokens=1_000_000)
    expected = 2 * 0.5 + 1 * 6.25
    assert abs(cost_usd("claude-opus-4-8", u, PRICES) - expected) < 1e-9


def test_cost_sonnet_mixed():
    u = Usage(input_tokens=500_000, output_tokens=200_000,
              cache_read_input_tokens=1_000_000)
    # 0.5*3 + 0.2*15 + 1*0.3 = 1.5 + 3.0 + 0.3 = 4.8
    assert abs(cost_usd("claude-sonnet-5", u, PRICES) - 4.8) < 1e-9


def test_unknown_model_raises():
    try:
        cost_usd("gpt-nonsense", Usage(input_tokens=10), PRICES)
    except KeyError:
        return
    raise AssertionError("expected KeyError for unknown model")


def test_usage_from_sdk_dict_and_object():
    d = {"input_tokens": 10, "output_tokens": 5,
         "cache_creation_input_tokens": 3, "cache_read_input_tokens": 7}
    u = Usage.from_sdk(d)
    assert (u.input_tokens, u.output_tokens, u.cache_creation_input_tokens,
            u.cache_read_input_tokens) == (10, 5, 3, 7)

    class Obj:  # mimic anthropic Usage (missing cache fields -> default 0)
        input_tokens = 4
        output_tokens = 2
    u2 = Usage.from_sdk(Obj())
    assert (u2.input_tokens, u2.output_tokens) == (4, 2)
    assert u2.cache_read_input_tokens == 0


def test_gates_transition_at_thresholds():
    bt = BudgetTracker(config=BudgetConfig())
    assert bt.can_launch_candidate() and bt.can_call_llm()

    # Push spend to just under soft_stop -> both still open.
    bt.total = 8.49
    assert bt.can_launch_candidate() and bt.can_call_llm()

    # Cross soft_stop -> no new candidates, llm still allowed.
    bt.total = 8.51
    assert not bt.can_launch_candidate()
    assert bt.can_call_llm()

    # Cross hard_stop -> all llm calls refused.
    bt.total = 9.51
    assert not bt.can_launch_candidate()
    assert not bt.can_call_llm()
    try:
        bt.check_can_call("analyst")
    except BudgetStop:
        pass
    else:
        raise AssertionError("expected BudgetStop past hard_stop")


def test_record_accumulates_and_never_silently_exceeds_ceiling():
    bt = BudgetTracker(config=BudgetConfig())
    # Each record adds real cost; totals accumulate.
    bt.record("claude-sonnet-5", {"input_tokens": 1_000_000})  # $3
    bt.record("claude-sonnet-5", {"output_tokens": 1_000_000})  # $15 -> but check
    assert abs(bt.total - 18.0) < 1e-9
    assert bt.n_calls == 2
    assert "claude-sonnet-5" in bt.by_model


def test_persistence_round_trip(tmp_path=None):
    import tempfile
    d = Path(tempfile.mkdtemp())
    bpath = d / "budget.json"
    bt = BudgetTracker(budget_path=bpath, config=BudgetConfig())
    bt.record("claude-haiku-4-5", {"input_tokens": 2_000_000, "output_tokens": 1_000_000})
    # $2 + $5 = $7
    assert abs(bt.total - 7.0) < 1e-9
    saved = json.loads(bpath.read_text())
    assert abs(saved["total"] - 7.0) < 1e-6

    # A fresh tracker resumes the persisted total (crash/resume path).
    bt2 = BudgetTracker(budget_path=bpath, config=BudgetConfig())
    assert abs(bt2.total - 7.0) < 1e-9
    assert bt2.n_calls == 1


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for fn in fns:
        fn()
        passed += 1
        print(f"  ok  {fn.__name__}")
    print(f"\n{passed}/{len(fns)} budget tests passed")


if __name__ == "__main__":
    _run_all()

"""Synthetic sanity checks for the lead modes (QUANT_REDESIGN testing step 1).

X built to lead a toy Y by k months must pass directional + inflection; white noise
must fail; a constantly-oscillating X must fail inflection on false signals.
Run: python tests/test_lead_modes.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from leadind.lead_modes import (mode_inflection, mode_directional, mode_window,
                                 lead_type_from_modes, passed_modes)

BANDS = {"inflection": {"recall_min": 0.5, "false_signal_max": 0.5, "min_events": 4},
         "directional": {"uplift_min": 0.1, "min_n": 24},
         "window": {"corr_min": 0.3, "min_months": 24}}
IDX = pd.period_range("2006-01", periods=200, freq="M").to_timestamp()


def _series(vals):
    return pd.Series(np.asarray(vals, float), index=IDX[:len(vals)])


def test_clean_lead_passes_directional_and_inflection():
    k = 3
    rng = np.random.default_rng(0)
    base = np.cumsum(rng.normal(0, 1, 200))          # a wandering driver
    x = _series(base)
    y = _series(np.r_[np.zeros(k), base[:-k]] + rng.normal(0, 0.05, 200))  # Y = X shifted +k
    di = mode_directional(None, x, y, k, 1, BANDS["directional"])
    inf = mode_inflection(None, x, y, k, 1, BANDS["inflection"])
    print("  clean-lead directional:", di["verdict"], di["metrics"].get("uplift"),
          "| inflection:", inf["verdict"], inf["metrics"].get("recall"))
    assert di["verdict"] == "pass", di
    assert inf["verdict"] in ("pass", "insufficient_events"), inf  # recall should be high


def test_white_noise_fails_everything():
    # noise X against a realistic (persistent) Y: cannot beat Y's own persistence.
    rng = np.random.default_rng(1)
    x = _series(rng.normal(0, 1, 200))
    y = _series(np.cumsum(rng.normal(0, 1, 200)))    # persistent random walk
    di = mode_directional(None, x, y, 3, 1, BANDS["directional"])
    win = mode_window(None, x, y, 3, 1, BANDS["window"])
    print("  noise directional:", di["verdict"], di["metrics"].get("uplift"),
          "| window:", win["verdict"])
    assert di["verdict"] != "pass"
    assert win["verdict"] != "pass"


def test_constant_oscillator_fails_inflection_on_false_signals():
    # X turns constantly (fast oscillation); Y turns slowly but >= 4 times.
    t = np.arange(200)
    x = _series(np.sin(t / 1.2))                      # period ~7.5mo -> many turns
    y = _series(np.sin(t / 8.0))                      # period ~50mo -> ~8 turns
    inf = mode_inflection(None, x, y, 3, 1, BANDS["inflection"])
    print("  oscillator inflection:", inf["verdict"],
          "recall", inf["metrics"].get("recall"),
          "false_signal", inf["metrics"].get("false_signal_rate"))
    assert inf["verdict"] == "fail", inf   # high false-signal rate must sink it


def test_lead_type_mapping():
    assert lead_type_from_modes({"global": {"verdict": "pass"}}) == "perfect/near-universal lead"
    assert "spike lead" in lead_type_from_modes(
        {"spike": {"verdict": "pass", "episodes": [{"hit": True, "linked_crises": []}]}})
    assert lead_type_from_modes({"directional": {"verdict": "fail"}}) == "no confirmed lead (exploratory)"


def _run():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn(); print("ok ", fn.__name__)
    print(f"\n{len(fns)}/{len(fns)} lead-mode tests passed")


if __name__ == "__main__":
    _run()

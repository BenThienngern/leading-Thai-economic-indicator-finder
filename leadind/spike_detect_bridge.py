"""Thin bridge that imports crisis-events-kb/spike_detect.py as a module.

spike_detect.py is a standalone script, not a package. We load it by path and
call its own functions (RULES, episodes_from_mask) with the FROZEN detect_config
so episode detection is exactly the KB's logic — never reimplemented here.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

from .config import DETECT_CONFIG_JSON, SPIKE_DETECT_PY


def load_spike_detect() -> ModuleType:
    spec = importlib.util.spec_from_file_location("spike_detect", SPIKE_DETECT_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def frozen_config() -> dict:
    """The frozen detection config, merged over the script's DEFAULTS."""
    mod = load_spike_detect()
    cfg = dict(mod.DEFAULTS)
    loaded = json.loads(Path(DETECT_CONFIG_JSON).read_text())
    cfg.update({k: v for k, v in loaded.items() if not k.startswith("_")})
    cfg["_config_source"] = DETECT_CONFIG_JSON.name
    return cfg

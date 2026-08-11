"""Process-wide matplotlib safety.

Both pipeline.py and report/charts.py draw with pyplot (which keeps GLOBAL figure
state), and the orchestrator runs scoring and report compilation in worker
threads. Concurrent pyplot calls from multiple threads corrupt matplotlib's global
figure registry and SEGFAULT the process on macOS; the backend can also default to
the GUI 'macosx' backend, which crashes when used off the main thread.

Fixes:
  1. Force the headless Agg backend before matplotlib is imported anywhere
     (MPLBACKEND env — entry points import this module first).
  2. Serialize every matplotlib figure lifecycle through MPL_LOCK.
"""
import os

os.environ.setdefault("MPLBACKEND", "Agg")

import threading

# Reentrant so a single thread can nest lock acquisitions safely.
MPL_LOCK = threading.RLock()

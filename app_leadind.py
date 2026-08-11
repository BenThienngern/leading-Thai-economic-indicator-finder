"""Dead-simple input form for the leading-indicator pipeline.

Why this is structured the way it is: the macOS "Python quit unexpectedly" crash is
Streamlit's process running matplotlib. So this app NEVER imports matplotlib and NEVER
runs the pipeline in-process — it only collects inputs and launches `python -m leadind`
as a SEPARATE process. No output is rendered here; open the generated PDFs from the
reports folder yourself.

Run:  streamlit run app_leadind.py
"""
import subprocess
import sys
from datetime import date

import pandas as pd
import streamlit as st

# Only import matplotlib-free modules (config + data_io use pandas only).
from leadind.config import (DEFAULT_Y_CODE, DEFAULT_START, DEFAULT_END,
                            SERIES_META_CSV, REPORTS_ROOT, RUN_ROOT, PROJECT_ROOT)
from leadind.data_io import series_name

st.set_page_config(page_title="Leading Indicators", layout="centered")
st.title("Thai Liquidity Leading Indicators")
st.caption("Set the inputs and click Run. The pipeline runs in a separate process; "
           "reports are written to the reports folder, which you open yourself. "
           "Nothing is rendered here, so this page cannot crash on output.")


@st.cache_data
def _codes() -> list[str]:
    meta = pd.read_csv(SERIES_META_CSV)
    col = "series_code" if "series_code" in meta.columns else meta.columns[0]
    return meta[col].dropna().astype(str).tolist()


codes = _codes()
idx = codes.index(DEFAULT_Y_CODE) if DEFAULT_Y_CODE in codes else 0

y = st.selectbox("Target Y series", codes, index=idx,
                 format_func=lambda c: f"{series_name(c)[:50]}  ·  {c}")
c1, c2, c3 = st.columns(3)
start = c1.date_input("Start", value=date.fromisoformat(DEFAULT_START))
end = c2.date_input("End", value=date.fromisoformat(DEFAULT_END))
n = int(c3.number_input("Candidates to propose", min_value=1, max_value=30, value=4, step=1))
dev = st.checkbox("dev mode (Sonnet — cheaper & faster)", value=True)
fetch = st.checkbox("fetch series not already local (BOT API)", value=False)

if st.button("▶ Run pipeline", type="primary", width="stretch"):
    cmd = [sys.executable, "-m", "leadind",
           "--y", y, "--start", start.isoformat(), "--end", end.isoformat(),
           "--candidates", str(n)]
    if dev:
        cmd.append("--dev")
    if fetch:
        cmd.append("--fetch")
    RUN_ROOT.mkdir(parents=True, exist_ok=True)
    log = RUN_ROOT / "ui_last_run.log"
    # Launch detached; the child process does all the work (incl. matplotlib) in its
    # own process, so Streamlit never touches matplotlib.
    with open(log, "w") as fh:
        subprocess.Popen(cmd, cwd=str(PROJECT_ROOT), stdout=fh,
                         stderr=subprocess.STDOUT, start_new_session=True)
    st.success("Pipeline started in a separate process. You can close this tab — it keeps running.")
    st.write(f"**Reports appear in:**  `{REPORTS_ROOT}`")
    st.write(f"**Live log:**  `{log}`")
    st.code(f'tail -f "{log}"', language="bash")

st.divider()
st.caption(f"Reports folder: {REPORTS_ROOT}")

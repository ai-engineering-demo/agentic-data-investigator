"""Live page: ask a new question, run the investigator on this machine and replay the run.

The run is `python -m investigator QUESTION --run-dir runs/live/<UTC>` in a child process, so the page
stays responsive and the run writes the same redacted files as any CLI run. The page reads only those
files. Without a valid .env (as on a public demo) the form is disabled and the page is a preview.
"""

import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import streamlit as st

from investigator.config import ConfigError, get_settings
from investigator.retry_notice import retry_notice
from investigator.stop_explanations import StopExplanation
from replay.catalog import ROOT, load_run_dir

LIVE_RUNS = ROOT / "runs" / "live"
POLL_S = 1.0
EXAMPLE = "Why did net revenue decrease in November compared with October?"
NOTE = (
    "**Run it on your own machine.** A live run calls an LLM with an API key and queries the "
    "read-only data server. The public demo has neither, so there this page is only a preview of the "
    "interface. Locally: fill in `.env` (see `.env.example`), start mock-data-mcp, then run "
    "`.venv/bin/streamlit run replay/app.py --server.address 127.0.0.1`."
)


def config_problem() -> str | None:
    """Why a live run cannot start, or None. ConfigError messages name variables, never values."""
    try:
        get_settings()
    except ConfigError as error:
        return str(error)
    return None


def start_run(question: str) -> Path:
    folder = LIVE_RUNS / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True)
    # The question is one argv item, never parsed by a shell.
    process = subprocess.Popen([sys.executable, "-m", "investigator", question, "--run-dir", str(folder)],
                               cwd=ROOT, stdout=subprocess.DEVNULL,
                               stderr=(folder / "stderr.log").open("w"))
    st.session_state["live"] = {"process": process, "folder": folder}
    return folder


def trace_events(folder: Path) -> list[str]:
    path = folder / "trace.jsonl"
    return [line for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def follow(process: subprocess.Popen, folder: Path, title: Callable[[dict[str, Any]], str]) -> None:
    """Show progress from trace.jsonl until the child process exits."""
    with st.status("Investigating…", expanded=True) as status:
        line, waiting = st.empty(), st.empty()
        while process.poll() is None:
            events = trace_events(folder)
            if events:
                last = load_run_dir(folder)["trace"][-1]
                line.markdown(f"{len(events)} trace events so far · last: {last.get('agent') or 'harness'} · "
                              f"{title(last)}")
                notice = retry_notice(last)
                if notice:
                    waiting.warning(notice, icon=":material/hourglass_top:")
                else:
                    waiting.empty()
            time.sleep(POLL_S)
        status.update(label=f"Run finished (exit code {process.returncode})",
                      state="complete" if process.returncode == 0 else "error", expanded=False)


def past_runs() -> list[Path]:
    return sorted((p for p in LIVE_RUNS.glob("*") if (p / "trace.jsonl").exists()), reverse=True)


def show_finished(folder: Path, show_tabs: Callable[[dict[str, Any]], None]) -> None:
    run = load_run_dir(folder)
    meta = run["meta"]
    if not run["report"] or not meta:
        st.error(f"The run stopped without a report. See `{(folder / 'stderr.log').relative_to(ROOT)}` "
                 "on this machine.")
        return
    counters = meta["counters"]
    st.subheader(meta["question"])
    st.markdown(f"**Status:** `{meta['status']}` · **stop reason:** `{meta['stop_reason']}` · "
                f"{counters['llm_calls']} model calls, {counters['tool_calls']} tool calls, "
                f"{meta['elapsed_s']:.0f} s · data_version `{meta.get('data_version')}`")
    explanation = meta.get("stop_explanation")  # absent in runs saved before SPEC §3.8
    if explanation:
        st.warning("\n\n".join(StopExplanation(**explanation).lines()))
    st.caption(f"Not scored: no pass rule exists for a new question. Files: `{folder.relative_to(ROOT)}`")
    show_tabs(run)


def live_page(show_tabs: Callable[[dict[str, Any]], None], title: Callable[[dict[str, Any]], str]) -> None:
    st.title("Ask a question (live)")
    st.info(NOTE, icon=":material/info:")
    problem = config_problem()
    if problem:
        st.warning(f"Live runs are off on this server: {problem}", icon=":material/lock:")
    live = st.session_state.get("live")
    running = bool(live) and live["process"].poll() is None
    with st.form("ask"):
        question = st.text_area("Business question", placeholder=EXAMPLE, disabled=bool(problem) or running)
        asked = st.form_submit_button("Investigate", disabled=bool(problem) or running)
    if asked and question.strip():
        start_run(question.strip())
        live, running = st.session_state["live"], True
    if running:
        follow(live["process"], live["folder"], title)
    runs = past_runs()
    if not runs:
        return
    default = runs.index(live["folder"]) if live and live["folder"] in runs else 0
    chosen = st.selectbox("Live runs on this machine", runs, index=default, format_func=lambda p: p.name)
    show_finished(chosen, show_tabs)

"""Replay of saved investigations (portfolio step 6), plus an optional live page.

Three pages: Data (the published snapshot the agents query), Investigation replay (pick a case and run,
see its question, pass rule and result, step through trace.jsonl, open every evidence ID and read the
final report with verified labels) and Ask a question (live). The first two read only files under
replay/ and eval/scenarios*.json: no credentials, VPN, MCP server or model calls. The live page runs the
investigator CLI and needs .env, the VPN and the MCP server (see replay/live_page.py).

Run from the repository root: .venv/bin/streamlit run replay/app.py --server.address 127.0.0.1
"""

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # Streamlit puts only the script folder on sys.path.

from investigator.revenue import verify_amounts  # noqa: E402
from investigator.state import Evidence, InvestigationState  # noqa: E402
from replay.catalog import (case_of, final_runs, load_cases, load_catalog, load_evaluation,  # noqa: E402
                            load_run)
from replay.data_page import data_page  # noqa: E402
from replay.live_page import live_page  # noqa: E402

AGENTS = ("lead", "analyst", "critic")
# Bookkeeping events that carry no step of the investigation.
HIDDEN_EVENTS = {"skills_loaded"}
# Step kind -> (name, Streamlit color, icon); the same color marks the counts and the steps.
KINDS = {
    "model": ("model call", "violet", ":material/psychology:"),
    "tool": ("tool call", "blue", ":material/database:"),
    "orchestration": ("orchestration step", "orange", ":material/account_tree:"),
}


def labelled_report(run: dict[str, Any]) -> dict[str, Any]:
    """Recompute verified labels with the current verify_amounts from the saved evidence only."""
    state = InvestigationState(question=run["report"]["question"], data_version=run["meta"].get("data_version"))
    for e in run["evidence"].values():
        state.evidence[e["id"]] = Evidence(e["id"], e["agent"], e["tool"], e["args"], e["result"])
    report = copy.deepcopy(run["report"])
    verify_amounts(report, state)
    return report


def steps(trace: list[dict[str, Any]], with_llm_calls: bool) -> list[dict[str, Any]]:
    return [e for e in trace
            if e["event"] not in HIDDEN_EVENTS and (with_llm_calls or e["event"] != "llm_call")]


def title(event: dict[str, Any]) -> str:
    """One-line label for a trace event."""
    event_type, status = event["event"], event.get("status")
    match event_type:
        case "run_start":
            return "Run starts"
        case "delegate":
            return "Lead → Analyst: task" if status == "started" else "Analyst → Lead: findings"
        case "review":
            return "Lead → Critic: claims to check" if status == "started" else f"Critic verdict: {event['verdict']}"
        case "tool_call":
            return f"{event['tool']} → {event.get('evidence_id') or 'not run'} ({tool_outcome(event)})"
        case "answer_only":
            return f"Tool budget reached ({event['limit']}): answer from evidence"
        case "gate_rejected":
            return "Submission rejected by a gate"
        case "submit":
            return f"Report accepted: {event['report_status']}"
        case "run_end":
            return f"Run ends: {status}, {event['stop_reason']}"
        case "llm_call":
            return f"Model call ({event.get('latency_ms', 0) / 1000:.1f} s)"
        case "error":
            return f"Error: {status}, {event.get('stop_reason')}"
    return event_type


def show_result(result: dict[str, Any]) -> None:
    """Render a tool result: a table for rows, JSON otherwise."""
    if "rows" in result and isinstance(result.get("columns"), list):
        names = [c if isinstance(c, str) else c.get("name") for c in result["columns"]]
        st.dataframe(pd.DataFrame(result["rows"], columns=names), hide_index=True)
        st.caption(f"{result.get('row_count', len(result['rows']))} rows · truncated={result.get('truncated')}"
                   f" · data_version={result.get('data_version')}")
    else:
        st.json(result, expanded=False)


def show_evidence(evidence: dict[str, Any]) -> None:
    st.markdown(f"**{evidence['id']}** · {evidence['agent']} · `{evidence['tool']}`")
    if evidence.get("purpose") or evidence["args"].get("purpose"):
        st.caption(evidence.get("purpose") or evidence["args"]["purpose"])
    if "sql" in evidence["args"]:
        st.code(evidence["args"]["sql"], language="sql")
    elif evidence["args"]:
        st.json(evidence["args"], expanded=False)
    show_result(evidence["result"])


def show_event(event: dict[str, Any], evidence: dict[str, dict[str, Any]]) -> None:
    """Body of one trace event."""
    match event["event"]:
        case "run_start":
            st.write(event["args"]["question"])
            st.caption("Models: " + ", ".join(f"{k} {v}" for k, v in event["models"].items()))
        case "delegate" if event["status"] == "started":
            st.text(event["args"]["task"])
        case "delegate":
            for f in event.get("findings", []):
                st.markdown(f"- {f['claim']} `{', '.join(f['evidence_ids'])}`")
        case "review" if event["status"] == "started":
            st.text(event["args"]["claims"])
        case "review":
            for issue in event.get("issues") or []:
                st.markdown(f"- **{issue['claim']}**  \n{issue['problem']} `{', '.join(issue['evidence_ids'])}`")
            st.caption("Checked: " + ", ".join(event.get("checked_evidence_ids") or []))
        case "tool_call" if event.get("evidence_id") in evidence:
            if event.get("reused"):
                st.caption("Same call as before: the stored result was reused, not sent to MCP again.")
            show_evidence(evidence[event["evidence_id"]])
        case "tool_call":
            st.code(event["args"].get("sql") or json.dumps(event["args"]), language="sql")
            st.caption(f"Status {event['status']}: no evidence stored.")
        case "gate_rejected":
            for error in event["errors"]:
                st.markdown(f"- {error}")
        case "error":
            st.error(event.get("message") or event.get("status"))
        case _:
            st.caption(f"Counters: {event.get('counters')}")


def actor(event: dict[str, Any]) -> str:
    """Harness events (no agent, e.g. an MCP connection error) are shown in the Lead column."""
    return (event.get("agent") or "harness").capitalize()


def kind(event: dict[str, Any]) -> str:
    return {"llm_call": "model", "tool_call": "tool"}.get(event["event"], "orchestration")


def label(text: str) -> str:
    """Escape Markdown that trace text may contain, e.g. underscores in budget names."""
    return text.replace("_", "\\_").replace("[", "(").replace("]", ")")


def tool_outcome(event: dict[str, Any]) -> str:
    """sent: MCP ran it and a new evidence ID was stored; reused: an identical earlier call succeeded, so
    its stored result was returned without MCP (SPEC §3.6); refused: a tool budget was reached."""
    if event["status"] != "ok":
        return "refused"
    return "reused" if event.get("reused") else "sent"


TOOL_OUTCOMES = {
    "sent": "MCP ran the call and stored a new evidence ID",
    "reused": "an identical earlier call had succeeded, so its stored result was returned without calling MCP",
    "refused": "a tool budget was reached, so the call was not run",
}


# Orchestration event -> short name, in the order they usually occur.
ORCHESTRATION = {
    "run_start": "run start",
    "delegate": "delegation",
    "review": "review",
    "answer_only": "tool budget stop",
    "gate_rejected": "gate rejection",
    "submit": "submit",
    "run_end": "run end",
}


def step_counts(trace: list[dict[str, Any]], shown: list[dict[str, Any]]) -> None:
    """Show how the trace steps add up, one color per step kind (KINDS), and which step numbers of the
    current view are reused or refused tool calls."""
    events = steps(trace, with_llm_calls=True)
    counts = {k: sum(kind(e) == k for e in events) for k in KINDS}
    badges = " + ".join(f":{color}-badge[{counts[k]} {name}s]" for k, (name, color, _) in KINDS.items())
    st.markdown(f"**{len(events)} trace steps** = {badges}")
    parts = []
    for outcome, meaning in TOOL_OUTCOMES.items():
        numbers = [str(i + 1) for i, e in enumerate(shown) if kind(e) == "tool" and tool_outcome(e) == outcome]
        where = f" (steps {', '.join(numbers)})" if outcome != "sent" and numbers else ""
        parts.append(f"- **{len(numbers)} {outcome}**{where}: {meaning}")
    st.markdown(f":blue-badge[{counts['tool']} tool calls] =\n" + "\n".join(parts))
    names = [f"{n} {name}{'s' if n > 1 else ''}" for event_type, name in ORCHESTRATION.items()
             if (n := sum(e["event"] == event_type for e in events))]
    st.markdown(f":orange-badge[{counts['orchestration']} orchestration steps] = " + " · ".join(names))


def sends_back(event: dict[str, Any]) -> bool:
    """A Critic verdict that sends the work back to the Lead."""
    return event["event"] == "review" and event.get("verdict") in ("revise", "reject")


def revise_story(events: list[dict[str, Any]]) -> list[str]:
    """Step-numbered lines from the first revise/reject verdict: verdicts, gate rejections, new delegations."""
    first = next((i for i, e in enumerate(events) if sends_back(e)), None)
    if first is None:
        return []
    lines = []
    for i, e in enumerate(events[first:], start=first + 1):
        if sends_back(e):
            lines.append(f":red[**Step {i}: the Critic returns {e['verdict']}**] with {len(e.get('issues') or [])} "
                         "issues; open the step to read them")
        elif e["event"] == "gate_rejected":
            lines.append(f"Step {i}: a gate refuses the Lead's report because the latest verdict sends it back")
        elif e["event"] == "delegate" and e["status"] == "started":
            lines.append(f"Step {i}: the Lead delegates a corrective task to the Analyst")
        elif e["event"] == "review" and e.get("verdict") == "accept":
            lines.append(f"Step {i}: the Critic accepts the corrected work")
    return lines


def step_title(event: dict[str, Any], i: int, index: int) -> str:
    """Expander label: the kind color, or bold red for a verdict that sends the work back."""
    _, color, _ = KINDS[kind(event)]
    text = f"{'▶ ' if i == index else ''}{i + 1}. {label(title(event))}"
    return f":red[**{text}**]" if sends_back(event) else f":{color}[{text}]"


def replay_tab(run: dict[str, Any]) -> None:
    with_llm = st.toggle("Show model calls", value=False)
    events = steps(run["trace"], with_llm)
    if story := revise_story(events):
        st.info("**Where the revise happens**\n" + "\n".join(f"- {line}" for line in story),
                icon=":material/undo:")
    step_counts(run["trace"], events)
    index = st.slider("Trace step", 1, len(events), len(events)) - 1 if len(events) > 1 else 0
    current = events[index]
    color = "red" if sends_back(current) else KINDS[kind(current)][1]
    st.markdown(f"**Step {index + 1}/{len(events)}** · {actor(current)}: :{color}[{label(title(current))}]"
                f" · `{current['ts'][11:19]}` UTC")
    columns = dict(zip(AGENTS, st.columns(3)))
    for agent, column in columns.items():
        column.subheader(agent.capitalize())
    for i, event in enumerate(events[:index + 1]):
        icon = ":material/undo:" if sends_back(event) else KINDS[kind(event)][2]
        with columns[event.get("agent") or "lead"].expander(step_title(event, i, index), expanded=i == index,
                                                             icon=icon):
            show_event(event, run["evidence"])


def evidence_tab(run: dict[str, Any]) -> None:
    ids = list(run["evidence"])
    if not ids:
        st.info("This run stored no evidence: no data tool call succeeded.")
        return
    chosen = st.selectbox("Evidence ID", ids, format_func=lambda i: f"{i} · {run['evidence'][i]['agent']} · {run['evidence'][i]['tool']}")
    show_evidence(run["evidence"][chosen])


def amount_label(finding: dict[str, Any]) -> str:
    if "verified" not in finding:
        return "no EUR value"
    if finding["verified"]:
        return "verified: " + " + ".join(finding["verified_by"])
    return "unverified: not reproduced by both Analyst and Critic SQL"


def report_tab(run: dict[str, Any], recompute: bool) -> None:
    report = labelled_report(run) if recompute else run["report"]
    st.markdown(f"**Status:** `{report['status']}` · **Question:** {report['question']}")
    if recompute:
        st.caption("This report predates verified labels: they are recomputed offline by "
                   "investigator.revenue.verify_amounts from the saved evidence (SPEC §10.3.1).")
    rows = [{"claim": f["claim"], "value": f["value"], "unit": f["unit"], "cited": ", ".join(f["evidence_ids"]),
             "label": amount_label(f)} for f in report["findings"]]
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    else:
        st.caption("No findings.")
    for section in ("hypotheses", "data_quality", "limitations", "open_questions"):
        items = report.get(section) or []
        with st.expander(f"{section.replace('_', ' ').capitalize()} ({len(items)})"):
            for item in items:
                st.markdown(f"- {item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)}")
    verdicts = [e for e in run["trace"] if e["event"] == "review" and e.get("verdict")]
    st.markdown("**Critic verdicts:** " + (" → ".join(e["verdict"] for e in verdicts) or "none"))


RESULT_ICONS = {"pass": "✅", "fail": "❌", "pending": "⏳"}
# Streamlit caps a dropdown at 300 px and the sidebar width, which hides and cuts off case questions.
# Show every option at full width; a long list still scrolls inside 80% of the window.
DROPDOWN_CSS = """<style>
[data-testid="stSelectboxVirtualDropdown"] {max-height: 80vh !important; width: max-content !important; max-width: 760px}
[data-testid="stSelectboxVirtualDropdown"] [role="listbox"] {max-height: 80vh !important; height: auto !important}
</style>"""
CHECK_PREFIX = "Author-confirmed (assistant draft reviewed by the author)."


def run_number(run: str) -> str:
    """'S4-delete-r2' -> 'S4-delete - Run2': readable without knowing the folder naming."""
    case_id, number = run.rsplit("-r", 1)
    return f"{case_id} - Run{number}"


def run_label(option: tuple[str, str]) -> str:
    evaluation, run = option
    icon = RESULT_ICONS.get(load_evaluation(evaluation)["runs"].get(run, {}).get("result"), "?")
    featured = load_catalog()["featured"]
    if option == (featured["evaluation"], featured["run"]):
        # Same red as the revise step it points to.
        return f":red[**{icon} {case_of(run)} - Extra run · {featured['label']}**]"
    return f"{icon} {run_number(run)}"


def choose_run() -> tuple[str, str]:
    """Sidebar: a case, then its final-evaluation runs; the featured run is added, highlighted and explained,
    to its case (and selected by default)."""
    featured, runs, cases = load_catalog()["featured"], final_runs(), load_cases()
    featured_case = case_of(featured["run"])
    case_ids = [c for c in cases if any(case_of(r) == c for _, r in runs)]
    case = st.sidebar.selectbox("Case", case_ids, index=case_ids.index(featured_case),
                                format_func=lambda c: f"{c}: {cases[c]['question']}")
    options = [(e, r) for e, r in runs if case_of(r) == case]
    captions = ["final evaluation"] * len(options)
    if case == featured_case:
        options.append((featured["evaluation"], featured["run"]))
        captions.append(featured["caption"])
    index = len(options) - 1 if case == featured_case else 0
    return st.sidebar.radio("Run", options, index=index, format_func=run_label, captions=captions)


def header(evaluation: str, run: str, meta: dict[str, Any]) -> None:
    """Question, pass rule, threshold and this run's result, so the replay can be judged."""
    case_id = case_of(run)
    case, scored = load_cases()[case_id], load_evaluation(evaluation)
    totals, result = scored["cases"].get(case_id, {}), scored["runs"].get(run, {})
    threshold = case["threshold"]
    st.title(f"{case_id}: {case['question']}")
    final = load_catalog()["evaluations"][evaluation].get("final")
    scope = (f"**This evaluation:** {totals.get('passed', '?')} of {totals.get('runs', '?')} passed, "
             f"threshold {totals.get('threshold_result', '?')}" if final
             else "**Not scored:** an extra example from testing before the final evaluation")
    st.markdown(f"**Pass rule:** {case['pass_rule']}  \n"
                f"**Threshold:** at least {threshold['passes']} of {threshold['of']} runs · {scope}")
    outcome = result.get("result")
    box = {"pass": st.success, "fail": st.error}.get(outcome, st.info)
    box(f"{'This run' if final else 'Checked against the pass rule'}: **{outcome}** · "
        f"{result.get('detail', 'no scorer detail')}")
    checks = [c for c in scored["human_checks"] if c["run"] == run]
    if checks:
        with st.expander(f"Human checks, author-confirmed ({sum(c['pass'] for c in checks)} of {len(checks)} passed)"):
            for c in checks:
                note = c["note"].removeprefix(CHECK_PREFIX).strip()
                recorded = " (recorded only, no effect on pass/fail)" if c["check"] == "secondary_contributor" else ""
                st.markdown(f"{'✅' if c['pass'] else '❌'} **{c['check']}**{recorded}: {note}")
    # The extra run is not one of the scored Run 1-3, so it gets no run number here.
    where = run_number(run) if final else case_id
    st.caption(f"{load_catalog()['evaluations'][evaluation]['label']} · {where} · "
               f"started {meta['started_utc'][:19]} UTC · git HEAD `{(meta.get('git_commit') or '?')[:7]}` · "
               f"data_version `{meta.get('data_version')}` · status `{meta['status']}`")


def replay_page() -> None:
    evaluation, run_name = choose_run()
    run = load_run(evaluation, run_name)
    header(evaluation, run_name, run["meta"])
    show_tabs(run, bool(load_catalog()["evaluations"][evaluation].get("recompute_labels")))
    st.markdown(DROPDOWN_CSS, unsafe_allow_html=True)  # last, so its empty block adds no gap above the title


def show_tabs(run: dict[str, Any], recompute: bool = False) -> None:
    replay, evidence, report = st.tabs(["Replay", "Evidence", "Report"])
    with replay:
        replay_tab(run)
    with evidence:
        evidence_tab(run)
    with report:
        report_tab(run, recompute)


def ask_page() -> None:
    live_page(show_tabs, title)


def main() -> None:
    st.set_page_config(page_title="Agentic Data Investigator", layout="wide")
    st.navigation([
        st.Page(data_page, title="Data", icon=":material/bar_chart:", url_path="data", default=True),
        st.Page(replay_page, title="Investigation replay", icon=":material/play_circle:", url_path="replay"),
        st.Page(ask_page, title="Ask a question (live)", icon=":material/chat:", url_path="live"),
    ]).run()


if __name__ == "__main__":  # Streamlit runs the script as __main__
    main()

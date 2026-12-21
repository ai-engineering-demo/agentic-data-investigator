"""Offline replay of one saved investigation (portfolio step 6).

Steps through trace.jsonl, opens every evidence ID from evidence.json, shows the final report.json
with verified labels and the published-batch reconciliation. Reads only files under replay/saved/:
no credentials, VPN, MCP server or model calls.

Run from the repository root: .venv/bin/streamlit run replay/app.py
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

SAVED = ROOT / "replay" / "saved"
AGENTS = ("lead", "analyst", "critic")
# Bookkeeping events that carry no step of the investigation.
HIDDEN_EVENTS = {"skills_loaded"}
# Step kind -> (name, Streamlit color, icon); the same color marks the counts and the steps.
KINDS = {
    "model": ("model call", "violet", ":material/psychology:"),
    "tool": ("tool call", "blue", ":material/database:"),
    "orchestration": ("orchestration step", "orange", ":material/account_tree:"),
}


@st.cache_data
def load_run(name: str) -> dict[str, Any]:
    folder = SAVED / name
    trace = [json.loads(line) for line in (folder / "trace.jsonl").read_text().splitlines() if line.strip()]
    return {
        "trace": trace,
        "evidence": {e["id"]: e for e in json.loads((folder / "evidence.json").read_text())["evidence"]},
        "report": json.loads((folder / "report.json").read_text()),
        "meta": json.loads((folder / "meta.json").read_text()),
        "reconciliation": json.loads((folder / "reconciliation.json").read_text()),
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
        case _:
            st.caption(f"Counters: {event.get('counters')}")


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


def replay_tab(run: dict[str, Any]) -> None:
    with_llm = st.toggle("Show model calls", value=False)
    events = steps(run["trace"], with_llm)
    step_counts(run["trace"], events)
    index = st.slider("Trace step", 1, len(events), len(events)) - 1
    current = events[index]
    _, color, _ = KINDS[kind(current)]
    st.markdown(f"**Step {index + 1}/{len(events)}** · {current['agent'].capitalize()}: "
                f":{color}[{label(title(current))}] · `{current['ts'][11:19]}` UTC")
    columns = dict(zip(AGENTS, st.columns(3)))
    for agent, column in columns.items():
        column.subheader(agent.capitalize())
    for i, event in enumerate(events[:index + 1]):
        _, color, icon = KINDS[kind(event)]
        marker = "▶ " if i == index else ""
        text = f"{marker}{i + 1}. {label(title(event))}"
        with columns[event["agent"]].expander(f":{color}[{text}]", expanded=i == index, icon=icon):
            show_event(event, run["evidence"])


def evidence_tab(run: dict[str, Any]) -> None:
    ids = list(run["evidence"])
    chosen = st.selectbox("Evidence ID", ids, format_func=lambda i: f"{i} · {run['evidence'][i]['agent']} · {run['evidence'][i]['tool']}")
    show_evidence(run["evidence"][chosen])


def amount_label(finding: dict[str, Any]) -> str:
    if "verified" not in finding:
        return "no EUR value"
    if finding["verified"]:
        return "verified: " + " + ".join(finding["verified_by"])
    return "unverified: not reproduced by both Analyst and Critic SQL"


def report_tab(run: dict[str, Any]) -> None:
    report = labelled_report(run)
    st.markdown(f"**Status:** `{report['status']}` · **Question:** {report['question']}")
    st.caption("Verified labels are recomputed offline by investigator.revenue.verify_amounts from the saved evidence "
               "(SPEC §10.3.1). The saved report predates these labels.")
    rows = [{"claim": f["claim"], "value": f["value"], "unit": f["unit"], "cited": ", ".join(f["evidence_ids"]),
             "label": amount_label(f)} for f in report["findings"]]
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    for section in ("hypotheses", "data_quality", "limitations", "open_questions"):
        with st.expander(section.replace("_", " ").capitalize()):
            for item in report.get(section) or []:
                st.markdown(f"- {item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)}")
    verdicts = [e for e in run["trace"] if e["event"] == "review" and e.get("verdict")]
    st.markdown("**Critic verdicts:** " + " → ".join(e["verdict"] for e in verdicts))


def pipeline_tab(run: dict[str, Any]) -> None:
    r = run["reconciliation"]
    st.markdown(f"Published batch `{r['data_version']}`, transformation revision `{r['transformation_revision']}`. "
                f"The batch job excluded the second copy of `{r['excluded_sale_id']}` (source line {r['excluded_source_line']}).")
    a, b, c = st.columns(3)
    a.metric("Raw October rows", r["raw_october_rows"])
    b.metric("Published October rows", r["clean_october_rows"])
    c.metric("Excluded rows", r["raw_october_rows"] - r["clean_october_rows"])
    st.markdown(f"October net revenue: raw €{r['raw_october_net_revenue']:,.2f} − published "
                f"€{r['clean_october_net_revenue']:,.2f} = **€{r['excluded_net_revenue']:,.2f}** removed by de-duplication.")
    with st.expander("Input hashes"):
        st.json(r["input_sha256"])


def main() -> None:
    st.set_page_config(page_title="Investigation replay", layout="wide")
    name = st.sidebar.selectbox("Saved run", sorted(p.name for p in SAVED.iterdir() if p.is_dir()))
    run = load_run(name)
    meta = run["meta"]
    st.title("Investigation replay")
    st.caption(f"{name} · started {meta['started_utc'][:19]} UTC · git HEAD `{meta['git_commit'][:7]}` · "
               f"data_version `{meta['data_version']}` · status `{meta['status']}`")
    replay, evidence, report, pipeline = st.tabs(["Replay", "Evidence", "Report", "Pipeline"])
    with replay:
        replay_tab(run)
    with evidence:
        evidence_tab(run)
    with report:
        report_tab(run)
    with pipeline:
        pipeline_tab(run)


main()

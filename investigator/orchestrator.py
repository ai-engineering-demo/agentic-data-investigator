"""Run one investigation end to end (SPEC §3.1, §3.4, §5).

`run(question, settings)` creates the run directory, state, budget and trace, opens the MCP
session, builds the three agents and runs the Lead until it submits an accepted report or a
stop condition ends the run. It always writes `evidence.json`, `report.json`, `report.md`,
`trace.jsonl` and `meta.json`, and never raises to the CLI: every failure becomes a stop reason.

Status of the written report:
- report accepted by the gates: the status the Lead submitted (stop reason `submitted` or `refused`);
- budget limit or a second rejected submission: `partial`, written by the harness from state;
- invalid model output, model error, lost platform or unexpected error: `error`, written by the
  harness from state.
"""

import asyncio
import importlib.metadata
import json
import platform
import subprocess
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from agent_framework.openai import OpenAIChatClient

from investigator.agents import (
    GATE_REJECTED,
    INTERNAL_ERROR,
    INVALID_OUTPUT,
    MAX_REPLY_CHARS,
    LeadTools,
    build_agent,
    final_text,
    lead_input,
    record_stop,
    stop_run,
)
from investigator.budget import Budget, BudgetExceeded
from investigator.config import PROJECT_ROOT, Settings
from investigator.context_limits import check_question
from investigator.llm import agent_model, build_chat_client
from investigator.mcp_tools import McpTools, PlatformUnavailable, open_mcp_tools
from investigator.report import format_issue, render_markdown
from investigator.revenue import verify_amounts
from investigator.state import Counters, InvestigationState
from investigator.stop_explanations import StopExplanation, explain_stop
from investigator.trace import Trace

RUNS_DIR = PROJECT_ROOT / "runs"
AGENTS = ("lead", "analyst", "critic")
PACKAGES = ("agent-framework-core", "agent-framework-openai", "mcp", "openai", "python-dotenv")
BUDGET_FIELDS = (
    "max_rounds",
    "max_llm_calls",
    "max_tool_calls",
    "critic_max_queries",
    "analyst_max_tool_calls",
    "run_timeout_s",
    "llm_timeout_s",
    "max_rows_to_model",
    "llm_retries",
    "llm_recovery_max_s",
)

ClientFactory = Callable[[str], OpenAIChatClient]  # agent name -> chat client
ToolsOpener = Callable[[Settings, InvestigationState, Budget, Trace], AbstractAsyncContextManager[McpTools]]


@dataclass
class RunResult:
    run_dir: Path
    report_path: Path
    status: str
    stop_reason: str
    counters: Counters
    explanation: StopExplanation | None = None  # SPEC §3.8


def run(
    question: str,
    settings: Settings,
    *,
    run_dir: Path | None = None,
    make_client: ClientFactory | None = None,
    open_tools: ToolsOpener = open_mcp_tools,
) -> RunResult:
    """Run one investigation. `make_client` and `open_tools` are replaced only by offline tests."""
    return asyncio.run(investigate(question, settings, run_dir, make_client, open_tools))


async def investigate(
    question: str,
    settings: Settings,
    run_dir: Path | None = None,
    make_client: ClientFactory | None = None,
    open_tools: ToolsOpener = open_mcp_tools,
) -> RunResult:
    started = datetime.now(UTC)
    run_dir = run_dir or RUNS_DIR / started.strftime("%Y%m%dT%H%M%SZ")
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = Trace(run_dir / "trace.jsonl", run_dir.name, settings.lehmus_api_key)
    input_error = None
    try:
        check_question(question)
    except BudgetExceeded as exc:
        input_error = exc
        question = "[Question omitted: input limit exceeded]"
    state = InvestigationState(question=question)
    budget = Budget(settings, state.counters)
    make_client = make_client or _lehmus_clients(settings)
    trace.write("run_start", agent="lead", args={"question": question},
                models={agent: agent_model(settings, agent) for agent in AGENTS}, budgets=_budgets(settings))

    if input_error is not None:
        record_stop(state, trace, "lead", input_error)
        accepted = None
    else:
        accepted = await _run_lead(question, settings, state, budget, trace, make_client, open_tools)
    if state.stop_reason is None:  # defensive: every path above sets a stop reason, so this is a harness fault
        stop_run(state, trace, "lead", INTERNAL_ERROR, "error", "The run ended without a stop reason")
    report = accepted if accepted is not None else harness_report(state)
    verify_amounts(report, state)  # label each EUR amount against Analyst and Critic SQL (SPEC §10.3)

    explanation = explain_stop(state.stop_reason, state.stop_detail, settings)

    # Every run file gets the trace's redaction: model text, SQL and data values can hold the key (SPEC §5).
    _write_evidence(run_dir, state, trace)
    report_path = run_dir / "report.md"
    (run_dir / "report.json").write_text(json.dumps(trace.redact(report), indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    # Redact the rendered text: the evidence appendix reads the unredacted records in state.
    report_path.write_text(trace.redact(render_markdown(report, state, explanation)), encoding="utf-8")
    ended = datetime.now(UTC)
    meta = _meta(settings, state, report["status"], started, ended, budget.lost_s())
    meta.update(data_version=state.data_version, stop_explanation=asdict(explanation) if explanation else None)
    (run_dir / "meta.json").write_text(json.dumps(trace.redact(meta), indent=2) + "\n", encoding="utf-8")
    trace.write("run_end", agent="lead", status=report["status"], stop_reason=state.stop_reason,
                elapsed_s=meta["elapsed_s"], llm_recovery_s=meta["llm_recovery_s"], counters=asdict(state.counters))
    return RunResult(run_dir, report_path, report["status"], state.stop_reason, state.counters, explanation)


async def _run_lead(
    question: str,
    settings: Settings,
    state: InvestigationState,
    budget: Budget,
    trace: Trace,
    make_client: ClientFactory,
    open_tools: ToolsOpener,
) -> dict[str, Any] | None:
    """Run the Lead inside the run's MCP session; return the accepted report, if any."""
    clients: list[OpenAIChatClient] = []

    def tracked_client(agent: str) -> OpenAIChatClient:
        client = make_client(agent)
        clients.append(client)
        return client

    try:
        return await _lead_session(question, settings, state, budget, trace, tracked_client, open_tools)
    finally:
        await _close_clients(clients)


async def _close_clients(clients: list[OpenAIChatClient]) -> None:
    """Close each model client inside the run's event loop. An unclosed client is closed later by the
    garbage collector on whatever loop is then running, which fails once this run's loop is gone
    ("Event loop is closed"). A close failure must not change the run's result, so it is ignored."""
    for client in clients:
        with suppress(Exception):
            await client.client.close()


async def _lead_session(
    question: str,
    settings: Settings,
    state: InvestigationState,
    budget: Budget,
    trace: Trace,
    make_client: ClientFactory,
    open_tools: ToolsOpener,
) -> dict[str, Any] | None:
    lead_tools: LeadTools | None = None
    try:
        async with open_tools(settings, state, budget, trace) as tools:
            # Worker data tools are given per run, not to the agent, so a correction turn can run
            # without them (SPEC §3.6, answer-only mode).
            analyst = build_agent("analyst", make_client("analyst"), [], state, budget, trace)
            critic = build_agent("critic", make_client("critic"), [], state, budget, trace)
            worker_tools = {agent: tools.tools_for(agent) for agent in ("analyst", "critic")}
            lead_tools = LeadTools(settings, state, budget, trace, analyst, critic, worker_tools)
            lead = build_agent("lead", make_client("lead"), lead_tools.tools(), state, budget, trace)
            try:
                # Hard limit for the whole run: budget checks alone cannot interrupt a running call (A4.4).
                # The budget lifts it while a failed model request is recovered (SPEC §3.6).
                async with asyncio.timeout(max(settings.run_timeout_s - budget.elapsed_s(), 0.001)) as deadline:
                    budget.deadline = deadline
                    response = await lead.run(lead_input(question, settings))
                # A normal return means the Lead answered in text without an accepted submit_report:
                # an output the harness cannot use (SPEC §3.1, invalid_output).
                if state.stop_reason is None:
                    stop_run(state, trace, "lead", INVALID_OUTPUT, "error", "The Lead ended without calling submit_report",
                             status="no_report", reply=final_text(response)[:MAX_REPLY_CHARS])
            except Exception as error:
                record_stop(state, trace, "lead", error)
    except PlatformUnavailable:
        pass  # open_mcp_tools set the stop reason and traced the error
    except Exception as error:
        record_stop(state, trace, "lead", error)
    return lead_tools.report if lead_tools is not None else None


def harness_report(state: InvestigationState) -> dict[str, Any]:
    """Report written by the harness when no report was accepted (SPEC §3.6): findings so far,
    Analyst limitations and the open issues of the latest verdict. Verdicts and the evidence
    appendix are added by `render_markdown` from state."""
    reason = state.stop_reason or INTERNAL_ERROR
    status = "partial" if reason.startswith("budget_") or reason == GATE_REJECTED else "error"
    latest = state.verdicts[-1] if state.verdicts else None
    open_questions = []
    if latest is not None and latest.verdict != "accept":
        open_questions = [format_issue(issue) for issue in latest.issues]
    limitations = [
        f"The run stopped before the Lead submitted an accepted report (stop reason: {reason}). "
        "The harness wrote this report from the Analyst findings collected so far; "
        "they were not necessarily reviewed by the Critic."
    ]
    limitations += [text for result in state.analyst_results for text in result.limitations]
    findings = [asdict(finding) for result in state.analyst_results for finding in result.findings]
    return {
        "status": status,
        "question": state.question,
        "assumptions": [],
        "metric_definitions": [],
        "findings": findings,
        "hypotheses": [],
        "data_quality": [],
        "limitations": limitations,
        "open_questions": open_questions,
    }


def _write_evidence(run_dir: Path, state: InvestigationState, trace: Trace) -> None:
    """Write every evidence record of the run to `evidence.json` (SPEC §5), in ID order.

    Records come from state as stored when the call succeeded: full arguments (SQL not cut),
    purpose, and the result the worker received (rows capped, `row_count`, `truncated`).
    The file is redacted like the trace. A run without evidence gets an empty list.
    """
    records = [
        {"id": e.id, "agent": e.agent, "tool": e.tool, "args": e.args, "purpose": e.purpose, "result": e.result}
        for e in state.evidence.values()
    ]
    content = trace.redact({"run_id": trace.run_id, "evidence": records})
    (run_dir / "evidence.json").write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _lehmus_clients(settings: Settings) -> ClientFactory:
    def make_client(agent: str) -> OpenAIChatClient:
        return build_chat_client(settings, agent_model(settings, agent))

    return make_client


def _budgets(settings: Settings) -> dict[str, float]:
    return {name: getattr(settings, name) for name in BUDGET_FIELDS}


def _package_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {"python": platform.python_version()}
    for name in PACKAGES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def _git_commit() -> str | None:
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, capture_output=True, text=True,
                                timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _git_dirty() -> bool | None:
    """True when staged, unstaged or untracked non-ignored files exist, so the run may differ from HEAD."""
    try:
        result = subprocess.run(["git", "status", "--porcelain"], cwd=PROJECT_ROOT, capture_output=True, text=True,
                                timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return bool(result.stdout.strip())


def _meta(
    settings: Settings, state: InvestigationState, status: str, started: datetime, ended: datetime, lost_s: float
) -> dict[str, Any]:
    """Run metadata (SPEC §5), built from selected settings fields only: never the API key.

    `elapsed_s` is wall time; `llm_recovery_s` is the part of it lost to failed model requests
    and their recovery, which does not count toward `RUN_TIMEOUT_S` (SPEC §3.6).
    """
    return {
        "question": state.question,
        "status": status,
        "stop_reason": state.stop_reason,
        "counters": asdict(state.counters),
        "started_utc": started.isoformat(),
        "ended_utc": ended.isoformat(),
        "elapsed_s": round((ended - started).total_seconds(), 1),
        "llm_recovery_s": round(lost_s, 1),
        "models": {agent: agent_model(settings, agent) for agent in AGENTS},
        "base_url_host": urlsplit(settings.lehmus_base_url).hostname,
        "budgets": _budgets(settings),
        "packages": _package_versions(),
        "git_commit": _git_commit(),
        "git_dirty": _git_dirty(),
    }

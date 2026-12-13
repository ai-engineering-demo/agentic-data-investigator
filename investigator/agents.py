"""Build the agents and run a worker with validated JSON output (SPEC §3.4).

Stage 5: only the Data Analyst. `run_analyst_once` is a temporary entry point that runs
the Analyst alone on one task; the orchestrator replaces it in stage 6.
"""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from agent_framework import Agent, AgentResponse, ChatContext, ChatMiddleware, FunctionTool, Message
from agent_framework.exceptions import ChatClientException
from openai import APITimeoutError

from investigator.budget import Budget, BudgetExceeded
from investigator.config import PROJECT_ROOT, Settings, get_settings
from investigator.llm import build_chat_client
from investigator.mcp_tools import PlatformUnavailable, open_mcp_tools
from investigator.report import OBJECT_LISTS, TEXT_LIST, _field_errors
from investigator.skills import load_skills
from investigator.state import AnalystResult, Finding, InvestigationState
from investigator.trace import Trace

PROMPTS_DIR = PROJECT_ROOT / "prompts"
RUNS_DIR = PROJECT_ROOT / "runs"
MODEL_ERROR = "model_error"
LLM_TIMEOUT = "budget_llm_timeout_s"
ANALYST_FIELDS = {"findings": OBJECT_LISTS["findings"], "limitations": TEXT_LIST}


class CountLlmCalls(ChatMiddleware):
    """Count every model request against the budget and trace it (docs/verified_facts.md A4.1).

    `BudgetExceeded` raised here is not caught by the tool loop and ends `agent.run` (A4.7).
    """

    def __init__(self, agent: str, budget: Budget, trace: Trace) -> None:
        self._agent = agent
        self._budget = budget
        self._trace = trace

    async def process(self, context: ChatContext, call_next: Callable[[], Awaitable[None]]) -> None:
        self._budget.check_llm_call()
        start = perf_counter()
        status = "error"
        error: str | None = None
        usage = None
        try:
            await call_next()
            status = "ok"
            usage = getattr(context.result, "usage_details", None)
        except BaseException as exc:
            error = type(exc).__name__
            raise
        finally:
            self._trace.write(
                "llm_call",
                agent=self._agent,
                status=status,
                error=error,
                latency_ms=round((perf_counter() - start) * 1000, 1),
                usage={k: v for k, v in dict(usage).items() if v is not None} if usage else None,
                counters=asdict(self._budget.counters),
            )


def _instructions(agent: str, trace: Trace) -> str:
    prompt = (PROMPTS_DIR / f"{agent}.md").read_text(encoding="utf-8").strip()
    return f"{prompt}\n\n# Skills\n\n{load_skills(agent, trace)}"


def build_analyst(
    settings: Settings, tools: list[FunctionTool], budget: Budget, trace: Trace
) -> Agent:
    """The Data Analyst: analyst prompt + its skills, and the four data tools only."""
    return Agent(
        build_chat_client(settings, settings.analyst_model),
        _instructions("analyst", trace),
        name="analyst",
        tools=tools,
        default_options={"store": False},  # Lehmus rejects previous_response_id (B2, B3)
        middleware=[CountLlmCalls("analyst", budget, trace)],
    )


def final_text(response: AgentResponse) -> str:
    """Text of the last assistant message that has text (A2.4)."""
    for message in reversed(response.messages):
        if message.role == "assistant" and message.text.strip():
            return message.text
    return ""


def extract_json_object(text: str) -> Any:
    """Parse a reply that should be one JSON object.

    The model sometimes adds a sentence or a markdown fence around the object (stage 5 run
    20261213T225433Z), so if the whole text is not JSON, the first complete JSON object in it
    is used. The object is still fully validated by the caller. Raises `JSONDecodeError`
    when the text contains no JSON object.
    """
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        first_error = error
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            data, _ = decoder.raw_decode(text, start)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
        start = text.find("{", start + 1)
    raise first_error


def parse_analyst_result(
    text: str, state: InvestigationState
) -> tuple[AnalystResult | None, list[str]]:
    """Parse the Analyst's final JSON (SPEC §4.2); the result is None when there are errors.

    Besides the shape, every finding must cite at least one evidence ID that exists in state.
    """
    try:
        data = extract_json_object(text)
    except json.JSONDecodeError as error:
        return None, [f"invalid JSON ({error})"]
    if not isinstance(data, dict):
        return None, ["expected a JSON object"]
    errors = [f"{name}: unknown field" for name in data if name not in ANALYST_FIELDS]
    errors += _field_errors(data, {"limitations": TEXT_LIST}, "")
    findings = data.get("findings")
    if not isinstance(findings, list):
        errors.append(f"findings: {'expected a list' if 'findings' in data else 'missing'}")
        return None, errors
    for index, item in enumerate(findings):
        where = f"findings[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: expected an object")
            continue
        item_errors = _field_errors(item, ANALYST_FIELDS["findings"], f"{where}.")
        item_errors += [f"{where}.{key}: unknown field" for key in item if key not in ANALYST_FIELDS["findings"]]
        if not item_errors:
            if not item["evidence_ids"]:
                item_errors.append(f"{where}: no evidence ID")
            item_errors += [
                f"{where}: unknown evidence ID '{evidence_id}'"
                for evidence_id in item["evidence_ids"]
                if evidence_id not in state.evidence
            ]
        errors += item_errors
    if errors:
        return None, errors
    return AnalystResult(
        findings=[Finding(**finding) for finding in findings], limitations=data["limitations"]
    ), []


def _correction(errors: list[str], state: InvestigationState) -> str:
    ids = ", ".join(f"{e.id} ({e.tool})" for e in state.evidence.values()) or "none"
    return (
        f"Your final message was not valid: {'; '.join(errors)}. "
        "Reply again with only the JSON object described in your instructions, no other text. "
        f"Evidence IDs returned by your tools so far: {ids}."
    )


MAX_REPLY_CHARS = 2000


def _reply_record(response: AgentResponse, text: str) -> dict[str, Any]:
    """Diagnostic view of one reply: the extracted text and the shape of every message."""
    shape = [{"role": m.role, "contents": [c.type for c in m.contents]} for m in response.messages]
    return {"text": text[:MAX_REPLY_CHARS], "text_chars": len(text), "messages": shape}


async def run_analyst(
    analyst: Agent, task: str, state: InvestigationState, replies: list[dict[str, Any]] | None = None
) -> tuple[AnalystResult | None, list[str]]:
    """Run the Analyst on one task; one correction message if its JSON is invalid (SPEC A4).

    Each final reply is appended to `replies` (when given) so an invalid reply can be inspected.
    """
    replies = [] if replies is None else replies
    response = await analyst.run(task)
    first = final_text(response)
    replies.append(_reply_record(response, first))
    result, errors = parse_analyst_result(first, state)
    if result is not None:
        return result, []
    retry = [Message("user", [task]), Message("assistant", [first]), Message("user", [_correction(errors, state)])]
    response = await analyst.run(retry)
    second = final_text(response)
    replies.append(_reply_record(response, second))
    result, second_errors = parse_analyst_result(second, state)
    return result, [f"first reply: {'; '.join(errors)}", *(f"after correction: {e}" for e in second_errors)]


def _describe(error: BaseException) -> str:
    cause = f" (caused by {type(error.__cause__).__name__}: {error.__cause__})" if error.__cause__ else ""
    return f"{type(error).__name__}: {error}{cause}"


async def run_analyst_once(task: str) -> Path:
    """Temporary (stage 5): run the Analyst alone on one task; return the run directory.

    Writes `trace.jsonl` and `analyst_result.json`. Never retries a model call.
    """
    settings = get_settings()
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = RUNS_DIR / run_id
    trace = Trace(run_dir / "trace.jsonl", run_id, settings.lehmus_api_key)
    state = InvestigationState(question=task)
    budget = Budget(settings, state.counters)
    trace.write("run_start", agent="analyst", args={"task": task}, model=settings.analyst_model)
    result: AnalystResult | None = None
    errors: list[str] = []
    replies: list[dict[str, Any]] = []
    try:
        async with open_mcp_tools(settings, state, budget, trace) as tools:
            analyst = build_analyst(settings, tools.tools_for("analyst"), budget, trace)
            budget.check_round()
            trace.write("delegate", agent="analyst", args={"task": task}, counters=asdict(state.counters))
            result, errors = await run_analyst(analyst, task, state, replies)
    except BudgetExceeded as exceeded:
        state.stop_reason = state.stop_reason or f"budget_{exceeded.limit_name}"
        trace.write("budget_stop", agent="analyst", stop_reason=state.stop_reason, counters=asdict(state.counters))
    except PlatformUnavailable:
        pass  # open_mcp_tools already set the stop reason and traced the error
    except ChatClientException as error:
        state.stop_reason = state.stop_reason or (
            LLM_TIMEOUT if isinstance(error.__cause__, APITimeoutError) else MODEL_ERROR
        )
        trace.write("error", agent="analyst", status=MODEL_ERROR, stop_reason=state.stop_reason, message=_describe(error))
    status = "ok" if result is not None else ("invalid_json" if errors else "stopped")
    output: dict[str, Any] = {
        "status": status,
        "result": asdict(result) if result is not None else None,
        "errors": errors,
        "replies": replies,
        "stop_reason": state.stop_reason,
        "counters": asdict(state.counters),
    }
    (run_dir / "analyst_result.json").write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    trace.write("run_end", agent="analyst", status=status, stop_reason=state.stop_reason,
                counters=asdict(state.counters))
    return run_dir


if __name__ == "__main__":
    # Temporary (stage 5): .venv/bin/python -m investigator.agents "task"
    print(asyncio.run(run_analyst_once(sys.argv[1])))

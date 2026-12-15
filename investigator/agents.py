"""Build the three agents and the Lead's harness tools (SPEC §3.4-3.5).

The Lead gets `delegate_to_analyst`, `request_review` and `submit_report`. The first two run a
worker agent inside a plain async function tool (docs/verified_facts.md A3.3), validate its
JSON with one correction retry (SPEC A4) and store the result in state; `submit_report`
applies the report gates (SPEC §3.6). The workers get the four data tools from `mcp_tools.py`.

Stopping: whatever ends the run (an accepted report, a budget limit, a lost platform, a model
error) is recorded in `state.stop_reason`. The next model request of any agent then raises
`RunStopped` from the call-counting middleware, which ends `agent.run` without sending that
request (A4.7).
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from time import perf_counter
from typing import Annotated, Any

from agent_framework import Agent, AgentResponse, ChatContext, ChatMiddleware, ChatResponse, FunctionTool, Message, tool
from agent_framework.exceptions import ChatClientException
from agent_framework.openai import OpenAIChatClient
from openai import APITimeoutError
from pydantic import Field

from investigator.budget import Budget, BudgetExceeded
from investigator.config import PROJECT_ROOT, Settings
from investigator.llm import error_fields, is_transient, probe
from investigator.mcp_tools import PlatformUnavailable
from investigator.report import OBJECT_LISTS, TEXT, TEXT_LIST, _field_errors, _one_of, gate_errors, parse_report
from investigator.skills import load_skills
from investigator.state import AnalystResult, Finding, InvestigationState, Issue, Verdict
from investigator.trace import Trace

PROMPTS_DIR = PROJECT_ROOT / "prompts"

# Stop reasons (SPEC §3.1).
SUBMITTED = "submitted"
REFUSED = "refused"
MODEL_ERROR = "model_error"
LLM_TIMEOUT = "budget_llm_timeout_s"
RUN_TIMEOUT = "budget_run_timeout_s"
GATE_REJECTED = "gate_rejected"  # second rejected submit_report
INTERNAL_ERROR = "internal_error"  # unexpected exception in the harness

MAX_GATE_FAILURES = 2  # SPEC §3.6
PROBE_INTERVAL_S = 15.0  # wait before each probe while a failed model request is recovered (SPEC §3.6)
PROBE_TIMEOUT_S = 30.0
MAX_REPLY_CHARS = 2000
# Fewest model requests for one full cycle: the Lead delegates, requests a review and submits (3),
# the Analyst runs one query and answers (2), the Critic gives its verdict (1).
MIN_CYCLE_LLM_CALLS = 6
RUN_STOPPING = "RUN_STOPPING"

ANALYST_FIELDS = {"findings": OBJECT_LISTS["findings"], "limitations": TEXT_LIST}
VERDICTS = ("accept", "revise", "reject")
VERDICT_FIELDS = {"verdict": _one_of(VERDICTS), "checked_evidence_ids": TEXT_LIST}
ISSUE_FIELDS = {"claim": TEXT, "problem": TEXT, "evidence_ids": TEXT_LIST}
# Required reply shapes, repeated in the correction message (same as the prompt files).
ANALYST_FORMAT = '{"findings": [{"claim": "...", "value": 0, "unit": "...", "evidence_ids": ["E1"]}], "limitations": ["..."]}'
VERDICT_FORMAT = (
    '{"verdict": "accept", "issues": [{"claim": "...", "problem": "...", "evidence_ids": ["E1"]}], '
    '"checked_evidence_ids": ["E1"]}'
)
EVIDENCE_ID = re.compile(r"\bE\d+\b")


class RunStopped(Exception):
    """Raised before a model request once `state.stop_reason` is set; ends `agent.run`."""


def _requested_tools(response: ChatResponse) -> list[str]:
    """Names in one model response, before any of its local tools run (A4.8)."""
    return [
        item.name
        for message in response.messages
        for item in message.contents
        if item.type == "function_call" and item.name and not item.informational_only and not item.hosted
    ]


def _ms(seconds: float) -> float:
    return round(seconds * 1000, 1)


class CountLlmCalls(ChatMiddleware):
    """Count every model request against the budget and trace it (docs/verified_facts.md A4.1).

    A request that fails with a transient error (`llm.is_transient`) is recovered (SPEC §3.6): the
    run clock stops, the model is probed until it answers, and the same request is sent again by
    calling `call_next()` once more (A4.9). A resend is not a new counted call. Exceptions raised
    here are not caught by the tool loop and end `agent.run` (A4.7).
    """

    def __init__(
        self, agent: str, client: OpenAIChatClient, state: InvestigationState, budget: Budget, trace: Trace
    ) -> None:
        self._agent = agent
        self._client = client
        self._state = state
        self._budget = budget
        self._trace = trace

    async def process(self, context: ChatContext, call_next: Callable[[], Awaitable[None]]) -> None:
        if self._state.stop_reason is not None:
            raise RunStopped(self._state.stop_reason)
        self._budget.check_llm_call()
        resends = 0
        while True:
            start = perf_counter()
            try:
                await call_next()
            except ChatClientException as error:
                failed_s = perf_counter() - start
                if not (is_transient(error) and self._budget.can_resend(resends)):
                    self._write_call(context, type(error).__name__, failed_s, resends)
                    raise
                self._trace.write("llm_retry", agent=self._agent, status="error", **error_fields(error),
                                  latency_ms=_ms(failed_s), attempt=resends + 1, counters=self._counters())
                if not await self._recover(failed_s):
                    self._write_call(context, type(error).__name__, failed_s, resends)
                    raise
                resends += 1
                continue
            except BaseException as error:
                self._write_call(context, type(error).__name__, perf_counter() - start, resends)
                raise
            self._write_call(context, None, perf_counter() - start, resends)
            return

    async def _recover(self, failed_s: float) -> bool:
        """Stop the run clock and probe the model every `PROBE_INTERVAL_S` until it answers.

        False when the run's recovery time runs out first, or a probe fails with an error that
        is not transient.
        """
        self._budget.stop_clock(failed_s)
        failed_at = perf_counter()
        try:
            while self._budget.recovery_left_s() > 0:
                await asyncio.sleep(min(PROBE_INTERVAL_S, self._budget.recovery_left_s()))
                left_s = self._budget.recovery_left_s()
                if left_s <= 0:
                    break
                start = perf_counter()
                try:
                    await probe(self._client, min(PROBE_TIMEOUT_S, left_s))
                except Exception as error:  # no answer from the model
                    self._write_probe(error, start, failed_at)
                    if not is_transient(error):
                        return False
                    continue
                self._write_probe(None, start, failed_at)
                return True
            return False
        finally:
            self._budget.restart_clock()

    def _counters(self) -> dict[str, int]:
        return asdict(self._budget.counters)

    def _write_probe(self, error: Exception | None, start: float, failed_at: float) -> None:
        now = perf_counter()
        fields = error_fields(error) if error is not None else {"error": None, "status_code": None}
        self._trace.write("llm_probe", agent=self._agent, status="ok" if error is None else "error", **fields,
                          latency_ms=_ms(now - start), since_failure_s=round(now - failed_at, 1),
                          counters=self._counters())

    def _write_call(self, context: ChatContext, error: str | None, latency_s: float, resends: int) -> None:
        """One `llm_call` event per counted call; `attempts` only when the request was sent again."""
        result = context.result if error is None and isinstance(context.result, ChatResponse) else None
        usage = result.usage_details if result is not None else None
        self._trace.write(
            "llm_call",
            agent=self._agent,
            status="ok" if error is None else "error",
            error=error,
            requested_tools=_requested_tools(result) if result is not None else None,
            latency_ms=_ms(latency_s),
            usage={k: v for k, v in dict(usage).items() if v is not None} if usage else None,
            **({"attempts": resends + 1} if resends else {}),
            counters=self._counters(),
        )


def _instructions(agent: str, trace: Trace) -> str:
    prompt = (PROMPTS_DIR / f"{agent}.md").read_text(encoding="utf-8").strip()
    return f"{prompt}\n\n# Skills\n\n{load_skills(agent, trace)}"


def build_agent(
    agent: str,
    client: OpenAIChatClient,
    tools: list[FunctionTool],
    state: InvestigationState,
    budget: Budget,
    trace: Trace,
) -> Agent:
    """One agent: its prompt + skills as instructions, its tools, and the call-counting middleware."""
    return Agent(
        client,
        _instructions(agent, trace),
        name=agent,
        tools=tools,
        default_options={"store": False},  # Lehmus rejects previous_response_id (B2, B3)
        middleware=[CountLlmCalls(agent, client, state, budget, trace)],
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
    20261213T225433Z), so if the whole text is not JSON, the object that starts at the first `{`
    is used. Only that one: when it is broken, an object nested inside it is not the reply
    (stage 9 run 20261215T104837Z, S3-r3). The object is still fully validated by the caller.
    Raises `JSONDecodeError`, with the position of the defect, when no object parses there.
    """
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        first_error = error
    start = text.find("{")
    if start == -1:
        raise first_error
    data, _ = json.JSONDecoder().raw_decode(text, start)
    return data


def _near(text: str, position: int) -> str:
    """The text around a JSON error position, quoted, so the model can see the defect."""
    return json.dumps(text[max(position - 40, 0):position + 40], ensure_ascii=False)


def _json_object(text: str) -> tuple[dict[str, Any] | None, list[str]]:
    try:
        data = extract_json_object(text)
    except json.JSONDecodeError as error:
        return None, [f"invalid JSON ({error}) near {_near(error.doc, error.pos)}"]
    if not isinstance(data, dict):
        return None, ["expected a JSON object"]
    return data, []


def _unknown_ids(evidence_ids: list[str], state: InvestigationState, where: str) -> list[str]:
    return [f"{where}: unknown evidence ID '{evidence_id}'" for evidence_id in evidence_ids if evidence_id not in state.evidence]


def _object_list_errors(
    data: dict[str, Any], name: str, fields: dict[str, Any], state: InvestigationState, *, need_evidence: bool
) -> list[str]:
    """Shape errors of a list of objects, plus evidence IDs that do not exist in state."""
    items = data.get(name)
    if not isinstance(items, list):
        return [f"{name}: {'expected a list' if name in data else 'missing'}"]
    errors = []
    for index, item in enumerate(items):
        where = f"{name}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: expected an object")
            continue
        item_errors = _field_errors(item, fields, f"{where}.")
        item_errors += [f"{where}.{key}: unknown field" for key in item if key not in fields]
        if not item_errors:
            if need_evidence and not item["evidence_ids"]:
                item_errors.append(f"{where}: no evidence ID")
            item_errors += _unknown_ids(item["evidence_ids"], state, where)
        errors += item_errors
    return errors


def parse_analyst_result(text: str, state: InvestigationState) -> tuple[AnalystResult | None, list[str]]:
    """Parse the Analyst's final JSON (SPEC §4.2); the result is None when there are errors.

    Besides the shape, every finding must cite at least one evidence ID that exists in state.
    An omitted `limitations` key is read as [] and recorded in `defaulted_fields`; a
    `limitations` value of the wrong type is still an error.
    """
    data, errors = _json_object(text)
    if data is None:
        return None, errors
    defaulted = []
    if "limitations" not in data:  # the model sometimes drops this key (stage 9 runs 20261214T204659Z, 20261214T230104Z)
        data = {**data, "limitations": []}
        defaulted.append("limitations")
    errors = [f"{name}: unknown field" for name in data if name not in ANALYST_FIELDS]
    errors += _field_errors(data, {"limitations": TEXT_LIST}, "")
    errors += _object_list_errors(data, "findings", ANALYST_FIELDS["findings"], state, need_evidence=True)
    if errors:
        return None, errors
    findings = [Finding(**finding) for finding in data["findings"]]
    return AnalystResult(findings=findings, limitations=data["limitations"], defaulted_fields=defaulted), []


def parse_verdict(text: str, state: InvestigationState) -> tuple[Verdict | None, list[str]]:
    """Parse the Critic's final JSON (SPEC §4.3); every cited evidence ID must exist in state."""
    data, errors = _json_object(text)
    if data is None:
        return None, errors
    errors = [f"{name}: unknown field" for name in data if name not in VERDICT_FIELDS and name != "issues"]
    errors += _field_errors(data, VERDICT_FIELDS, "")
    errors += _object_list_errors(data, "issues", ISSUE_FIELDS, state, need_evidence=False)
    if not errors:
        errors += _unknown_ids(data["checked_evidence_ids"], state, "checked_evidence_ids")
    if errors:
        return None, errors
    issues = [Issue(**issue) for issue in data["issues"]]
    return Verdict(data["verdict"], issues, data["checked_evidence_ids"]), []


def _correction(errors: list[str], state: InvestigationState, output_format: str) -> str:
    ids = ", ".join(f"{e.id} ({e.tool})" for e in state.evidence.values()) or "none"
    return (
        f"Your final message was not valid: {'; '.join(errors)}. "
        "Do not call tools. Reply again with only this JSON object, every key included, no other text: "
        f"{output_format} "
        f"Evidence IDs that exist so far: {ids}."
    )


def _reply_record(response: AgentResponse, text: str) -> dict[str, Any]:
    """Diagnostic view of one reply: the extracted text and the shape of every message."""
    shape = [{"role": m.role, "contents": [c.type for c in m.contents]} for m in response.messages]
    return {"text": text, "text_chars": len(text), "messages": shape}  # full text: traced only when invalid


async def run_worker[T](
    worker: Agent,
    task: str,
    parse: Callable[[str, InvestigationState], tuple[T | None, list[str]]],
    output_format: str,
    state: InvestigationState,
    replies: list[dict[str, Any]],
) -> tuple[T | None, list[str]]:
    """Run a worker on one task; one correction message if its JSON is invalid (SPEC A4).

    Each final reply is appended to `replies` so that an invalid reply can be inspected.
    """
    response = await worker.run(task)
    first = final_text(response)
    replies.append(_reply_record(response, first))
    result, errors = parse(first, state)
    if result is not None:
        return result, []
    retry = [Message("user", [task]), Message("assistant", [first]), Message("user", [_correction(errors, state, output_format)])]
    response = await worker.run(retry)
    second = final_text(response)
    replies.append(_reply_record(response, second))
    result, second_errors = parse(second, state)
    return result, [f"first reply: {'; '.join(errors)}", *(f"after correction: {e}" for e in second_errors)]


def describe(error: BaseException) -> str:
    cause = f" (caused by {type(error.__cause__).__name__}: {error.__cause__})" if error.__cause__ else ""
    return f"{type(error).__name__}: {error}{cause}"


def stop_run(
    state: InvestigationState,
    trace: Trace,
    agent: str,
    reason: str,
    event: str,
    message: str | None = None,
    **fields: Any,
) -> None:
    """Record a stop reason (the first one wins) and trace it."""
    if state.stop_reason is not None and event == "budget_stop":
        return  # already stopping; nothing new to record
    if state.stop_reason is None:
        state.stop_reason = reason
    trace.write(event, agent=agent, stop_reason=state.stop_reason, message=message,
                counters=asdict(state.counters), **fields)


def record_stop(state: InvestigationState, trace: Trace, agent: str, error: Exception) -> None:
    """Map an exception that ended an agent run to a stop reason (SPEC §3.4, §3.6)."""
    if isinstance(error, RunStopped | PlatformUnavailable):
        return  # recorded where the stop began
    if isinstance(error, BudgetExceeded):
        stop_run(state, trace, agent, f"budget_{error.limit_name}", "budget_stop")
    elif isinstance(error, TimeoutError):  # asyncio.timeout around the whole run
        stop_run(state, trace, agent, RUN_TIMEOUT, "budget_stop")
    elif isinstance(error, ChatClientException) and isinstance(error.__cause__, APITimeoutError):
        stop_run(state, trace, agent, LLM_TIMEOUT, "budget_stop", describe(error))
    elif isinstance(error, ChatClientException):
        stop_run(state, trace, agent, MODEL_ERROR, "error", describe(error))
    else:
        stop_run(state, trace, agent, INTERNAL_ERROR, "error", describe(error))


def _one_line(text: str) -> str:
    return " ".join(text.split())


def evidence_summary(evidence_id: str, state: InvestigationState) -> str:
    """One line for the Analyst's evidence index, e.g. `E5: run_query: <purpose> (row_count 4)`."""
    evidence = state.evidence[evidence_id]
    detail = evidence.purpose or ", ".join(f"{k}={v}" for k, v in evidence.args.items()) or "no arguments"
    rows = f" (row_count {evidence.result['row_count']})" if "row_count" in evidence.result else ""
    return f"{evidence.id}: {evidence.tool}: {_one_line(detail)}{rows}"


def analyst_input(task: str, state: InvestigationState) -> str:
    """Task from the Lead plus a compact index of existing evidence (SPEC §3.3)."""
    index = "\n".join(f"- {evidence_summary(evidence_id, state)}" for evidence_id in state.evidence) or "none"
    return (
        f"Task from the Lead Investigator:\n{task}\n\n"
        "Evidence collected earlier in this investigation (ID: tool: purpose or arguments). "
        "You may cite these IDs; call the tool again to see their data.\n"
        f"{index}"
    )


def critic_input(claims: str, state: InvestigationState, max_queries: int) -> str:
    """Claims under review plus the evidence records they cite (SPEC §3.3)."""
    cited = list(dict.fromkeys(EVIDENCE_ID.findall(claims)))
    records = {}
    for evidence_id in cited:
        evidence = state.evidence.get(evidence_id)
        if evidence is not None:
            result = {k: v for k, v in evidence.result.items() if k not in ("ok", "evidence_id")}
            records[evidence_id] = {"tool": evidence.tool, "args": evidence.args, "purpose": evidence.purpose,
                                    "result": result}
    parts = [
        f"Claims to review:\n{claims}",
        "Evidence records cited in the claims (rows shown may be truncated; row_count is the full count):\n"
        + (json.dumps(records, ensure_ascii=False) if records else "none"),
    ]
    unknown = [evidence_id for evidence_id in cited if evidence_id not in state.evidence]
    if unknown:
        parts.append(f"Cited evidence IDs that do not exist: {', '.join(unknown)}")
    parts.append(f"You may call run_query at most {max_queries} times in this review.")
    return "\n\n".join(parts)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def suggested_delegations(settings: Settings) -> int:
    """Delegations that can each use their full tool allowance and still leave the run room for
    one review's queries. A planning estimate, not a limit; 0 when not even one delegation fits."""
    per_delegation = max(1, settings.analyst_max_tool_calls)  # config already requires >= 1
    room = settings.max_tool_calls - settings.critic_max_queries
    return max(0, min(settings.max_rounds, room // per_delegation))


def budget_plan(settings: Settings) -> str:
    """Planning advice for the Lead, or "" when the run cannot afford one full cycle."""
    if settings.max_llm_calls < MIN_CYCLE_LLM_CALLS:
        return ""
    count = suggested_delegations(settings)
    if count == 0:
        estimate = ("With the current budget, a delegation that uses its full tool allowance would leave "
                    "too little room for review, so keep delegations small.")
    else:
        estimate = (f"With the current budget, approximately {_count(count, 'delegation')} can leave room for "
                    "review; this is a planning estimate, not a limit.")
    return (
        "Plan your investigation within the shared budget. Reserve sufficient capacity for Critic review "
        f"and final submission. Prefer focused, sequential delegations. {estimate} Adapt this plan to the "
        "question, available evidence and remaining budget. Additional delegation is appropriate when "
        "necessary to resolve material issues raised by the Critic and the budget still allows it."
    )


def lead_input(question: str, settings: Settings) -> str:
    """Question plus the run's limits and, when the budget allows a full cycle, a budget plan."""
    limits = (
        f"Limits for this run: at most {_count(settings.max_rounds, 'delegation')}, "
        f"{_count(settings.max_llm_calls, 'model request')} shared across all agents, and "
        f"{_count(settings.max_tool_calls, 'counted data tool call')} in total. "
        "When a limit is reached the run stops and the harness writes a partial report. "
        f"Each Analyst delegation can use up to {_count(settings.analyst_max_tool_calls, 'counted data tool call')}. "
        f"Each Critic review can use up to {_count(settings.critic_max_queries, 'run_query call')}; its other "
        "data tool calls also count toward the total."
    )
    plan = budget_plan(settings)
    return f"Question: {question}\n\n{limits}" + (f"\n\n{plan}" if plan else "")


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


class LeadTools:
    """The Lead's three harness tools, bound to one run (SPEC §3.5). Tools never raise."""

    def __init__(
        self,
        settings: Settings,
        state: InvestigationState,
        budget: Budget,
        trace: Trace,
        analyst: Agent,
        critic: Agent,
    ) -> None:
        self._settings = settings
        self._state = state
        self._budget = budget
        self._trace = trace
        self._analyst = analyst
        self._critic = critic
        self.report: dict[str, Any] | None = None  # the accepted report

    def _stopping(self) -> dict[str, Any]:
        return _error(RUN_STOPPING, f"The run is stopping ({self._state.stop_reason}); the harness writes the report.")

    def _counters(self) -> dict[str, int]:
        return asdict(self._state.counters)

    async def _run_worker[T](
        self,
        agent: str,
        worker: Agent,
        task: str,
        parse: Callable[[str, InvestigationState], tuple[T | None, list[str]]],
        output_format: str,
    ) -> T | None:
        """Run a worker; any failure, or invalid JSON after one correction, stops the run."""
        replies: list[dict[str, Any]] = []
        try:
            result, errors = await run_worker(worker, task, parse, output_format, self._state, replies)
        except Exception as error:
            record_stop(self._state, self._trace, agent, error)
            return None
        if result is None:  # SPEC A4 and §0.1 rule 5: stop after one failed correction
            stop_run(self._state, self._trace, agent, MODEL_ERROR, "error", "; ".join(errors),
                     status="invalid_output", replies=replies)
        return result

    async def delegate(self, task: str) -> dict[str, Any]:
        if self._state.stop_reason is not None:
            return self._stopping()
        try:
            self._budget.check_round()
        except BudgetExceeded as exceeded:
            record_stop(self._state, self._trace, "lead", exceeded)
            return self._stopping()
        self._trace.write("delegate", agent="lead", tool="delegate_to_analyst", status="started",
                          args={"task": task}, counters=self._counters())
        result = await self._run_worker("analyst", self._analyst, analyst_input(task, self._state), parse_analyst_result,
                                         ANALYST_FORMAT)
        if result is None:
            self._trace.write("delegate", agent="lead", tool="delegate_to_analyst", status="stopped",
                              stop_reason=self._state.stop_reason, counters=self._counters())
            return self._stopping()
        self._state.analyst_results.append(result)
        details = {"findings": [asdict(f) for f in result.findings], "limitations": result.limitations}  # SPEC §4.2
        defaulted = {"defaulted_fields": result.defaulted_fields} if result.defaulted_fields else {}
        self._trace.write("delegate", agent="lead", tool="delegate_to_analyst", status="ok", **details, **defaulted,
                          counters=self._counters())
        return {"ok": True, **details}

    async def review(self, claims: str) -> dict[str, Any]:
        if self._state.stop_reason is not None:
            return self._stopping()
        try:
            self._budget.start_review()
        except BudgetExceeded as exceeded:
            record_stop(self._state, self._trace, "lead", exceeded)
            return self._stopping()
        self._trace.write("review", agent="lead", tool="request_review", status="started",
                          args={"claims": claims}, counters=self._counters())
        task = critic_input(claims, self._state, self._settings.critic_max_queries)
        verdict = await self._run_worker("critic", self._critic, task, parse_verdict, VERDICT_FORMAT)
        if verdict is None:
            self._trace.write("review", agent="lead", tool="request_review", status="stopped",
                              stop_reason=self._state.stop_reason, counters=self._counters())
            return self._stopping()
        self._state.add_verdict(verdict)
        details = asdict(verdict)  # verdict, issues, checked_evidence_ids (SPEC §4.3)
        self._trace.write("review", agent="lead", tool="request_review", status="ok", **details,
                          counters=self._counters())
        return {"ok": True, **details}

    async def submit(self, report_json: str) -> str:
        if self._state.stop_reason is not None:
            return f"rejected: the run is stopping ({self._state.stop_reason})."
        report, errors = parse_report(report_json)
        if report is not None:
            errors = gate_errors(report, self._state)
        if not errors:
            self.report = report
            self._state.stop_reason = REFUSED if report["status"] == "refused" else SUBMITTED
            self._trace.write("submit", agent="lead", tool="submit_report", status="accepted",
                              report_status=report["status"], stop_reason=self._state.stop_reason,
                              counters=self._counters())
            return "accepted"
        self._state.gate_rejections.append("; ".join(errors))
        last = len(self._state.gate_rejections) >= MAX_GATE_FAILURES
        if last:
            self._state.stop_reason = GATE_REJECTED
        self._trace.write("gate_rejected", agent="lead", tool="submit_report", status="rejected", errors=errors,
                          rejections=len(self._state.gate_rejections), stop_reason=self._state.stop_reason,
                          counters=self._counters())
        if last:
            return f"rejected: {'; '.join(errors)}. Second rejected report: the run stops with a partial report."
        return f"rejected: {'; '.join(errors)}. Fix the report and call submit_report again."

    def tools(self) -> list[FunctionTool]:
        @tool
        async def delegate_to_analyst(
            task: Annotated[str, Field(description="One focused task: metric definition, periods or groups, breakdown")],
        ) -> str:
            """Give the Data Analyst one task. It queries the data and returns JSON findings (claim, value,
            unit, evidence_ids) and limitations. Each call counts as one delegation round."""
            return json.dumps(await self.delegate(task), ensure_ascii=False)

        @tool
        async def request_review(
            claims: Annotated[str, Field(description="The claims to check, each with its number and evidence IDs, "
                                                     "plus the metric definitions used")],
        ) -> str:
            """Ask the Evidence Critic to check claims against the evidence they cite. Returns JSON with a
            verdict (accept, revise or reject), issues and the evidence IDs it checked."""
            return json.dumps(await self.review(claims), ensure_ascii=False)

        @tool
        async def submit_report(
            report_json: Annotated[str, Field(description="The final report: one JSON object as a string")],
        ) -> str:
            """Submit the final report. Returns "accepted" (the run ends) or the reasons it was rejected."""
            return await self.submit(report_json)

        return [delegate_to_analyst, request_review, submit_report]

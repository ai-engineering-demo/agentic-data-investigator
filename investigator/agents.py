"""Build the three agents and the Lead's harness tools (SPEC §3.4-3.5).

The Lead gets `delegate_to_analyst`, `request_review` and `submit_report`. The first two run a
worker agent inside a plain async function tool (docs/verified_facts.md A3.3), validate its
JSON with one correction retry (SPEC A4) and store the result in state; `submit_report`
applies the report gates (SPEC §3.6). The workers get the four data tools from `mcp_tools.py`.

Stopping: whatever ends the run (an accepted report, a budget limit, a lost platform, a model
error, an invalid worker reply) is recorded in `state.stop_reason`. The next model request of any agent then raises
`RunStopped` from the call-counting middleware, which ends `agent.run` without sending that
request (A4.7).
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from time import perf_counter
from typing import Annotated, Any

from agent_framework import Agent, AgentResponse, ChatContext, ChatMiddleware, ChatResponse, FunctionTool, Message, tool
from agent_framework.exceptions import ChatClientException
from agent_framework.openai import OpenAIChatClient
from openai import APITimeoutError
from pydantic import Field

from investigator.budget import Budget, BudgetExceeded
from investigator.config import PROJECT_ROOT, Settings
from investigator.context_limits import check_context
from investigator.llm import error_fields, is_transient, probe
from investigator.mcp_tools import PlatformUnavailable
from investigator.report import OBJECT_LISTS, TEXT, TEXT_LIST, _field_errors, _one_of, gate_errors, parse_report
from investigator.pair_counts import PAIR_SQL, mentions_pairs, pair_errors
from investigator.revenue import (
    duplicate_amount, monthly_sources, monthly_suggestions, revenue_errors, verified_monthly_findings,
)
from investigator.skills import load_skills
from investigator.state import AnalystResult, Finding, InvestigationState, Issue, Verdict
from investigator.trace import Trace

PROMPTS_DIR = PROJECT_ROOT / "prompts"

# Stop reasons (SPEC §3.1).
SUBMITTED = "submitted"
REFUSED = "refused"
MODEL_ERROR = "model_error"  # a model request failed at the provider (after recovery, SPEC §3.6)
INVALID_OUTPUT = "invalid_output"  # a reply the harness cannot use (SPEC §3.1, A4)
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
# Recovery of a worker reply whose JSON object lacks only its closing `}` (SPEC A4). The only
# wrappers removed after the object: this sequence of tool-call closing tags, as observed in run
# 20261215T104837Z (S3-r3), and a closing markdown fence that matches an opening one.
TOOL_CALL_CLOSING_TAGS = ("</parameter>", "</function>", "</tool_call>")
FENCE = "```"
RECOVERY_ACTION = "appended_outer_brace"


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


def _offered_tools(context: ChatContext) -> list[str]:
    """Names of the tools offered in one model request; [] in answer-only mode or a correction turn."""
    return [item.name for item in context.options.get("tools") or []]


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
        check_context(context)
        self._budget.check_llm_call()
        resends = 0
        while True:
            start = perf_counter()
            try:
                await call_next()
                if (isinstance(context.result, ChatResponse)
                        and context.result.finish_reason == "length"):
                    raise BudgetExceeded("reply_tokens")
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
            offered_tools=_offered_tools(context),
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
    instructions = _instructions(agent, trace)
    extra = (PROMPTS_DIR / "portfolio" / f"{agent}.txt").read_text(encoding="utf-8")
    instructions += "\n\n# Snapshot rules (take precedence over general guidance)\n" + extra
    if mentions_pairs(state.question):
        instructions += (f"\nFor explicitly requested whole-snapshot pair counts use: {PAIR_SQL}. "
                         "Report repeated_pairs (pairs) or pair_excess_rows (rows) with one SQL ID.")
    instructions += ("\nSales lines are keyed by sale_id alone. Repeated order/product combinations "
                     "do not establish duplicate sales. Verify null keys and count excess sale IDs "
                     "for the requested period independently.")
    if not re.search(r"\b(?:19|20)\d{2}\b", state.question):
        instructions += "\nNo year specified. Discover available years before choosing dates. Never guess a year."
    return Agent(
        client,
        instructions,
        name=agent,
        tools=tools,
        default_options={"store": False},  # Lehmus rejects previous_response_id (B2, B3)
        middleware=[CountLlmCalls(agent, client, state, budget, trace)],
    )


def final_text(response: AgentResponse) -> str:
    """Text of the last assistant message that has text, within the run's last model response (A2.4).

    The last response is the trailing run of assistant messages: an earlier response is followed
    by the `tool` message with its call results. A last response that only requested a tool
    (answer-only mode, SPEC §3.6) gives "", never the text written next to an earlier call.
    """
    for message in reversed(response.messages):
        if message.role != "assistant":
            break
        if message.text.strip():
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


def _opens_fence(prefix: str) -> bool:
    """Whether the text before the object ends with an opening markdown fence."""
    head = prefix.rstrip()
    return head.endswith(FENCE) or head.endswith(FENCE + "json")


def _strip_wrapper(text: str, start: int) -> tuple[str, str]:
    """Split the text from `start` into the body and what follows it: trailing whitespace plus at
    most one known closing wrapper. The wrapper is either the whole observed sequence of
    tool-call closing tags, or a closing markdown fence when an opening fence precedes the object."""
    end = len(text.rstrip())
    cut = end
    for tag in reversed(TOOL_CALL_CLOSING_TAGS):
        if not text[start:cut].endswith(tag):
            break
        cut = len(text[:cut - len(tag)].rstrip())
    else:
        return text[start:cut], text[cut:]
    if text[start:end].endswith(FENCE) and _opens_fence(text[:start]):
        cut = len(text[:end - len(FENCE)].rstrip())
        return text[start:cut], text[cut:]
    return text[start:end], text[end:]


def _open_brackets(body: str) -> list[str] | None:
    """Brackets still open at the end of `body`, which starts with `{`.

    None when the body is not a clean beginning of one object: a closing bracket that does not
    match, the outer object closed before the end, or the end inside a string or an escape.
    Characters outside strings are left to the JSON parser, which checks the repaired text.
    """
    stack: list[str] = []
    in_string = escaped = False
    for char in body:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "{[":
            stack.append(char)
        elif char in "}]":
            if not stack or stack.pop() != ("{" if char == "}" else "["):
                return None
            if not stack:
                return None  # the outer object is closed: its defect is not a missing brace
    return None if in_string else stack


def recover_outer_brace(text: str) -> tuple[str, dict[str, Any]] | None:
    """Add the one `}` missing at the end of a worker reply's JSON object (SPEC A4).

    Applies only when the object that starts at the first `{` does not parse, every nested object
    and array is closed, the last value is complete (the body ends with `"`, `]` or `}`), nothing
    but whitespace and one known closing wrapper follows it, and the text with one `}` added
    parses. Nothing else is changed. Returns the repaired JSON text and what was done, else None.
    Stage 9: replies of runs 20261215T104837Z (S3-r3) and 20261215T173632Z (S2-r3).
    """
    start = text.find("{")
    if start == -1:
        return None
    try:
        json.loads(text)
        return None  # the whole reply is JSON: nothing is missing
    except json.JSONDecodeError:
        pass
    try:
        json.JSONDecoder().raw_decode(text, start)
        return None  # the object parses
    except json.JSONDecodeError as error:
        original = error
    body, suffix = _strip_wrapper(text, start)
    if not body.endswith(('"', "]", "}")) or _open_brackets(body) != ["{"]:
        return None
    repaired = body + "}"
    try:
        json.loads(repaired)
    except json.JSONDecodeError:
        return None
    return repaired, {"action": RECOVERY_ACTION, "removed_suffix": suffix,
                      "json_error": original.msg, "error_position": original.pos}


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    duplicate = next((key for key in keys if keys.count(key) > 1), None)
    if duplicate is not None:
        raise ValueError(f"duplicate key '{duplicate}'")
    return dict(pairs)


def _json_object(text: str, recovered: bool = False) -> tuple[dict[str, Any] | None, list[str]]:
    """The reply's JSON object. A recovered reply is plain JSON and may not repeat a key."""
    try:
        data = json.loads(text, object_pairs_hook=_unique_keys) if recovered else extract_json_object(text)
    except json.JSONDecodeError as error:
        return None, [f"invalid JSON ({error}) near {_near(error.doc, error.pos)}"]
    except ValueError as error:  # duplicate key in a recovered reply
        return None, [str(error)]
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


def parse_analyst_result(
    text: str, state: InvestigationState, recovered: bool = False
) -> tuple[AnalystResult | None, list[str]]:
    """Parse the Analyst's final JSON (SPEC §4.2); the result is None when there are errors.

    Besides the shape, every finding must cite at least one evidence ID that exists in state.
    An omitted `limitations` key is read as [] and recorded in `defaulted_fields`; a
    `limitations` value of the wrong type is still an error. A `recovered` reply (its missing
    outer `}` was added) gets no default: every key must be there, and no key may repeat.
    """
    data, errors = _json_object(text, recovered)
    if data is None:
        return None, errors
    defaulted = []
    if "limitations" not in data and not recovered:  # the model sometimes drops this key (stage 9 runs 20261214T204659Z, 20261214T230104Z)
        data = {**data, "limitations": []}
        defaulted.append("limitations")
    errors = [f"{name}: unknown field" for name in data if name not in ANALYST_FIELDS]
    errors += _field_errors(data, {"limitations": TEXT_LIST}, "")
    errors += _object_list_errors(data, "findings", ANALYST_FIELDS["findings"], state, need_evidence=True)
    if errors:
        return None, errors
    findings = [Finding(**finding) for finding in data["findings"]]
    return AnalystResult(findings=findings, limitations=data["limitations"], defaulted_fields=defaulted), []


def parse_verdict(text: str, state: InvestigationState, recovered: bool = False) -> tuple[Verdict | None, list[str]]:
    """Parse the Critic's final JSON (SPEC §4.3); every cited evidence ID must exist in state.

    A `recovered` reply (its missing outer `}` was added) may not repeat a key.
    """
    data, errors = _json_object(text, recovered)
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


def _correction(errors: list[str], output_format: str) -> str:
    guidance = ""
    if output_format == ANALYST_FORMAT:
        guidance = "Return only decisive findings with IDs. Keep limitations to brief phrases. "
    return (
        f"Your final message was not valid: {'; '.join(errors)}. {guidance}"
        f"Do not call tools. Reply again with only this JSON object, every key included, no other text: {output_format}"
    )


def _reply_record(response: AgentResponse, text: str) -> dict[str, Any]:
    """Diagnostic view of one reply: the extracted text and the shape of every message."""
    shape = [{"role": m.role, "contents": [c.type for c in m.contents]} for m in response.messages]
    return {"text": text, "text_chars": len(text), "messages": shape}  # full text: traced only when invalid


type Parser[T] = Callable[[str, InvestigationState, bool], tuple[T | None, list[str]]]


@dataclass
class WorkerOutcome[T]:
    """A worker's validated result, or the errors that made its replies unusable."""

    result: T | None
    errors: list[str] = field(default_factory=list)
    recovery: dict[str, Any] | None = None  # the accepted reply needed its outer `}` added (SPEC A4)
    corrected: bool = False  # the accepted reply answered the correction message

    def trace_fields(self) -> dict[str, Any]:
        """Trace-only markers of how the result was obtained; the Lead never sees them."""
        return {**({"recovery": self.recovery} if self.recovery else {}), **({"corrected": True} if self.corrected else {})}


def check_reply[T](
    text: str, parse: Parser[T], state: InvestigationState, record: dict[str, Any]
) -> tuple[T | None, list[str], dict[str, Any] | None]:
    """Validate one final reply; when it is invalid, try the outer-brace recovery once (SPEC A4).

    Returns the result, the errors of the reply as written, and the recovery when the result
    needed it. A recovery that was tried is also added to the reply's trace `record`.
    """
    result, errors = parse(text, state, False)
    if result is not None:
        return result, [], None
    repaired = recover_outer_brace(text)
    if repaired is None:
        return None, errors, None
    fixed, recovery = repaired
    result, recovery_errors = parse(fixed, state, True)
    record["recovery"] = {**recovery, "accepted": result is not None,
                          **({} if result is not None else {"errors": recovery_errors})}
    return (result, [], recovery) if result is not None else (None, errors, None)


async def run_worker[T](
    worker: Agent,
    task: str,
    parse: Parser[T],
    output_format: str,
    state: InvestigationState,
    replies: list[dict[str, Any]],
    tools: list[FunctionTool],
) -> WorkerOutcome[T]:
    """Run a worker on one task (SPEC A4): validate its final reply, recovering a missing outer `}`
    once; if the reply is still invalid, send one correction message and do the same with the
    answer. No other model request is made.

    The task runs with `tools`; the framework copies them into a new live list for this run, which
    the data tools empty in answer-only mode (SPEC §3.6). The correction runs without tools, so no
    tool call can be executed in it (docs/verified_facts.md A4.13).
    Each final reply is appended to `replies` so that an invalid reply can be inspected.
    """
    response = await worker.run(task, tools=tools)
    first = final_text(response)
    replies.append(_reply_record(response, first))
    result, errors, recovery = check_reply(first, parse, state, replies[-1])
    if result is not None:
        return WorkerOutcome(result, recovery=_recovery_record(worker, "first", recovery))
    # Keep completed tool exchanges. Replay the final reply as text only, without any unexecuted call.
    history = list(response.messages)
    while history and history[-1].role == "assistant":
        history.pop()
    # The syntax error can hide a second issue exposed by the existing brace recovery.
    recovery_errors = replies[-1].get("recovery", {}).get("errors", [])
    feedback = errors.copy()
    if recovery_errors:
        feedback.append("After adding the missing closing brace: " + "; ".join(recovery_errors))
    retry = [Message("user", [task]), *history, Message("assistant", [first]),
             Message("user", [_correction(feedback, output_format)])]
    response = await worker.run(retry)  # answer-only: no tools offered or executed
    second = final_text(response)
    replies.append(_reply_record(response, second))
    result, second_errors, recovery = check_reply(second, parse, state, replies[-1])
    if result is not None:
        return WorkerOutcome(result, recovery=_recovery_record(worker, "correction", recovery), corrected=True)
    return WorkerOutcome(None, [f"first reply: {'; '.join(errors)}", *(f"after correction: {e}" for e in second_errors)])


def _recovery_record(worker: Agent, reply: str, recovery: dict[str, Any] | None) -> dict[str, Any] | None:
    """Trace record of an accepted recovery: worker, reply ("first" or "correction"), what was done."""
    return None if recovery is None else {"worker": worker.name, "reply": reply, **recovery}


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
    if not state.evidence:
        return (f"Task from the Lead Investigator:\n{task}\n\n"
                "No evidence has been collected. Call list_tables now, then read the relevant schemas. "
                "Do not infer missing data from an empty evidence list.")
    index = "\n".join(f"- {evidence_summary(evidence_id, state)}" for evidence_id in state.evidence)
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


def _asks_for_attribution(question: str) -> bool:
    """Route English attribution requests to a metadata-only first delegation."""
    return bool(re.search(
        r"\b(?:which|what)\b[^?.!]*\b(?:cause[ds]?|drove|drives?|led to|responsible for|contributed to)\b",
        question, re.IGNORECASE,
    ))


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
    if _asks_for_attribution(question):
        plan = ("First delegation is schema-only. If discovery confirms a required link is absent, "
                "submit inconclusive with schema citations immediately. Otherwise delegate analysis separately.")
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
        worker_tools: dict[str, list[FunctionTool]],
    ) -> None:
        self._settings = settings
        self._state = state
        self._budget = budget
        self._trace = trace
        self._analyst = analyst
        self._critic = critic
        self._worker_tools = worker_tools  # data tools per worker, given to each worker run
        self.report: dict[str, Any] | None = None  # the accepted report

    def _stopping(self) -> dict[str, Any]:
        return _error(RUN_STOPPING, f"The run is stopping ({self._state.stop_reason}); the harness writes the report.")

    def _counters(self) -> dict[str, int]:
        return asdict(self._state.counters)

    def _schema_only(self) -> bool:
        """Attribution needs a positive, schema-cited link before data access."""
        state = self._state
        if not _asks_for_attribution(state.question):
            return False
        return not any(
            finding.value == 1 and state.evidence[key].tool == "get_table_schema"
            for result in state.analyst_results for finding in result.findings
            for key in finding.evidence_ids
        )

    async def _run_worker[T](
        self, agent: str, worker: Agent, task: str, parse: Parser[T], output_format: str
    ) -> WorkerOutcome[T] | None:
        """Run a worker; any failure, or a reply still invalid after recovery and one correction,
        stops the run (None)."""
        tools = self._worker_tools[agent]
        if agent == "analyst" and self._schema_only():
            tools = [item for item in tools if item.name in {"list_tables", "get_table_schema"}]
            task += ("\nSchema only. Check all tables. Return findings ONLY for an existing link to the "
                     "requested dimension, naming its columns, citing schema IDs and setting value to 1 for present. "
                     "Otherwise return empty findings and explain missing or incomplete links with IDs "
                     "in limitations. A failed lookup cannot establish absence.")
        replies: list[dict[str, Any]] = []
        try:
            outcome = await run_worker(worker, task, parse, output_format, self._state, replies,
                                       tools)
        except Exception as error:
            record_stop(self._state, self._trace, agent, error)
            return None
        if outcome.result is None:  # SPEC A4 and §0.1 rule 5: this investigation ends with invalid_output
            stop_run(self._state, self._trace, agent, INVALID_OUTPUT, "error", "; ".join(outcome.errors),
                     status="invalid_output", replies=replies)
            return None
        return outcome

    async def delegate(self, task: str) -> dict[str, Any]:
        if self._state.stop_reason is not None:
            return self._stopping()
        try:
            self._budget.check_round()
        except BudgetExceeded as exceeded:
            record_stop(self._state, self._trace, "lead", exceeded)
            return self._stopping()
        self._state.verified_draft.clear()
        self._trace.write("delegate", agent="lead", tool="delegate_to_analyst", status="started",
                          args={"task": task}, counters=self._counters())
        outcome = await self._run_worker("analyst", self._analyst, analyst_input(task, self._state),
                                          parse_analyst_result, ANALYST_FORMAT)
        if outcome is None or outcome.result is None:
            self._trace.write("delegate", agent="lead", tool="delegate_to_analyst", status="stopped",
                              stop_reason=self._state.stop_reason, counters=self._counters())
            return self._stopping()
        result = outcome.result
        self._state.analyst_results.append(result)
        details: dict[str, Any] = {"findings": [asdict(f) for f in result.findings], "limitations": result.limitations}  # SPEC §4.2
        defaulted = {"defaulted_fields": result.defaulted_fields} if result.defaulted_fields else {}
        self._trace.write("delegate", agent="lead", tool="delegate_to_analyst", status="ok", **details, **defaulted,
                          **outcome.trace_fields(), counters=self._counters())
        # Keep raw Analyst findings in state and trace, outside the Lead's usable claims.
        usable = [item for item in details["findings"] if not duplicate_amount(item)]
        withheld = len(details["findings"]) - len(usable)
        if withheld:
            details["findings"] = usable
            details["withheld_duplicate_amounts"] = withheld
            details["limitations"] = [*result.limitations, (
                "Duplicate amounts withheld. Review excess rows and coverage independently. "
                "Explain the effect in data_quality. Do not substitute monthly totals. "
                "If an exact impact amount is required, submit partial unless verified."
            )]
        details["delegations_remaining"] = self._settings.max_rounds - self._state.counters.rounds
        sources = monthly_sources(self._state)
        if sources:
            details["monthly_sql"] = sources
        return {"ok": True, **details}  # recovery markers stay in the trace

    async def review(self, claims: str) -> dict[str, Any]:
        if self._state.stop_reason is not None:
            return self._stopping()
        if (_asks_for_attribution(self._state.question)
                and self._state.analyst_results
                and all(e.tool in {"list_tables", "get_table_schema"} for e in self._state.evidence.values())):
            # Discovery alone has no analysis to review. Never infer absence from a failed lookup.
            self._trace.write("review", agent="lead", tool="request_review", status="skipped",
                              reason="schema_only", counters=self._counters())
            return _error("SCHEMA_ONLY", "No analysis to review. If the schemas confirm a missing link, "
                          "submit inconclusive now with schema citations. Otherwise delegate the remaining "
                          "discovery or analysis to the Analyst.")
        try:
            self._budget.start_review()
        except BudgetExceeded as exceeded:
            record_stop(self._state, self._trace, "lead", exceeded)
            return self._stopping()
        self._state.verified_draft.clear()
        self._trace.write("review", agent="lead", tool="request_review", status="started",
                          args={"claims": claims}, counters=self._counters())
        task = critic_input(claims, self._state, self._settings.critic_max_queries)
        outcome = await self._run_worker("critic", self._critic, task, parse_verdict, VERDICT_FORMAT)
        if outcome is None or outcome.result is None:
            self._trace.write("review", agent="lead", tool="request_review", status="stopped",
                              stop_reason=self._state.stop_reason, counters=self._counters())
            return self._stopping()
        verdict = outcome.result
        self._state.add_verdict(verdict)
        suggestions = monthly_suggestions(self._state, set(EVIDENCE_ID.findall(claims)))
        details = asdict(verdict)  # verdict, issues, checked_evidence_ids (SPEC §4.3)
        self._trace.write("review", agent="lead", tool="request_review", status="ok", **details,
                          **outcome.trace_fields(), counters=self._counters())
        if suggestions:
            self._state.verified_draft.update((item.claim, item) for item in suggestions)
            details["monthly_findings"] = [asdict(item) for item in suggestions]
        sources = monthly_sources(self._state)
        if sources:
            details["monthly_sql"] = sources
        return {"ok": True, **details}  # recovery markers stay in the trace

    async def submit(self, report_json: str) -> str:
        if self._state.stop_reason is not None:
            return f"rejected: the run is stopping ({self._state.stop_reason})."
        defaulted: list[str] = []
        report, errors = parse_report(report_json, defaulted_fields=defaulted, monthly=self._state.verified_draft)
        if report is not None:
            errors = gate_errors(report, self._state)
            unverified = revenue_errors(report, self._state)
            unverified.extend(pair_errors(report, self._state))
            if report["status"] == "complete":
                if errors or unverified:
                    # Each saved finding must independently pass even when another citation fails.
                    for item in verified_monthly_findings(report, self._state):
                        self._state.verified_draft.setdefault(item.claim, item)
                errors.extend(unverified)
                if not self._state.data_version or not report["findings"]:
                    errors.append("Complete reports require versioned data and findings.")
            else:
                report["limitations"].extend(unverified)
        if not errors:
            self.report = report
            self._state.stop_reason = REFUSED if report["status"] == "refused" else SUBMITTED
            self._trace.write("submit", agent="lead", tool="submit_report", status="accepted",
                              report_status=report["status"], stop_reason=self._state.stop_reason,
                              counters=self._counters(), defaulted_fields=defaulted)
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
        guidance = ""
        if self._state.verified_draft:
            guidance = (f"Use exact claim strings in findings, selected from {list(self._state.verified_draft)}. "
                        "If a required scope is missing, request another review for that scope or submit partial; "
                        "do not substitute breakdown rows for missing totals. ")
        elif any("INVALID_CLAIM_FORMAT" in error for error in errors):
            guidance += ("Use one monthly_findings item per required total when available. "
                        "Remove redundant summaries. If a required result is unverified, submit partial. ")
        return f"rejected: {'; '.join(errors)}. {guidance}Fix the report and call submit_report again."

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

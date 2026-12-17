"""Stage 2 spike: verify assumptions A1-A5 and A7 (SPEC §3.0) on Lehmus and mock-data-mcp.

Usage (from the project root):
    .venv/bin/python scripts/spike_lehmus.py [MODEL_ID ...] [--checks 1,2,3] [--max-llm-calls N]

Runs the selected checks (default: all) for LEHMUS_MODEL and then for each extra MODEL_ID.
Every model request is counted by chat middleware and capped by --max-llm-calls (default 40).
SPEC §0.1 rule 5: the first failed check stops that model's checks; nothing is retried.
Agents use store=False because Lehmus rejects previous_response_id (verified_facts.md B2, B3).
"""

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from agent_framework import Agent, ChatContext, ChatMiddleware, Message, tool  # noqa: E402
from agent_framework.openai import OpenAIChatClient  # noqa: E402
from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402
from openai import AsyncOpenAI  # noqa: E402

from investigator.config import Settings, get_settings  # noqa: E402

DEFAULT_MAX_LLM_CALLS = 40
MAX_ITERATIONS = 5  # tool-loop cap per run; worst case is MAX_ITERATIONS + 1 model calls (A4.5)


class SpikeBudgetExceeded(RuntimeError):
    """Raised before a model request that would exceed the spike's call cap."""


class CheckFailed(RuntimeError):
    """A check ran but its result does not meet the pass condition."""


@dataclass
class Ledger:
    """Counts model requests across all checks and models."""

    max_total: int
    total: int = 0
    model_calls: int = 0
    check_calls: list[dict[str, Any]] = field(default_factory=list)
    model_latencies: list[float] = field(default_factory=list)

    def before_call(self, agent: str) -> None:
        if self.total >= self.max_total:
            raise SpikeBudgetExceeded(f"spike LLM call cap {self.max_total} reached before a call by {agent}")
        self.total += 1
        self.model_calls += 1

    def after_call(self, agent: str, latency_s: float, usage: Any, streamed: bool) -> None:
        self.check_calls.append(
            {"agent": agent, "latency_s": round(latency_s, 2), "streamed": streamed, "usage": _usage(usage)}
        )
        if not streamed:
            self.model_latencies.append(latency_s)


class CountCalls(ChatMiddleware):
    """Agent-level chat middleware: one invocation per model request (A4.1)."""

    def __init__(self, ledger: Ledger, agent: str) -> None:
        self.ledger = ledger
        self.agent = agent

    async def process(self, context: ChatContext, call_next: Callable[[], Awaitable[None]]) -> None:
        self.ledger.before_call(self.agent)
        start = time.perf_counter()
        await call_next()
        # For streamed calls the result is a stream; latency then covers only the start.
        usage = getattr(context.result, "usage_details", None)
        self.ledger.after_call(self.agent, time.perf_counter() - start, usage, context.stream)


@dataclass
class Spike:
    settings: Settings
    model: str
    client: OpenAIChatClient
    ledger: Ledger

    def agent(self, name: str, instructions: str, tools: list[Any] | None = None) -> Agent:
        return Agent(
            self.client,
            instructions,
            name=name,
            tools=tools,
            default_options={"store": False},  # full history per request, no previous_response_id (A1.9)
            middleware=[CountCalls(self.ledger, name)],
        )


def _usage(usage: Any) -> dict[str, Any] | None:
    if not usage:
        return None
    return {k: v for k, v in dict(usage).items() if v is not None}


def _tool_calls(messages: list[Message]) -> list[dict[str, Any]]:
    """Function calls exactly as the model sent them, plus the results sent back."""
    calls = []
    for message in messages:
        for content in message.contents:
            if content.type == "function_call":
                calls.append({"call": content.name, "raw_arguments": content.arguments})
            elif content.type == "function_result":
                calls.append({"result": _short(content.result)})
    return calls


def _short(value: Any, limit: int = 300) -> str:
    text = value if isinstance(value, str) else repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


def _args(raw: Any) -> dict[str, Any]:
    return json.loads(raw) if isinstance(raw, str) else dict(raw or {})


def _describe_error(exc: BaseException) -> str:
    """Exception type and message, its cause chain and any HTTP details (A1.11, A5.8)."""
    parts = []
    current: BaseException | None = exc
    while current is not None:
        line = f"{type(current).__module__}.{type(current).__qualname__}: {current}"
        status = getattr(current, "status_code", None)
        if status is not None:
            line += f" [status_code={status}, body={_short(getattr(current, 'body', None), 500)}]"
        parts.append(line)
        if isinstance(current, BaseExceptionGroup):
            parts.extend(f"  sub-exception: {_describe_error(sub)}" for sub in current.exceptions)
        current = current.__cause__
    return "\n    caused by: ".join(parts)


def _report(name: str, result: dict[str, Any], seconds: float, ledger: Ledger) -> None:
    usage_total: dict[str, int] = {}
    for call in ledger.check_calls:
        for key, value in (call["usage"] or {}).items():
            if isinstance(value, int):
                usage_total[key] = usage_total.get(key, 0) + value
    print(f"  PASS {name}  ({seconds:.2f} s, {len(ledger.check_calls)} LLM calls)")
    for key, value in result.items():
        print(f"    {key}: {_short(value, 800)}")
    for call in ledger.check_calls:
        print(f"    llm_call: {call}")
    print(f"    usage (sum of non-streamed calls): {usage_total or 'not returned'}")


# ---------------------------------------------------------------------------- checks


async def check_plain(spike: Spike) -> dict[str, Any]:
    """1. Plain request through OpenAIChatClient (A1)."""
    instructions = "Answer in one short sentence."
    response = await spike.agent("plain", instructions).run("What is the capital of Finland?")
    if not response.text.strip():
        raise CheckFailed("empty text")
    return {
        "text": response.text,
        "instructions_chars": len(instructions),
        "agent_usage_details": _usage(response.usage_details),
    }


async def check_add_tool(spike: Spike) -> dict[str, Any]:
    """2. One typed function tool; the model must call it and use the result (A2)."""
    invocations: list[dict[str, int]] = []

    @tool
    def add(a: int, b: int) -> int:
        """Add two integers and return the sum."""
        invocations.append({"a": a, "b": b})
        return a + b

    agent = spike.agent("add", "Use the add tool for every addition. Do not compute sums yourself.", [add])
    response = await agent.run("What is 1234 + 5678? Use the tool, then state the sum.")
    calls = _tool_calls(response.messages)
    raw = [_args(c["raw_arguments"]) for c in calls if "call" in c]
    if not invocations:
        raise CheckFailed(f"add was not called; text={response.text!r}")
    typed = all(type(r.get("a")) is int and type(r.get("b")) is int for r in raw)
    if not typed:
        raise CheckFailed(f"argument types not int: {raw}")
    if "6912" not in response.text.replace(",", ""):
        raise CheckFailed(f"result 6912 not in answer: {response.text!r}")
    return {"text": response.text, "tool_calls": calls, "raw_argument_types_int": typed}


async def check_multi_step(spike: Spike) -> dict[str, Any]:
    """3. Three dependent tool calls in sequence: get_value -> get_value -> multiply (A2)."""
    values = {"pointer": "unit_price_b", "unit_price_b": 3.75}
    order: list[tuple[int, str, dict[str, Any]]] = []

    @tool
    def get_value(key: str) -> str:
        """Return the stored value for a key, or 'unknown key'."""
        order.append((spike.ledger.model_calls, "get_value", {"key": key}))
        return str(values.get(key, "unknown key"))

    @tool
    def multiply(a: float, b: float) -> float:
        """Multiply two numbers and return the product."""
        order.append((spike.ledger.model_calls, "multiply", {"a": a, "b": b}))
        return a * b

    agent = spike.agent(
        "multi_step",
        "You use tools for every lookup and every calculation. Never guess values.",
        [get_value, multiply],
    )
    task = (
        "Call get_value with key 'pointer'. Its result is the name of another key. "
        "Call get_value with that key to read a number. Then use multiply to multiply that number by 6.2. "
        "Report the final product."
    )
    response = await agent.run(task)
    names = [name for _, name, _ in order]
    if names != ["get_value", "get_value", "multiply"]:
        raise CheckFailed(f"expected get_value, get_value, multiply; got {order}; text={response.text!r}")
    if "23.25" not in response.text:
        raise CheckFailed(f"product 23.25 not in answer: {response.text!r}")
    return {
        "text": response.text,
        "invocations (model_call_index, tool, parsed_args)": order,
        "sequential (each call from a different model turn)": len({i for i, _, _ in order}) == 3,
        "tool_calls": _tool_calls(response.messages),
    }


INNER_INSTRUCTIONS = "You hold the reference code ZQ-4471-MAPLE. When asked for the reference code, reply with it."
OUTER_INSTRUCTIONS = (
    "You do not know the reference code. Ask the inner agent for it with your tool, "
    "then reply exactly: 'The code is <code>'."
)


async def check_agent_as_tool(spike: Spike) -> dict[str, Any]:
    """4. Outer agent calls an inner agent: native as_tool() (streaming) and a plain async tool (A3)."""
    results: dict[str, Any] = {}
    failures: list[str] = []

    inner = spike.agent("inner_native", INNER_INSTRUCTIONS)
    native_tool = inner.as_tool(name="ask_inner", description="Ask the inner agent; pass your question as task.")
    results["native"] = await _run_outer(spike, "outer_native", native_tool, failures)

    inner_plain = spike.agent("inner_plain", INNER_INSTRUCTIONS)

    @tool
    async def ask_inner(task: str) -> str:
        """Ask the inner agent a question and return its answer."""
        return (await inner_plain.run(task)).text

    results["plain_function"] = await _run_outer(spike, "outer_plain", ask_inner, failures)
    if failures:
        raise CheckFailed("; ".join(failures) + f" | results={results}")
    return results


async def _run_outer(spike: Spike, name: str, inner_tool: Any, failures: list[str]) -> dict[str, Any]:
    start = time.perf_counter()
    first_call = len(spike.ledger.check_calls)
    try:
        response = await spike.agent(name, OUTER_INSTRUCTIONS, [inner_tool]).run("What is the reference code?")
    except Exception as exc:  # report both variants even if the first fails
        failures.append(f"{name} raised")
        return {"error": _describe_error(exc), "seconds": round(time.perf_counter() - start, 2)}
    calls = _tool_calls(response.messages)
    # The code is known only to the inner agent, so it must come back as a tool result.
    inner_answered = any("ZQ-4471-MAPLE" in c.get("result", "") for c in calls)
    if not (inner_answered and "ZQ-4471-MAPLE" in response.text):
        failures.append(f"{name}: inner answer not returned as tool result or not used in the final text")
    agents = [c["agent"] for c in spike.ledger.check_calls[first_call:]]
    return {
        "text": response.text,
        "tool_calls": calls,
        "llm_calls_by_agent": {a: agents.count(a) for a in dict.fromkeys(agents)},
        "seconds": round(time.perf_counter() - start, 2),
        "agent_usage_details (outer only)": _usage(response.usage_details),
    }


JSON_INSTRUCTIONS = (
    "You review claims. Reply with only a JSON object, no other text, of the form "
    '{"verdict": "accept|revise|reject", "issues": [{"claim": "...", "problem": "..."}]}.'
)


def _parse_verdict(text: str) -> dict[str, Any]:
    data = json.loads(text.strip())
    if not isinstance(data, dict) or data.get("verdict") not in {"accept", "revise", "reject"}:
        raise ValueError("verdict must be one of accept, revise, reject")
    if not isinstance(data.get("issues"), list):
        raise ValueError("issues must be a list")
    return data


async def check_json(spike: Spike) -> dict[str, Any]:
    """5. Strict JSON reply; one correction message on a parse error (A4)."""
    agent = spike.agent("json", JSON_INSTRUCTIONS)
    question = "Claim: 'Revenue grew by 10% from 200 to 230.' Check the arithmetic."
    first = await agent.run(question)
    try:
        return {"first_try": "valid", "text": first.text, "parsed": _parse_verdict(first.text)}
    except ValueError as exc:  # json.JSONDecodeError is a ValueError
        error = str(exc)
    correction = f"Your reply was not valid: {error}. Reply again with only the JSON object."
    second = await agent.run(
        [Message("user", [question]), Message("assistant", [first.text]), Message("user", [correction])]
    )
    try:
        parsed = _parse_verdict(second.text)
    except ValueError as exc:
        raise CheckFailed(f"invalid after one correction: {exc}; first={first.text!r}; second={second.text!r}")
    return {"first_try": f"invalid ({error})", "first_text": first.text, "text": second.text, "parsed": parsed}


async def check_mcp(spike: Spike) -> dict[str, Any]:
    """6. MCP session in the same event loop: direct call, then an agent with a wrapper tool (A5)."""
    mcp_start = time.perf_counter()
    async with streamable_http_client(spike.settings.mcp_url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = [t.name for t in (await session.list_tools()).tools]
            direct = await session.call_tool("execute_readonly_query", {"sql": "SELECT COUNT(*) FROM sales"})
            mcp_seconds = round(time.perf_counter() - mcp_start, 2)
            if direct.is_error or not direct.structured_content:
                raise CheckFailed(f"direct MCP call failed: is_error={direct.is_error}, content={direct.content}")
            count = direct.structured_content["rows"][0][0]
            sql_seen: list[str] = []

            @tool
            async def run_query(sql: str) -> str:
                """Run one read-only SQL query on the data platform and return the result as JSON."""
                sql_seen.append(sql)
                result = await session.call_tool("execute_readonly_query", {"sql": sql})
                if result.is_error:
                    return json.dumps({"ok": False, "error": _short(result.content)})
                return json.dumps(result.structured_content)

            agent = spike.agent("mcp", "Answer questions about the database by querying it with run_query.", [run_query])
            response = await agent.run("How many rows are in sales?")
    if not sql_seen:
        raise CheckFailed(f"agent did not call run_query; text={response.text!r}")
    if str(count) not in response.text.replace(",", ""):
        raise CheckFailed(f"direct count {count} not in answer: {response.text!r}; sql={sql_seen}")
    return {
        "mcp_tools": tools,
        "direct_structured_content": direct.structured_content,
        "direct_mcp_seconds (connect+init+list+call)": mcp_seconds,
        "agent_sql": sql_seen,
        "text": response.text,
    }


async def check_context(spike: Spike) -> dict[str, Any]:
    """7. Prompt sizes used in this spike and the context limit, if the server publishes one (A7)."""
    sizes = {
        "inner": len(INNER_INSTRUCTIONS),
        "outer": len(OUTER_INSTRUCTIONS),
        "json": len(JSON_INSTRUCTIONS),
    }
    entry: Any = "not listed"
    try:
        models = await spike.client.client.models.list()  # GET /v1/models: not an LLM call
        for model in models.data:
            if model.id == spike.model:
                entry = model.model_dump()
    except Exception as exc:
        entry = f"GET /models failed: {_describe_error(exc)}"
    context_keys = [k for k in entry if "len" in k or "context" in k or "token" in k] if isinstance(entry, dict) else []
    return {
        "instructions_chars": sizes,
        "largest_instructions_chars": max(sizes.values()),
        "models_endpoint_entry": entry,
        "context_limit_fields": {k: entry[k] for k in context_keys} or "none published",
    }


CHECKS: list[tuple[str, Callable[[Spike], Awaitable[dict[str, Any]]]]] = [
    ("1 plain request (A1)", check_plain),
    ("2 add tool (A2)", check_add_tool),
    ("3 multi-step tools (A2)", check_multi_step),
    ("4 agent as tool (A3)", check_agent_as_tool),
    ("5 JSON output (A4)", check_json),
    ("6 MCP in event loop (A5)", check_mcp),
    ("7 prompt size / context (A7)", check_context),
]


def build_client(settings: Settings, model: str) -> OpenAIChatClient:
    """Responses client with explicit timeout and no hidden SDK retries (A1.5, A1.7)."""
    async_client = AsyncOpenAI(
        api_key=settings.lehmus_api_key,
        base_url=settings.lehmus_base_url,
        timeout=settings.llm_timeout_s,
        max_retries=0,
    )
    return OpenAIChatClient(
        model=model,
        async_client=async_client,
        function_invocation_configuration={"max_iterations": MAX_ITERATIONS},
    )


async def run_model(settings: Settings, model: str, ledger: Ledger, selected: set[int]) -> bool:
    print(f"\n=== model {model} (LLM calls so far {ledger.total}/{ledger.max_total}) ===")
    ledger.model_calls = 0
    ledger.model_latencies = []
    spike = Spike(settings, model, build_client(settings, model), ledger)
    ok = True
    for number, (name, check) in enumerate(CHECKS, start=1):
        if number not in selected:
            continue
        ledger.check_calls = []
        start = time.perf_counter()
        try:
            result = await check(spike)
        except Exception as exc:
            seconds = time.perf_counter() - start
            print(f"  FAIL {name}  ({seconds:.2f} s, {len(ledger.check_calls)} LLM calls in this check)")
            print(f"    error: {_describe_error(exc)}")
            for call in ledger.check_calls:
                print(f"    llm_call: {call}")
            print(f"  STOP {model} (SPEC 0.1 rule 5). LLM calls used: {ledger.total} total, {ledger.model_calls} for {model}")
            if isinstance(exc, SpikeBudgetExceeded):
                raise
            ok = False
            break
        _report(name, result, time.perf_counter() - start, ledger)
    lat = ledger.model_latencies
    mean = sum(lat) / len(lat) if lat else 0.0
    print(
        f"  model {model}: {'selected checks passed' if ok else 'FAILED'}, {ledger.model_calls} LLM calls, "
        f"mean non-streamed latency {mean:.2f} s, max {max(lat, default=0):.2f} s, 25 x mean = {25 * mean:.0f} s"
    )
    return ok


async def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 2 spike on Lehmus + MCP")
    parser.add_argument("models", nargs="*", help="extra model ids to test after LEHMUS_MODEL")
    parser.add_argument("--checks", default="1,2,3,4,5,6,7", help="comma-separated check numbers (default: all)")
    parser.add_argument("--max-llm-calls", type=int, default=DEFAULT_MAX_LLM_CALLS, help="cap for this script run")
    parser.add_argument("--skip-default", action="store_true", help="do not test LEHMUS_MODEL, only the given ids")
    args = parser.parse_args()
    settings = get_settings()
    models = ([] if args.skip_default else [settings.lehmus_model]) + args.models
    selected = {int(n) for n in args.checks.split(",")}
    ledger = Ledger(max_total=args.max_llm_calls)
    print(f"base URL host: {urlsplit(settings.lehmus_base_url).netloc}; MCP_URL: {settings.mcp_url}")
    print(
        "versions: "
        + ", ".join(f"{p}={version(p)}" for p in ("agent-framework-core", "agent-framework-openai", "openai", "mcp"))
    )
    print(f"LLM timeout {settings.llm_timeout_s} s, max_retries 0, max_iterations {MAX_ITERATIONS}")
    print(f"checks {sorted(selected)}, store=False, LLM call cap {ledger.max_total}")
    results = {}
    try:
        for model in models:
            results[model] = await run_model(settings, model, ledger, selected)
    except SpikeBudgetExceeded:
        print("STOP: spike LLM call cap reached")
        return 1
    finally:
        print(f"\nTotal LLM calls: {ledger.total}/{ledger.max_total}; results: {results}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

"""MCP client session and the four worker data tools (SPEC §3.4-3.5).

One Streamable HTTP session is opened per run (`open_mcp_tools`). `McpTools.call` is the
single path for every data tool call: it serves a repeat of an earlier successful call
from stored evidence, otherwise checks budgets, calls mock-data-mcp over MCP, validates the
response, truncates rows to `MAX_ROWS_TO_MODEL` and assigns an evidence ID on success. It
writes one trace event per call. `McpTools.tools_for(agent)` binds the calling agent
to the four function tools the worker model sees.

Answer-only mode (SPEC §3.6): when a worker reaches its cap or repeatedly requests the
same cached evidence, the wrapper removes every data tool from that worker run's live list
(`FunctionInvocationContext.tools`). The next model request offers no tools, and the framework
cannot execute a tool call from then on (docs/verified_facts.md A4.11). Calls already requested
in the same model response are refused here with `ANSWER_ONLY`, without MCP or budget.

Tools never raise: the framework turns an ordinary tool exception into a tool error for
the model instead of stopping the run (docs/verified_facts.md A2.7). A condition that
must stop the run (`max_tool_calls`, `run_timeout_s`, lost platform) is therefore
returned as a structured error and recorded in `state.stop_reason` for the orchestrator.
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import asdict
from time import perf_counter
from typing import Annotated, Any

from agent_framework import FunctionInvocationContext, FunctionTool, tool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from pydantic import Field

from investigator.budget import Budget, BudgetExceeded
from investigator.config import Settings
from investigator.revenue import missing_monthly_columns
from investigator.state import Evidence, InvestigationState
from investigator.trace import Trace

WORKER_AGENTS = ("analyst", "critic")
PLATFORM_UNAVAILABLE = "platform_unavailable"  # stop reason (SPEC §3.1)

# Local wrapper error codes (SPEC §3.5). Service codes such as NOT_READ_ONLY pass through.
MCP_TOOL_ERROR = "MCP_TOOL_ERROR"
INVALID_MCP_RESPONSE = "INVALID_MCP_RESPONSE"
LIMIT_REACHED = "LIMIT_REACHED"
ANSWER_ONLY = "ANSWER_ONLY"  # a call after the worker's tools were removed (answer-only mode)
# Sent with LIMIT_REACHED and ANSWER_ONLY: the next reply has no tools (SPEC §3.6). Stage 9 runs show
# replies that repeated a tool call as text or added up rows by hand at this point.
ANSWER_NOW = (
    "Your tools are now removed. Reply with only your final JSON object in the required format. "
    "Do not request a tool. Do not add up rows or derive new totals by hand; report only numbers "
    "returned by successful tool results, and name every result you could not compute in your "
    "limitations or issues."
)
BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
PLATFORM_ERROR = "PLATFORM_UNAVAILABLE"
CANCELLED = "CANCELLED"  # trace status only: the call was interrupted and the run is stopping

PER_WORKER_LIMITS = frozenset({"analyst_max_tool_calls", "critic_max_queries", "critic_reserve"})
MAX_CONSECUTIVE_REUSES = 3
MAX_ERROR_CHARS = 300

# Our tool name -> mock-data-mcp MCP tool name. Only run_query is renamed; `purpose` stays local.
MCP_TOOL_NAMES = {
    "list_tables": "list_tables",
    "get_table_schema": "get_table_schema",
    "get_table_sample": "get_table_sample",
    "run_query": "execute_readonly_query",
}


class PlatformUnavailable(Exception):
    """The MCP session could not be opened; the run stops with `platform_unavailable`."""


def _call_key(tool_name: str, args: dict[str, Any]) -> str:
    """Identity of a data tool call: tool and arguments, without `purpose` (SPEC §3.6)."""
    return json.dumps([tool_name, args], sort_keys=True)


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": _clean(message)}}


def _clean(text: str) -> str:
    """One line, bounded length: error text is shown to a model and written to the trace."""
    text = " ".join(text.split())
    return text if len(text) <= MAX_ERROR_CHARS else text[: MAX_ERROR_CHARS - 3] + "..."


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _all_dicts_with_text(items: Any, keys: tuple[str, ...]) -> bool:
    return isinstance(items, list) and all(
        isinstance(item, dict) and all(_is_text(item.get(key)) for key in keys) for item in items
    )


def _tables_view(content: dict[str, Any], max_rows: int) -> dict[str, Any] | None:
    tables = content.get("tables")
    if not _all_dicts_with_text(tables, ("name", "description")):
        return None
    return {"tables": [{"name": t["name"], "description": t["description"]} for t in tables]}


def _schema_view(content: dict[str, Any], max_rows: int) -> dict[str, Any] | None:
    columns = content.get("columns")
    if not (
        _is_text(content.get("table"))
        and _is_text(content.get("description"))
        and _all_dicts_with_text(columns, ("name", "type", "description"))
        and _is_count(content.get("row_count"))
    ):
        return None
    return {
        "table": content["table"],
        "description": content["description"],
        "columns": [{"name": c["name"], "type": c["type"], "description": c["description"]} for c in columns],
        "row_count": content["row_count"],
    }


def _rows_view(content: dict[str, Any], max_rows: int) -> dict[str, Any] | None:
    """Sample/query result. `row_count` is what MCP returned, before our row cap (SPEC §3.5)."""
    columns, rows, truncated = content.get("columns"), content.get("rows"), content.get("truncated")
    if not (
        isinstance(columns, list)
        and all(_is_text(c) for c in columns)
        and isinstance(rows, list)
        and all(isinstance(row, list) and len(row) == len(columns) for row in rows)
        and isinstance(truncated, bool)
    ):
        return None
    return {
        "columns": columns,
        "rows": rows[:max_rows],
        "row_count": len(rows),
        "truncated": truncated or len(rows) > max_rows,
    }


VIEWS: dict[str, Callable[[dict[str, Any], int], dict[str, Any] | None]] = {
    "list_tables": _tables_view,
    "get_table_schema": _schema_view,
    "get_table_sample": _rows_view,
    "run_query": _rows_view,
}


def _text_of(result: CallToolResult) -> str:
    return " ".join(getattr(item, "text", "") for item in result.content) or "MCP tool reported an error"


def worker_view(tool_name: str, result: CallToolResult, max_rows: int) -> dict[str, Any]:
    """Map one MCP result to the worker format, without an evidence ID (SPEC §3.5 rules 2-4)."""
    if result.is_error:
        return _error(MCP_TOOL_ERROR, _text_of(result))
    content = result.structured_content
    if not isinstance(content, dict) or not isinstance(content.get("ok"), bool):
        return _error(INVALID_MCP_RESPONSE, f"{tool_name}: missing or malformed structured content")
    if content["ok"] is False:
        error = content.get("error")
        if not (isinstance(error, dict) and _is_text(error.get("code")) and _is_text(error.get("message"))):
            return _error(INVALID_MCP_RESPONSE, f"{tool_name}: malformed error response")
        return _error(error["code"], error["message"])
    view = VIEWS[tool_name](content, max_rows)
    if view is None:
        return _error(INVALID_MCP_RESPONSE, f"{tool_name}: success response is missing required fields")
    return {"ok": True, **view}


class McpTools:
    """The four data tools over one open MCP session, bound to one run's state."""

    def __init__(
        self, session: ClientSession, settings: Settings, state: InvestigationState, budget: Budget, trace: Trace
    ) -> None:
        self._session = session
        self._settings = settings
        self._state = state
        self._budget = budget
        self._trace = trace
        self._evidence_by_call: dict[str, str] = {}  # successful call key -> its evidence ID
        self._last_tools: list[Any] | None = None
        self._last_reused_id: str | None = None
        self._consecutive_reuses = 0

    async def call(
        self,
        agent: str,
        tool_name: str,
        args: dict[str, Any],
        purpose: str | None = None,
        live_tools: list[Any] | None = None,
    ) -> dict[str, Any]:
        """Run one data tool call for `agent` and return the worker result; never raises.

        `live_tools` is the worker run's live tool list (None outside an agent run). An empty
        list means the worker is in answer-only mode.
        """
        logged_args = dict(args) if purpose is None else {**args, "purpose": purpose}
        if self._state.stop_reason is not None:
            response = _error(BUDGET_EXCEEDED, f"The run is stopping ({self._state.stop_reason}); no more tool calls.")
            return self._traced(agent, tool_name, logged_args, response, latency_ms=None)
        if live_tools is not None and not live_tools:  # answer-only: a later call of the same model response
            response = _error(ANSWER_ONLY, f"Tools are disabled for this task. {ANSWER_NOW}")
            return self._traced(agent, tool_name, logged_args, response, latency_ms=None)
        existing = self._evidence_by_call.get(_call_key(tool_name, args))
        # Each delegation or review gets a fresh live list (docs/verified_facts.md A4.11).
        if live_tools is not self._last_tools or existing != self._last_reused_id:
            self._consecutive_reuses = 0
        self._last_tools = live_tools
        self._last_reused_id = existing
        if existing is not None:  # SPEC §3.6: no MCP call, no budget or cap count
            self._consecutive_reuses += 1
            prior = self._state.evidence[existing]
            response = {**prior.result, "reused": True}
            self._traced(agent, tool_name, logged_args, response, latency_ms=None)
            if live_tools and self._consecutive_reuses >= MAX_CONSECUTIVE_REUSES:
                self._answer_only(agent, tool_name, "consecutive_reuses", live_tools)
            if agent == "critic" and tool_name == "run_query" and prior.agent != "critic":
                return {**response, "note": "Identical to earlier SQL (reused, not counted). Run a differently structured query to verify independently."}
            return response
        try:
            self._budget.check_tool_call(agent, tool_name)
        except BudgetExceeded as exceeded:
            response = self._refused(agent, tool_name, logged_args, exceeded.limit_name)
            if exceeded.limit_name in PER_WORKER_LIMITS and live_tools:
                self._answer_only(agent, tool_name, exceeded.limit_name, live_tools)
            return response

        # A hung server must not outlive the run: wait at most the remaining run time. The SDK's
        # read_timeout_seconds is not enough: its clock starts only after the request is handed
        # to the transport, which can itself block (docs/verified_facts.md A5.7).
        remaining_s = max(self._settings.run_timeout_s - self._budget.elapsed_s(), 0.001)
        start = perf_counter()
        try:
            async with asyncio.timeout(remaining_s):
                result = await self._session.call_tool(MCP_TOOL_NAMES[tool_name], args)
        except Exception as error:  # timeout or a failed request; the session state is unknown
            latency_ms = round((perf_counter() - start) * 1000, 1)
            if self._budget.elapsed_s() >= self._settings.run_timeout_s:
                return self._refused(agent, tool_name, logged_args, "run_timeout_s", latency_ms)
            self._stop(PLATFORM_UNAVAILABLE)
            self._trace.write("error", agent=agent, tool=tool_name, status=PLATFORM_ERROR,
                              stop_reason=PLATFORM_UNAVAILABLE, message=_clean(_describe(error)))
            response = _error(PLATFORM_ERROR, "The data platform is unavailable; the run is stopping.")
            return self._traced(agent, tool_name, logged_args, response, latency_ms)
        except BaseException:
            # Cancelled, e.g. because the transport's task group failed when the connection was
            # lost (docs/verified_facts.md A5.8). Record the call; open_mcp_tools sets the stop reason.
            latency_ms = round((perf_counter() - start) * 1000, 1)
            self._traced(agent, tool_name, logged_args, _error(CANCELLED, "The tool call was cancelled."), latency_ms)
            raise
        latency_ms = round((perf_counter() - start) * 1000, 1)

        content = result.structured_content
        if not result.is_error and isinstance(content, dict) and content.get("ok") is True:
            if not self._matches_snapshot(content):
                self._stop("data_version_mismatch")
                response = _error("DATA_VERSION_MISMATCH", "Missing or inconsistent snapshot version. Stopping.")
                self._trace.write("error", agent=agent, tool=tool_name, stop_reason=self._state.stop_reason,
                                  message=response["error"]["message"])
                return self._traced(agent, tool_name, logged_args, response, latency_ms)

        response = worker_view(tool_name, result, self._settings.max_rows_to_model)
        if response["ok"]:
            self._state.data_version = content["data_version"]
            response.update(data_version=self._state.data_version)
            response = self._with_evidence_id(agent, tool_name, args, purpose, response)
            traced = self._traced(agent, tool_name, logged_args, response, latency_ms)
            if tool_name == "run_query":
                missing = missing_monthly_columns(response["columns"])
                if missing:
                    return {
                        **traced,
                        "note": (
                            f"Cannot verify monthly net revenue: missing {', '.join(missing)}. "
                            "If verifying this metric, use the next available query to return one row "
                            "per sale_month and category with currency and a single numeric net_revenue column."
                        ),
                    }
            return traced
        return self._traced(agent, tool_name, logged_args, response, latency_ms)

    def _matches_snapshot(self, content: dict[str, Any]) -> bool:
        version = content.get("data_version")
        return (
            isinstance(version, str)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", version) is not None
            and self._state.data_version in (None, version)
        )

    def _with_evidence_id(
        self, agent: str, tool_name: str, args: dict[str, Any], purpose: str | None, view: dict[str, Any]
    ) -> dict[str, Any]:
        """Store a new Evidence for a successful call sent to MCP (SPEC §3.5 rule 4)."""
        evidence_id = f"E{len(self._state.evidence) + 1}"
        result = {"ok": True, "evidence_id": evidence_id, **{k: v for k, v in view.items() if k != "ok"}}
        self._state.evidence[evidence_id] = Evidence(
            id=evidence_id, agent=agent, tool=tool_name, args=dict(args), result=result, purpose=purpose
        )
        self._evidence_by_call[_call_key(tool_name, args)] = evidence_id
        return result

    def _refused(
        self, agent: str, tool_name: str, logged_args: dict[str, Any], limit_name: str, latency_ms: float | None = None
    ) -> dict[str, Any]:
        """Structured error for a limit; a run budget also records the stop reason."""
        if limit_name in PER_WORKER_LIMITS:
            if limit_name == "critic_reserve":
                reason = "The remaining data calls are reserved for the Critic review."
            else:
                reason = f"{limit_name}={getattr(self._settings, limit_name)} reached; no more calls of this kind."
            response = _error(LIMIT_REACHED, f"{reason} {ANSWER_NOW}")
            return self._traced(agent, tool_name, logged_args, response, latency_ms)
        stop_reason = f"budget_{limit_name}"
        self._stop(stop_reason)
        self._trace.write("budget_stop", agent=agent, tool=tool_name, stop_reason=stop_reason,
                          counters=asdict(self._state.counters))
        response = _error(BUDGET_EXCEEDED, f"Run budget {limit_name} reached; the run is stopping.")
        return self._traced(agent, tool_name, logged_args, response, latency_ms)

    def _answer_only(self, agent: str, tool_name: str, limit_name: str, live_tools: list[Any]) -> None:
        """Remove every tool from the worker run's live list, in place (docs/verified_facts.md A4.11)."""
        removed = [item.name for item in live_tools]
        live_tools.clear()
        self._trace.write("answer_only", agent=agent, tool=tool_name, limit=limit_name, removed_tools=removed,
                          counters=asdict(self._state.counters))

    def _stop(self, stop_reason: str) -> None:
        if self._state.stop_reason is None:
            self._state.stop_reason = stop_reason

    def _traced(
        self, agent: str, tool_name: str, logged_args: dict[str, Any], response: dict[str, Any], latency_ms: float | None
    ) -> dict[str, Any]:
        ok = response["ok"]
        self._trace.write(
            "tool_call",
            agent=agent,
            tool=tool_name,
            args=logged_args,
            status="ok" if ok else response["error"]["code"],
            evidence_id=response.get("evidence_id"),
            reused=response.get("reused", False),
            row_count=response.get("row_count"),
            truncated=response.get("truncated"),
            latency_ms=latency_ms,
            counters=asdict(self._state.counters),
        )
        return response

    def tools_for(self, agent: str) -> list[FunctionTool]:
        """The four function tools for one worker; each call is traced and capped as `agent`."""
        if agent not in WORKER_AGENTS:
            raise ValueError(f"Data tools are only for {', '.join(WORKER_AGENTS)}, not {agent!r}")

        # `ctx` is injected by the framework and is not part of the tool schema (docs/verified_facts.md A2.8).
        @tool
        async def list_tables(ctx: FunctionInvocationContext) -> str:
            """List the tables you can query, with a description of each. Call this first."""
            return json.dumps(await self.call(agent, "list_tables", {}, live_tools=ctx.tools))

        @tool
        async def get_table_schema(
            table: Annotated[str, Field(description="Table name from list_tables")],
            ctx: FunctionInvocationContext,
        ) -> str:
            """Describe one table: its columns (name, type, meaning) and total row count."""
            return json.dumps(await self.call(agent, "get_table_schema", {"table": table}, live_tools=ctx.tools))

        @tool
        async def get_table_sample(
            table: Annotated[str, Field(description="Table name from list_tables")],
            ctx: FunctionInvocationContext,
            limit: Annotated[int, Field(description="Number of rows to return (small positive integer)")] = 5,
        ) -> str:
            """Return the first rows of one table to see real values."""
            return json.dumps(await self.call(agent, "get_table_sample", {"table": table, "limit": limit},
                                              live_tools=ctx.tools))

        @tool
        async def run_query(
            sql: Annotated[str, Field(description="One read-only SQL query (SELECT or WITH ... SELECT)")],
            purpose: Annotated[str, Field(description="What this query tests, in one sentence")],
            ctx: FunctionInvocationContext,
        ) -> str:
            """Run one read-only SQL query. Rows shown to you are capped; row_count is the full count
            returned and truncated=true means rows were cut, so aggregate in SQL.
            For monthly net revenue include sale_month, category, currency and net_revenue.
            Select 'EUR' AS currency and, only for totals across all categories, 'ALL' AS category.
            For category breakdowns select the actual category."""
            return json.dumps(await self.call(agent, "run_query", {"sql": sql}, purpose=purpose,
                                              live_tools=ctx.tools))

        return [list_tables, get_table_schema, get_table_sample, run_query]


@asynccontextmanager
async def open_mcp_tools(
    settings: Settings, state: InvestigationState, budget: Budget, trace: Trace
) -> AsyncIterator[McpTools]:
    """Open the run's MCP session; raise `PlatformUnavailable` if it fails (SPEC §3.5 rule 1).

    Connection refused surfaces as an `ExceptionGroup` (docs/verified_facts.md A5.8),
    possibly only when the transport closes, so every failure before the session is
    ready is mapped to `PlatformUnavailable`. A connection lost mid-run makes the
    transport's task group fail: it cancels the caller's body (including a pending
    tool call) and raises an `ExceptionGroup` on exit, also mapped to
    `PlatformUnavailable`. Evidence already in `state` is kept. An exception raised by
    the caller's body would come out wrapped in nested `ExceptionGroup`s, so it is held
    until the session is closed and re-raised as is.
    """
    ready = False
    body_done = False  # the caller's body returned or raised, i.e. was not cancelled
    body_error: Exception | None = None
    try:
        async with AsyncExitStack() as stack:
            read, write = await stack.enter_async_context(streamable_http_client(settings.mcp_url))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            ready = True
            try:
                yield McpTools(session, settings, state, budget, trace)
            except Exception as error:
                body_error = error
            body_done = True
    except Exception as error:
        if body_done:
            raise
        reason = "MCP connection lost during the run" if ready else f"Cannot open MCP session at {settings.mcp_url}"
        message = _clean(f"{reason}: {_describe(error)}")
        if state.stop_reason is None:
            state.stop_reason = PLATFORM_UNAVAILABLE
        trace.write("error", status=PLATFORM_ERROR, stop_reason=PLATFORM_UNAVAILABLE, message=message)
        raise PlatformUnavailable(message) from error
    if body_error is not None:
        raise body_error


def _describe(error: BaseException) -> str:
    """Name the first leaf exception, e.g. `ConnectError: All connection attempts failed`."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return f"{type(error).__name__}: {error}"

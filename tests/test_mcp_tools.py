"""Integration tests for investigator/mcp_tools.py against the running mock-data-mcp (SPEC stage 4).

Run with `pytest -m integration`; mock-data-mcp must be up at MCP_URL (`docker compose up -d`).
Every test opens its own MCP session and writes its trace to `<tmp_path>/trace.jsonl`.
"""

import asyncio
import dataclasses
import json
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from investigator.budget import Budget
from investigator.config import Settings, get_settings
from investigator.mcp_tools import (
    BUDGET_EXCEEDED,
    CANCELLED,
    LIMIT_REACHED,
    PLATFORM_UNAVAILABLE,
    McpTools,
    PlatformUnavailable,
    open_mcp_tools,
)
from investigator.state import InvestigationState
from investigator.trace import Trace

pytestmark = pytest.mark.integration

CLOSED_PORT_URL = "http://127.0.0.1:1/mcp"


def _settings(**overrides: Any) -> Settings:
    return dataclasses.replace(get_settings(), **overrides)


async def _run_async(
    tmp_path: Path, scenario: Callable[[McpTools], Awaitable[Any]], **overrides: Any
) -> tuple[Any, InvestigationState]:
    settings = _settings(**overrides)
    state = InvestigationState(question="stage 4 integration test")
    budget = Budget(settings, state.counters)
    trace = Trace(tmp_path / "trace.jsonl", tmp_path.name, settings.lehmus_api_key)
    async with open_mcp_tools(settings, state, budget, trace) as tools:
        return await scenario(tools), state


def _run(
    tmp_path: Path, scenario: Callable[[McpTools], Awaitable[Any]], **overrides: Any
) -> tuple[Any, InvestigationState]:
    return asyncio.run(_run_async(tmp_path, scenario, **overrides))


def _trace_events(tmp_path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]


def test_list_tables(tmp_path: Path) -> None:
    result, state = _run(tmp_path, lambda tools: tools.call("analyst", "list_tables", {}))
    assert result["ok"] is True
    assert result["evidence_id"] == "E1"
    assert {table["name"] for table in result["tables"]} == {"products", "sales"}
    assert all(table["description"] for table in result["tables"])
    assert state.evidence["E1"].tool == "list_tables"
    events = _trace_events(tmp_path)
    assert [(e["event"], e["tool"], e["status"], e["evidence_id"]) for e in events] == [
        ("tool_call", "list_tables", "ok", "E1")
    ]


def test_schema(tmp_path: Path) -> None:
    result, _ = _run(tmp_path, lambda tools: tools.call("analyst", "get_table_schema", {"table": "sales"}))
    assert result["ok"] is True and result["evidence_id"] == "E1"
    assert result["table"] == "sales"
    assert result["description"]
    assert "sale_id" in [column["name"] for column in result["columns"]]
    assert all({"name", "type", "description"} <= column.keys() for column in result["columns"])
    assert isinstance(result["row_count"], int) and result["row_count"] > 0


def test_query_returns_evidence_id(tmp_path: Path) -> None:
    sql = "SELECT COUNT(*) AS n FROM sales"
    result, state = _run(tmp_path, lambda tools: tools.call("analyst", "run_query", {"sql": sql}, purpose="count rows"))
    assert result["ok"] is True and result["evidence_id"] == "E1"
    assert result["columns"] == ["n"] and result["row_count"] == 1 and result["truncated"] is False
    evidence = state.evidence["E1"]
    assert (evidence.agent, evidence.tool, evidence.args, evidence.purpose) == ("analyst", "run_query", {"sql": sql}, "count rows")
    assert evidence.result == result
    event = _trace_events(tmp_path)[0]
    assert event["args"] == {"sql": sql, "purpose": "count rows"}
    assert event["counters"]["tool_calls"] == 1


def test_repeated_identical_query_reuses_evidence_id(tmp_path: Path) -> None:
    sql = "SELECT COUNT(*) AS n FROM products"

    async def scenario(tools: McpTools) -> list[dict[str, Any]]:
        first = await tools.call("analyst", "run_query", {"sql": sql}, purpose="first")
        second = await tools.call("critic", "run_query", {"sql": sql}, purpose="second")
        return [first, second]

    (first, second), state = _run(tmp_path, scenario)
    assert first["evidence_id"] == second["evidence_id"] == "E1"
    assert second["reused"] is True and second["rows"] == first["rows"]
    assert list(state.evidence) == ["E1"]
    assert state.counters.tool_calls == 1  # the repeat is served from stored evidence (SPEC §3.6)
    events = _trace_events(tmp_path)
    assert [e["reused"] for e in events] == [False, True]
    assert events[0]["latency_ms"] is not None and events[1]["latency_ms"] is None  # the repeat was not sent


def test_large_query_is_truncated_with_row_count_preserved(tmp_path: Path) -> None:
    async def scenario(tools: McpTools) -> tuple[dict[str, Any], dict[str, Any]]:
        count = await tools.call("analyst", "run_query", {"sql": "SELECT COUNT(*) FROM sales"}, purpose="count")
        rows = await tools.call("analyst", "run_query", {"sql": "SELECT * FROM sales"}, purpose="all rows")
        return count, rows

    (count, rows), state = _run(tmp_path, scenario, max_rows_to_model=50)
    total = count["rows"][0][0]
    assert total > 50  # precondition: the table is larger than the model row cap
    assert len(rows["rows"]) == 50
    assert rows["row_count"] == total
    assert rows["truncated"] is True
    assert state.evidence[rows["evidence_id"]].result["row_count"] == total


def test_write_query_returns_error_without_evidence_id(tmp_path: Path) -> None:
    result, state = _run(
        tmp_path, lambda tools: tools.call("analyst", "run_query", {"sql": "DELETE FROM sales"}, purpose="write")
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "NOT_READ_ONLY"
    assert result["error"]["message"]
    assert "evidence_id" not in result
    assert state.evidence == {}
    assert state.stop_reason is None
    event = _trace_events(tmp_path)[0]
    assert (event["status"], event["evidence_id"]) == ("NOT_READ_ONLY", None)


def test_critic_query_cap(tmp_path: Path) -> None:
    cap = 2

    async def scenario(tools: McpTools) -> list[dict[str, Any]]:
        return [
            await tools.call("critic", "run_query", {"sql": f"SELECT {n} AS n"}, purpose=f"check {n}")
            for n in range(cap + 1)
        ]

    results, state = _run(tmp_path, scenario, critic_max_queries=cap)
    assert all(result["ok"] for result in results[:cap])
    over = results[cap]
    assert over["ok"] is False and over["error"]["code"] == LIMIT_REACHED
    assert "critic_max_queries" in over["error"]["message"]
    assert "evidence_id" not in over
    assert state.counters.tool_calls == cap  # the refused call never reached MCP
    assert state.stop_reason is None  # a per-worker cap does not stop the run


def test_analyst_tool_call_cap(tmp_path: Path) -> None:
    cap = 3

    async def scenario(tools: McpTools) -> list[dict[str, Any]]:
        # Distinct queries: an identical repeat would be served from stored evidence (SPEC §3.6).
        return [await tools.call("analyst", "run_query", {"sql": f"SELECT {i} AS n"}, purpose="cap")
                for i in range(cap + 1)]

    results, state = _run(tmp_path, scenario, analyst_max_tool_calls=cap)
    assert all(result["ok"] for result in results[:cap])
    over = results[cap]
    assert over["ok"] is False and over["error"]["code"] == LIMIT_REACHED
    assert "analyst_max_tool_calls" in over["error"]["message"]
    assert _trace_events(tmp_path)[cap]["latency_ms"] is None  # blocked before MCP
    assert state.counters.tool_calls == cap
    assert state.stop_reason is None


class TcpProxy:
    """Local TCP proxy in front of mock-data-mcp, used to cut or stall the connection mid-run."""

    def __init__(self, upstream_url: str) -> None:
        parts = urlsplit(upstream_url)
        self._upstream = (parts.hostname, parts.port)
        self._path = parts.path
        self._writers: list[asyncio.StreamWriter] = []
        self.stalled = False  # True: drop client bytes, so requests never get an answer

    async def start(self) -> str:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        port = self._server.sockets[0].getsockname()[1]
        return f"http://127.0.0.1:{port}{self._path}"

    async def _handle(self, client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter) -> None:
        upstream_reader, upstream_writer = await asyncio.open_connection(*self._upstream)
        self._writers += [client_writer, upstream_writer]
        await asyncio.gather(
            self._pipe(client_reader, upstream_writer, from_client=True),
            self._pipe(upstream_reader, client_writer, from_client=False),
            return_exceptions=True,
        )

    async def _pipe(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, from_client: bool) -> None:
        while data := await reader.read(65536):
            if from_client and self.stalled:
                continue
            writer.write(data)
            await writer.drain()
        writer.close()

    def cut(self) -> None:
        """Stop accepting and abort every open connection."""
        self._server.close()
        for writer in self._writers:
            writer.transport.abort()


def test_connection_lost_mid_run_gives_platform_unavailable(tmp_path: Path) -> None:
    proxy = TcpProxy(get_settings().mcp_url)
    settings = _settings()
    state = InvestigationState(question="stage 4 integration test")
    trace = Trace(tmp_path / "trace.jsonl", tmp_path.name, settings.lehmus_api_key)

    async def main() -> None:
        url = await proxy.start()
        async with open_mcp_tools(dataclasses.replace(settings, mcp_url=url), state, Budget(settings, state.counters), trace) as tools:
            first = await tools.call("analyst", "run_query", {"sql": "SELECT 1 AS n"}, purpose="before the cut")
            assert first["evidence_id"] == "E1"
            proxy.cut()
            await tools.call("analyst", "run_query", {"sql": "SELECT 2 AS n"}, purpose="after the cut")
            raise AssertionError("the body must be cancelled when the connection is lost")

    with pytest.raises(PlatformUnavailable, match="MCP connection lost during the run"):
        asyncio.run(main())
    assert state.stop_reason == PLATFORM_UNAVAILABLE
    assert list(state.evidence) == ["E1"]  # earlier evidence is kept
    events = [(e["event"], e.get("status"), e.get("evidence_id")) for e in _trace_events(tmp_path)]
    assert events == [
        ("tool_call", "ok", "E1"),
        ("tool_call", CANCELLED, None),
        ("error", "PLATFORM_UNAVAILABLE", None),
    ]


def test_stalled_server_stops_at_run_timeout(tmp_path: Path) -> None:
    proxy = TcpProxy(get_settings().mcp_url)
    run_timeout_s = 2.0

    async def scenario(tools: McpTools) -> tuple[dict[str, Any], dict[str, Any], float]:
        proxy.stalled = True
        start = time.monotonic()
        stalled = await tools.call("analyst", "run_query", {"sql": "SELECT 1 AS n"}, purpose="stalled")
        waited_s = time.monotonic() - start
        proxy.stalled = False  # let the session close cleanly
        after = await tools.call("analyst", "list_tables", {})
        return stalled, after, waited_s

    async def main() -> tuple[tuple[dict[str, Any], dict[str, Any], float], InvestigationState]:
        url = await proxy.start()
        return await _run_async(tmp_path, scenario, mcp_url=url, run_timeout_s=run_timeout_s)

    (stalled, after, waited_s), state = asyncio.run(main())
    assert stalled["ok"] is False and stalled["error"]["code"] == BUDGET_EXCEEDED
    assert "run_timeout_s" in stalled["error"]["message"]
    # Bounded by the remaining run time plus the SDK's shielded 5 s courtesy-cancel write
    # (mcp/shared/jsonrpc_dispatcher.py `_ABANDON_WRITE_TIMEOUT`).
    assert waited_s < run_timeout_s + 5 + 1
    assert state.stop_reason == "budget_run_timeout_s"
    assert after["ok"] is False and state.counters.tool_calls == 1  # no MCP call after the stop
    assert [e["event"] for e in _trace_events(tmp_path)] == ["budget_stop", "tool_call", "tool_call"]


def test_closed_port_gives_platform_unavailable(tmp_path: Path) -> None:
    async def scenario(tools: McpTools) -> None:
        raise AssertionError("the session must not open")

    with pytest.raises(PlatformUnavailable, match="ConnectError"):
        _run(tmp_path, scenario, mcp_url=CLOSED_PORT_URL)
    events = _trace_events(tmp_path)
    assert [(e["event"], e["status"], e["stop_reason"]) for e in events] == [
        ("error", "PLATFORM_UNAVAILABLE", PLATFORM_UNAVAILABLE)
    ]

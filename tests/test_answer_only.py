"""Offline tests of the worker answer-only mode (SPEC §3.6, stage 9 phase 2).

The real orchestrator and Agent Framework tool loop run against scripted model replies
(tests/fake_llm.py) and a fake MCP session; no model or network is used.
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from mcp.types import CallToolResult

from investigator.budget import Budget
from investigator.config import Settings
from investigator.mcp_tools import McpTools
from investigator.state import InvestigationState
from investigator.trace import Trace
from tests.fake_llm import call, calls, say
from tests.test_orchestrator import (
    LEAD_TOOLS,
    FakeSession,
    analyst_answer,
    delegate,
    of_type,
    one_cycle,
    query,
    review,
    run_case,
    submit,
    verdict,
)
from tests.test_worker_output import ANALYST, TAGS, cut

DATA_TOOLS = ["list_tables", "get_table_schema", "get_table_sample", "run_query"]


class Session(FakeSession):
    """FakeSession that also lists one table."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        if name == "list_tables":
            tables = {"data_version": "batch-example", "ok": True, "tables": [{"name": "t", "description": "test table"}]}
            return CallToolResult(content=[], structured_content=tables, is_error=False)
        return await super().call_tool(name, arguments)


@asynccontextmanager
async def tools_with_tables(
    settings: Settings, state: InvestigationState, budget: Budget, trace: Trace
) -> AsyncIterator[McpTools]:
    yield McpTools(Session(), settings, state, budget, trace)  # type: ignore[arg-type]


def offered(events: list[dict[str, Any]], agent: str) -> list[list[str]]:
    return [e["offered_tools"] for e in of_type(events, "llm_call") if e["agent"] == agent]


def tool_calls(events: list[dict[str, Any]], agent: str) -> list[tuple[str, str]]:
    return [(e["tool"], e["status"]) for e in of_type(events, "tool_call") if e["agent"] == agent]


def test_cap_removes_the_tools_for_the_rest_of_the_worker_run(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), query("SELECT 2 AS n"), analyst_answer("E1")]
    result, fake, events, _ = run_case(tmp_path, scripts, ANALYST_MAX_TOOL_CALLS="1")
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert tool_calls(events, "analyst") == [("run_query", "ok"), ("run_query", "LIMIT_REACHED")]
    [switch] = of_type(events, "answer_only")
    assert (switch["agent"], switch["tool"], switch["limit"], switch["removed_tools"]) == (
        "analyst", "run_query", "analyst_max_tool_calls", DATA_TOOLS)
    assert offered(events, "analyst") == [DATA_TOOLS, DATA_TOOLS, []]
    answer_request = fake.requests["analyst"][2]
    assert answer_request["tools"] == [] and "tool_choice" not in answer_request
    assert offered(events, "lead") == [list(LEAD_TOOLS)] * 3 and offered(events, "critic") == [DATA_TOOLS]
    assert result.counters.tool_calls == 1 and result.counters.llm_calls == 7


def test_reserve_allows_a_verdict_at_the_shared_limit(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1"), query("SELECT 1"), query("SELECT 2"), analyst_answer("E1")]
    scripts["critic"] = [calls(query("SELECT 2"), query("SELECT 3"), query("SELECT 4"), query("SELECT 5")),
                         verdict("accept", "E1")]
    result, _, events, _ = run_case(tmp_path, scripts, MAX_TOOL_CALLS="4")
    assert result.status == "complete" and result.counters.tool_calls == 4
    assert [e["limit"] for e in of_type(events, "answer_only")] == ["critic_reserve", "critic_max_queries"]
    assert [e["evidence_id"] for e in of_type(events, "tool_call")] == ["E1", "E1", None, "E2", "E3", "E4", None]
    assert offered(events, "analyst")[-1] == offered(events, "critic")[-1] == []


def test_tool_call_requested_in_answer_only_mode_is_not_executed(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), query("SELECT 2 AS n"), query("SELECT 3 AS n"),
                          analyst_answer("E1")]
    result, fake, events, _ = run_case(tmp_path, scripts, ANALYST_MAX_TOOL_CALLS="1")
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert tool_calls(events, "analyst") == [("run_query", "ok"), ("run_query", "LIMIT_REACHED")]  # 3rd not run
    calls_made = [(e["offered_tools"], e["requested_tools"]) for e in of_type(events, "llm_call")
                  if e["agent"] == "analyst"]
    assert calls_made[2] == ([], ["run_query"])  # the model ignored answer-only; the loop ended there
    assert calls_made[3] == ([], [])  # the correction turn offers no tools
    assert len(fake.requests["analyst"]) == 4 and "tools" not in fake.requests["analyst"][3]
    [ok] = [e for e in of_type(events, "delegate") if e["status"] == "ok"]
    assert ok["corrected"] is True


def test_text_written_next_to_an_earlier_call_is_not_the_final_answer(tmp_path: Path) -> None:
    """The last response only requests a tool; an earlier one had a valid answer and a call."""
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), calls(analyst_answer("E1"), query("SELECT 2 AS n")),
                          query("SELECT 3 AS n"), analyst_answer("E1")]
    result, fake, events, _ = run_case(tmp_path, scripts, ANALYST_MAX_TOOL_CALLS="1")
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    calls_made = [(e["offered_tools"], e["requested_tools"]) for e in of_type(events, "llm_call")
                  if e["agent"] == "analyst"]
    assert calls_made[1:] == [(DATA_TOOLS, ["run_query"]), ([], ["run_query"]), ([], [])]
    retry = fake.requests["analyst"][3]["input"]
    replies = [item for item in retry if item.get("role") == "assistant"]
    assert replies[-1]["content"][0]["text"] == ""  # not the earlier answer
    requested = [item["call_id"] for item in retry if item.get("type") == "function_call"]
    outputs = [item for item in retry if item.get("type") == "function_call_output"]
    assert len(requested) == 2  # the unexecuted third query has no result to replay
    assert requested == [item["call_id"] for item in outputs]
    assert json.loads(outputs[0]["output"])["rows"] == [[1]]
    assert json.loads(outputs[1]["output"])["error"]["code"] == "LIMIT_REACHED"
    [ok] = [e for e in of_type(events, "delegate") if e["status"] == "ok"]
    assert ok["corrected"] is True


def test_tool_calls_in_answer_only_and_correction_end_with_invalid_output(tmp_path: Path) -> None:
    scripts = {"lead": [delegate(), review(), submit()],
               "analyst": [query("SELECT 1 AS n"), query("SELECT 2 AS n"), query("SELECT 3 AS n"),
                           query("SELECT 4 AS n")]}
    result, fake, events, _ = run_case(tmp_path, scripts, ANALYST_MAX_TOOL_CALLS="1")
    assert (result.status, result.stop_reason) == ("error", "invalid_output")
    assert len(fake.requests["analyst"]) == 4 and fake.unused() == {"lead": 2}
    assert tool_calls(events, "analyst") == [("run_query", "ok"), ("run_query", "LIMIT_REACHED")]
    [error] = of_type(events, "error")
    assert [reply["text"] for reply in error["replies"]] == ["", ""]
    assert [reply["messages"][-1]["contents"] for reply in error["replies"]] == [["function_call"]] * 2


def test_later_calls_of_the_same_response_are_refused_without_mcp(tmp_path: Path) -> None:
    """The Critic's cap counts run_query only: list_tables before the cap runs and is counted."""
    scripts = one_cycle()
    scripts["critic"] = [
        calls(call("list_tables"), query("SELECT 5 AS n"), query("SELECT 6 AS n"),
              call("get_table_sample", table="t", limit=2), query("SELECT 1 AS n")),
        verdict("accept", "E1"),
    ]
    result, fake, events, _ = run_case(tmp_path, scripts, tools_with_tables, CRITIC_MAX_QUERIES="1")
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    critic = [e for e in of_type(events, "tool_call") if e["agent"] == "critic"]
    assert [(e["tool"], e["status"], e["evidence_id"]) for e in critic] == [
        ("list_tables", "ok", "E2"), ("run_query", "ok", "E3"), ("run_query", "LIMIT_REACHED", None),
        ("get_table_sample", "ANSWER_ONLY", None), ("run_query", "ANSWER_ONLY", None),  # a repeat of E1 too
    ]
    assert [(e["latency_ms"], e["reused"]) for e in critic[3:]] == [(None, False), (None, False)]
    [switch] = of_type(events, "answer_only")
    assert (switch["agent"], switch["limit"]) == ("critic", "critic_max_queries")
    assert offered(events, "critic") == [DATA_TOOLS, []]
    assert result.counters.tool_calls == 3  # analyst 1, critic list_tables and one run_query


def test_each_delegation_and_review_starts_with_the_tools_again(tmp_path: Path) -> None:
    scripts = {
        "lead": [delegate(), delegate("Second task"), review(), review(), submit()],
        "analyst": [query("SELECT 1 AS n"), query("SELECT 2 AS n"), analyst_answer("E1"),
                    query("SELECT 3 AS n"), analyst_answer("E2")],
        "critic": [query("SELECT 4 AS n"), query("SELECT 5 AS n"), verdict("accept", "E1"),
                   query("SELECT 6 AS n"), verdict("accept", "E1")],
    }
    result, _, events, _ = run_case(tmp_path, scripts, ANALYST_MAX_TOOL_CALLS="1", CRITIC_MAX_QUERIES="1")
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    expected = [DATA_TOOLS, DATA_TOOLS, [], DATA_TOOLS, DATA_TOOLS]
    assert offered(events, "analyst") == expected and offered(events, "critic") == expected
    for agent in ("analyst", "critic"):
        assert tool_calls(events, agent) == [("run_query", "ok"), ("run_query", "LIMIT_REACHED"), ("run_query", "ok")]
    assert [e["agent"] for e in of_type(events, "answer_only")] == ["analyst", "critic"]


def test_correction_offers_no_tools_even_without_a_cap(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), say("The metric is 1."), analyst_answer("E1")]
    result, fake, events, _ = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert offered(events, "analyst") == [DATA_TOOLS, DATA_TOOLS, []]
    assert "tools" not in fake.requests["analyst"][2] and of_type(events, "answer_only") == []


def test_critic_correction_keeps_only_its_own_tool_exchanges(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["critic"] = [calls(query("SELECT 1 AS n"), query("SELECT 2 AS n")),
                         say("Please fix the format."), verdict("accept", "E1")]
    result, fake, _, _ = run_case(tmp_path, scripts)
    assert result.status == "complete" and result.counters.tool_calls == 2
    _, before, retry = fake.requests["critic"]
    assert "tools" not in retry and "tool_choice" not in retry
    original = [item for item in before["input"] if item.get("type") == "function_call_output"]
    replayed = [item for item in retry["input"] if item.get("type") == "function_call_output"]
    assert replayed == original
    cached, fresh = [json.loads(item["output"]) for item in replayed]
    assert cached["evidence_id"] == "E1" and cached["reused"] is True
    assert fresh["evidence_id"] == "E2" and fresh["rows"] == [[1]]


def test_answer_only_reply_still_gets_the_outer_brace_recovery(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), query("SELECT 2 AS n"), say(cut(ANALYST) + TAGS)]
    result, fake, events, _ = run_case(tmp_path, scripts, ANALYST_MAX_TOOL_CALLS="1")
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert len(fake.requests["analyst"]) == 3  # no correction request
    [ok] = [e for e in of_type(events, "delegate") if e["status"] == "ok"]
    assert ok["recovery"]["reply"] == "first" and "corrected" not in ok


def test_three_consecutive_reuses_return_the_evidence_then_remove_tools(tmp_path: Path) -> None:
    scripts = one_cycle()
    sql = "SELECT 1 AS n"
    scripts["analyst"] = [
        query(sql), query(sql), query(sql),
        calls(call("run_query", sql=sql, purpose="different wording"), query("SELECT 2 AS n")),
        analyst_answer("E1"),
    ]
    result, _, events, _ = run_case(tmp_path, scripts)
    assert result.status == "complete" and result.counters.tool_calls == 1
    records = of_type(events, "tool_call")
    assert [(e["evidence_id"], e["reused"]) for e in records[:4]] == [("E1", False)] + [("E1", True)] * 3
    assert records[4]["status"] == "ANSWER_ONLY"
    [switch] = of_type(events, "answer_only")
    assert switch["limit"] == "consecutive_reuses"
    assert offered(events, "analyst") == [DATA_TOOLS] * 4 + [[]]
    assert offered(events, "critic") == [DATA_TOOLS]


def test_reuse_count_resets_on_changed_call_and_new_worker_run(tmp_path: Path) -> None:
    first, second = "SELECT 1 AS n", "SELECT 2 AS n"
    scripts = {
        "lead": [delegate(), delegate("Check again"), review(), submit()],
        "analyst": [query(first), query(first), query(first), query(second), query(first), query(first),
                    analyst_answer("E1"), query(first), query(first), query(second), query(first),
                    query(first), analyst_answer("E1")],
        "critic": [query(first), query(first), query(first), verdict("accept", "E1")],
    }
    result, _, events, _ = run_case(tmp_path, scripts)
    assert result.status == "complete" and result.counters.tool_calls == 2
    [switch] = of_type(events, "answer_only")
    assert (switch["agent"], switch["limit"]) == ("critic", "consecutive_reuses")
    assert offered(events, "analyst") == [DATA_TOOLS] * len(scripts["analyst"])
    assert offered(events, "critic") == [DATA_TOOLS] * 3 + [[]]

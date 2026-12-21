"""Offline tests of `evidence.json` (SPEC §5, stage 9 phase 3).

The real orchestrator and Agent Framework tool loop run against scripted model replies
(tests/fake_llm.py) and a fake MCP session; no model or network is used.
"""

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from mcp.types import CallToolResult

import eval.run_eval as run_eval
from investigator import orchestrator
from investigator.budget import Budget
from investigator.config import Settings, load_settings
from investigator.mcp_tools import McpTools
from investigator.state import InvestigationState
from investigator.trace import MAX_SQL_CHARS, REDACTED, Trace
from tests.fake_llm import FakeLlm, call
from tests.test_config import KEY, make_env
from tests.test_orchestrator import (
    CLAIM,
    CLOSED_PORT_URL,
    LOST_SQL,
    QUESTION,
    analyst_answer,
    delegate,
    of_type,
    query,
    review,
    run_case,
    submit,
    submit_refused,
    verdict,
)

MANY_SQL = "SELECT n FROM numbers"  # the fake session returns MANY_ROWS rows for this query
MANY_ROWS = 5


class EchoSession:
    """MCP stand-in: MANY_SQL returns MANY_ROWS rows, LOST_SQL loses the connection, and any other
    query returns its own SQL as one row (so a secret in the SQL also reaches the result)."""

    def __init__(self) -> None:
        self.calls = 0

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        assert name == "execute_readonly_query"
        self.calls += 1
        sql = arguments["sql"]
        if sql == LOST_SQL:
            raise ConnectionError("connection reset by peer")
        if sql == MANY_SQL:
            content = {"ok": True, "columns": ["n"], "rows": [[n] for n in range(MANY_ROWS)], "truncated": False}
        else:
            content = {"ok": True, "columns": ["sql"], "rows": [[sql]], "truncated": False}
        return CallToolResult(content=[], structured_content=content | {"data_version": "batch-example"}, is_error=False)


def echo_tools(session: EchoSession) -> orchestrator.ToolsOpener:
    @asynccontextmanager
    async def open_tools(
        settings: Settings, state: InvestigationState, budget: Budget, trace: Trace
    ) -> AsyncIterator[McpTools]:
        yield McpTools(session, settings, state, budget, trace)  # type: ignore[arg-type]

    return open_tools


def evidence_file(run_dir: Path) -> dict[str, Any]:
    return json.loads((run_dir / "evidence.json").read_text(encoding="utf-8"))


def tool_outputs(fake: FakeLlm, agent: str) -> list[dict[str, Any]]:
    """Every tool result the agent's model received, parsed, in order (deduplicated by call ID)."""
    seen: dict[str, dict[str, Any]] = {}
    for body in fake.requests.get(agent, []):
        for item in body["input"]:
            if item.get("type") == "function_call_output":
                seen.setdefault(item["call_id"], json.loads(item["output"]))
    return list(seen.values())


def test_evidence_file_holds_what_the_worker_received(tmp_path: Path) -> None:
    session = EchoSession()
    scripts = {
        "lead": [delegate(), review(), submit()],
        "analyst": [query(MANY_SQL), analyst_answer("E1")],
        # A repeat of E1 is served from stored evidence: no MCP call and no new evidence record.
        "critic": [query(MANY_SQL), verdict("accept", "E1")],
    }
    result, fake, events, _ = run_case(tmp_path, scripts, open_tools=echo_tools(session), MAX_ROWS_TO_MODEL="2")
    assert result.stop_reason == "submitted"

    record = evidence_file(tmp_path)
    assert record["run_id"] == tmp_path.name
    assert [e["id"] for e in record["evidence"]] == ["E1"]
    evidence = record["evidence"][0]
    assert (evidence["agent"], evidence["tool"], evidence["args"], evidence["purpose"]) == (
        "analyst", "run_query", {"sql": MANY_SQL}, "test purpose"
    )
    # Exactly the result the Analyst's model received, with the row cap and its markers.
    assert tool_outputs(fake, "analyst") == [evidence["result"]]
    assert evidence["result"] == {"data_version": "batch-example", "ok": True, "evidence_id": "E1", "columns": ["n"], "rows": [[0], [1]],
                                  "row_count": MANY_ROWS, "truncated": True}
    reused = tool_outputs(fake, "critic")
    assert reused == [{**evidence["result"], "reused": True, "note": reused[0]["note"]}]
    assert "reused, not counted" in reused[0]["note"]

    # Same evidence IDs as the successful calls sent to MCP; writing the file sent nothing to MCP.
    sent = [e for e in of_type(events, "tool_call") if e["latency_ms"] is not None]
    assert [e["evidence_id"] for e in sent] == ["E1"]
    assert session.calls == len(sent) == 1


def test_long_sql_is_kept_whole(tmp_path: Path) -> None:
    sql = "SELECT 1 AS n -- " + "x" * (3 * MAX_SQL_CHARS)
    scripts = {"lead": [delegate(), review(), submit()], "analyst": [query(sql), analyst_answer("E1")],
               "critic": [verdict("accept", "E1")]}
    _, _, events, _ = run_case(tmp_path, scripts, open_tools=echo_tools(EchoSession()))
    evidence = evidence_file(tmp_path)["evidence"][0]
    assert evidence["args"]["sql"] == sql
    assert evidence["result"]["rows"] == [[sql]]
    assert len(of_type(events, "tool_call")[0]["args"]["sql"]) == MAX_SQL_CHARS  # the trace still cuts it


def submit_with_key() -> Any:
    """An accepted report whose question and limitation repeat the key."""
    report = {
        "status": "complete", "question": f"{QUESTION} {KEY}", "assumptions": [],
        "metric_definitions": [{"name": "test metric", "definition": "row count"}],
        "findings": [{"claim": CLAIM, "value": 1, "unit": "rows", "evidence_ids": ["E1"]}],
        "hypotheses": [], "data_quality": [], "limitations": [f"Checked with {KEY}"], "open_questions": [],
    }
    return call("submit_report", report_json=json.dumps(report))


@pytest.mark.parametrize(
    ("lead", "env", "expected"),
    [
        ([delegate(), review(), submit_with_key()], {}, ("complete", "submitted")),
        ([delegate(), review()], {"MAX_LLM_CALLS": "5"}, ("partial", "budget_max_llm_calls")),  # harness report
    ],
)
def test_every_run_file_is_redacted(
    tmp_path: Path, lead: list[Any], env: dict[str, str], expected: tuple[str, str]
) -> None:
    sql = f"SELECT '{KEY}' AS secret"
    fake = FakeLlm({"lead": lead,
                    "analyst": [call("run_query", sql=sql, purpose=f"check {KEY}"), analyst_answer("E1")],
                    "critic": [verdict("accept", "E1")]})
    result = orchestrator.run(f"{QUESTION} {KEY}", load_settings(make_env(**env)), run_dir=tmp_path,
                              make_client=fake.client, open_tools=echo_tools(EchoSession()))
    assert (result.status, result.stop_reason) == expected

    files = sorted(path.name for path in tmp_path.iterdir())
    assert files == ["evidence.json", "meta.json", "report.json", "report.md", "trace.jsonl"]
    for name in files:
        text = (tmp_path / name).read_text(encoding="utf-8")
        assert KEY not in text, name
        assert REDACTED in text, name  # the key reached every file and was replaced

    redacted_sql = sql.replace(KEY, REDACTED)
    evidence = evidence_file(tmp_path)["evidence"][0]
    assert evidence["args"]["sql"] == redacted_sql
    assert evidence["purpose"] == f"check {REDACTED}"
    assert evidence["result"]["rows"] == [[redacted_sql]]
    report_md = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert f"- Purpose: check {REDACTED}" in report_md and redacted_sql in report_md  # the evidence appendix
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["question"] == f"{QUESTION} {REDACTED}"


@pytest.mark.parametrize(
    ("scripts", "env", "expected"),
    [
        ({"lead": [submit_refused()]}, {}, ("refused", "refused")),
        ({"lead": [delegate()]}, {"MCP_URL": CLOSED_PORT_URL}, ("error", "platform_unavailable")),
    ],
)
def test_run_without_evidence_writes_an_empty_list(
    tmp_path: Path, scripts: dict[str, Any], env: dict[str, str], expected: tuple[str, str]
) -> None:
    opener = orchestrator.open_mcp_tools if "MCP_URL" in env else echo_tools(EchoSession())
    result, _, _, _ = run_case(tmp_path, scripts, open_tools=opener, **env)
    assert (result.status, result.stop_reason) == expected
    assert evidence_file(tmp_path) == {"run_id": tmp_path.name, "evidence": []}


@pytest.mark.parametrize(
    ("analyst", "env", "expected"),
    [
        ([query("SELECT 1 AS n"), query(LOST_SQL), analyst_answer("E1")], {}, ("error", "platform_unavailable")),
        ([query("SELECT 1 AS n"), analyst_answer("E1")], {"MAX_LLM_CALLS": "3"}, ("partial", "budget_max_llm_calls")),
    ],
)
def test_stopped_runs_keep_their_evidence(
    tmp_path: Path, analyst: list[Any], env: dict[str, str], expected: tuple[str, str]
) -> None:
    scripts = {"lead": [delegate(), submit()], "analyst": analyst}
    result, _, _, _ = run_case(tmp_path, scripts, open_tools=echo_tools(EchoSession()), **env)
    assert (result.status, result.stop_reason) == expected
    assert [(e["id"], e["args"]) for e in evidence_file(tmp_path)["evidence"]] == [("E1", {"sql": "SELECT 1 AS n"})]


def test_evaluation_run_writes_evidence_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeLlm({"lead": [delegate(), review(), submit()],
                    "analyst": [query("SELECT 1 AS n"), analyst_answer("E1")],
                    "critic": [verdict("accept", "E1")]})

    @contextmanager
    def test_settings(overrides: dict[str, str]) -> Iterator[Settings]:
        yield load_settings(make_env(**overrides))

    monkeypatch.setattr(run_eval, "settings_with", test_settings)
    monkeypatch.setattr(run_eval, "run", partial(orchestrator.run, make_client=fake.client,
                                                 open_tools=echo_tools(EchoSession())))
    case = {"id": "S2", "question": QUESTION, "env": {}, "code_check": "category_value"}
    result = run_eval.run_case(case, 1, tmp_path)
    assert result.stop_reason == "submitted"
    assert [e["id"] for e in evidence_file(tmp_path / "S2-r1")["evidence"]] == ["E1"]

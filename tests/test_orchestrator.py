"""Offline orchestrator tests: scripted model replies (tests/fake_llm.py) and a fake MCP session.

The real orchestrator, agents, Lead tools, gates, budget, evidence IDs and trace run unchanged;
only the HTTP transport to the model and the MCP session are replaced (SPEC R-11).
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from mcp.types import CallToolResult

from investigator.budget import Budget
from investigator.config import Settings, load_settings
from investigator.mcp_tools import McpTools
from investigator.orchestrator import RunResult, run
from investigator.state import InvestigationState
from investigator.trace import Trace
from tests.fake_llm import FakeLlm, Step, call, say
from tests.test_config import make_env

QUESTION = "Why did the test metric change?"
CLAIM = "The test metric is 1"
QUERY_RESULT = {"ok": True, "columns": ["n"], "rows": [[1]], "row_count": 1, "truncated": False}
LEAD_TOOLS = ("delegate_to_analyst", "request_review", "submit_report")


class FakeSession:
    """Stands in for the MCP ClientSession: every query succeeds with one small row."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        assert name == "execute_readonly_query"
        return CallToolResult(content=[], structured_content=QUERY_RESULT, is_error=False)


@asynccontextmanager
async def fake_tools(
    settings: Settings, state: InvestigationState, budget: Budget, trace: Trace
) -> AsyncIterator[McpTools]:
    yield McpTools(FakeSession(), settings, state, budget, trace)  # type: ignore[arg-type]


def query(sql: str) -> Step:
    return call("run_query", sql=sql, purpose="test purpose")


def analyst_answer(evidence_id: str) -> Step:
    finding = {"claim": CLAIM, "value": 1, "unit": "rows", "evidence_ids": [evidence_id]}
    return say({"findings": [finding], "limitations": []})


def verdict(value: str, evidence_id: str) -> Step:
    issues = [] if value == "accept" else [{"claim": CLAIM, "problem": "Recheck it", "evidence_ids": [evidence_id]}]
    return say({"verdict": value, "issues": issues, "checked_evidence_ids": [evidence_id]})


def submit(evidence_id: str = "E1") -> Step:
    report = {
        "status": "complete",
        "question": QUESTION,
        "assumptions": [],
        "metric_definitions": [{"name": "test metric", "definition": "row count"}],
        "findings": [{"claim": CLAIM, "value": 1, "unit": "rows", "evidence_ids": [evidence_id]}],
        "hypotheses": [],
        "data_quality": [],
        "limitations": [],
        "open_questions": [],
    }
    return call("submit_report", report_json=json.dumps(report))


def delegate(task: str = "Compute the test metric") -> Step:
    return call("delegate_to_analyst", task=task)


def review(evidence_id: str = "E1") -> Step:
    return call("request_review", claims=f"{CLAIM} [{evidence_id}]")


def run_case(
    tmp_path: Path, scripts: dict[str, list[Step]], **env: str
) -> tuple[RunResult, FakeLlm, list[dict[str, Any]], dict[str, Any]]:
    fake = FakeLlm(scripts)
    settings = load_settings(make_env(**env))
    result = run(QUESTION, settings, run_dir=tmp_path, make_client=fake.client, open_tools=fake_tools)
    events = [json.loads(line) for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    return result, fake, events, report


def of_type(events: list[dict[str, Any]], event: str) -> list[dict[str, Any]]:
    return [e for e in events if e["event"] == event]


def test_submit_without_review_is_rejected(tmp_path: Path) -> None:
    scripts = {
        "lead": [delegate(), submit(), review(), submit()],
        "analyst": [query("SELECT 1 AS n"), analyst_answer("E1")],
        "critic": [verdict("accept", "E1")],
    }
    result, fake, events, report = run_case(tmp_path, scripts)
    rejected = of_type(events, "gate_rejected")
    assert len(rejected) == 1
    assert rejected[0]["errors"][0].startswith("gate 1")
    # The Lead received the reason as the submit_report result.
    assert "rejected: gate 1" in json.dumps(fake.requests["lead"][2]["input"])
    lead_tool_events = [(e["event"], e["status"]) for e in events if e.get("tool") in LEAD_TOOLS]
    assert lead_tool_events == [
        ("delegate", "started"), ("delegate", "ok"), ("gate_rejected", "rejected"),
        ("review", "started"), ("review", "ok"), ("submit", "accepted"),
    ]
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert report["status"] == "complete"
    assert fake.unused() == {}
    assert len(fake.requests["lead"]) == 4  # no model request after the accepted report


def test_invalid_evidence_id_is_rejected(tmp_path: Path) -> None:
    scripts = {
        "lead": [delegate(), review(), submit("E9"), submit("E1")],
        "analyst": [query("SELECT 1 AS n"), analyst_answer("E1")],
        "critic": [verdict("accept", "E1")],
    }
    result, fake, events, _ = run_case(tmp_path, scripts)
    rejected = of_type(events, "gate_rejected")
    assert len(rejected) == 1
    assert rejected[0]["errors"] == ["gate 2: findings[0] cites unknown evidence ID 'E9'"]
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert fake.unused() == {}


def test_two_gate_failures_produce_partial_report(tmp_path: Path) -> None:
    scripts = {
        "lead": [delegate(), submit("E9"), submit("E9"), submit("E1")],  # the last step must not be reached
        "analyst": [query("SELECT 1 AS n"), analyst_answer("E1")],
    }
    result, fake, events, report = run_case(tmp_path, scripts)
    assert len(of_type(events, "gate_rejected")) == 2
    assert (result.status, result.stop_reason) == ("partial", "gate_rejected")
    assert fake.unused() == {"lead": 1}
    # The harness report keeps the Analyst findings with their valid evidence IDs.
    assert report["findings"] == [{"claim": CLAIM, "value": 1, "unit": "rows", "evidence_ids": ["E1"]}]
    markdown = result.report_path.read_text(encoding="utf-8")
    assert "- Status: partial" in markdown and "- Stop reason: gate_rejected" in markdown


@pytest.mark.parametrize(
    ("env", "lead_steps", "stop_reason", "findings"),
    [
        # Lead request 1 + Analyst request 1 use the limit; the Analyst's 2nd request is refused.
        ({"MAX_LLM_CALLS": "2"}, [delegate(), submit()], "budget_max_llm_calls", 0),
        # The second delegation exceeds MAX_ROUNDS; the first round's finding is kept.
        ({"MAX_ROUNDS": "1"}, [delegate(), delegate("Compute more"), submit()], "budget_max_rounds", 1),
    ],
)
def test_budget_stop_produces_partial_with_stop_reason(
    tmp_path: Path, env: dict[str, str], lead_steps: list[Step], stop_reason: str, findings: int
) -> None:
    scripts = {"lead": lead_steps, "analyst": [query("SELECT 1 AS n"), analyst_answer("E1")]}
    result, _, events, report = run_case(tmp_path, scripts, **env)
    assert (result.status, result.stop_reason) == ("partial", stop_reason)
    assert [e["stop_reason"] for e in of_type(events, "budget_stop")] == [stop_reason]
    assert len(report["findings"]) == findings
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert (meta["status"], meta["stop_reason"]) == ("partial", stop_reason)
    assert meta["counters"] == {"rounds": 1, "llm_calls": result.counters.llm_calls, "tool_calls": 1}
    assert events[-1]["event"] == "run_end" and events[-1]["stop_reason"] == stop_reason
    assert f"- Stop reason: {stop_reason}" in result.report_path.read_text(encoding="utf-8")


def test_critic_reject_followed_by_new_delegation_is_recorded(tmp_path: Path) -> None:
    scripts = {
        "lead": [delegate(), review("E1"), delegate("Recompute the test metric"), review("E2"), submit("E2")],
        "analyst": [query("SELECT 1 AS n"), analyst_answer("E1"), query("SELECT 1 AS m"), analyst_answer("E2")],
        "critic": [verdict("reject", "E1"), verdict("accept", "E2")],
    }
    result, fake, events, _ = run_case(tmp_path, scripts)
    steps = [
        (e["event"], e.get("verdict"))
        for e in events
        if e["event"] in ("delegate", "review") and e["status"] == "ok"
    ]
    assert steps == [("delegate", None), ("review", "reject"), ("delegate", None), ("review", "accept")]
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    markdown = result.report_path.read_text(encoding="utf-8")
    assert "- Review 1: reject" in markdown and "- Review 2: accept" in markdown
    # Context strategy (SPEC §3.3): the second task lists earlier evidence; the Critic sees cited SQL.
    assert "E1: run_query: test purpose" in json.dumps(fake.requests["analyst"][2]["input"])
    assert "SELECT 1 AS n" in json.dumps(fake.requests["critic"][0]["input"])
    assert fake.unused() == {}

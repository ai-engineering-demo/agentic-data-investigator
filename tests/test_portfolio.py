"""Offline portfolio orchestration and snapshot boundaries."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from mcp.types import CallToolResult

from investigator.budget import Budget
from investigator.config import Settings
from investigator.mcp_tools import McpTools
from investigator.orchestrator import ToolsOpener
from investigator.state import InvestigationState
from investigator.trace import Trace
from tests.fake_llm import Step, call, say
from tests.test_orchestrator import analyst_answer, delegate, of_type, query, review, run_case, submit, verdict

VERSION = {"data_version": "batch-example"}
ROW = {"ok": True, "columns": ["category", "sale_month", "currency", "net_revenue"],
       "rows": [["ALL", "2024-01", "EUR", 12.34]], "row_count": 1, "truncated": False}


def responses(*metadata: dict[str, Any]) -> ToolsOpener:
    remaining = iter(metadata)

    class Session:
        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            return CallToolResult(content=[], structured_content=ROW | next(remaining), is_error=False)

    @asynccontextmanager
    async def open_tools(settings: Settings, state: InvestigationState, budget: Budget,
                         trace: Trace) -> AsyncIterator[McpTools]:
        yield McpTools(Session(), settings, state, budget, trace)  # type: ignore[arg-type]

    return open_tools


def amount(value: float) -> Step:
    report = json.loads(json.loads(submit()["arguments"])["report_json"])
    report["findings"] = [{"claim": "Net revenue in 2024-01 across all categories", "unit": "EUR",
                           "value": value, "evidence_ids": ["E1"]}]
    return call("submit_report", report_json=json.dumps(report))


@pytest.mark.parametrize(("value", "label", "pair"), [
    (12.34, "(verified: E1 + E2)", ["E1", "E2"]),
    (-12.34, "(unverified: not reproduced by both Analyst and Critic SQL)", []),
])
def test_amounts_are_labeled_not_rejected(tmp_path: Path, value: float, label: str, pair: list[str]) -> None:
    scripts = {
        "lead": [delegate(), review("E1"), amount(value)],
        "analyst": [query("SELECT sum(amount) FROM sales"), analyst_answer("E1")],
        "critic": [query("SELECT sum(price) - sum(discount) FROM sales"), verdict("accept", "E2")],
    }
    result, fake, events, report = run_case(tmp_path, scripts, open_tools=responses(VERSION, VERSION))
    finding = report["findings"][0]
    assert result.status == "complete" and not of_type(events, "gate_rejected")
    assert finding["verified"] is bool(pair) and finding["verified_by"] == pair
    assert label in (tmp_path / "report.md").read_text()
    assert json.loads((tmp_path / "meta.json").read_text())["data_version"] == "batch-example"
    assert all("Snapshot rules" in fake.requests[role][0]["instructions"] for role in scripts)


@pytest.mark.parametrize("second", [{}, VERSION | {"data_version": "batch-other"},
                                     {"data_version": "../bad"}, VERSION | {"data_version": ""}])
def test_mixed_evidence_stops_run(tmp_path: Path, second: dict[str, str]) -> None:
    scripts = {"lead": [delegate()], "analyst": [query("SELECT 1"), query("SELECT 2")]}
    result, _, _, _ = run_case(tmp_path, scripts, open_tools=responses(VERSION, second))
    assert result.stop_reason == "data_version_mismatch" and result.status == "error"
    records = json.loads((tmp_path / "evidence.json").read_text())["evidence"]
    assert len(records) == 1 and records[0]["result"]["data_version"] == "batch-example"


@pytest.mark.parametrize("metadata", [{}, {"data_version": "bad id"}, {"data_version": "x" * 129}])
def test_invalid_first_version(tmp_path: Path, metadata: dict[str, str]) -> None:
    scripts = {"lead": [delegate()], "analyst": [query("SELECT 1")]}
    result, _, _, _ = run_case(tmp_path, scripts, open_tools=responses(metadata))
    assert result.stop_reason == "data_version_mismatch"
    assert not json.loads((tmp_path / "evidence.json").read_text())["evidence"]


def test_duplicate_amount_is_preserved_in_trace_but_withheld_from_lead(tmp_path: Path) -> None:
    count = {"claim": "Duplicate excess rows", "value": 0, "unit": "rows", "evidence_ids": ["E1"]}
    impact = dict(count, claim="Duplicates inflated revenue by EUR 0", unit="EUR")
    data = json.loads(json.loads(submit()["arguments"])["report_json"])
    data["findings"] = [dict(count, evidence_ids=["E1", "E2"])]
    data["data_quality"] = [{"issue": "No duplicate keys", "effect": "No inflation from duplicates",
                             "evidence_ids": ["E1", "E2"]}]
    rows = VERSION | {"columns": ["excess_rows"], "rows": [[0]]}
    scripts = {
        "lead": [delegate(), review(), call("submit_report", report_json=json.dumps(data))],
        "analyst": [query("SELECT count(*) - count(DISTINCT sale_id) FROM sales"),
                    say({"findings": [count, impact], "limitations": []})],
        "critic": [query("SELECT count(sale_id) - count(DISTINCT sale_id) FROM sales"), verdict("accept", "E2")],
    }
    result, fake, events, report = run_case(tmp_path, scripts, open_tools=responses(rows, rows))
    assert result.status == "complete" and report["findings"] == data["findings"]
    context = json.dumps(fake.requests["lead"][1]["input"])
    assert "withheld_duplicate_amounts" in context and count["claim"] in context
    assert impact["claim"] not in context
    assert of_type(events, "delegate")[-1]["findings"] == [count, impact]


@pytest.mark.parametrize("question", ["Which sales channel drove the decline?", "Did a sales channel drive the decline?"])
def test_question_wording_does_not_change_tools_or_review(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, question: str) -> None:
    """SPEC §3.6: no question routing. Tools, the task text and the review are the same for any phrasing."""
    monkeypatch.setattr("tests.test_orchestrator.QUESTION", question)
    scripts = {"lead": [delegate(), review(), submit()], "analyst": [query("SELECT 1"), analyst_answer("E1")],
               "critic": [verdict("accept", "E1")]}
    result, fake, events, _ = run_case(tmp_path, scripts, open_tools=responses(VERSION))
    first = next(e for e in of_type(events, "llm_call") if e["agent"] == "analyst")
    assert "run_query" in first["offered_tools"]
    assert "schema-only" not in json.dumps(fake.requests["lead"][0]["input"]).lower()
    assert "schema only" not in json.dumps(fake.requests["analyst"][0]["input"]).lower()
    assert [e["status"] for e in of_type(events, "review")] == ["started", "ok"]
    assert result.status == "complete"

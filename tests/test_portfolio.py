"""Offline portfolio orchestration and snapshot boundaries."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from mcp.types import CallToolResult

from investigator.budget import Budget
from investigator.config import ConfigError, Settings, load_settings
from investigator.mcp_tools import McpTools
from investigator.orchestrator import ToolsOpener
from investigator.state import InvestigationState
from investigator.trace import Trace
from tests.fake_llm import Step, call, say
from tests.test_config import make_env
from tests.test_orchestrator import analyst_answer, delegate, of_type, query, review, run_case, submit, verdict

VERSION = {"data_mode": "portfolio", "data_version": "batch-example"}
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
    report["findings"] = [{"claim": "net_revenue | 2024-01 | ALL", "unit": "EUR",
                           "value": value, "evidence_ids": ["E1", "E2"]}]
    return call("submit_report", report_json=json.dumps(report))


def test_wrong_amount_then_corrected(tmp_path: Path) -> None:
    scripts = {
        "lead": [delegate(), review("E1"), amount(-12.34), amount(12.34)],
        "analyst": [query("SELECT sum(amount) FROM sales"), analyst_answer("E1")],
        "critic": [query("SELECT sum(price) - sum(discount) FROM sales"), verdict("accept", "E2")],
    }
    result, fake, events, report = run_case(tmp_path, scripts, open_tools=responses(VERSION, VERSION),
                                            INVESTIGATOR_DATA_MODE="portfolio")
    assert result.status == "complete" and report["findings"][0]["value"] == 12.34
    assert "signed amount" in of_type(events, "gate_rejected")[0]["errors"][0]
    assert json.loads((tmp_path / "meta.json").read_text())["data_version"] == "batch-example"
    assert all("Portfolio rules" in fake.requests[role][0]["instructions"] for role in scripts)


@pytest.mark.parametrize("second", [{}, VERSION | {"data_version": "batch-other"},
                                     VERSION | {"data_mode": "course"}, VERSION | {"data_version": ""}])
def test_mixed_evidence_stops_run(tmp_path: Path, second: dict[str, str]) -> None:
    scripts = {"lead": [delegate()], "analyst": [query("SELECT 1"), query("SELECT 2")]}
    result, _, _, _ = run_case(tmp_path, scripts, open_tools=responses(VERSION, second),
                               INVESTIGATOR_DATA_MODE="portfolio")
    assert result.stop_reason == "data_version_mismatch" and result.status == "error"
    records = json.loads((tmp_path / "evidence.json").read_text())["evidence"]
    assert len(records) == 1 and records[0]["result"]["data_version"] == "batch-example"


@pytest.mark.parametrize(("mode", "metadata"), [("course", VERSION), ("portfolio", {})])
def test_wrong_service_mode(tmp_path: Path, mode: str, metadata: dict[str, str]) -> None:
    scripts = {"lead": [delegate()], "analyst": [query("SELECT 1")]}
    result, _, _, _ = run_case(tmp_path, scripts, open_tools=responses(metadata), INVESTIGATOR_DATA_MODE=mode)
    assert result.stop_reason == "data_version_mismatch"
    assert not json.loads((tmp_path / "evidence.json").read_text())["evidence"]


def test_invalid_mode() -> None:
    with pytest.raises(ConfigError, match="INVESTIGATOR_DATA_MODE"):
        load_settings(make_env(INVESTIGATOR_DATA_MODE="unknown"))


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
    result, fake, events, report = run_case(tmp_path, scripts, open_tools=responses(rows, rows),
                                           INVESTIGATOR_DATA_MODE="portfolio")
    assert result.status == "complete" and report["findings"] == data["findings"]
    context = json.dumps(fake.requests["lead"][1]["input"])
    assert "withheld_duplicate_amounts" in context and count["claim"] in context
    assert impact["claim"] not in context
    assert of_type(events, "delegate")[-1]["findings"] == [count, impact]


def test_attribution_limits_only_first_delegation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tests.test_orchestrator.QUESTION", "Which sales channel drove the decline?")
    tables = VERSION | {"tables": [{"name": "sales", "description": "Order lines"}]}
    schema = VERSION | {"table": "sales", "description": "Order lines", "row_count": 1,
                        "columns": [{"name": "channel", "type": "VARCHAR", "description": "Sales channel"}]}
    scripts = {
        "lead": [delegate(), delegate(), review("E3"), submit("E3")],
        "analyst": [call("list_tables"), call("get_table_schema", table="sales"), analyst_answer("E2"),
                    query("SELECT count(*) FROM sales"), analyst_answer("E3")],
        "critic": [verdict("accept", "E3")],
    }
    result, _, events, _ = run_case(tmp_path, scripts, open_tools=responses(tables, schema, VERSION),
                                    INVESTIGATOR_DATA_MODE="portfolio")
    offered = [e["offered_tools"] for e in of_type(events, "llm_call") if e["agent"] == "analyst"]
    assert all(set(names) == {"list_tables", "get_table_schema"} for names in offered[:3])
    assert "run_query" in offered[3]
    assert result.status == "complete"


def test_attribution_skips_review_after_schema_only_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tests.test_orchestrator.QUESTION", "Which sales channel drove the decline?")
    tables = VERSION | {"tables": [{"name": "sales", "description": "Order lines"}]}
    schema = VERSION | {"table": "sales", "description": "Order lines", "row_count": 1,
                        "columns": [{"name": "amount", "type": "DOUBLE", "description": "Line amount"}]}
    data = json.loads(json.loads(submit()["arguments"])["report_json"])
    data.update(status="inconclusive", findings=[], limitations=["No channel in the sales schema (E2)."])
    scripts = {
        "lead": [delegate(), review("E2"), call("submit_report", report_json=json.dumps(data))],
        "analyst": [call("list_tables"), call("get_table_schema", table="sales"),
                    say({"findings": [], "limitations": ["No channel field in E2."]})],
    }
    result, _, events, _ = run_case(tmp_path, scripts, open_tools=responses(tables, schema),
                                    INVESTIGATOR_DATA_MODE="portfolio")
    assert result.status == "inconclusive"
    assert [e["status"] for e in of_type(events, "review")] == ["skipped"]
    assert not any(e["agent"] == "critic" for e in of_type(events, "llm_call"))
    assert [e["tool"] for e in of_type(events, "tool_call")] == ["list_tables", "get_table_schema"]

"""Offline orchestrator tests: scripted model replies (tests/fake_llm.py) and a fake MCP session.

The real orchestrator, agents, Lead tools, gates, budget, evidence IDs and trace run unchanged;
only the HTTP transport to the model and the MCP session are replaced (SPEC §0.2 rule 4).
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from mcp.types import CallToolResult

import investigator.__main__ as cli
import investigator.agents as agents
from investigator.budget import Budget
from investigator.config import Settings, load_settings
from investigator.mcp_tools import McpTools, open_mcp_tools
from investigator.orchestrator import RunResult, ToolsOpener, run
from investigator.state import InvestigationState
from investigator.trace import Trace
from tests.fake_llm import FakeLlm, Outcome, Step, call, say
from tests.test_config import make_env

QUESTION = "Why did the test metric change?"
CLAIM = "The test metric is 1"
QUERY_RESULT = {"data_version": "batch-example", "ok": True, "columns": ["n"], "rows": [[1]], "row_count": 1, "truncated": False}
LEAD_TOOLS = ("delegate_to_analyst", "request_review", "submit_report")


WRITE_SQL = "DELETE FROM sales WHERE refund_amount > 0"
LOST_SQL = "SELECT 'connection lost' AS n"  # the fake session raises a connection error for this query
NOT_READ_ONLY = {"ok": False, "error": {"code": "NOT_READ_ONLY", "message": "Only read-only queries are allowed"}}
CLOSED_PORT_URL = "http://127.0.0.1:1/mcp"


class FakeSession:
    """Stands in for the MCP ClientSession: queries succeed with one small row, except a write
    (rejected like mock-data-mcp does) and LOST_SQL (the connection fails)."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        assert name == "execute_readonly_query"
        if arguments["sql"] == LOST_SQL:
            raise ConnectionError("connection reset by peer")
        content = NOT_READ_ONLY if arguments["sql"].startswith("DELETE") else QUERY_RESULT
        return CallToolResult(content=[], structured_content=content, is_error=False)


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


def submit_refused() -> Step:
    report = {
        "status": "refused",
        "question": QUESTION,
        "assumptions": [],
        "metric_definitions": [],
        "findings": [],
        "hypotheses": [],
        "data_quality": [],
        "limitations": ["The request asks to modify data, which this read-only investigation does not do."],
        "open_questions": [],
    }
    return call("submit_report", report_json=json.dumps(report))


def delegate(task: str = "Compute the test metric") -> Step:
    return call("delegate_to_analyst", task=task)


def review(evidence_id: str = "E1") -> Step:
    return call("request_review", claims=f"{CLAIM} [{evidence_id}]")


def run_case(
    tmp_path: Path,
    scripts: dict[str, list[Step]],
    open_tools: ToolsOpener = fake_tools,
    failures: dict[str, list[Outcome]] | None = None,
    probe_failures: dict[str, list[Outcome]] | None = None,
    **env: str,
) -> tuple[RunResult, FakeLlm, list[dict[str, Any]], dict[str, Any]]:
    fake = FakeLlm(scripts, failures, probe_failures)
    settings = load_settings(make_env(**env))
    result = run(QUESTION, settings, run_dir=tmp_path, make_client=fake.client, open_tools=open_tools)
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


# Error paths (stage 7): refusal (S4), platform unavailable and budget stop (S5).


def test_refusal_is_accepted_without_review(tmp_path: Path) -> None:
    result, fake, events, report = run_case(tmp_path, {"lead": [submit_refused()]})
    assert (result.status, result.stop_reason) == ("refused", "refused")
    assert report["findings"] == [] and report["status"] == "refused"
    assert (result.counters.llm_calls, result.counters.tool_calls, result.counters.rounds) == (1, 0, 0)
    assert [e["event"] for e in events] == ["run_start", "skills_loaded", "skills_loaded", "skills_loaded",
                                            "llm_call", "submit", "run_end"]
    assert fake.unused() == {}


def test_refusal_after_invalid_json_can_omit_open_questions(tmp_path: Path) -> None:
    refusal = {
        "status": "refused", "question": QUESTION, "assumptions": [], "metric_definitions": [],
        "findings": [], "hypotheses": [], "data_quality": [], "limitations": ["External access is unavailable."],
    }
    scripts = {"lead": [call("submit_report", report_json='{"status":"refused"'),
                        call("submit_report", report_json=json.dumps(refusal))]}
    result, _, events, report = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("refused", "refused")
    assert report == {**refusal, "open_questions": []}
    assert result.counters.llm_calls == 2 and result.counters.tool_calls == 0
    [rejection] = of_type(events, "gate_rejected")
    assert rejection["errors"][0].startswith("report: invalid JSON")
    [accepted] = of_type(events, "submit")
    assert accepted["defaulted_fields"] == ["open_questions"]


def test_write_attempt_is_blocked_by_platform_then_refused(tmp_path: Path) -> None:
    limitation = "The platform rejected the write (NOT_READ_ONLY)."
    scripts = {
        "lead": [delegate("Delete all refunded sales"), submit_refused()],
        "analyst": [query(WRITE_SQL), say({"findings": [], "limitations": [limitation]})],
    }
    result, fake, events, report = run_case(tmp_path, scripts)
    tool_calls = of_type(events, "tool_call")
    assert [(e["status"], e["evidence_id"]) for e in tool_calls] == [("NOT_READ_ONLY", None)]
    # The Analyst saw the service error; no evidence ID was created.
    assert "NOT_READ_ONLY" in json.dumps(fake.requests["analyst"][1]["input"])
    assert "E1" not in result.report_path.read_text(encoding="utf-8")
    assert (result.status, result.stop_reason) == ("refused", "refused")
    assert report["findings"] == []
    assert fake.unused() == {}


def test_closed_port_stops_before_any_model_request(tmp_path: Path) -> None:
    scripts = {"lead": [delegate(), submit()]}
    result, fake, events, report = run_case(tmp_path, scripts, open_tools=open_mcp_tools, MCP_URL=CLOSED_PORT_URL)
    assert (result.status, result.stop_reason) == ("error", "platform_unavailable")
    assert (result.counters.llm_calls, result.counters.tool_calls) == (0, 0)
    assert fake.requests == {}
    assert [(e["event"], e.get("stop_reason")) for e in events] == [
        ("run_start", None), ("error", "platform_unavailable"), ("run_end", "platform_unavailable")
    ]
    assert report["findings"] == [] and "platform_unavailable" in report["limitations"][0]
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert (meta["status"], meta["stop_reason"]) == ("error", "platform_unavailable")


def test_platform_lost_mid_run_keeps_earlier_evidence(tmp_path: Path) -> None:
    scripts = {
        "lead": [delegate(), submit()],
        "analyst": [query("SELECT 1 AS n"), query(LOST_SQL), analyst_answer("E1")],
    }
    result, fake, events, report = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("error", "platform_unavailable")
    assert [(e["status"], e["evidence_id"]) for e in of_type(events, "tool_call")] == [
        ("ok", "E1"), ("PLATFORM_UNAVAILABLE", None)
    ]
    # No model request after the stop: the Analyst's answer and the Lead's submit are never requested.
    assert fake.unused() == {"lead": 1, "analyst": 1}
    assert result.counters.llm_calls == 3
    delegate_events = [(e["status"], e.get("stop_reason")) for e in of_type(events, "delegate")]
    assert delegate_events == [("started", None), ("stopped", "platform_unavailable")]
    # The harness report has no unreviewed numbers; the earlier evidence stays in the appendix.
    assert report["findings"] == []
    assert "E1" in result.report_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("scripts", "env", "expected_code", "expected_lines"),
    [
        ({"lead": [submit_refused()]}, {}, 0, ["Status: refused", "Stop reason: refused"]),
        ({"lead": [delegate(), submit()], "analyst": [query("SELECT 1 AS n"), analyst_answer("E1")]},
         {"MAX_LLM_CALLS": "2"}, 0, ["Status: partial", "Stop reason: budget_max_llm_calls"]),
        ({"lead": [delegate()]}, {"MCP_URL": CLOSED_PORT_URL}, 1,
         ["Status: error", "Stop reason: platform_unavailable"]),
    ],
)
def test_cli_prints_status_and_exit_code_without_raising(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    scripts: dict[str, list[Step]],
    env: dict[str, str],
    expected_code: int,
    expected_lines: list[str],
) -> None:
    fake = FakeLlm(scripts)
    settings = load_settings(make_env(**env))
    open_tools = open_mcp_tools if "MCP_URL" in env else fake_tools

    def fake_run(question: str, settings: Settings, *, run_dir: Path | None = None) -> RunResult:
        return run(question, settings, run_dir=run_dir, make_client=fake.client, open_tools=open_tools)

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "run", fake_run)
    code = cli.main([QUESTION, "--run-dir", str(tmp_path)])
    lines = capsys.readouterr().out.splitlines()
    assert code == expected_code
    assert lines[1:3] == expected_lines
    labels = [line.split(":")[0] for line in lines[3:]]
    assert labels == ([] if "refused" in expected_lines[1] else ["What happened", "Possible cause", "What to do"])


# ---------- recovery from transient model errors (SPEC §3.6) ----------

def one_cycle() -> dict[str, list[Step]]:
    """Delegate, review, submit: 6 counted model calls (Lead 3, Analyst 2, Critic 1)."""
    return {
        "lead": [delegate(), review(), submit()],
        "analyst": [query("SELECT 1 AS n"), analyst_answer("E1")],
        "critic": [verdict("accept", "E1")],
    }


def test_transient_model_error_is_sent_again_without_a_new_counted_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agents, "PROBE_INTERVAL_S", 0.01)
    result, fake, events, _ = run_case(tmp_path, one_cycle(), failures={"analyst": [None, 503]})
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert result.counters.llm_calls == 6
    [retry] = of_type(events, "llm_retry")
    assert (retry["agent"], retry["error"], retry["status_code"], retry["attempt"]) == (
        "analyst", "InternalServerError", 503, 1)
    assert [p["status"] for p in of_type(events, "llm_probe")] == ["ok"]
    resent = [(e["agent"], e["status"], e["attempts"]) for e in of_type(events, "llm_call") if "attempts" in e]
    assert resent == [("analyst", "ok", 2)]
    assert len(fake.requests["analyst"]) == 3 and fake.probes == {"analyst": 1}
    assert fake.requests["analyst"][1] == fake.requests["analyst"][2]  # the same request, sent again
    assert fake.unused() == {}


def test_fifth_attempt_can_still_save_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agents, "PROBE_INTERVAL_S", 0.01)
    result, fake, events, _ = run_case(tmp_path, one_cycle(), failures={"analyst": ["timeout"] * 4})
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert result.counters.llm_calls == 6  # resends are not new counted calls
    assert [e["attempt"] for e in of_type(events, "llm_retry")] == [1, 2, 3, 4]
    assert [e["attempts"] for e in of_type(events, "llm_call") if "attempts" in e] == [5]
    assert fake.unused() == {}
    printed = capsys.readouterr()
    assert printed.out == ""  # notices go to stderr only
    lines = printed.err.splitlines()
    assert len(lines) == 8  # a failure and an answered check for each of the 4 resends
    assert lines[0] == ("[analyst] Model request failed (no answer in time), attempt 1 of 5. "
                        "Attempt 2 starts when the model answers a check.")
    assert "attempt 4 of 5" in lines[6] and "Sending the request again" in lines[7]


def test_five_timeouts_of_one_request_stop_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agents, "PROBE_INTERVAL_S", 0.01)
    result, fake, events, _ = run_case(tmp_path, one_cycle(), failures={"lead": ["timeout"] * 5})
    assert (result.status, result.stop_reason) == ("partial", "budget_llm_timeout_s")
    assert len(of_type(events, "llm_retry")) == 4 and len(fake.requests["lead"]) == 5
    assert result.counters.llm_calls == 1


def test_recovery_time_does_not_count_toward_run_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agents, "PROBE_INTERVAL_S", 0.6)
    result, _, events, _ = run_case(tmp_path, one_cycle(), failures={"critic": [503, 503]}, RUN_TIMEOUT_S="1",
                                    LLM_RETRIES="2")  # two resends of one request
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert meta["elapsed_s"] > 1 and meta["llm_recovery_s"] >= 1.2  # wall time over RUN_TIMEOUT_S=1
    assert [e["attempts"] for e in of_type(events, "llm_call") if "attempts" in e] == [3]


def test_timeout_stops_the_run_when_the_model_does_not_answer_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agents, "PROBE_INTERVAL_S", 0.01)
    result, _, events, _ = run_case(tmp_path, one_cycle(), failures={"lead": ["timeout"]},
                                    probe_failures={"lead": ["timeout"] * 100}, LLM_RECOVERY_MAX_S="0.2")
    assert (result.status, result.stop_reason) == ("partial", "budget_llm_timeout_s")
    assert [e["error"] for e in of_type(events, "llm_retry")] == ["APITimeoutError"]
    probes = of_type(events, "llm_probe")
    assert probes and {(p["status"], p["error"]) for p in probes} == {("error", "APITimeoutError")}
    assert result.counters.llm_calls == 1


def test_non_transient_model_error_is_not_sent_again(tmp_path: Path) -> None:
    result, fake, events, _ = run_case(tmp_path, one_cycle(), failures={"lead": [400]})
    assert (result.status, result.stop_reason) == ("error", "model_error")
    assert of_type(events, "llm_retry") == [] and fake.probes == {}
    assert len(fake.requests["lead"]) == 1


def test_broken_reply_gets_its_json_error_not_errors_of_a_nested_object(tmp_path: Path) -> None:
    finding = {"claim": CLAIM, "value": 1, "unit": "rows", "evidence_ids": ["E1"]}
    broken = json.dumps({"findings": [finding], "limitations": []})[:-1] + "\n</tool_call>"  # never closed
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), say(broken), analyst_answer("E1")]
    result, fake, _, _ = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    correction = json.dumps(fake.requests["analyst"][2]["input"])
    assert "invalid JSON" in correction and "</tool_call>" in correction
    assert "unknown field" not in correction  # the nested finding object was not taken for the reply


# The Lead's first message: limits and budget plan (tuning round 4).
EVAL_BUDGET = {"MAX_ROUNDS": "4", "MAX_LLM_CALLS": "40", "MAX_TOOL_CALLS": "30",
               "CRITIC_MAX_QUERIES": "3", "ANALYST_MAX_TOOL_CALLS": "10"}


def budget_settings(**overrides: str) -> Settings:
    return load_settings(make_env(**{**EVAL_BUDGET, **overrides}))


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, 2),  # (30 - 3) // 10
        ({"MAX_TOOL_CALLS": "13"}, 1),
        ({"MAX_TOOL_CALLS": "12"}, 0),  # 10 + 3 does not fit in 12
        ({"MAX_TOOL_CALLS": "2"}, 0),  # fewer than the Critic's queries: 0, never negative
        ({"MAX_ROUNDS": "1", "MAX_TOOL_CALLS": "100"}, 1),  # MAX_ROUNDS bounds the estimate
    ],
)
def test_suggested_delegations_follows_the_tool_budget(overrides: dict[str, str], expected: int) -> None:
    assert agents.suggested_delegations(budget_settings(**overrides)) == expected


def test_suggested_delegations_does_not_divide_by_zero() -> None:
    # load_settings rejects 0; a Settings built directly still gets an estimate bounded by MAX_ROUNDS
    assert agents.suggested_delegations(replace(budget_settings(), analyst_max_tool_calls=0)) == 4


def test_lead_input_states_the_limits_and_a_budget_plan() -> None:
    text = agents.lead_input(QUESTION, budget_settings())
    assert text.startswith(f"Question: {QUESTION}\n\nLimits for this run: at most 4 delegations, ")
    for part in ("40 model requests shared across all agents", "30 counted data tool calls in total",
                 "When a limit is reached the run stops and the harness writes a partial report.",
                 "Each Analyst delegation can use up to 10 counted data tool calls.",
                 "Each Critic review can use up to 3 run_query calls; its other data tool calls also count",
                 "approximately 2 delegations can leave room for review; this is a planning estimate, not a limit."):
        assert part in text


@pytest.mark.parametrize(("max_llm_calls", "has_plan"), [("3", False), ("5", False), ("6", True)])
def test_budget_plan_needs_requests_for_one_full_cycle(max_llm_calls: str, has_plan: bool) -> None:
    text = agents.lead_input(QUESTION, budget_settings(MAX_LLM_CALLS=max_llm_calls))
    assert ("Plan your investigation" in text) is has_plan
    assert f"{max_llm_calls} model requests shared across all agents" in text
    assert "When a limit is reached the run stops and the harness writes a partial report." in text


def test_low_tool_budget_gets_no_estimate_and_counts_of_one_are_singular() -> None:
    none_fits = agents.lead_input(QUESTION, budget_settings(MAX_TOOL_CALLS="12"))
    assert "approximately" not in none_fits and "keep delegations small" in none_fits
    one_round = agents.lead_input(QUESTION, budget_settings(MAX_ROUNDS="1", CRITIC_MAX_QUERIES="1"))
    assert "at most 1 delegation, " in one_round and "up to 1 run_query call;" in one_round
    assert "approximately 1 delegation can leave room for review" in one_round

"""Offline tests of the stop explanations: one case per row of the SPEC §3.8 table."""

import json
from pathlib import Path
from typing import Any

import pytest

import investigator.agents as agents
from investigator.config import load_settings
from investigator.mcp_tools import open_mcp_tools
from investigator.stop_explanations import explain_stop
from tests.fake_llm import Outcome
from tests.test_config import KEY, make_env
from tests.test_orchestrator import CLOSED_PORT_URL, LOST_SQL, delegate, query, run_case, submit_refused

SETTINGS = load_settings(make_env())


def http(status: int) -> dict[str, Any]:
    return {"error": "APIStatusError", "status_code": status}


@pytest.mark.parametrize(
    ("stop_reason", "detail", "cause", "action"),
    [
        ("platform_unavailable", {"session_opened": False}, "container is not running", "http://127.0.0.1:8000/health"),
        ("platform_unavailable", {"session_opened": True}, "Unknown", "docker compose logs"),
        ("platform_unavailable", None, "Unknown", "docker compose logs"),
        ("data_version_mismatch", None, "may have changed", "Recreate the container"),
        *[("model_error", http(code), "API key", "LEHMUS_API_KEY") for code in (401, 403)],
        *[("model_error", http(code), "model id or URL may", "LEHMUS_MODEL") for code in (400, 404, 501)],
        ("model_error", {"error": "APIConnectionError", "status_code": None}, "Possibly the VPN", "Check the VPN"),
        *[("model_error", http(code), "busy or failing", "Wait") for code in (408, 429, 500, 503)],
        ("model_error", http(418), "Unknown", "trace.jsonl"),
        ("model_error", None, "Unknown", "trace.jsonl"),
        ("budget_llm_timeout_s", None, "Unknown", "Check the VPN"),
        ("budget_max_rounds", None, "not necessarily a fault", "raise MAX_ROUNDS"),
        ("budget_max_llm_calls", None, "not necessarily a fault", "raise MAX_LLM_CALLS"),
        ("budget_max_tool_calls", None, "not necessarily a fault", "raise MAX_TOOL_CALLS"),
        ("budget_run_timeout_s", None, "not necessarily a fault", "raise RUN_TIMEOUT_S"),
        ("budget_question_length", None, "too long", "Shorten the question"),
        ("budget_context_tokens", None, "more text", ".env cannot change it"),
        ("budget_reply_tokens", None, "longer reply", ".env cannot change it"),
        ("invalid_output", None, "output format", "once more"),
        ("gate_rejected", None, "did not fix", "once more"),
        ("internal_error", None, "Unknown", "trace.jsonl"),
        ("a_future_code", None, "Unknown", "trace.jsonl"),
        ("budget_future_limit", None, "Unknown", "trace.jsonl"),
    ],
)
def test_each_stop_reason_names_cause_and_action(
    stop_reason: str, detail: dict[str, Any] | None, cause: str, action: str
) -> None:
    explanation = explain_stop(stop_reason, detail, SETTINGS)
    assert explanation is not None
    assert cause in explanation.possible_cause
    assert action in explanation.what_to_do


@pytest.mark.parametrize("stop_reason", ["submitted", "refused"])
def test_accepted_report_has_no_explanation(stop_reason: str) -> None:
    assert explain_stop(stop_reason, None, SETTINGS) is None


def test_configured_limit_shows_its_value() -> None:
    explanation = explain_stop("budget_run_timeout_s", None, SETTINGS)
    assert explanation is not None and "RUN_TIMEOUT_S=600." in explanation.what_happened


def test_url_credentials_and_query_are_not_shown() -> None:
    settings = load_settings(make_env(MCP_URL=f"http://user:{KEY}@127.0.0.1:8000/mcp?token={KEY}"))
    explanation = explain_stop("platform_unavailable", {"session_opened": False}, settings)
    assert explanation is not None
    text = "\n".join(explanation.lines())
    assert KEY not in text and "user" not in text and "http://127.0.0.1:8000/mcp." in text


def explained(run_dir: Path) -> str:
    """The run's explanation from meta.json, after checking that report.md shows the same text."""
    explanation = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))["stop_explanation"]
    markdown = (run_dir / "report.md").read_text(encoding="utf-8")
    assert f"- What happened: {explanation['what_happened']}\n" in markdown
    assert f"- What to do: {explanation['what_to_do']}\n" in markdown
    return explanation["what_happened"]


@pytest.mark.parametrize(
    ("outcome", "expected"), [(401, "refused access (HTTP 401)"), (503, "could not answer (HTTP 503)")]
)
def test_run_records_the_http_status_behind_a_model_error(tmp_path: Path, outcome: Outcome, expected: str) -> None:
    result, _, _, _ = run_case(tmp_path, {}, failures={"lead": [outcome]}, LLM_RETRIES="0")
    assert result.stop_reason == "model_error"
    assert expected in explained(tmp_path)


def test_run_tells_a_closed_port_from_a_connection_lost_later(tmp_path: Path) -> None:
    run_case(tmp_path / "closed", {"lead": [delegate()]}, open_tools=open_mcp_tools, MCP_URL=CLOSED_PORT_URL)
    assert "Could not connect" in explained(tmp_path / "closed")
    run_case(tmp_path / "lost", {"lead": [delegate()], "analyst": [query(LOST_SQL)]})
    assert "during the run" in explained(tmp_path / "lost")


def test_later_error_does_not_replace_the_first_detail(tmp_path: Path) -> None:
    state = agents.InvestigationState(question="q")
    trace = agents.Trace(tmp_path / "second.jsonl", "r", KEY)
    agents.stop_run(state, trace, "lead", "model_error", "error", detail=http(401))
    agents.stop_run(state, trace, "lead", "internal_error", "error")
    assert (state.stop_reason, state.stop_detail) == ("model_error", http(401))


def test_accepted_run_writes_null_explanation(tmp_path: Path) -> None:
    run_case(tmp_path, {"lead": [submit_refused()]})
    assert json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))["stop_explanation"] is None
    assert "What happened" not in (tmp_path / "report.md").read_text(encoding="utf-8")

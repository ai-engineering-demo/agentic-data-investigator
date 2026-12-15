import json
from typing import Any

import pytest

from investigator.report import gate_errors, parse_report, render_markdown, validate_report
from investigator.state import Evidence, InvestigationState, Issue, Verdict


def make_report(**overrides: Any) -> dict[str, Any]:
    report = {
        "status": "complete",
        "question": "Sample question?",
        "assumptions": ["Sample assumption"],
        "metric_definitions": [{"name": "net revenue", "definition": "gross - discounts - refunds"}],
        "findings": [{"claim": "Sample claim", "value": 10.5, "unit": "EUR", "evidence_ids": ["E1"]}],
        "hypotheses": [{"text": "Sample hypothesis", "result": "supported", "evidence_ids": ["E1"]}],
        "data_quality": [],
        "limitations": [],
        "open_questions": [],
    }
    report.update(overrides)
    return report


def make_state(verdict: str | None = "accept") -> InvestigationState:
    state = InvestigationState(question="Sample question?")
    state.evidence["E1"] = Evidence(
        id="E1",
        agent="analyst",
        tool="run_query",
        args={"sql": "SELECT 1"},
        result={"ok": True, "row_count": 1},
        purpose="Sample purpose",
    )
    state.counters.rounds = 1
    if verdict:
        state.add_verdict(Verdict(verdict, [Issue("Sample claim", "Sample problem", ["E1"])], ["E1"]))
    return state


def test_valid_report_passes() -> None:
    report, errors = parse_report(json.dumps(make_report()))
    assert errors == []
    assert gate_errors(report, make_state()) == []


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"status": "error"}, "status: expected one of"),
        ({"extra": 1}, "extra: unknown field"),
        ({"findings": [{"claim": "c", "value": "10", "unit": "", "evidence_ids": []}]}, "findings[0].value"),
        ({"hypotheses": [{"text": "t", "result": "yes", "evidence_ids": []}]}, "hypotheses[0].result"),
        ({"data_quality": "none"}, "data_quality: expected a list"),
    ],
)
def test_schema_errors(overrides: dict[str, Any], expected: str) -> None:
    assert any(expected in error for error in validate_report(make_report(**overrides)))


def test_missing_field_and_invalid_json() -> None:
    report = make_report()
    del report["limitations"]
    assert validate_report(report) == ["limitations: missing"]
    parsed, errors = parse_report("```json\n{}\n```")
    assert parsed is None
    assert errors[0].startswith("report: invalid JSON")


def test_open_questions_default_preserves_gate_and_schema_checks() -> None:
    report = make_report()
    del report["open_questions"]
    parsed, errors = parse_report(json.dumps(report))
    assert not errors and parsed == {**report, "open_questions": []}
    assert gate_errors(parsed, make_state(verdict=None))[0].startswith("gate 1")
    for invalid in (None, "none", [1]):
        assert parse_report(json.dumps({**report, "open_questions": invalid}))[0] is None
    for name in report:
        incomplete = {key: value for key, value in report.items() if key != name}
        assert parse_report(json.dumps(incomplete))[0] is None


def test_gate_1_needs_a_verdict() -> None:
    errors = gate_errors(make_report(), make_state(verdict=None))
    assert len(errors) == 1 and errors[0].startswith("gate 1")


@pytest.mark.parametrize("section", ["findings", "hypotheses", "data_quality"])
def test_gate_2_unknown_evidence_id(section: str) -> None:
    items = {
        "findings": {"claim": "c", "value": 1, "unit": "", "evidence_ids": ["E9"]},
        "hypotheses": {"text": "t", "result": "unresolved", "evidence_ids": ["E9"]},
        "data_quality": {"issue": "i", "effect": "e", "evidence_ids": ["E9"]},
    }
    errors = gate_errors(make_report(**{section: [items[section]]}), make_state())
    assert errors == [f"gate 2: {section}[0] cites unknown evidence ID 'E9'"]


def test_gate_2_evidence_from_failed_call() -> None:
    state = make_state()
    state.evidence["E2"] = Evidence(
        id="E2",
        agent="analyst",
        tool="run_query",
        args={"sql": "DELETE FROM sales"},
        result={"ok": False, "error": {"code": "NOT_READ_ONLY", "message": "Rejected"}},
    )
    finding = {"claim": "c", "value": 1, "unit": "", "evidence_ids": ["E2"]}
    errors = gate_errors(make_report(findings=[finding]), state)
    assert errors == ["gate 2: findings[0] cites evidence ID 'E2' that is not a successful tool result"]


def test_gate_3_finding_without_evidence() -> None:
    finding = {"claim": "c", "value": None, "unit": "", "evidence_ids": []}
    errors = gate_errors(make_report(findings=[finding]), make_state())
    assert errors == ["gate 3: findings[0] has no evidence ID"]


def test_gate_4_reject_needs_delegation_or_partial() -> None:
    state = make_state(verdict="reject")
    errors = gate_errors(make_report(), state)
    assert len(errors) == 1 and errors[0].startswith("gate 4")
    assert gate_errors(make_report(status="partial"), state) == []
    state.counters.rounds += 1
    assert gate_errors(make_report(), state) == []


@pytest.mark.parametrize("status", ["refused", "inconclusive"])
def test_refused_and_inconclusive_skip_review_gates(status: str) -> None:
    empty = make_report(status=status, findings=[], hypotheses=[])
    assert gate_errors(empty, make_state(verdict=None)) == []
    assert gate_errors(make_report(status=status), make_state(verdict="reject")) == []
    finding = {"claim": "c", "value": 1, "unit": "", "evidence_ids": ["E9"]}
    errors = gate_errors(make_report(status=status, findings=[finding]), make_state(verdict=None))
    assert errors == ["gate 2: findings[0] cites unknown evidence ID 'E9'"]


def test_rendering_includes_stop_reason_and_evidence_appendix() -> None:
    state = make_state(verdict="revise")
    state.stop_reason = "budget_max_llm_calls"
    text = render_markdown(make_report(status="partial"), state)
    assert "- Stop reason: budget_max_llm_calls" in text
    assert "- Sample claim: 10.5 EUR [E1]" in text
    assert "- Review 1: revise" in text
    appendix = text.split("## Evidence appendix")[1]
    for part in ("### E1: run_query (analyst)", "- Row count: 1", "```sql\nSELECT 1\n```"):
        assert part in appendix

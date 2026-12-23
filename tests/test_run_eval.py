"""Offline tests of the evaluation runner's failure policy (SPEC §0.1 rule 5, §6).

`run_case` is replaced by a script of stop reasons, so no model, MCP server or network is used.
"""

import json
from pathlib import Path
from typing import Any

import pytest

import eval.run_eval as run_eval
from investigator.config import ConfigError
from investigator.orchestrator import RunResult
from investigator.state import Counters

STATUS = {"submitted": "complete", "refused": "refused", "invalid_output": "error", "model_error": "error",
          "internal_error": "error", "platform_unavailable": "error", "data_version_mismatch": "error",
          "budget_llm_timeout_s": "partial",
          "budget_max_llm_calls": "partial", "budget_max_tool_calls": "partial"}
SECRET = "test-secret-key"


def cases(*ids: str, expected: dict[str, str] | None = None) -> list[dict[str, Any]]:
    return [{"id": case_id, "env": {}, **({"expected_stop_reason": expected[case_id]}
                                          if expected and case_id in expected else {})} for case_id in ids]


class Script:
    """Stands in for `run_case`: each run ends with the next scripted stop reason, or raises."""

    def __init__(self, outcomes: list[str | Exception]) -> None:
        self.outcomes = list(outcomes)
        self.started: list[str] = []

    def __call__(self, case: dict[str, Any], repetition: int, results_dir: Path) -> RunResult:
        name = f"{case['id']}-r{repetition}"
        self.started.append(name)
        (results_dir / name).mkdir()
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return RunResult(results_dir / name, results_dir / name / "report.md", STATUS[outcome], outcome, Counters())


def evaluate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case_list: list[dict[str, Any]], runs: int,
             outcomes: list[str | Exception]) -> tuple[int, dict[str, Any], Script]:
    script = Script(outcomes)
    monkeypatch.setattr(run_eval, "run_case", script)
    code = run_eval.run_evaluation(case_list, runs, 0, tmp_path, SECRET)
    return code, json.loads((tmp_path / "eval.json").read_text(encoding="utf-8")), script


def classes(record: dict[str, Any]) -> list[str]:
    return [attempt["classification"] for attempt in record["attempts"]]


def test_one_invalid_output_does_not_lose_later_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, record, script = evaluate(tmp_path, monkeypatch, cases("A", "B", "C"), 1,
                                    ["submitted", "invalid_output", "submitted"])
    assert code == 0 and record["completed"] is True and "aborted" not in record
    assert script.started == ["A-r1", "B-r1", "C-r1"]
    assert classes(record) == ["normal", "run_failure", "normal"]
    assert record["attempts"][1] == {"run": "B-r1", "case_id": "B", "repetition": 1, "status": "error",
                                     "stop_reason": "invalid_output", "classification": "run_failure"}


def test_two_consecutive_invalid_outputs_trip_the_breaker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, record, script = evaluate(tmp_path, monkeypatch, cases("A", "B", "C"), 1,
                                    ["invalid_output", "invalid_output", "submitted"])
    assert code == 1 and record["completed"] is False
    assert record["aborted"] == "B-r1: invalid_output; circuit breaker: 2 consecutive runs ended with invalid_output"
    assert script.started == ["A-r1", "B-r1"] and len(record["attempts"]) == 2


def test_three_invalid_outputs_in_total_trip_the_breaker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outcomes = ["invalid_output", "submitted", "invalid_output", "budget_max_tool_calls", "invalid_output", "submitted"]
    code, record, script = evaluate(tmp_path, monkeypatch, cases("A", "B", "C"), 2, outcomes)
    assert code == 1
    assert record["aborted"] == "C-r1: invalid_output; circuit breaker: 3 runs ended with invalid_output"
    assert script.started == ["A-r1", "A-r2", "B-r1", "B-r2", "C-r1"]


def test_any_other_stop_reason_resets_the_consecutive_count() -> None:
    breaker = run_eval.Breaker()
    assert breaker.record("run_failure") is None
    assert breaker.record("normal") is None and (breaker.consecutive, breaker.total) == (0, 1)
    assert breaker.record("run_failure") is None and (breaker.consecutive, breaker.total) == (1, 2)
    assert breaker.record("run_failure") == "2 consecutive runs ended with invalid_output"


def test_invalid_outputs_apart_complete_the_evaluation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, record, _ = evaluate(tmp_path, monkeypatch, cases("A", "B"), 2,
                               ["invalid_output", "submitted", "invalid_output", "submitted"])
    assert code == 0 and record["completed"] is True
    assert classes(record) == ["run_failure", "normal", "run_failure", "normal"]


def test_expected_failures_of_s5_cases_neither_stop_nor_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    expected = {"P": "platform_unavailable", "L": "budget_max_llm_calls"}
    code, record, _ = evaluate(tmp_path, monkeypatch, cases("A", "P", "L", expected=expected), 1,
                               ["invalid_output", "platform_unavailable", "budget_max_llm_calls"])
    assert code == 0 and record["completed"] is True
    assert classes(record) == ["run_failure", "normal", "normal"]


@pytest.mark.parametrize("stop_reason", ["model_error", "internal_error", "budget_llm_timeout_s",
                                         "platform_unavailable", "data_version_mismatch"])
def test_systemic_stop_reason_stops_the_evaluation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop_reason: str
) -> None:
    code, record, script = evaluate(tmp_path, monkeypatch, cases("A", "B"), 1, [stop_reason, "submitted"])
    assert code == 1 and record["completed"] is False
    assert record["aborted"] == f"A-r1: {stop_reason}"
    assert classes(record) == ["systemic"] and script.started == ["A-r1"]


def test_platform_loss_expected_elsewhere_still_stops_an_ordinary_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, record, _ = evaluate(tmp_path, monkeypatch, cases("P", "A", expected={"P": "platform_unavailable"}), 1,
                               ["platform_unavailable", "platform_unavailable"])
    assert code == 1 and record["aborted"] == "A-r1: platform_unavailable"


def test_exception_in_the_runner_is_recorded_without_a_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, record, _ = evaluate(tmp_path, monkeypatch, cases("A", "B"), 1,
                               [RuntimeError(f"row counts not readable with key {SECRET}"), "submitted"])
    assert code == 1
    [attempt] = record["attempts"]
    assert attempt == {"run": "A-r1", "case_id": "A", "repetition": 1, "status": None, "stop_reason": None,
                       "classification": "systemic", "error": "RuntimeError: row counts not readable with key ***"}
    assert record["aborted"] == "A-r1: RuntimeError: row counts not readable with key ***"
    assert SECRET not in (tmp_path / "eval.json").read_text(encoding="utf-8")
    assert list(tmp_path.rglob("report.*")) == [] and list(tmp_path.rglob("meta.json")) == []


def test_eval_json_records_the_policy_and_each_attempt_as_it_happens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []
    script = Script(["submitted", "invalid_output"])

    def watching(case: dict[str, Any], repetition: int, results_dir: Path) -> RunResult:
        seen.append(len(json.loads((results_dir / "eval.json").read_text(encoding="utf-8"))["attempts"]))
        return script(case, repetition, results_dir)

    monkeypatch.setattr(run_eval, "run_case", watching)
    run_eval.run_evaluation(cases("A", "B"), 1, 0, tmp_path, SECRET)
    record = json.loads((tmp_path / "eval.json").read_text(encoding="utf-8"))
    assert seen == [0, 1]
    assert record["failure_policy"] == {
        "run_failure_stop_reasons": ["invalid_output"],
        "abort_stop_reasons": ["budget_llm_timeout_s", "data_version_mismatch", "internal_error", "model_error",
                               "platform_unavailable"],
        "abort_on": ["configuration error", "exception in the runner"],
        "max_consecutive_run_failures": 2,
        "max_run_failures": 3,
    }
    assert (record["runs_per_case"], record["pause_s"], record["cases"]) == (1, 0, ["A", "B"])
    assert record["scenarios"] == "scenarios.json"


def test_scenarios_option_accepts_only_a_file_in_eval(capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("../scenarios.json", "missing.json"):
        with pytest.raises(SystemExit):
            run_eval.main(["--runs", "1", "--scenarios", name])
        assert "--scenarios must name a file in eval/" in capsys.readouterr().err


def test_configuration_error_stops_before_any_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken() -> None:
        raise ConfigError("LEHMUS_API_KEY is not set")

    monkeypatch.setattr(run_eval, "get_settings", broken)
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    assert run_eval.main(["--runs", "1"]) == 1
    assert "Configuration error" in capsys.readouterr().err
    assert not (tmp_path / "results").exists()

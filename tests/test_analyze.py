"""Offline tests of the analyzer's scoring of failed runs and of the evaluation record (SPEC §6).

Run directories, cases and expected values are synthetic: no dataset facts or ground truth.
"""

import json
from pathlib import Path
from typing import Any

import pytest

import eval.analyze as analyze

CASE = {"id": "T1", "code_check": "category_monthly_net", "category": "Widgets",
        "human_checks": ["primary_contributor", "no_causal_overclaim"], "recorded_checks": [],
        "threshold": {"passes": 2, "of": 3}}
EXPECTED = {"category_without_duplicate": {"Widgets": {"october": {"net_revenue": 200.0},
                                                       "november": {"net_revenue": 150.0}}}}
TOLERANCE = 0.01
CORRECT = [200.0, 150.0]
ALL_PASS = {"primary_contributor": True, "no_causal_overclaim": True}
TOOL_CALL = {"event": "tool_call", "agent": "analyst", "tool": "run_query", "status": "ok", "evidence_id": "E1",
             "latency_ms": 5, "reused": False, "row_count": 1}


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def write_run(path: Path, stop_reason: str, status: str, values: list[float],
              events: list[dict[str, Any]] | None = None, case_id: str = "T1") -> Path:
    """A synthetic run directory: meta.json, report.json, trace.jsonl and eval_case.json."""
    path.mkdir(parents=True)
    findings = [{"claim": f"Widgets net revenue was {value:.2f}", "value": value, "unit": "EUR",
                 "evidence_ids": ["E1"]} for value in values]
    write_json(path / "meta.json", {"stop_reason": stop_reason, "status": status,
                                    "counters": {"rounds": 1, "llm_calls": 4, "tool_calls": 1}, "elapsed_s": 2.0})
    write_json(path / "report.json", {"status": status, "findings": findings, "hypotheses": [], "data_quality": []})
    write_json(path / "eval_case.json", {"case_id": case_id, "repetition": int(path.name.rsplit("-r", 1)[1]),
                                         "env": {}})
    lines = [TOOL_CALL, *(events or [])]
    (path / "trace.jsonl").write_text("".join(json.dumps(e) + "\n" for e in lines), encoding="utf-8")
    return path


def error_event(agent: str, stop_reason: str, status: str) -> dict[str, Any]:
    return {"event": "error", "agent": agent, "stop_reason": stop_reason, "status": status}


def score(path: Path, human: dict[str, bool]) -> analyze.RunMetrics:
    return analyze.score_run(path, CASE, EXPECTED, TOLERANCE, human)


# ---------- invalid_output always fails ----------

def test_invalid_output_fails_with_correct_findings_and_passing_human_checks(tmp_path: Path) -> None:
    path = write_run(tmp_path / "T1-r1", "invalid_output", "error", CORRECT,
                     [error_event("analyst", "invalid_output", "invalid_output")])
    metrics = score(path, ALL_PASS)
    assert metrics.result == analyze.FAIL
    assert metrics.detail == "invalid_output: always fail; both months within tolerance=True"
    assert all(number.within_tolerance for number in metrics.key_numbers)  # kept as diagnostics
    assert metrics.invalid_output_agent == "analyst"


def test_invalid_output_fails_with_missing_human_checks(tmp_path: Path) -> None:
    path = write_run(tmp_path / "T1-r1", "invalid_output", "error", CORRECT,
                     [error_event("lead", "invalid_output", "no_report")])
    metrics = score(path, {})
    assert metrics.result == analyze.FAIL and "human check missing" in metrics.detail
    assert metrics.invalid_output_agent == "lead"


def test_historical_model_error_keeps_its_old_scoring(tmp_path: Path) -> None:
    path = write_run(tmp_path / "T1-r1", "model_error", "error", CORRECT,
                     [error_event("analyst", "model_error", "invalid_output")])
    assert score(path, {}).result == analyze.PENDING
    assert score(path, ALL_PASS).result == analyze.PASS
    assert score(path, ALL_PASS).invalid_output_agent is None


@pytest.mark.parametrize(
    ("values", "human", "result"),
    [(CORRECT, ALL_PASS, analyze.PASS), (CORRECT, {}, analyze.PENDING),
     (CORRECT, {**ALL_PASS, "no_causal_overclaim": False}, analyze.FAIL), ([210.0, 150.0], ALL_PASS, analyze.FAIL)],
)
def test_partial_report_scoring_is_unchanged(tmp_path: Path, values: list[float], human: dict[str, bool],
                                             result: str) -> None:
    path = write_run(tmp_path / "T1-r1", "budget_max_tool_calls", "partial", values)
    assert score(path, human).result == result


def test_failed_run_stays_in_the_case_denominator(tmp_path: Path) -> None:
    runs = [score(write_run(tmp_path / "T1-r1", "submitted", "complete", CORRECT), ALL_PASS),
            score(write_run(tmp_path / "T1-r2", "submitted", "complete", CORRECT), ALL_PASS),
            score(write_run(tmp_path / "T1-r3", "invalid_output", "error", CORRECT), ALL_PASS)]
    [row] = analyze.scenario_rows(runs, {"T1": CASE})
    assert (row["runs"], row["passed"], row["failed"], row["threshold_result"]) == (3, 2, 1, "met")
    metrics = dict(analyze.metric_rows(runs, 0))
    assert metrics["Runs ended with invalid_output (always fail)"] == "33.3% (1/3) (unknown: 1)"


# ---------- recovery and correction counts ----------

def test_recoveries_and_corrections_are_counted_apart(tmp_path: Path) -> None:
    recovery = {"worker": "analyst", "action": "appended_outer_brace", "removed_suffix": "",
                "json_error": "Expecting ',' delimiter", "error_position": 10}
    events = [
        {"event": "delegate", "status": "ok", "recovery": {**recovery, "reply": "first"}},
        {"event": "review", "status": "ok", "recovery": {**recovery, "worker": "critic", "reply": "correction"},
         "corrected": True},
        {"event": "delegate", "status": "ok", "corrected": True},
        {"event": "delegate", "status": "ok"},
        {"event": "delegate", "status": "started"},
    ]
    metrics = score(write_run(tmp_path / "T1-r1", "submitted", "complete", CORRECT, events), ALL_PASS)
    assert (metrics.worker_recovered_first, metrics.worker_recovered_correction, metrics.worker_corrected) == (1, 1, 1)
    rows = dict(analyze.metric_rows([metrics], 0))
    assert rows["Worker results recovered by adding the outer `}` (first reply / correction reply)"] == "1 / 1"
    assert rows["Worker results accepted as written after one correction message"] == "1"
    assert rows["Runs ended with invalid_output (always fail)"] == "0.0% (0/1)"


# ---------- the evaluation record ----------

def test_evaluation_record_separates_attempted_finished_and_unexecuted(tmp_path: Path) -> None:
    write_run(tmp_path / "T1-r1", "invalid_output", "error", CORRECT)
    write_run(tmp_path / "T1-r2", "submitted", "complete", CORRECT)
    (tmp_path / "T2-r1").mkdir()  # attempted; the runner failed before meta.json
    write_json(tmp_path / "T2-r1" / "eval_case.json", {"case_id": "T2", "repetition": 1, "env": {}})
    attempts = [{"run": "T1-r1", "classification": "run_failure"}, {"run": "T1-r2", "classification": "normal"},
                {"run": "T2-r1", "classification": "systemic"}]
    write_json(tmp_path / "eval.json", {"runs_per_case": 2, "pause_s": 0, "cases": ["T1", "T2"],
                                        "failure_policy": {"max_run_failures": 3}, "attempts": attempts,
                                        "completed": False, "aborted": "T2-r1: RuntimeError: boom"})
    selected, _, skipped = analyze.select_runs([str(tmp_path)])
    record = analyze.evaluation_record(tmp_path.resolve(), selected)
    assert record["outcome"] == "aborted: T2-r1: RuntimeError: boom"
    assert record["run_failures"] == ["T1-r1"]
    assert record["cases"] == [
        {"case_id": "T1", "planned_runs": 2, "attempted_runs": 2, "finished_runs": 2,
         "attempted_not_finished_runs": 0, "unexecuted_runs": 0},
        {"case_id": "T2", "planned_runs": 2, "attempted_runs": 1, "finished_runs": 0,
         "attempted_not_finished_runs": 1, "unexecuted_runs": 1},
    ]
    assert skipped == ["T2-r1: no meta.json (run did not finish)"]


def test_evaluation_record_reads_an_eval_json_from_before_the_policy(tmp_path: Path) -> None:
    write_run(tmp_path / "T1-r1", "model_error", "error", CORRECT)
    write_json(tmp_path / "eval.json", {"runs_per_case": 1, "cases": ["T1", "T2"], "completed": False,
                                        "aborted": "T1-r1: model_error"})
    selected, _, _ = analyze.select_runs([str(tmp_path)])
    record = analyze.evaluation_record(tmp_path.resolve(), selected)
    assert record["outcome"] == "aborted: T1-r1: model_error"
    assert record["failure_policy"] is None and record["run_failures"] is None
    assert [(c["attempted_runs"], c["finished_runs"], c["unexecuted_runs"]) for c in record["cases"]] == [
        (1, 1, 0), (0, 0, 1)]
    lines = analyze.render_evaluation(record)
    assert "- Failure policy: not recorded (eval.json predates stage 9 failure isolation)" in lines


def test_evaluation_record_names_a_run_that_never_ended(tmp_path: Path) -> None:
    write_json(tmp_path / "eval.json", {"runs_per_case": 1, "cases": ["T1"], "completed": False})
    assert analyze.evaluation_record(tmp_path, [])["outcome"].startswith("not ended")


def test_analyze_writes_the_evaluation_section(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    eval_dir, results = tmp_path / "eval", tmp_path / "eval" / "results" / "20260101T000000Z"
    results.mkdir(parents=True)
    write_json(eval_dir / "scenarios.json", {"tolerance": TOLERANCE, "cases": [CASE]})
    write_json(eval_dir / "expected.json", EXPECTED)
    write_run(results / "T1-r1", "invalid_output", "error", CORRECT,
              [error_event("analyst", "invalid_output", "invalid_output")])
    write_json(results / "eval.json", {"runs_per_case": 3, "pause_s": 0, "cases": ["T1"], "failure_policy": {},
                                       "attempts": [{"run": "T1-r1", "classification": "run_failure"}],
                                       "completed": False, "aborted": "T1-r1: model_error"})
    write_json(results / "human_checks.json", [{"run": "T1-r1", "check": name, "pass": True} for name in ALL_PASS])
    monkeypatch.setattr(analyze, "EVAL_DIR", eval_dir)
    monkeypatch.setattr(analyze, "RESULTS_DIR", eval_dir / "results")
    assert analyze.main([str(results)]) == 0
    summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
    assert summary["evaluation"]["cases"][0]["unexecuted_runs"] == 2
    assert summary["runs"][0]["result"] == "fail"
    assert summary["scenarios"][0]["threshold_result"] == "fewer than 3 runs"
    out = capsys.readouterr().out
    assert out.startswith("## Evaluation\n") and "- Outcome: aborted: T1-r1: model_error" in out

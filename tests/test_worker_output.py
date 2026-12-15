"""Offline tests of worker output handling (SPEC A4): the outer-brace recovery, the one correction
message, and `invalid_output`. Synthetic replies only; no model or network is used."""

import json
from pathlib import Path
from typing import Any

import pytest

from investigator.agents import (
    RECOVERY_ACTION,
    check_reply,
    parse_analyst_result,
    parse_verdict,
    recover_outer_brace,
)
from investigator.state import Evidence, InvestigationState
from tests.fake_llm import say
from tests.test_orchestrator import CLAIM, analyst_answer, delegate, of_type, one_cycle, query, review, run_case, submit

TAGS = "\n</parameter>\n</function>\n</tool_call>"  # the closing sequence allowed after the object
FINDING = {"claim": CLAIM, "value": 1, "unit": "rows", "evidence_ids": ["E1"]}
ANALYST = {"findings": [FINDING], "limitations": ["Only one test table was read."]}
VERDICT = {"verdict": "accept", "issues": [], "checked_evidence_ids": ["E1"]}


def state() -> InvestigationState:
    result = InvestigationState(question="Why did the test metric change?")
    for number in (1, 2):
        evidence_id = f"E{number}"
        result.evidence[evidence_id] = Evidence(evidence_id, "analyst", "run_query", {"sql": "SELECT 1 AS n"},
                                                {"rows": [[1]]})
    return result


def cut(data: dict[str, Any] | str) -> str:
    """The JSON text of `data` without its last character, the outer `}`."""
    text = data if isinstance(data, str) else json.dumps(data)
    assert text.endswith("}")
    return text[:-1]


# ---------- recover_outer_brace: what it repairs ----------

def test_valid_json_is_left_unchanged() -> None:
    text = json.dumps(ANALYST)
    assert recover_outer_brace(text) is None
    record: dict[str, Any] = {}
    result, errors, recovery = check_reply(text, parse_analyst_result, state(), record)
    assert result is not None and errors == [] and recovery is None and record == {}


def test_single_missing_outer_brace_is_added() -> None:
    text = cut(ANALYST)
    repaired, recovery = recover_outer_brace(text)
    assert repaired == json.dumps(ANALYST)
    assert recovery == {"action": RECOVERY_ACTION, "removed_suffix": "",
                        "json_error": "Expecting ',' delimiter", "error_position": len(text)}
    result, errors = parse_analyst_result(repaired, state(), True)
    assert errors == [] and result.limitations == ANALYST["limitations"] and result.defaulted_fields == []


def test_missing_brace_before_the_closing_tool_call_tags_is_added() -> None:
    repaired, recovery = recover_outer_brace(cut(ANALYST) + TAGS + "\n")
    assert repaired == json.dumps(ANALYST)
    assert recovery["removed_suffix"] == TAGS + "\n"


def test_missing_brace_inside_a_markdown_fence_is_added() -> None:
    repaired, recovery = recover_outer_brace("```json\n" + cut(VERDICT) + "\n```")
    assert repaired == json.dumps(VERDICT) and recovery["removed_suffix"] == "\n```"


def test_brackets_and_escaped_quotes_inside_strings_are_text() -> None:
    claim = 'Rows {a} and [b] are "quoted", a backslash \\ ends here: }'
    data = {"findings": [{**FINDING, "claim": claim}], "limitations": ["Ends with ]"]}
    repaired, _ = recover_outer_brace(cut(data))
    result, errors = parse_analyst_result(repaired, state(), True)
    assert errors == [] and result.findings[0].claim == claim and result.limitations == ["Ends with ]"]


# ---------- recover_outer_brace: what it refuses ----------

@pytest.mark.parametrize(
    "text",
    [
        pytest.param(json.dumps(ANALYST)[:-3] + "}", id="missing ] of a nested list"),
        pytest.param('{"findings": [{"claim": "c", "value": 1, "unit": "rows", "evidence_ids": ["E1"]',
                     id="missing nested } and ]"),
        pytest.param('{"verdict": "accept", "detail": {"a": "b"', id="two } missing"),
        pytest.param('{"findings": [{"claim": "c"]', id="mismatched closer"),
        pytest.param('{"verdict": "acc', id="unfinished string"),
        pytest.param('{"verdict": "accept\\', id="unfinished escape"),
        pytest.param(cut(VERDICT) + ",", id="trailing comma"),
        pytest.param('{"verdict": "accept", "issues":', id="dangling colon"),
        pytest.param('{"verdict": "accept", "issues": [], "checked_evidence_ids"', id="key without value"),
        pytest.param('{"verdict": "accept", "count": 1', id="number may be cut"),
        pytest.param(cut(VERDICT) + "\nI checked every claim.", id="unexplained text after"),
        pytest.param(cut(VERDICT) + TAGS + "\nmore", id="text after the tags"),
        pytest.param(cut(VERDICT) + "\n</tool_call>", id="part of the tag sequence"),
        pytest.param(cut(VERDICT) + "\n</tool_call>\n</function>\n</parameter>", id="tags in another order"),
        pytest.param(cut(VERDICT) + "\n```", id="closing fence without an opening one"),
        pytest.param(json.dumps(VERDICT) + "}", id="one brace too many"),
        pytest.param("no JSON here", id="no object"),
    ],
)
def test_other_defects_are_not_recovered(text: str) -> None:
    assert recover_outer_brace(text) is None


@pytest.mark.parametrize(
    ("text", "error"),
    [
        (cut({"findings": [FINDING]}), "limitations: missing"),  # no default for a recovered reply
        (cut({**ANALYST, "notes": "x"}), "notes: unknown field"),
        (cut(ANALYST) + ', "limitations": []', "duplicate key 'limitations'"),
        (cut(json.dumps(ANALYST).replace('"unit": "rows"', '"unit": "rows", "unit": "rows"')), "duplicate key 'unit'"),
        (cut({**ANALYST, "limitations": "none"}), "limitations: expected"),
        (cut({"findings": [{**FINDING, "evidence_ids": ["E9"]}], "limitations": []}), "unknown evidence ID 'E9'"),
    ],
)
def test_recovered_analyst_reply_is_fully_validated(text: str, error: str) -> None:
    record: dict[str, Any] = {}
    result, errors, recovery = check_reply(text, parse_analyst_result, state(), record)
    assert result is None and recovery is None
    assert errors and all("invalid JSON" in e for e in errors)  # the correction names the reply as written
    assert record["recovery"]["accepted"] is False
    assert any(error in e for e in record["recovery"]["errors"])


def test_omitted_limitations_still_defaults_in_complete_json() -> None:
    result, errors = parse_analyst_result(json.dumps({"findings": [FINDING]}), state())
    assert errors == [] and result.limitations == [] and result.defaulted_fields == ["limitations"]


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({**VERDICT, "verdict": "maybe"}, "verdict"),
        ({**VERDICT, "checked_evidence_ids": ["E9"]}, "unknown evidence ID 'E9'"),
        ({**VERDICT, "score": "high"}, "score: unknown field"),
    ],
)
def test_recovered_verdict_is_fully_validated(data: dict[str, Any], error: str) -> None:
    record: dict[str, Any] = {}
    result, _, _ = check_reply(cut(data), parse_verdict, state(), record)
    assert result is None and any(error in e for e in record["recovery"]["errors"])


def test_a_nested_object_is_never_taken_as_the_reply() -> None:
    text = cut({"answer": ANALYST})  # the inner object is valid, the outer one has unknown keys
    record: dict[str, Any] = {}
    result, _, _ = check_reply(text, parse_analyst_result, state(), record)
    assert result is None and "answer: unknown field" in record["recovery"]["errors"]


# ---------- in a run: model requests, trace, the Lead's view ----------

def analyst_reply(data: dict[str, Any]) -> str:
    return cut(data) + TAGS


def delegate_ok(events: list[dict[str, Any]]) -> dict[str, Any]:
    [event] = [e for e in of_type(events, "delegate") if e["status"] == "ok"]
    return event


def test_recovery_of_the_first_reply_sends_no_correction(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), say(analyst_reply({"findings": [FINDING], "limitations": []}))]
    result, fake, events, _ = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert len(fake.requests["analyst"]) == 2 and fake.unused() == {}
    recovery = delegate_ok(events)["recovery"]
    assert {k: recovery[k] for k in ("worker", "reply", "action", "removed_suffix")} == {
        "worker": "analyst", "reply": "first", "action": RECOVERY_ACTION, "removed_suffix": TAGS}
    assert recovery["json_error"] and isinstance(recovery["error_position"], int)
    assert "corrected" not in delegate_ok(events)
    lead_view = json.dumps(fake.requests["lead"][1:])
    assert RECOVERY_ACTION not in lead_view and "removed_suffix" not in lead_view  # trace only


def test_recovery_of_the_correction_reply_makes_no_further_request(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), say("The metric is 1."),
                          say(analyst_reply({"findings": [FINDING], "limitations": []}))]
    result, fake, events, _ = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert len(fake.requests["analyst"]) == 3
    event = delegate_ok(events)
    assert event["corrected"] is True and event["recovery"]["reply"] == "correction"


def test_correction_accepted_as_written_is_marked_corrected_only(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["analyst"] = [query("SELECT 1 AS n"), say("The metric is 1."), analyst_answer("E1")]
    _, fake, events, _ = run_case(tmp_path, scripts)
    event = delegate_ok(events)
    assert event["corrected"] is True and "recovery" not in event
    correction = json.dumps(fake.requests["analyst"][2]["input"])
    assert "Your final message was not valid" in correction


def test_critic_reply_is_recovered_too(tmp_path: Path) -> None:
    scripts = one_cycle()
    scripts["critic"] = [say(cut(VERDICT) + TAGS)]
    result, fake, events, _ = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("complete", "submitted")
    assert len(fake.requests["critic"]) == 1
    [event] = [e for e in of_type(events, "review") if e["status"] == "ok"]
    assert event["recovery"]["worker"] == "critic" and event["recovery"]["reply"] == "first"


def test_reply_still_invalid_after_correction_ends_the_run_with_invalid_output(tmp_path: Path) -> None:
    broken = cut({"findings": [FINDING]}) + TAGS  # recoverable syntax, but `limitations` is missing
    scripts = {"lead": [delegate(), review(), submit()], "analyst": [query("SELECT 1 AS n"), say(broken), say(broken)]}
    result, fake, events, report = run_case(tmp_path, scripts)
    assert (result.status, result.stop_reason) == ("error", "invalid_output")
    assert len(fake.requests["analyst"]) == 3  # one answer, one correction, nothing more
    assert fake.unused() == {"lead": 2}
    [error] = of_type(events, "error")
    assert (error["agent"], error["status"], error["stop_reason"]) == ("analyst", "invalid_output", "invalid_output")
    assert error["message"].startswith("first reply: invalid JSON")
    assert [reply["recovery"]["accepted"] for reply in error["replies"]] == [False, False]
    assert all("limitations: missing" in reply["recovery"]["errors"] for reply in error["replies"])
    assert report["status"] == "error" and report["findings"] == []


def test_lead_ending_without_submit_report_is_invalid_output(tmp_path: Path) -> None:
    result, _, events, _ = run_case(tmp_path, {"lead": [say("The metric is 1.")]})
    assert (result.status, result.stop_reason) == ("error", "invalid_output")
    [error] = of_type(events, "error")
    assert (error["agent"], error["status"]) == ("lead", "no_report")

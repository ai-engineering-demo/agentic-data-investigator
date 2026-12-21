"""Report JSON validation, submission gates and markdown rendering (SPEC §3.6, §4.4).

The model writes JSON; only this module writes markdown.
"""

import json
import math
from dataclasses import asdict
from collections.abc import Callable, Mapping
from typing import Any

from investigator.state import Evidence, Finding, InvestigationState, Issue

MODEL_STATUSES = ("complete", "partial", "inconclusive", "refused")  # "error" is harness-only
HYPOTHESIS_RESULTS = ("supported", "rejected", "unresolved")

Check = Callable[[Any], bool]


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _is_value(value: Any) -> bool:
    """A finite number, or null for a finding without a number."""
    if value is None:
        return True
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _is_text_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


TEXT: tuple[Check, str] = (_is_text, "a string")
TEXT_LIST: tuple[Check, str] = (_is_text_list, "a list of strings")
VALUE: tuple[Check, str] = (_is_value, "a number or null")


def _one_of(options: tuple[str, ...]) -> tuple[Check, str]:
    return (lambda value: value in options, f"one of {', '.join(options)}")


# Top-level lists of objects: field name -> fields of each item.
OBJECT_LISTS: dict[str, dict[str, tuple[Check, str]]] = {
    "metric_definitions": {"name": TEXT, "definition": TEXT},
    "findings": {"claim": TEXT, "value": VALUE, "unit": TEXT, "evidence_ids": TEXT_LIST},
    "hypotheses": {"text": TEXT, "result": _one_of(HYPOTHESIS_RESULTS), "evidence_ids": TEXT_LIST},
    "data_quality": {"issue": TEXT, "effect": TEXT, "evidence_ids": TEXT_LIST},
}
SCALAR_FIELDS: dict[str, tuple[Check, str]] = {
    "status": _one_of(MODEL_STATUSES),
    "question": TEXT,
    "assumptions": TEXT_LIST,
    "limitations": TEXT_LIST,
    "open_questions": TEXT_LIST,
}


def _field_errors(data: Mapping[str, Any], fields: Mapping[str, tuple[Check, str]], where: str) -> list[str]:
    errors = []
    for name, (is_valid, expected) in fields.items():
        if name not in data:
            errors.append(f"{where}{name}: missing")
        elif not is_valid(data[name]):
            errors.append(f"{where}{name}: expected {expected}")
    return errors


def validate_report(data: Any) -> list[str]:
    """Return schema errors; an empty list means the report has the §4.4 shape."""
    if not isinstance(data, dict):
        return ["report: expected a JSON object"]
    errors = _field_errors(data, SCALAR_FIELDS, "")
    errors += [f"{name}: unknown field" for name in data if name not in SCALAR_FIELDS and name not in OBJECT_LISTS]
    for name, fields in OBJECT_LISTS.items():
        items = data.get(name)
        if not isinstance(items, list):
            errors.append(f"{name}: {'expected a list' if name in data else 'missing'}")
            continue
        for index, item in enumerate(items):
            where = f"{name}[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{where}: expected an object")
                continue
            errors += _field_errors(item, fields, f"{where}.")
            errors += [f"{where}.{key}: unknown field" for key in item if key not in fields]
    return errors


def parse_report(
    report_json: str, *, defaulted_fields: list[str] | None = None,
    monthly: Mapping[str, Finding] | None = None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Expand exact reviewed claims before normal report validation."""
    try:
        data = json.loads(report_json)
    except json.JSONDecodeError as error:
        return None, [f"report: invalid JSON ({error})"]
    if isinstance(data, dict) and "open_questions" not in data:
        data["open_questions"] = []
        if defaulted_fields is not None:
            defaulted_fields.append("open_questions")
    if monthly and isinstance(data, dict) and isinstance(data.get("findings"), list):
        data["findings"] = [asdict(monthly[item]) if isinstance(item, str) and item in monthly else item
                            for item in data["findings"]]
    errors = validate_report(data)
    if errors:
        return None, errors
    if monthly:
        for index, item in enumerate(data["findings"]):
            reviewed = monthly.get(item["claim"])
            ids = item["evidence_ids"]
            if (reviewed and len(ids) == 1 and ids[0] in reviewed.evidence_ids
                    and item["value"] == reviewed.value and item["unit"] == reviewed.unit):
                item["evidence_ids"] = reviewed.evidence_ids.copy()
                if defaulted_fields is not None:
                    defaulted_fields.append(f"findings[{index}].evidence_ids")
    return data, []


def gate_errors(report: Mapping[str, Any], state: InvestigationState) -> list[str]:
    """Return the failed gates of a schema-valid report (SPEC §3.6).

    Evidence gates (2, 3) apply to every status; review gates (1, 4) to `complete` only.
    """
    errors = []
    complete = report["status"] == "complete"
    if complete and not state.verdicts:
        errors.append("gate 1: status 'complete' needs at least one Critic verdict; call request_review")
    for name in ("findings", "hypotheses", "data_quality"):
        for index, item in enumerate(report[name]):
            for evidence_id in item["evidence_ids"]:
                evidence = state.evidence.get(evidence_id)
                source = f"gate 2: {name}[{index}]"
                if evidence is None:
                    errors.append(f"{source} cites unknown evidence ID '{evidence_id}'")
                elif evidence.result.get("ok") is not True:
                    errors.append(f"{source} cites evidence ID '{evidence_id}' that is not a successful tool result")
    errors += [
        f"gate 3: findings[{index}] has no evidence ID"
        for index, finding in enumerate(report["findings"])
        if not finding["evidence_ids"]
    ]
    latest = state.verdicts[-1].verdict if state.verdicts else None
    if complete and latest in ("revise", "reject") and not state.delegated_since_last_verdict():
        errors.append(
            f"gate 4: the latest verdict is '{latest}'; delegate a corrective task, "
            "or request another review, or submit status 'partial'"
        )
    return errors


def _inline(text: str) -> str:
    """Keep model text on one line so it cannot break the report structure."""
    return " ".join(text.split())


def _cited(evidence_ids: list[str]) -> str:
    return f" [{', '.join(evidence_ids)}]" if evidence_ids else " [no evidence]"


def _section(title: str, lines: list[str]) -> list[str]:
    return ["", f"## {title}", "", *(lines or ["None."])]


def _finding_line(finding: Mapping[str, Any]) -> str:
    value = ""
    if finding["value"] is not None:
        value = f": {finding['value']} {_inline(finding['unit'])}".rstrip()
    return f"- {_inline(finding['claim'])}{value}{_cited(finding['evidence_ids'])}"


def format_issue(issue: Issue) -> str:
    """Keep the Critic's citations with the issue wherever it appears."""
    return f"{_inline(issue.claim)}: {_inline(issue.problem)}{_cited(issue.evidence_ids)}"


def _verdict_lines(state: InvestigationState) -> list[str]:
    lines = []
    for number, verdict in enumerate(state.verdicts, start=1):
        lines.append(f"- Review {number}: {verdict.verdict}")
        lines += [f"  - {format_issue(issue)}" for issue in verdict.issues]
    return lines


def _evidence_lines(evidence: Evidence) -> list[str]:
    lines = [f"### {evidence.id}: {evidence.tool} ({evidence.agent})", ""]
    if evidence.purpose:
        lines.append(f"- Purpose: {_inline(evidence.purpose)}")
    args = [f"{name}={value!r}" for name, value in evidence.args.items() if name != "sql"]
    if args:
        lines.append(f"- Arguments: {', '.join(args)}")
    elif not evidence.args:
        lines.append("- Arguments: none")
    if "row_count" in evidence.result:
        lines.append(f"- Row count: {evidence.result['row_count']}")
    if "sql" in evidence.args:
        lines += ["", "```sql", str(evidence.args["sql"]).strip(), "```"]
    return [*lines, ""]


def render_markdown(report: Mapping[str, Any], state: InvestigationState) -> str:
    """Render a report plus stop reason, counters, verdicts and the evidence appendix."""
    counters = state.counters
    lines = [
        "# Investigation report",
        "",
        f"- Question: {_inline(report['question'])}",
        f"- Status: {report['status']}",
        f"- Stop reason: {state.stop_reason or 'unknown'}",
    ]
    lines += _section("Assumptions", [f"- {_inline(text)}" for text in report["assumptions"]])
    lines += _section(
        "Metric definitions",
        [f"- {_inline(m['name'])}: {_inline(m['definition'])}" for m in report["metric_definitions"]],
    )
    lines += _section("Findings", [_finding_line(finding) for finding in report["findings"]])
    lines += _section(
        "Hypotheses",
        [f"- {h['result']}: {_inline(h['text'])}{_cited(h['evidence_ids'])}" for h in report["hypotheses"]],
    )
    lines += _section(
        "Data quality",
        [
            f"- {_inline(d['issue'])} (effect: {_inline(d['effect'])}){_cited(d['evidence_ids'])}"
            for d in report["data_quality"]
        ],
    )
    lines += _section("Critic verdicts", _verdict_lines(state))
    lines += _section("Limitations", [f"- {_inline(text)}" for text in report["limitations"]])
    lines += _section("Open questions", [f"- {_inline(text)}" for text in report["open_questions"]])
    lines += _section(
        "Run counters",
        [
            f"- Delegation rounds (calls to the Analyst): {counters.rounds}",
            f"- LLM calls (model requests, retries included): {counters.llm_calls}",
            f"- Tool calls (data tool calls by the workers): {counters.tool_calls}",
        ],
    )
    appendix = [line for evidence in state.evidence.values() for line in _evidence_lines(evidence)]
    lines += _section("Evidence appendix", appendix)
    return "\n".join(lines).rstrip() + "\n"

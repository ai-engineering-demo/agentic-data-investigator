"""Code verification of EUR amounts (SPEC §10.3.1), independent of model, MCP and course fixtures."""

from typing import Any

import pytest

from investigator.revenue import duplicate_amount, text_amounts, verified_pair, verify_amounts
from investigator.state import Evidence, InvestigationState

VERSION = "batch-test"


@pytest.fixture
def state() -> InvestigationState:
    state = InvestigationState(question="How did the monthly amounts change?", data_version=VERSION)
    analyst = {"ok": True, "data_version": VERSION, "truncated": False,
               "columns": ["sale_month", "category", "net_revenue"],
               "rows": [["2024-01", "Tools", 0.3], ["2024-02", "Tools", 0.1], ["2024-02", "ALL", 0.8]]}
    critic = {"ok": True, "data_version": VERSION, "truncated": False,
              "columns": ["m", "jan_net", "feb_net"], "rows": [["Tools", 0.3, 0.1]]}
    state.evidence["E1"] = Evidence("E1", "analyst", "run_query", {"sql": "SELECT a FROM sales"}, analyst)
    state.evidence["E2"] = Evidence("E2", "critic", "run_query", {"sql": "SELECT b FROM sales"}, critic)
    return state


def finding(**changes: Any) -> dict[str, Any]:
    return {"claim": "Tools net revenue in February 2024", "value": 0.1, "unit": "EUR",
            "evidence_ids": ["E1"]} | changes


@pytest.mark.parametrize("changes", [
    {},                                                      # one cell in each result
    {"claim": "Tools net revenue 2024-01", "value": 0.3},    # YYYY-MM label
    {"claim": "Tools change from Jan to Feb", "value": -0.2},  # Analyst column difference, Critic row difference
    {"evidence_ids": ["E2"]},                                # citing only the Critic still finds the Analyst
    {"unit": " eur "},
])
def test_verified_amounts(state: InvestigationState, changes: dict[str, Any]) -> None:
    assert verified_pair(finding(**changes), state) == ["E1", "E2"]


@pytest.mark.parametrize("changes", [
    {"value": 0.8},                                   # Critic never reproduced the overall total
    {"value": 0.12},                                  # wrong amount
    {"claim": "Tools net revenue in March 2024"},     # matched row is labeled with another month
    {"unit": "USD"},
    {"value": None},
    {"evidence_ids": ["E9"]},                         # neither result is cited
])
def test_unverified_amounts(state: InvestigationState, changes: dict[str, Any]) -> None:
    assert verified_pair(finding(**changes), state) == []


@pytest.mark.parametrize("issue", ["truncated", "failed", "version", "same_sql", "tool", "no_critic"])
def test_results_that_cannot_verify(state: InvestigationState, issue: str) -> None:
    critic = state.evidence["E2"]
    match issue:
        case "truncated":
            critic.result["truncated"] = True
        case "failed":
            critic.result["ok"] = False
        case "version":
            critic.result["data_version"] = "batch-other"
        case "same_sql":
            critic.args["sql"] = "select  a from SALES;"
        case "tool":
            critic.tool = "get_table_sample"
        case "no_critic":
            critic.agent = "analyst"
    assert verified_pair(finding(), state) == []


def test_amounts_round_to_cents_before_matching(state: InvestigationState) -> None:
    state.evidence["E2"].result["rows"] = [["Tools", 0.3, 0.1000004]]
    assert verified_pair(finding(), state) == ["E1", "E2"]


def test_verify_amounts_labels_only_eur_findings(state: InvestigationState) -> None:
    report = {"findings": [finding(), finding(value=0.8), finding(claim="Rows", value=3, unit="rows")]}
    verify_amounts(report, state)
    first, second, third = report["findings"]
    assert (first["verified"], first["verified_by"]) == (True, ["E1", "E2"])
    assert (second["verified"], second["verified_by"]) == (False, [])
    assert "verified" not in third


@pytest.mark.parametrize(("claim", "expected"), [
    ("Net fell from €1,234.50 to EUR 1,000.00, a change of −234.50", [1234.5, 1000.0, -234.5]),
    ("Sales fell 39.93% to 1,000.00 and stayed at 1,000.00", [1000.0]),   # no percentages, no repeats
    ("Units fell from 55 to 36 between 2024-01-01 and 2024-02-01", []),    # counts and dates
    ("Tools net revenue 2024-01 was €12", [12.0]),
])
def test_text_amounts(claim: str, expected: list[float]) -> None:
    assert text_amounts(claim) == expected


def test_one_row_grounds_a_signed_sum_of_up_to_three_cells(state: InvestigationState) -> None:
    # gross 1.00 - discounts 0.20 - refunds 0.10 = net 0.70; four terms are out of scope.
    state.evidence["E2"].result["rows"] = [["Tools", "2024-02", 1.0, 0.2, 0.1, 0.05]]
    state.evidence["E1"].result["rows"].append(["2024-02", "Tools", 0.7])
    assert verified_pair(finding(value=0.7), state) == ["E1", "E2"]
    assert verified_pair(finding(value=0.65), state) == []
    assert verified_pair(finding(value=-0.3), state) == []  # at least one term must be positive


def test_verify_amounts_records_amounts_from_value_and_text(state: InvestigationState) -> None:
    claim = "Tools net revenue fell from €0.30 in January to €0.10 in February 2024 (0.12 elsewhere)"
    report = {"findings": [finding(claim=claim, value=-0.2),
                           finding(claim="Tools February 2024 rows: 0.10", value=3, unit="rows")]}
    verify_amounts(report, state)
    first, second = report["findings"]
    assert (first["verified"], first["verified_amounts"]) == (True, [-0.2, 0.3, 0.1])
    assert "verified" not in second and second["verified_amounts"] == [0.1]


def test_duplicate_amount_detects_money_only() -> None:
    assert duplicate_amount({"claim": "Duplicates added EUR 240", "unit": ""})
    assert duplicate_amount({"claim": "Duplicate impact", "unit": "EUR"})
    assert not duplicate_amount({"claim": "Duplicate sale IDs", "unit": "rows"})

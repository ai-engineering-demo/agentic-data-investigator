"""Portfolio revenue checks independent of model, MCP and course fixtures."""

from typing import Any

import pytest

from investigator.revenue import missing_monthly_columns, monthly_sources, prose_amounts, revenue_errors
from investigator.state import Evidence, InvestigationState, Verdict


@pytest.fixture
def state() -> InvestigationState:
    state = InvestigationState(question="How did the monthly amounts change?")
    for key, role, sql in (("E1", "analyst", "SELECT sum(amount) FROM sales"),
                           ("E2", "critic", "SELECT sum(price) - sum(discount) FROM sales")):
        result = {
            "ok": True,
            "columns": ["category", "sale_month", "net_revenue", "currency"],
            "rows": [
                ["Tools", "2024-02", 0.1, "EUR"],
                ["Tools", "2024-01", 0.3, "EUR"],
                ["ALL", "2024-02", 0.8, "EUR"],
            ],
            "truncated": False,
        }
        state.evidence[key] = Evidence(key, role, "run_query", {"sql": sql}, result)
    return state


def report(**changes: Any) -> dict[str, Any]:
    finding = {
        "claim": "net_revenue_change | 2024-01 | 2024-02 | Tools",
        "value": -0.2,
        "unit": "EUR",
        "evidence_ids": ["E1", "E2"],
    }
    return {"findings": [finding | changes]}


def test_difference_in_cents_and_explicit_total(state: InvestigationState) -> None:
    assert not revenue_errors(report(), state)
    assert not revenue_errors(report(claim="net_revenue | 2024-02 | ALL", value=0.8), state)
    assert not revenue_errors(report(claim="net_revenue | 2024-02 | Tools", value=0.1), state)


@pytest.mark.parametrize("changes", [
    {"claim": "net_revenue | 2024-01 | Tools", "value": 0.1},
    {"claim": "net_revenue | 2024-02 | ALL", "value": 0.1},
    {"claim": "net_revenue | 2024-02 | Other", "value": 0.1},
    {"claim": "net_revenue | 2024-13 | Tools"},
    {"claim": "net_revenue_change | 2024-02 | 2024-01 | Tools"},
    {"claim": "net_revenue_change | 2024-01 | 2024-03 | Tools"},
    {"claim": "Revenue dropped."},
    {"claim": "gross_revenue | 2024-01 | Tools"},
    {"unit": "USD"},
    {"value": 0.2},
    {"value": -0.201},
    {"value": None},
    {"evidence_ids": ["E1"]},
    {"evidence_ids": ["E1", "E1"]},
    {"evidence_ids": ["E1", "E3"]},
])
def test_unverified_finding(state: InvestigationState, changes: dict[str, Any]) -> None:
    errors = revenue_errors(report(**changes), state)
    assert len(errors) == 1 and errors[0].startswith("findings[0] unverified:")


@pytest.mark.parametrize("issue", ["duplicate", "currency", "missing", "truncated", "failed", "same_delta",
                                   "fractional_cent", "alias", "tool", "same_query", "same_role"])
def test_invalid_critic_result(state: InvestigationState, issue: str) -> None:
    second = state.evidence["E2"]
    rows = second.result["rows"]
    match issue:
        case "duplicate":
            rows.append(rows[0])
        case "currency":
            rows[1][3] = "USD"
        case "missing":
            rows.pop(0)
        case "truncated":
            second.result["truncated"] = True
        case "failed":
            second.result["ok"] = False
        case "same_delta":
            rows[0][2], rows[1][2] = 1.1, 1.3
        case "fractional_cent":
            rows[0][2] = 0.101
        case "alias":
            second.result["columns"][2] = "gross_revenue"
        case "tool":
            second.tool = "get_table_sample"
        case "same_query":
            second.args["sql"] = "  select SUM(amount)   from sales;"
        case "same_role":
            second.agent = "analyst"
    assert revenue_errors(report(), state)


def test_duplicate_count_is_not_an_amount(state: InvestigationState) -> None:
    data = report(claim="Duplicate records affecting revenue", value=0, unit="rows", evidence_ids=["E1"])
    assert not revenue_errors(data, state)


@pytest.mark.parametrize("claim", [
    "Discounts increased between periods",
    "Refunds increased between periods",
    "Volume effect on gross change",
    "Price and mix effect",
    "Top product contribution changed",
    "Gross revenue declined by 500 EUR between periods",
])
def test_non_revenue_decomposition_findings_in_eur_allowed(state: InvestigationState, claim: str) -> None:
    data = report(claim=claim, value=12.5, unit="EUR", evidence_ids=["E1"])
    assert revenue_errors(data, state) == []


def test_qualitative_revenue_statement_and_excess_rows(state: InvestigationState) -> None:
    unavailable = report(claim="No campaign field to attribute revenue.", value=None, unit="")
    assert revenue_errors(unavailable, state) == []
    count = report(claim="Duplicate rows affecting revenue", value=0, unit="excess_rows")
    assert revenue_errors(count, state) == []
    for claim in ("Revenue was 123", "Revenue was €100", "net_revenue | missing | ALL"):
        assert revenue_errors(report(claim=claim, value=None, unit=""), state)
    assert revenue_errors(report(unit="rows", claim="net_revenue | 2024-01 | duplicate"), state)


def test_same_month_diagnostic_excludes_claim_content(state: InvestigationState) -> None:
    claim = "net_revenue_change | 2024-01 | 2024-01 | private-category"
    errors = revenue_errors(report(claim=claim), state)
    assert len(errors) == 1
    assert "INVALID_MONTH_ORDER" in errors[0] and "data_quality" in errors[0]
    assert "private-category" not in errors[0]


@pytest.mark.parametrize(("key", "role"), [("E1", "analyst"), ("E2", "critic")])
def test_missing_fields_diagnostic_only_names_required_columns(
    state: InvestigationState, key: str, role: str
) -> None:
    state.evidence[key].result["columns"] = ["private-alias", "net_revenue"]
    assert revenue_errors(report(), state) == [
        f"findings[0] unverified: MISSING_COLUMNS: {role} SQL lacks category, currency, sale_month"
    ]


def test_duplicate_amount_never_suggests_a_monthly_total(state: InvestigationState) -> None:
    data = report(claim="Duplicate sales inflated revenue by EUR 0", value=0)
    assert "DUPLICATE_AMOUNT" in revenue_errors(data, state)[0]


def test_repair_requires_reviewed_matching_pair_and_keeps_rejection(state: InvestigationState) -> None:
    data = report(evidence_ids=["E1", "E3"])
    state.add_verdict(Verdict("accept", checked_evidence_ids=["E2"]))
    assert "Recheck scope" not in revenue_errors(data, state)[0]
    state.add_verdict(Verdict("accept", checked_evidence_ids=["E1", "E2"]))
    assert "cite reviewed results E1 and E2" in revenue_errors(data, state)[0]
    assert data["findings"][0]["evidence_ids"] == ["E1", "E3"]
    data["findings"][0]["value"] = 0.2
    assert "Recheck scope" not in revenue_errors(data, state)[0]


def test_monthly_sources_show_missing_columns_without_claiming_verification(state: InvestigationState) -> None:
    state.evidence["E1"].result["columns"].remove("currency")
    assert missing_monthly_columns(state.evidence["E1"].result["columns"]) == ["currency"]
    assert missing_monthly_columns(["category", "rows"]) == []
    assert monthly_sources(state) == {"E1": "analyst missing currency", "E2": "critic monthly columns present"}
    state.evidence["E2"].result["truncated"] = True
    assert "E2" not in monthly_sources(state)


def test_prose_amounts_are_removed_only_beside_canonical_claims() -> None:
    canonical = {"claim": "net_revenue | 2024-02 | ALL", "value": 0.8, "unit": "EUR", "evidence_ids": ["E1"]}
    prose = {"claim": "Net revenue was 0.80 EUR in February", "value": 0.8, "unit": "EUR", "evidence_ids": ["E1"]}
    count = {"claim": "Duplicate excess rows", "value": 0, "unit": "rows", "evidence_ids": ["E1"]}
    assert prose_amounts({"findings": [canonical, prose, count]}) == [1]
    # Without a canonical claim the answer would vanish, so nothing is removed and the gate rejects.
    assert prose_amounts({"findings": [prose, count]}) == []

"""One group of three is one repeated pair and two excess rows."""

from investigator.pair_counts import PAIR_SQL, pair_errors
from investigator.state import Evidence, InvestigationState


def test_pair_count_scope_and_citations() -> None:
    state = InvestigationState(question="Count repeated order/product pairs")
    result = {"ok": True, "truncated": False, "columns": ["repeated_pairs", "pair_excess_rows"],
              "rows": [[1, 2]]}
    state.evidence["E1"] = Evidence("E1", "analyst", "run_query", {"sql": PAIR_SQL}, result)
    finding = dict(claim="repeated_pairs", value=1, unit="pairs", evidence_ids=["E1"])
    report = {"findings": [finding], "data_quality": []}
    assert not pair_errors(report, state)
    finding["value"] = 2
    assert pair_errors(report, state)
    finding.update(claim="pair_excess_rows", unit="rows")
    assert not pair_errors(report, state)
    state.evidence["E1"].args["sql"] = "SELECT 1 AS repeated_pairs, 2 AS pair_excess_rows"
    assert pair_errors(report, state)
    issue = {"issue": "Two columns (order_id, product_id)", "effect": "2 repeated pairs", "evidence_ids": ["E1"]}
    assert pair_errors({"findings": [], "data_quality": [issue]}, state)


def test_pair_query_cannot_support_a_sale_duplicate_count() -> None:
    state = InvestigationState(question="Are there duplicate sales?")
    state.evidence["E1"] = Evidence("E1", "analyst", "run_query", {"sql": PAIR_SQL}, {})
    finding = dict(claim="Duplicate excess rows", unit="rows", value=6, evidence_ids=["E1"])
    assert "sale_id" in pair_errors({"findings": [finding], "data_quality": []}, state)[0]


def test_product_name_is_not_a_pair_metric() -> None:
    finding = dict(claim="Training Glove Pair sold 12 units", unit="units", value=12, evidence_ids=[])
    assert not pair_errors({"findings": [finding], "data_quality": []}, InvestigationState(question="Sales?"))

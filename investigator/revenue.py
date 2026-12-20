"""Portfolio checks for monthly net revenue findings backed by two SQL results."""

import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from investigator.state import Evidence, InvestigationState

_MONTH = re.compile(r"(?!0000)[0-9]{4}-(?:0[1-9]|1[0-2])")
_MONEY = re.compile(r"\beuros?\b|\b(?:eur|usd|gbp)\b|[€$£]", re.IGNORECASE)
_REVENUE = re.compile(r"revenue|turnover", re.IGNORECASE)
_GROSS_REVENUE = re.compile(r"\bgross\s+revenue\b", re.IGNORECASE)
_COUNT_UNITS = {"count", "rows", "records", "lines", "duplicates", "excess_rows"}
_COLUMNS = {"sale_month", "category", "currency", "net_revenue"}


def _cents(value: object) -> int:
    if type(value) not in (int, float):
        raise ValueError("expected a numeric EUR amount")
    amount = Decimal(str(value))
    # MCP serializes decimals as floats. Do not compare cents beyond safe precision.
    if not amount.is_finite() or abs(amount) >= Decimal("1e13"):
        raise ValueError("amount outside the supported cent precision")
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise ValueError("amount has fractional cents")
    return int(cents)


def _scope(claim: str) -> tuple[list[str], str]:
    match claim.split(" | "):
        case ["net_revenue", month, category]:
            months = [month]
        case ["net_revenue_change", earlier, later, category]:
            if earlier >= later:
                raise ValueError("INVALID_MONTH_ORDER: use two distinct months in ascending order. "
                                 "For duplicate impact within one month, report the row count and explain "
                                 "the effect in data_quality.")
            months = [earlier, later]
        case _:
            raise ValueError("INVALID_CLAIM_FORMAT: use net_revenue | YYYY-MM | CATEGORY or net_revenue_change | earlier | later | CATEGORY")
    if not all(_MONTH.fullmatch(month) for month in months):
        raise ValueError("months must use YYYY-MM")
    if not category.strip() or category.strip() != category or not category.isprintable():
        raise ValueError("specify an exact category or ALL")
    return months, category


def _monthly_cents(evidence: Evidence, months: list[str], category: str) -> list[int]:
    result = evidence.result
    if evidence.tool != "run_query" or result.get("ok") is not True or result.get("truncated") is not False:
        raise ValueError("cite complete, successful SQL results")
    columns = result["columns"]
    if len(set(columns)) != len(columns):
        raise ValueError(f"DUPLICATE_COLUMNS: {evidence.agent} SQL needs unique column names")
    missing = sorted(_COLUMNS.difference(columns))
    if missing:
        raise ValueError(f"MISSING_COLUMNS: {evidence.agent} SQL lacks {', '.join(missing)}")
    amounts = {}
    for values in result["rows"]:
        row = dict(zip(columns, values, strict=True))
        month = row["sale_month"]
        if month not in months or row["category"] != category:
            continue
        if row["currency"] != "EUR" or month in amounts:
            raise ValueError("expected one EUR row per month and category")
        amounts[month] = _cents(row["net_revenue"])
    if len(amounts) != len(months):
        raise ValueError("missing monthly revenue row for the specified category")
    return [amounts[month] for month in months]


def missing_monthly_columns(columns: list[str]) -> list[str]:
    """Return required monthly-revenue aliases absent from a query that selects net_revenue."""
    if "net_revenue" not in columns:
        return []
    return sorted(_COLUMNS.difference(columns))


def monthly_sources(state: InvestigationState) -> dict[str, str]:
    """Expose column readiness before submission, without sending SQL or row values."""
    sources = {}
    for key, evidence in state.evidence.items():
        result = evidence.result
        columns = result.get("columns", [])
        if evidence.tool != "run_query" or "net_revenue" not in columns:
            continue
        missing = missing_monthly_columns(columns)
        if missing:
            sources[key] = f"{evidence.agent} missing {', '.join(missing)}"
        elif (result.get("ok") and result.get("truncated") is False
              and result.get("rows") and len(set(columns)) == len(columns)):
            sources[key] = f"{evidence.agent} monthly columns present"
    return sources


def _verify(finding: Mapping[str, Any], state: InvestigationState) -> None:
    months, category = _scope(finding["claim"])
    if finding["unit"] != "EUR":
        raise ValueError("monthly net revenue must use EUR")
    ids = finding["evidence_ids"]
    sources = [state.evidence[key] for key in ids if key in state.evidence]
    if len(ids) != 2 or {s.agent for s in sources} != {"analyst", "critic"}:
        raise ValueError("cite one Analyst and one Critic SQL result")
    queries = {" ".join(s.args.get("sql", "").casefold().split()).rstrip(";") for s in sources}
    if "" in queries or len(queries) != 2:
        raise ValueError("Critic must independently recompute the amounts")
    first, second = (_monthly_cents(source, months, category) for source in sources)
    if first != second:
        raise ValueError("the two queries disagree on monthly amounts")
    expected = first[0] if len(months) == 1 else first[1] - first[0]
    if _cents(finding["value"]) != expected:
        raise ValueError("signed amount does not match the cited SQL results")


def duplicate_amount(finding: Mapping[str, Any]) -> bool:
    """A duplicate effect expressed in money cannot stand in for a monthly total."""
    claim = finding["claim"]
    return (
        "duplicat" in claim.casefold()
        and not claim.startswith(("net_revenue |", "net_revenue_change |"))
        and bool(_MONEY.search(claim) or _MONEY.search(finding["unit"]))
    )


def _reviewed_pair(finding: Mapping[str, Any], state: InvestigationState) -> list[str]:
    """Suggest existing citations only when the unchanged finding passes verification."""
    if not state.verdicts or state.verdicts[-1].verdict != "accept":
        return []
    checked = set(state.verdicts[-1].checked_evidence_ids)
    sources = [e for e in state.evidence.values() if e.id in checked and e.tool == "run_query"]
    for analyst in sources:
        if analyst.agent != "analyst":
            continue
        for critic in sources:
            if critic.agent != "critic":
                continue
            ids = [analyst.id, critic.id]
            try:
                _verify({**finding, "evidence_ids": ids}, state)
            except ValueError:
                continue
            return ids
    return []


def revenue_errors(report: Mapping[str, Any], state: InvestigationState) -> list[str]:
    """Return explicit reasons for unverified monthly revenue findings in a schema-valid report."""
    errors = []
    for index, finding in enumerate(report["findings"]):
        claim, unit = finding["claim"], finding["unit"]
        count = "duplicat" in claim.casefold() and unit.casefold() in _COUNT_UNITS
        # Describing unavailable data is not an amount. Keep malformed numeric claims fail-closed.
        qualitative = finding["value"] is None and not unit and not re.search(r"\d", claim)
        canonical = claim.startswith(("net_revenue |", "net_revenue_change |"))
        gross_breakdown = (
            bool(_GROSS_REVENUE.search(claim))
            and " | " not in claim
            and "net" not in claim.casefold()
        )
        needs_check = canonical or duplicate_amount(finding) or (
            bool(_REVENUE.search(claim)) and not count and not qualitative and not gross_breakdown
        )
        if not needs_check:
            continue
        try:
            _verify(finding, state)
        except ValueError as exc:
            reason = str(exc)
            if duplicate_amount(finding):
                reason = ("DUPLICATE_AMOUNT: report verified excess rows and explain the effect in "
                          "data_quality without an amount. A monthly total cannot measure duplicate impact. "
                          "If a required amount cannot be verified, submit partial.")
            elif canonical and (ids := _reviewed_pair(finding, state)):
                reason += f". Recheck scope and cite reviewed results {ids[0]} and {ids[1]} for this claim."
            errors.append(f"findings[{index}] unverified: {reason}")
    return errors

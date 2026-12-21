"""Portfolio checks for monthly net revenue findings backed by two SQL results."""

import re
from collections import defaultdict
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from investigator.state import Evidence, Finding, InvestigationState

MAX_MONTHLY_SUGGESTIONS = 10  # Bound the extra review context.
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
        raise ValueError(
            "missing monthly revenue row for the specified category. For a comparison, use the "
            "same category and SQL pair as the two verified monthly totals. If the change is "
            "optional, keep both totals and explain the main contributor in hypotheses instead."
        )
    return [amounts[month] for month in months]


def missing_monthly_columns(columns: list[str]) -> list[str]:
    """Recognize the metric or its complete monthly scope, even when the amount is missing."""
    missing = _COLUMNS.difference(columns)
    if "net_revenue" in missing and len(missing) > 1:
        return []
    return sorted(missing)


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
    if state.verdicts and state.verdicts[-1].verdict == "accept":
        for key in set(state.verdicts[-1].checked_evidence_ids).difference(ids):
            other = state.evidence.get(key)
            if other is None or other.tool != "run_query":
                continue
            for month, cents in zip(months, first, strict=True):
                try:
                    amount, = _monthly_cents(other, [month], category)
                except ValueError:
                    continue
                if amount != cents:
                    raise ValueError(f"reviewed SQL {key} disagrees for {month} and {category}")
    expected = first[0] if len(months) == 1 else first[1] - first[0]
    if _cents(finding["value"]) != expected:
        raise ValueError("signed amount does not match the cited SQL results")


def _summarized(source: Evidence, row: dict[str, Any], state: InvestigationState) -> bool:
    """Use only cited sources and category labels already visible to the Lead."""
    category = row["category"]
    return any(
        source.id in finding.evidence_ids and finding.unit == "EUR"
        and not duplicate_amount(vars(finding))
        and (category == "ALL" or category in finding.claim)
        for result in state.analyst_results for finding in result.findings
    )


def _monthly_rows(source: Evidence) -> list[dict[str, Any]]:
    columns = source.result.get("columns", [])
    if not _COLUMNS.issubset(columns) or len(set(columns)) != len(columns):
        return []
    return [dict(zip(columns, row)) for row in source.result.get("rows", []) if len(row) == len(columns)]


def monthly_suggestions(state: InvestigationState, requested: set[str]) -> list[Finding]:
    """Build optional report items from reviewed SQL, without handing raw rows to the Lead."""
    if not state.data_version or not state.verdicts or state.verdicts[-1].verdict != "accept":
        return []
    checked = set(state.verdicts[-1].checked_evidence_ids)
    sources = [e for e in state.evidence.values() if e.tool == "run_query"
               and e.result.get("data_version") == state.data_version]
    critics = [e for e in sources if e.agent == "critic" and e.id in checked]
    suggestions: dict[str, Finding] = {}
    conflicts: set[str] = set()
    for source in sources:
        if source.agent != "analyst" or source.id not in requested:
            continue
        for row in _monthly_rows(source):
            category, month = row["category"], row["sale_month"]
            if not isinstance(category, str) or not isinstance(month, str) or not _MONTH.fullmatch(month):
                continue
            if not _summarized(source, row, state):
                continue
            amount = row["net_revenue"]
            claim = f"net_revenue | {month} | {category}"
            for critic in critics:
                ids = [source.id, critic.id]
                try:
                    _verify({"claim": claim, "value": amount, "unit": "EUR", "evidence_ids": ids}, state)
                except ValueError:
                    continue
                if claim in suggestions and suggestions[claim].value != amount:
                    conflicts.add(claim)
                suggestions.setdefault(claim, Finding(claim, amount, "EUR", ids))
                break
    totals = [item for key, item in suggestions.items() if key not in conflicts]
    items = totals + _changes(totals)
    items.sort(key=lambda item: not item.claim.endswith(" | ALL"))
    return items[:MAX_MONTHLY_SUGGESTIONS]


def _changes(totals: list[Finding]) -> list[Finding]:
    """Two verified months with the same scope and SQL pair support one signed change."""
    groups: dict[tuple[str, str, str], dict[str, int]] = defaultdict(dict)
    for item in totals:
        (month,), category = _scope(item.claim)
        analyst, critic = item.evidence_ids
        groups[category, analyst, critic][month] = _cents(item.value)
    changes = []
    for (category, analyst, critic), amounts in groups.items():
        if len(amounts) == 2:
            earlier, later = sorted(amounts)
            delta = (amounts[later] - amounts[earlier]) / 100
            claim = f"net_revenue_change | {earlier} | {later} | {category}"
            changes.append(Finding(claim, delta, "EUR", [analyst, critic]))
    return changes


def verified_monthly_findings(report: Mapping[str, Any], state: InvestigationState) -> list[Finding]:
    """Keep only independently verified Lead items from an otherwise rejected draft."""
    if not state.data_version or not state.verdicts or state.verdicts[-1].verdict != "accept":
        return []
    if state.delegated_since_last_verdict():
        return []
    checked = set(state.verdicts[-1].checked_evidence_ids)
    verified = []
    for finding in report["findings"]:
        if not finding["claim"].startswith(("net_revenue |", "net_revenue_change |")):
            continue
        try:
            _verify(finding, state)
        except ValueError:
            continue
        sources = [state.evidence[key] for key in finding["evidence_ids"]]
        if (all(source.result.get("data_version") == state.data_version for source in sources)
                and any(source.agent == "critic" and source.id in checked for source in sources)):
            verified.append(Finding(**finding))
    return verified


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


def _canonical(claim: str) -> bool:
    return claim.startswith(("net_revenue |", "net_revenue_change |"))


def _needs_check(finding: Mapping[str, Any]) -> bool:
    """A finding that states a revenue or duplicate amount must be verified against SQL."""
    claim, unit = finding["claim"], finding["unit"]
    count = "duplicat" in claim.casefold() and unit.casefold() in _COUNT_UNITS
    # Describing unavailable data is not an amount. Keep malformed numeric claims fail-closed.
    qualitative = finding["value"] is None and not unit and not re.search(r"\d", claim)
    gross_breakdown = (
        bool(_GROSS_REVENUE.search(claim))
        and " | " not in claim
        and "net" not in claim.casefold()
    )
    return _canonical(claim) or duplicate_amount(finding) or (
        bool(_REVENUE.search(claim)) and not count and not qualitative and not gross_breakdown
    )


def prose_amounts(report: Mapping[str, Any]) -> list[int]:
    """Indexes of findings that state a checked amount outside the canonical claim format.
    Code cannot match prose to SQL, so these are removed rather than trusted. Without a canonical
    claim nothing is returned: the gate then rejects the report instead of hiding its answer."""
    findings = report["findings"]
    if not any(_canonical(finding["claim"]) for finding in findings):
        return []
    return [index for index, finding in enumerate(findings)
            if _needs_check(finding) and not _canonical(finding["claim"])]


def revenue_errors(report: Mapping[str, Any], state: InvestigationState) -> list[str]:
    """Return explicit reasons for unverified monthly revenue findings in a schema-valid report."""
    errors = []
    for index, finding in enumerate(report["findings"]):
        if not _needs_check(finding):
            continue
        canonical = _canonical(finding["claim"])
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

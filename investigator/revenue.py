"""Code verification of EUR amounts in report findings against SQL rows (SPEC §10.3.1).

The model writes claims in its own words. A finding with unit EUR is verified when one Analyst
and one Critic `run_query` result with different SQL both reproduce its value to the cent, and at
least one of them is cited. Unverified amounts are labeled, never rejected.
"""

import calendar
import re
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from itertools import permutations
from typing import Any

from investigator.state import Evidence, InvestigationState

_MONEY = re.compile(r"\beuros?\b|\b(?:eur|usd|gbp)\b|[€$£]", re.IGNORECASE)
_MONTH_CELL = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])(?:-[0-9]{2}(?:[ T].*)?)?")
_EUR_UNITS = {"eur", "€"}
_MAX_CENTS = 10**15  # MCP serializes decimals as floats; larger values lose cent precision.


def _cents(value: object) -> int | None:
    """Round a numeric cell or value to whole cents; None for anything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        cents = (Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    return int(cents) if cents.is_finite() and abs(cents) < _MAX_CENTS else None


def _names_month(claim: str, year: str, month: str) -> bool:
    number = int(month)
    names = f"{calendar.month_name[number]}|{calendar.month_abbr[number]}"
    return f"{year}-{month}" in claim or re.search(rf"\b(?:{names})\b", claim, re.IGNORECASE) is not None


def _labels_match(claim: str, row: list[Any]) -> bool:
    """A row that carries a month or date must have that month named in the claim."""
    for cell in row:
        match = _MONTH_CELL.fullmatch(cell) if isinstance(cell, str) else None
        if match and not _names_month(claim, match.group(1), match.group(2)):
            return False
    return True


def grounds(evidence: Evidence, value: object, claim: str, data_version: str | None) -> bool:
    """True when a complete SQL result reproduces `value` as one cell, or as the difference of two
    cells in the same row or the same column, in rows whose months the claim names."""
    result = evidence.result
    target = _cents(value)
    if (target is None or evidence.tool != "run_query" or result.get("ok") is not True
            or result.get("truncated") is not False or data_version is None
            or result.get("data_version") != data_version):
        return False
    rows = [row for row in result.get("rows") or [] if isinstance(row, list)]
    cells = [[_cents(cell) for cell in row] for row in rows]
    for row, numbers in zip(rows, cells, strict=True):
        if not _labels_match(claim, row):
            continue
        present = [number for number in numbers if number is not None]
        if target in present or any(a - b == target for a, b in permutations(present, 2)):
            return True
    for first, second in permutations(range(len(rows)), 2):
        if not (_labels_match(claim, rows[first]) and _labels_match(claim, rows[second])):
            continue
        if any(a is not None and b is not None and a - b == target
               for a, b in zip(cells[first], cells[second])):
            return True
    return False


def _sql(evidence: Evidence) -> str:
    return " ".join(str(evidence.args.get("sql", "")).casefold().split()).rstrip(";")


def verified_pair(finding: Mapping[str, Any], state: InvestigationState) -> list[str]:
    """[Analyst ID, Critic ID] of two independent results that reproduce the finding, or []."""
    if str(finding["unit"]).strip().casefold() not in _EUR_UNITS:
        return []
    value, claim, cited = finding["value"], finding["claim"], set(finding["evidence_ids"])
    matching = [e for e in state.evidence.values() if grounds(e, value, claim, state.data_version)]
    analysts = [e for e in matching if e.agent == "analyst"]
    critics = [e for e in matching if e.agent == "critic"]
    # Prefer cited results, so verified_by points to what the Lead cited where possible.
    for analyst in sorted(analysts, key=lambda e: e.id not in cited):
        for critic in sorted(critics, key=lambda e: e.id not in cited):
            if (analyst.id in cited or critic.id in cited) and _sql(analyst) != _sql(critic):
                return [analyst.id, critic.id]
    return []


def verify_amounts(report: dict[str, Any], state: InvestigationState) -> None:
    """Add `verified` and `verified_by` to every finding with unit EUR (SPEC §4.4)."""
    for finding in report["findings"]:
        if str(finding["unit"]).strip().casefold() not in _EUR_UNITS:
            continue
        pair = verified_pair(finding, state)
        finding["verified"] = bool(pair)
        finding["verified_by"] = pair


def duplicate_amount(finding: Mapping[str, Any]) -> bool:
    """A duplicate effect expressed in money cannot stand in for a monthly total."""
    claim = finding["claim"]
    return "duplicat" in claim.casefold() and bool(_MONEY.search(claim) or _MONEY.search(finding["unit"]))

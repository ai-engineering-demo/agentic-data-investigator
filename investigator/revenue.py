"""Code verification of EUR amounts in report findings against SQL rows (SPEC §10.3.1).

The model writes claims in its own words. An amount is verified when one Analyst and one Critic
`run_query` result with different SQL both reproduce it to the cent, and at least one of them is
cited. Both `value` (unit EUR) and EUR amounts written in the claim text are checked. Unverified
amounts are labeled, never rejected.
"""

import calendar
import re
from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import cache
from itertools import combinations, permutations, product
from typing import Any

from investigator.state import Evidence, InvestigationState

_MONEY = re.compile(r"\beuros?\b|\b(?:eur|usd|gbp)\b|[€$£]", re.IGNORECASE)
_MONTH_CELL = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])(?:-[0-9]{2}(?:[ T].*)?)?")
_EUR_UNITS = {"eur", "€"}
_NUMBER = r"[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
# An amount in claim text: next to a currency marker, or written with exactly two decimals.
_TEXT_AMOUNT = re.compile(
    rf"(?:€|\bEUR\b)\s*(?P<before>{_NUMBER})"
    rf"|(?P<after>{_NUMBER})\s*(?:€|\bEUR\b|\beuros?\b)"
    r"|(?<![\w.,])(?P<cents>[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})(?![\d.]|\s*%)",
    re.IGNORECASE,
)
_MAX_TERMS = 3  # one row may ground net = gross - discounts - refunds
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


def text_amounts(claim: str) -> list[float]:
    """EUR amounts written in a claim, in order and without repeats."""
    amounts: list[float] = []
    for match in _TEXT_AMOUNT.finditer(claim):
        text = next(group for group in match.groups() if group is not None)
        amount = float(text.replace(",", "").replace("−", "-"))
        if amount not in amounts:
            amounts.append(amount)
    return amounts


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


@cache
def _row_sums(numbers: tuple[int, ...]) -> frozenset[int]:
    """Each cell, and each signed sum of two or three cells with at least one positive term."""
    sums = set(numbers)
    for size in range(2, _MAX_TERMS + 1):
        for terms in combinations(numbers, size):
            for signs in product((1, -1), repeat=size):
                if 1 in signs:
                    sums.add(sum(s * t for s, t in zip(signs, terms, strict=True)))
    return frozenset(sums)


def grounds(evidence: Evidence, value: object, claim: str, data_version: str | None) -> bool:
    """True when a complete SQL result reproduces `value` within one row (a cell or a signed sum of
    up to three cells) or as the difference of two cells in one column, in rows whose months the
    claim names."""
    result = evidence.result
    target = _cents(value)
    if (target is None or evidence.tool != "run_query" or result.get("ok") is not True
            or result.get("truncated") is not False or data_version is None
            or result.get("data_version") != data_version):
        return False
    rows = [row for row in result.get("rows") or [] if isinstance(row, list)]
    cells = [[_cents(cell) for cell in row] for row in rows]
    for row, numbers in zip(rows, cells, strict=True):
        if _labels_match(claim, row) and target in _row_sums(tuple(n for n in numbers if n is not None)):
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


def reproduced_by(amount: object, claim: str, cited: set[str], evidence: Iterable[Evidence],
                  data_version: str | None) -> list[str]:
    """[Analyst ID, Critic ID] of two results with different SQL that reproduce `amount`, at least
    one of them cited, or []."""
    matching = [e for e in evidence if grounds(e, amount, claim, data_version)]
    analysts = [e for e in matching if e.agent == "analyst"]
    critics = [e for e in matching if e.agent == "critic"]
    # Prefer cited results, so verified_by points to what the Lead cited where possible.
    for analyst in sorted(analysts, key=lambda e: e.id not in cited):
        for critic in sorted(critics, key=lambda e: e.id not in cited):
            if (analyst.id in cited or critic.id in cited) and _sql(analyst) != _sql(critic):
                return [analyst.id, critic.id]
    return []


def verified_pair(finding: Mapping[str, Any], state: InvestigationState) -> list[str]:
    """The pair that reproduces a finding's EUR `value`, or []."""
    if str(finding["unit"]).strip().casefold() not in _EUR_UNITS:
        return []
    return reproduced_by(finding["value"], finding["claim"], set(finding["evidence_ids"]),
                         state.evidence.values(), state.data_version)


def verify_amounts(report: dict[str, Any], state: InvestigationState) -> None:
    """Label EUR amounts in findings (SPEC §4.4): `verified` and `verified_by` for an EUR `value`,
    `verified_amounts` for every reproduced amount in `value` and the claim text."""
    for finding in report["findings"]:
        eur = str(finding["unit"]).strip().casefold() in _EUR_UNITS
        amounts = text_amounts(finding["claim"])
        if eur and finding["value"] is not None and finding["value"] not in amounts:
            amounts.insert(0, finding["value"])
        if not eur and not amounts:
            continue
        cited = set(finding["evidence_ids"])
        if eur:
            pair = verified_pair(finding, state)
            finding["verified"] = bool(pair)
            finding["verified_by"] = pair
        finding["verified_amounts"] = [
            amount for amount in amounts
            if reproduced_by(amount, finding["claim"], cited, state.evidence.values(), state.data_version)]


def duplicate_amount(finding: Mapping[str, Any]) -> bool:
    """A duplicate effect expressed in money cannot stand in for a monthly total."""
    claim = finding["claim"]
    return "duplicat" in claim.casefold() and bool(_MONEY.search(claim) or _MONEY.search(finding["unit"]))

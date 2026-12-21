"""Post-hoc audit of amount verification on the saved final-evaluation runs (offline, no model).

Re-checks every EUR amount in the findings of the passing `complete` reports with two rules that
investigator.revenue does not apply:

1. Labels: a matching row that carries a category or product label must have that label named in
   the claim, as the existing rule already requires for months.
2. Direction: when code reproduced an amount as the difference between two months, the change
   (later month minus earlier month) must go the way the claim states.

It prints counts and every amount that changes or needs reading. It changes no score or file.
Usage: python -m eval.audit_verification
"""

import calendar
import csv
import json
import re
from collections import Counter
from collections.abc import Callable, Iterator
from itertools import permutations
from pathlib import Path
from typing import Any
from unittest.mock import patch

from investigator import revenue
from investigator.state import Evidence

ROOT = Path(__file__).resolve().parent.parent
SAVED = ROOT / "replay" / "saved"
DOWN = r"fell|fall|falls|falling|decrease[sd]?|decline[sd]?|declining|drop(?:ped|s)?|down|lower|lost|loss|reduc\w*"
UP = r"rose|rise[sn]?|rising|increase[sd]?|grew|grow\w*|up|higher|gain\w*|added"
MONTH_NAMES = {name.casefold(): number for names in (calendar.month_name, calendar.month_abbr)
               for number, name in enumerate(names) if name}
WORDS_BEFORE = 5  # words before an amount searched for a direction word


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(text: object) -> str:
    return " ".join(re.sub(r"\s*&\s*", " and ", str(text).casefold()).split())


def product_labels() -> dict[str, set[str]]:
    """Category, product name and product ID of the published batch, each mapped to the names a
    claim may use for it."""
    version = _json(SAVED / "catalog.json")["data"]["version"]
    with (ROOT / "replay" / "data" / version / "products.csv").open(encoding="utf-8") as file:
        products = list(csv.DictReader(file))
    labels = {_norm(p["category"]): {_norm(p["category"])} for p in products}
    for p in products:
        names = {_norm(p["product_id"]), _norm(p["product_name"])}
        labels |= {name: names for name in names}
    return labels


def strict_labels(labels: dict[str, set[str]]) -> Callable[[str, list[Any]], bool]:
    """The month rule of investigator.revenue plus the same rule for category and product cells."""
    month_rule = revenue._labels_match

    def match(claim: str, row: list[Any]) -> bool:
        text = _norm(claim)
        named = lambda name: re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) is not None
        return month_rule(claim, row) and all(
            any(named(name) for name in labels[_norm(cell)])
            for cell in row if isinstance(cell, str) and _norm(cell) in labels)
    return match


def passing_reports() -> Iterator[tuple[str, dict[str, Any], dict[str, Evidence], str | None]]:
    """(run, report, evidence by ID, data_version) of each passed run that ended `complete`."""
    for evaluation, entry in _json(SAVED / "catalog.json")["evaluations"].items():
        if not entry.get("final"):
            continue
        for run in _json(SAVED / evaluation / "summary.json")["runs"]:
            folder = SAVED / evaluation / run["run"]
            report = _json(folder / "report.json")
            if run["result"] != "pass" or report["status"] != "complete":
                continue
            evidence = {e["id"]: Evidence(e["id"], e["agent"], e["tool"], e["args"], e["result"])
                        for e in _json(folder / "evidence.json")["evidence"]}
            yield run["run"], report, evidence, _json(folder / "meta.json").get("data_version")


def finding_amounts(finding: dict[str, Any]) -> list[float]:
    """The amounts verify_amounts checks: an EUR `value`, then the amounts in the claim text."""
    amounts = revenue.text_amounts(finding["claim"])
    eur = str(finding["unit"]).strip().casefold() in revenue._EUR_UNITS
    if eur and finding["value"] is not None and finding["value"] not in amounts:
        amounts.insert(0, finding["value"])
    return amounts


def stated_direction(finding: dict[str, Any], amount: float) -> int:
    """-1 or +1 when the claim states that the amount is a decrease or an increase, else 0."""
    for match in revenue._TEXT_AMOUNT.finditer(finding["claim"]):
        text = next(group for group in match.groups() if group is not None)
        if float(text.replace(",", "").replace("−", "-")) != amount:
            continue
        before = finding["claim"][:match.start()]
        if text[0] in "-−":
            return -1
        if before.rstrip().endswith("+"):
            return 1
        words = " ".join(re.findall(r"\w+", before.casefold())[-WORDS_BEFORE:])
        down, up = re.search(rf"\b(?:{DOWN})\b", words), re.search(rf"\b(?:{UP})\b", words)
        return -1 if down and not up else 1 if up and not down else 0
    return -1 if amount == finding["value"] and amount < 0 else 0


def _month(row: list[Any]) -> tuple[str, int] | None:
    """(year, month) of a row's first month cell: `2026-10`, a date, or a month name such as `oct`
    (year "")."""
    for cell in row:
        if not isinstance(cell, str):
            continue
        match = revenue._MONTH_CELL.fullmatch(cell)
        if match:
            return match.group(1), int(match.group(2))
        if cell.casefold() in MONTH_NAMES:
            return "", MONTH_NAMES[cell.casefold()]
    return None


def month_changes(evidence: Evidence, amount: float, claim: str,
                  labels_match: Callable[[str, list[Any]], bool]) -> set[int]:
    """Directions (later month minus earlier month) of the month-to-month differences that
    reproduce the amount's size in one column."""
    rows = [row for row in evidence.result.get("rows") or [] if isinstance(row, list)]
    cells = [[revenue._cents(cell) for cell in row] for row in rows]
    target, found = abs(revenue._cents(amount) or 0), set()
    for first, second in permutations(range(len(rows)), 2):
        months = _month(rows[first]), _month(rows[second])
        if not (months[0] and months[1] and months[0][0] == months[1][0] and months[0] > months[1]
                and labels_match(claim, rows[first]) and labels_match(claim, rows[second])):
            continue
        for later, earlier in zip(cells[first], cells[second]):
            if later is not None and earlier is not None and later != earlier and abs(later - earlier) == target:
                found.add(1 if later > earlier else -1)
    return found


def main() -> int:
    strict = strict_labels(product_labels())
    counts: Counter[str] = Counter()
    for run, report, evidence, version in passing_reports():
        for index, finding in enumerate(report["findings"]):
            claim, cited = finding["claim"], set(finding["evidence_ids"])
            for amount in finding_amounts(finding):
                counts["amounts"] += 1
                before = revenue.reproduced_by(amount, claim, cited, evidence.values(), version)
                with patch.object(revenue, "_labels_match", strict):
                    after = revenue.reproduced_by(amount, claim, cited, evidence.values(), version)
                counts["verified (current rule)"] += bool(before)
                counts["verified (label rule)"] += bool(after)
                if before and not after:
                    print(f"label rule removes {amount} in {run} finding {index} (was {before}): {claim}")
                if not after:
                    continue
                changes = set().union(*(month_changes(evidence[i], amount, claim, strict) for i in after))
                stated = stated_direction(finding, amount)
                if not changes:
                    counts["direction: no month-to-month difference"] += 1
                elif stated == 0:
                    counts["direction: read by hand"] += 1
                    print(f"direction to read: {amount} in {run} finding {index}, code computed "
                          f"{'down' if changes == {-1} else 'up' if changes == {1} else 'both'}: {claim}")
                else:
                    agrees = stated in changes
                    counts["direction: agrees" if agrees else "direction: disagrees"] += 1
                    if not agrees:
                        print(f"direction disagrees: {amount} in {run} finding {index}: {claim}")
    print()
    for name, value in counts.items():
        print(f"{name}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

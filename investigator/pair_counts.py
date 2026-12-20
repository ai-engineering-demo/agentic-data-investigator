"""Verify whole-snapshot order/product pair counts against a fixed aggregation."""

import re
from collections.abc import Mapping
from typing import Any

from investigator.state import InvestigationState

PAIR_SQL = (
    "SELECT COUNT(*) AS repeated_pairs, COALESCE(SUM(n - 1), 0) AS pair_excess_rows "
    "FROM (SELECT order_id, product_id, COUNT(*) AS n FROM sales "
    "GROUP BY order_id, product_id HAVING COUNT(*) > 1) AS groups_with_repeats"
)
_UNITS = {"repeated_pairs": "pairs", "pair_excess_rows": "rows"}


def mentions_pairs(text: str) -> bool:
    text = text.casefold()
    return bool(
        ("order_id" in text and "product_id" in text)
        or re.search(r"\b(?:repeated|duplicate|distinct|unique|product|order|\d+)\s+pairs?\b", text)
        or re.search(r"\bpairs?\s+(?:of|repeated|appear|occur|count)\b", text)
    )


def _verified(item: Mapping[str, Any], state: InvestigationState) -> bool:
    metric = item["claim"]
    if metric not in _UNITS or item["unit"] != _UNITS[metric] or len(item["evidence_ids"]) != 1:
        return False
    source = state.evidence.get(item["evidence_ids"][0])
    if source is None or source.tool != "run_query":
        return False
    sql = " ".join(source.args.get("sql", "").split()).removesuffix(";")
    result = source.result
    if (sql.casefold() != PAIR_SQL.casefold() or result.get("ok") is not True
            or result.get("truncated") is not False or result.get("columns") != list(_UNITS)):
        return False
    match result.get("rows"):
        case [[int(pairs), int(excess)]] if 0 <= pairs <= excess:
            return item["value"] == (pairs if metric == "repeated_pairs" else excess)
    return False


def pair_errors(report: Mapping[str, Any], state: InvestigationState) -> list[str]:
    errors = []
    for section in ("findings", "data_quality"):
        for index, item in enumerate(report[section]):
            text = item["claim"] if section == "findings" else f'{item["issue"]} {item["effect"]}'
            if (section == "findings" and "duplicat" in text.casefold()
                    and item.get("unit") == "rows" and not mentions_pairs(text)):
                queries = [state.evidence[k] for k in item["evidence_ids"] if k in state.evidence
                           and state.evidence[k].tool == "run_query"]
                if queries and all(re.search(r"\bpair_?excess|\brepeated_pairs", e.args.get("sql", ""), re.I)
                                   and not re.search(r"\bsale_id\b", e.args.get("sql", ""), re.I)
                                   for e in queries):
                    errors.append(f"findings[{index}] unverified: pair counts cannot prove duplicate sale_id rows")
                    continue
            if text not in _UNITS and not (mentions_pairs(text) and (
                re.search(r"\d", text) or item.get("value") is not None
            )):
                continue
            if section == "findings" and _verified(item, state):
                continue
            errors.append(f"{section}[{index}] unverified: PAIR_COUNT. Omit optional pair counts or "
                          "submit a verified repeated_pairs (pairs) or pair_excess_rows (rows) finding.")
    return errors

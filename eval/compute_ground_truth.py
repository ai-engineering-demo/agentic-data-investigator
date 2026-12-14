"""Ground truth from the seed CSV with pandas (SPEC §3.4). No LLM, no MCP.

Reads `SEED_DIR` and writes `eval/expected.json`. This is the evaluator's only direct data
access (SPEC §0.3 G7) and nothing under `investigator/` imports it.

Usage: python -m eval.compute_ground_truth
"""

import json
from pathlib import Path
from typing import Any

import pandas as pd

from investigator.config import PROJECT_ROOT, get_settings

EXPECTED_PATH = PROJECT_ROOT / "eval" / "expected.json"
MONTHS = {"october": 10, "november": 11}
MONEY_COLUMNS = ["gross_revenue", "discount_amount", "refund_amount", "net_revenue"]


def load_sales(seed_dir: Path) -> pd.DataFrame:
    """Sales rows as stored (duplicates included), with revenue, month and category columns."""
    sales = pd.read_csv(seed_dir / "sales.csv", parse_dates=["sale_date"])
    products = pd.read_csv(seed_dir / "products.csv")
    if sales["sale_date"].dt.year.nunique() != 1:
        raise ValueError("Expected sales from exactly one year")
    frame = sales.merge(products[["product_id", "category"]], on="product_id", how="left", validate="many_to_one")
    if frame["category"].isna().any():
        raise ValueError("A sale refers to a product that is not in products.csv")
    frame["gross_revenue"] = frame["quantity"] * frame["unit_price"]
    frame["net_revenue"] = frame["gross_revenue"] - frame["discount_amount"] - frame["refund_amount"]
    frame["month"] = frame["sale_date"].dt.month
    return frame


def totals(frame: pd.DataFrame) -> dict[str, float]:
    return {name: round(float(frame[name].sum()), 2) for name in MONEY_COLUMNS}


def monthly_totals(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    return {label: totals(frame[frame["month"] == month]) for label, month in MONTHS.items()}


def decomposition(months: dict[str, dict[str, float]]) -> dict[str, Any]:
    """Δnet = Δgross − Δdiscount − Δrefund (November minus October).

    A share is the component's signed contribution to Δnet divided by Δnet; the three sum to 1.
    """
    delta = {name: round(months["november"][name] - months["october"][name], 2) for name in MONEY_COLUMNS}
    contributions = {
        "gross_revenue": delta["gross_revenue"],
        "discount_amount": -delta["discount_amount"],
        "refund_amount": -delta["refund_amount"],
    }
    shares = {name: round(value / delta["net_revenue"], 4) for name, value in contributions.items()}
    return {"delta_november_minus_october": delta, "share_of_net_change": shares}


def category_totals(frame: pd.DataFrame) -> dict[str, dict[str, dict[str, float]]]:
    """Per category and month: quantity and money totals."""
    result: dict[str, dict[str, dict[str, float]]] = {}
    for category, rows in frame.groupby("category"):
        result[str(category)] = {}
        for label, month in MONTHS.items():
            month_rows = rows[rows["month"] == month]
            result[str(category)][label] = {"quantity": int(month_rows["quantity"].sum()), **totals(month_rows)}
    return result


def duplicate_effect(raw: pd.DataFrame, deduplicated: pd.DataFrame) -> dict[str, Any]:
    """The duplicated sale rows and how much they add to October revenue."""
    repeated = raw[raw.duplicated()]
    with_duplicate = monthly_totals(raw)["october"]
    without_duplicate = monthly_totals(deduplicated)["october"]
    return {
        "sale_ids": sorted(repeated["sale_id"].unique().tolist()),
        "extra_rows": len(repeated),
        "months": sorted(repeated["sale_date"].dt.month_name().str.lower().unique().tolist()),
        "october_effect": {
            name: round(with_duplicate[name] - without_duplicate[name], 2) for name in MONEY_COLUMNS
        },
    }


def compute(seed_dir: Path) -> dict[str, Any]:
    raw = load_sales(seed_dir)
    deduplicated = raw.drop_duplicates()
    if not deduplicated["sale_id"].is_unique:
        raise ValueError("A sale_id repeats with different values: the duplicate rule is undefined")
    months = monthly_totals(deduplicated)
    categories = category_totals(deduplicated)
    top = max(categories, key=lambda name: categories[name]["november"]["net_revenue"])
    return {
        "year": int(raw["sale_date"].dt.year.iloc[0]),
        "monthly_without_duplicate": months,
        "monthly_with_duplicate": monthly_totals(raw),
        "decomposition_without_duplicate": decomposition(months),
        "november_top_category": {"category": top, "net_revenue": categories[top]["november"]["net_revenue"]},
        "duplicate": duplicate_effect(raw, deduplicated),
        "category_without_duplicate": categories,
    }


def main() -> None:
    seed_dir = (PROJECT_ROOT / get_settings().seed_dir).resolve()
    expected = compute(seed_dir)
    EXPECTED_PATH.write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {EXPECTED_PATH}")


if __name__ == "__main__":
    main()

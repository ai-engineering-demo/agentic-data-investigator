"""Read the files behind the replay pages: saved runs, evaluation summaries, cases and published data."""

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
SAVED = ROOT / "replay" / "saved"
DATA = ROOT / "replay" / "data"
SCENARIO_FILES = (ROOT / "eval" / "scenarios.json", ROOT / "eval" / "scenarios_extra.json")


def _json(path: Path, default: Any = None) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


@st.cache_data
def load_catalog() -> dict[str, Any]:
    return _json(SAVED / "catalog.json")


@st.cache_data
def load_cases() -> dict[str, dict[str, Any]]:
    """Case ID -> question, pass rule and threshold, in scenario-file order."""
    return {case["id"]: case for path in SCENARIO_FILES for case in _json(path)["cases"]}


def case_of(run: str) -> str:
    """'S4-delete-r2' -> 'S4-delete'."""
    return run.rsplit("-r", 1)[0]


@st.cache_data
def final_runs() -> list[tuple[str, str]]:
    """(evaluation, run) for every saved run of the final evaluation, catalog order."""
    return [(evaluation, folder.name) for evaluation, entry in load_catalog()["evaluations"].items()
            if entry.get("final") for folder in sorted((SAVED / evaluation).iterdir()) if folder.is_dir()]


@st.cache_data
def load_evaluation(evaluation: str) -> dict[str, Any]:
    folder = SAVED / evaluation
    summary = _json(folder / "summary.json", {})
    return {
        "runs": {r["run"]: r for r in summary.get("runs", [])},
        "cases": {c["case_id"]: c for c in summary.get("scenarios", [])},
        "human_checks": _json(folder / "human_checks.json", []),
        "reconciliation": _json(folder / "reconciliation.json"),
    }


@st.cache_data
def load_run(evaluation: str, run: str) -> dict[str, Any]:
    return load_run_dir(SAVED / evaluation / run)


def load_run_dir(folder: Path) -> dict[str, Any]:
    """Trace, evidence, report and meta of one run folder; files a run did not write come back empty."""
    lines = (folder / "trace.jsonl").read_text().splitlines()
    return {
        "trace": [json.loads(line) for line in lines if line.strip()],
        "evidence": {e["id"]: e for e in _json(folder / "evidence.json", {"evidence": []})["evidence"]},
        "report": _json(folder / "report.json"),
        "meta": _json(folder / "meta.json"),
    }


@st.cache_data
def load_sales(version: str) -> pd.DataFrame:
    """Published order lines joined with products; gross and net as defined in the sales table."""
    sales = pd.read_csv(DATA / version / "sales.csv", parse_dates=["sale_date"])
    sales = sales.merge(pd.read_csv(DATA / version / "products.csv"), on="product_id", how="left")
    sales["month"] = sales["sale_date"].dt.strftime("%Y-%m")
    sales["gross_revenue"] = sales["quantity"] * sales["unit_price"]
    sales["net_revenue"] = sales["gross_revenue"] - sales["discount_amount"] - sales["refund_amount"]
    return sales

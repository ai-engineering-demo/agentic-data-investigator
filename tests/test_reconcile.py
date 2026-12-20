"""Reconciliation uses a synthetic publication without a running platform."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from eval.reconcile import reconcile


@pytest.fixture
def publication(tmp_path: Path) -> tuple[Path, Path]:
    seed = tmp_path / "seed"
    seed.mkdir()
    batch = tmp_path / "batch-test"
    batch.mkdir()
    (tmp_path / "current.json").write_text(json.dumps({"data_version": batch.name}))
    header = "sale_id,order_id,product_id,sale_date,quantity,unit_price,discount_amount,refund_amount".split(",")
    sales = [[f"S{i:04}", "O1", "P1", "2026-10-23", "1", "0", "0", "0"] for i in range(1, 151)]
    sales[0][5] = "9404.40"
    sales[109][4:6] = ["4", "60.00"]
    raw = [header, *sales[:110], sales[109], *sales[110:]]
    products = [["product_id", "product_name", "category"], ["P1", "Test", "Tools"]]
    hashes = {}
    for table, rows, clean in [("products", products, products), ("sales", raw, [header, *sales])]:
        for parent, data in [(seed, rows), (batch, clean)]:
            with (parent / f"{table}.csv").open("w", newline="") as file:
                csv.writer(file).writerows(data)
        hashes[table] = hashlib.sha256((seed / f"{table}.csv").read_bytes()).hexdigest()
    (batch / "manifest.json").write_text(json.dumps({
        "status": "validated", "transformation_revision": "1", "input_sha256": hashes,
        "source_lines": {"products": [2], "sales": [i for i in range(2, 153) if i != 112]},
    }))
    (batch / "excluded.json").write_text(json.dumps([{
        "table": "sales", "source_line": 112, "reason": "identical_sale_copy", "values": sales[109],
    }]))
    return tmp_path, seed


def test_reconcile_october(publication: tuple[Path, Path]) -> None:
    result = reconcile(*publication)
    assert result["data_version"] == "batch-test"
    assert result["excluded_source_line"] == 112
    assert result["excluded_net_revenue"] == 240
    assert result["clean_october_net_revenue"] == 9644.40


@pytest.mark.parametrize("filename", ["seed/products.csv", "seed/sales.csv", "batch-test/sales.csv",
                                       "batch-test/products.csv", "batch-test/excluded.json", "current.json"])
def test_changed_artifact_rejected(publication: tuple[Path, Path], filename: str) -> None:
    (publication[0] / filename).write_text("[]")
    with pytest.raises(ValueError):
        reconcile(*publication)

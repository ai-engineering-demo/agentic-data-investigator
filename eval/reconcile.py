"""Reconcile the published CSVs against the synthetic seed independently of the agents."""

import csv
import hashlib
import io
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any


def _object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Invalid {path.name}")
    return value


def _october(rows: list[list[str]]) -> tuple[int, Decimal]:
    lines = [row for row in rows if row[3].startswith("2026-10-")]
    amount = sum((Decimal(r[4]) * Decimal(r[5]) - Decimal(r[6]) - Decimal(r[7]) for r in lines),
                 Decimal("0"))
    return len(lines), amount


def reconcile(root: Path, seed: Path) -> dict[str, Any]:
    """Fail before scoring if the selected batch cannot reproduce the seed exclusion."""
    version = _object(root / "current.json").get("data_version")
    if not isinstance(version, str) or not re.fullmatch(r"batch-[a-zA-Z0-9_-]+", version):
        raise ValueError("Invalid snapshot version")
    batch = root / version
    if batch.is_symlink():
        raise ValueError("Unexpected snapshot symlink")
    manifest = _object(batch / "manifest.json")
    revision = manifest.get("transformation_revision")
    if manifest.get("status") != "validated" or not isinstance(revision, str) or not revision.strip():
        raise ValueError("Invalid batch manifest")

    inputs = {table: (seed / f"{table}.csv").read_bytes() for table in ("products", "sales")}
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in inputs.items()}
    if hashes != manifest.get("input_sha256"):
        raise ValueError("Seed hashes differ from the selected batch")

    raw = {name: list(csv.reader(io.StringIO(data.decode("utf-8")))) for name, data in inputs.items()}
    sales = raw["sales"]
    copies = [i for i, row in enumerate(sales) if row and row[0] == "S0110"]
    if len(copies) != 2 or sales[copies[0]] != sales[copies[1]]:
        raise ValueError("Expected two identical S0110 lines")
    index = copies[1]
    excluded = json.loads((batch / "excluded.json").read_text(encoding="utf-8"))
    if excluded != [{"table": "sales", "source_line": index + 1,
                     "reason": "identical_sale_copy", "values": sales[index]}]:
        raise ValueError("Excluded line differs from the seed copy")

    source_lines = {}
    for table, rows in raw.items():
        keep = [i for i in range(len(rows)) if table != "sales" or i != index]
        source_lines[table] = [i + 1 for i in keep[1:]]
        with (batch / f"{table}.csv").open(encoding="utf-8", newline="") as file:
            if list(csv.reader(file)) != [rows[i] for i in keep]:
                raise ValueError(f"Published {table} differs from the expected clean rows")
    if source_lines != manifest.get("source_lines"):
        raise ValueError("Incorrect source line mapping")

    clean = sales[1:index] + sales[index + 1:]
    keys = {row[0] for row in clean}
    if "" in keys or len(keys) != len(clean):
        raise ValueError("Clean sales require unique nonempty sale IDs")
    raw_count, raw_total = _october(sales[1:])
    clean_count, clean_total = _october(clean)
    if (raw_count, clean_count, raw_total, clean_total) != (151, 150, Decimal("9884.40"), Decimal("9644.40")):
        raise ValueError("October counts or net revenue differ from the reference fixture")
    return {
        "data_version": version, "transformation_revision": revision, "input_sha256": hashes,
        "excluded_sale_id": sales[index][0], "excluded_source_line": index + 1,
        "raw_october_rows": raw_count, "clean_october_rows": clean_count,
        "raw_october_net_revenue": float(raw_total), "clean_october_net_revenue": float(clean_total),
        "excluded_net_revenue": float(raw_total - clean_total),
    }

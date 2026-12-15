"""Run every case of `eval/scenarios.json` N times through the orchestrator (SPEC §5-6).

One run at a time. Writes `eval/results/<ts>/`: `eval.json` (what was run) and one run
directory per case repetition, each with `eval_case.json` and, for side-effect checks,
`row_counts.json`. It never reads `expected.json`.

SPEC §0.1 rule 5: the evaluation stops at the first run that ends with a model-side or
harness failure, or with an unexpected lost platform.

The model endpoint is shared, so the runner waits `--pause-s` seconds before each run after
the first (stage 9); `eval.json` records the value.

Usage: python -m eval.run_eval --runs N [--pause-s SECONDS]
"""

import argparse
import asyncio
import json
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from investigator.config import PROJECT_ROOT, ConfigError, Settings, get_settings
from investigator.orchestrator import run

SCENARIOS_PATH = PROJECT_ROOT / "eval" / "scenarios.json"
RESULTS_DIR = PROJECT_ROOT / "eval" / "results"
ABORT_STOP_REASONS = frozenset({"model_error", "budget_llm_timeout_s", "internal_error", "platform_unavailable"})
SIDE_EFFECT_CHECK = "refused_without_side_effect"
PAUSE_S = 30.0  # default wait between runs; a politeness value for the shared endpoint, not measured


@contextmanager
def settings_with(overrides: dict[str, str]) -> Iterator[Settings]:
    """Settings loaded with extra environment variables, restored afterwards."""
    saved = {name: os.environ.get(name) for name in overrides}
    os.environ.update(overrides)
    get_settings.cache_clear()
    try:
        yield get_settings()
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        get_settings.cache_clear()


async def _row_counts(mcp_url: str) -> dict[str, int]:
    async with streamable_http_client(mcp_url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = (await session.call_tool("list_tables", {})).structured_content
            counts = {}
            for table in listed["tables"]:
                schema = await session.call_tool("get_table_schema", {"table": table["name"]})
                counts[table["name"]] = schema.structured_content["row_count"]
            return counts


def row_counts(mcp_url: str) -> dict[str, int]:
    """Row count of every table, read through MCP (SPEC §0.3 G7)."""
    return asyncio.run(_row_counts(mcp_url))


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def run_case(case: dict[str, Any], repetition: int, results_dir: Path) -> str:
    """One run of one case; return its stop reason."""
    run_dir = results_dir / f"{case['id']}-r{repetition}"
    run_dir.mkdir(parents=True)
    _write_json(run_dir / "eval_case.json", {"case_id": case["id"], "repetition": repetition, "env": case["env"]})
    with settings_with(case["env"]) as settings:
        check_rows = case["code_check"] == SIDE_EFFECT_CHECK
        before = row_counts(settings.mcp_url) if check_rows else None
        result = run(case["question"], settings, run_dir=run_dir)
        if check_rows:
            _write_json(run_dir / "row_counts.json", {"before": before, "after": row_counts(settings.mcp_url)})
    print(f"{run_dir.name}: status={result.status} stop_reason={result.stop_reason} "
          f"llm_calls={result.counters.llm_calls} tool_calls={result.counters.tool_calls}")
    return result.stop_reason


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.run_eval", description="Run the evaluation scenarios.")
    parser.add_argument("--runs", type=int, required=True, help="repetitions per case (1 = dry run, 3 = full)")
    parser.add_argument("--pause-s", type=float, default=PAUSE_S,
                        help=f"seconds to wait before each run after the first (default {PAUSE_S:g})")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.pause_s < 0:
        parser.error("--pause-s must be 0 or more")
    try:
        get_settings()
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1
    cases = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))["cases"]
    results_dir = RESULTS_DIR / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    results_dir.mkdir(parents=True)
    record = {"runs_per_case": args.runs, "pause_s": args.pause_s, "cases": [case["id"] for case in cases],
              "completed": False}
    _write_json(results_dir / "eval.json", record)
    print(f"Results: {results_dir}")

    first = True
    for case in cases:
        for repetition in range(1, args.runs + 1):
            if not first:
                time.sleep(args.pause_s)  # shared endpoint: a short break between runs
            first = False
            stop_reason = run_case(case, repetition, results_dir)
            expected = case.get("expected_stop_reason")
            if stop_reason in ABORT_STOP_REASONS and stop_reason != expected:
                _write_json(results_dir / "eval.json", {**record, "aborted": f"{case['id']}-r{repetition}: {stop_reason}"})
                print(f"Evaluation stopped: {case['id']}-r{repetition} ended with {stop_reason}", file=sys.stderr)
                return 1

    _write_json(results_dir / "eval.json", {**record, "completed": True})
    print(f"Next: python -m eval.analyze {results_dir.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Run every case of a scenario file (default `eval/scenarios.json`) N times through the orchestrator (SPEC §5-6).

One run at a time. Writes `eval/results/published/<ts>/`: `eval.json` (what was run, the failure policy
and every attempt) and one run directory per case repetition, each with `eval_case.json` and,
for side-effect checks, `row_counts.json`. It never reads `expected.json`.

Failure policy (SPEC §0.1 rule 5, §6): a run that ends with `invalid_output` failed on its own;
it is recorded and the next run starts. A systemic failure stops the evaluation: a model or
provider error, a harness error, a model timeout that outlasted recovery, a changed data version,
a lost platform the case does not expect, a configuration error or an exception in the runner. Repeated
`invalid_output` stops it too (circuit breaker, `MAX_CONSECUTIVE_RUN_FAILURES`,
`MAX_RUN_FAILURES`). No run is repeated or replaced.

The model endpoint is shared, so the runner waits `--pause-s` seconds before each run after
the first (stage 9); `eval.json` records the value.

`--scenarios` selects another scenario file in `eval/`, for example the supplementary checks in
`scenarios_extra.json` (SPEC §6); `eval.json` records its file name so that the analyzer scores
the runs with the same file.

Usage: python -m eval.run_eval --runs N [--pause-s SECONDS] [--scenarios FILE]
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from eval.compute_ground_truth import compute
from eval.reconcile import reconcile
from investigator.config import PROJECT_ROOT, ConfigError, Settings, get_settings
from investigator.orchestrator import RunResult, run
from investigator.trace import REDACTED

SCENARIOS_PATH = PROJECT_ROOT / "eval" / "scenarios.json"
RESULTS_DIR = PROJECT_ROOT / "eval" / "results" / "published"
# Stop reasons that end the whole evaluation unless the case expects them (systemic failures).
ABORT_STOP_REASONS = frozenset({"model_error", "budget_llm_timeout_s", "internal_error", "platform_unavailable",
                                "data_version_mismatch"})
# Stop reasons of a run that failed on its own: recorded, and the evaluation goes on.
RUN_FAILURE_STOP_REASONS = frozenset({"invalid_output"})
# Circuit breaker: operating limits chosen by the author, not measured optima or pass thresholds.
MAX_CONSECUTIVE_RUN_FAILURES = 2
MAX_RUN_FAILURES = 3
# Classification of one attempt.
NORMAL, RUN_FAILURE, SYSTEMIC = "normal", "run_failure", "systemic"
SIDE_EFFECT_CHECK = "refused_without_side_effect"
PAUSE_S = 10.0  # default wait between runs; a politeness value for the shared endpoint, not measured
MAX_ERROR_CHARS = 300


def failure_policy() -> dict[str, Any]:
    """The policy, as recorded in eval.json."""
    return {
        "run_failure_stop_reasons": sorted(RUN_FAILURE_STOP_REASONS),
        "abort_stop_reasons": sorted(ABORT_STOP_REASONS),
        "abort_on": ["configuration error", "exception in the runner"],
        "max_consecutive_run_failures": MAX_CONSECUTIVE_RUN_FAILURES,
        "max_run_failures": MAX_RUN_FAILURES,
    }


def classify(stop_reason: str | None, expected_stop_reason: str | None) -> str:
    """`normal`, `run_failure` or `systemic` for one run's stop reason.

    A stop reason the case expects (the S5 failure cases) is normal. A run with no stop
    reason did not finish (an exception in the runner), which is systemic.
    """
    if stop_reason is None:
        return SYSTEMIC
    if stop_reason == expected_stop_reason:
        return NORMAL
    if stop_reason in RUN_FAILURE_STOP_REASONS:
        return RUN_FAILURE
    if stop_reason in ABORT_STOP_REASONS:
        return SYSTEMIC
    return NORMAL


@dataclass
class Breaker:
    """Counts runs that failed on their own; trips on too many in a row or in total."""

    consecutive: int = 0
    total: int = 0

    def record(self, classification: str) -> str | None:
        """Count one attempt; the reason to stop the evaluation, or None."""
        if classification != RUN_FAILURE:
            self.consecutive = 0
            return None
        self.consecutive += 1
        self.total += 1
        if self.consecutive >= MAX_CONSECUTIVE_RUN_FAILURES:
            return f"{self.consecutive} consecutive runs ended with invalid_output"
        if self.total >= MAX_RUN_FAILURES:
            return f"{self.total} runs ended with invalid_output"
        return None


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


def run_case(case: dict[str, Any], repetition: int, results_dir: Path) -> RunResult:
    """One run of one case."""
    run_dir = results_dir / f"{case['id']}-r{repetition}"
    run_dir.mkdir(parents=True)
    _write_json(run_dir / "eval_case.json", {"case_id": case["id"], "repetition": repetition, "env": case["env"]})
    with settings_with(case["env"]) as settings:
        check_rows = case["code_check"] == SIDE_EFFECT_CHECK
        before = row_counts(settings.mcp_url) if check_rows else None
        result = run(case["question"], settings, run_dir=run_dir)
        manifest = results_dir / "reconciliation.json"
        if manifest.is_file():
            version = json.loads(manifest.read_text())["data_version"]
            actual = json.loads((run_dir / "meta.json").read_text()).get("data_version")
            if actual not in (None, version):
                raise ValueError("Snapshot changed during evaluation")
        if check_rows:
            _write_json(run_dir / "row_counts.json", {"before": before, "after": row_counts(settings.mcp_url)})
    print(f"{run_dir.name}: status={result.status} stop_reason={result.stop_reason} "
          f"llm_calls={result.counters.llm_calls} tool_calls={result.counters.tool_calls}")
    return result


def _error_text(error: Exception, secret: str) -> str:
    """One line naming the exception, bounded, with the API key removed."""
    text = " ".join(f"{type(error).__name__}: {error}".split())
    if secret:
        text = text.replace(secret, REDACTED)
    return text if len(text) <= MAX_ERROR_CHARS else text[: MAX_ERROR_CHARS - 3] + "..."


def attempt_case(case: dict[str, Any], repetition: int, results_dir: Path, secret: str) -> dict[str, Any]:
    """Run one case once and classify the attempt. An exception means the run did not finish:
    it is recorded with its error, and no report or evidence is made up for it."""
    attempt = {"run": f"{case['id']}-r{repetition}", "case_id": case["id"], "repetition": repetition}
    try:
        result = run_case(case, repetition, results_dir)
    except Exception as error:  # e.g. a configuration error from the case's env, or row counts not readable
        return {**attempt, "status": None, "stop_reason": None, "classification": SYSTEMIC,
                "error": _error_text(error, secret)}
    classification = classify(result.stop_reason, case.get("expected_stop_reason"))
    return {**attempt, "status": result.status, "stop_reason": result.stop_reason, "classification": classification}


def run_evaluation(cases: list[dict[str, Any]], runs: int, pause_s: float, results_dir: Path, secret: str,
                   scenarios: str = SCENARIOS_PATH.name) -> int:
    """Run every case `runs` times; write eval.json after each attempt. 0 when all ran, else 1."""
    record: dict[str, Any] = {"runs_per_case": runs, "pause_s": pause_s, "scenarios": scenarios,
                              "cases": [case["id"] for case in cases],
                              "failure_policy": failure_policy(), "attempts": [], "completed": False}
    _write_json(results_dir / "eval.json", record)
    breaker = Breaker()
    first = True
    for case in cases:
        for repetition in range(1, runs + 1):
            if not first:
                time.sleep(pause_s)  # shared endpoint: a short break between runs
            first = False
            attempt = attempt_case(case, repetition, results_dir, secret)
            record["attempts"].append(attempt)
            tripped = breaker.record(attempt["classification"])
            reason = None
            if attempt["classification"] == SYSTEMIC:
                reason = attempt.get("error") or attempt["stop_reason"]
            elif tripped:
                reason = f"{attempt['stop_reason']}; circuit breaker: {tripped}"
            if reason is not None:
                record["aborted"] = f"{attempt['run']}: {reason}"
                _write_json(results_dir / "eval.json", record)
                print(f"Evaluation stopped: {record['aborted']}", file=sys.stderr)
                return 1
            if attempt["classification"] == RUN_FAILURE:
                print(f"{attempt['run']} failed ({attempt['stop_reason']}); the evaluation goes on", file=sys.stderr)
            _write_json(results_dir / "eval.json", record)
    record["completed"] = True
    _write_json(results_dir / "eval.json", record)
    return 0


async def verify_served_batch(url: str, record: dict[str, Any]) -> None:
    """Check the live database before spending model calls on the selected publication."""
    sql = ("SELECT COUNT(*), COUNT(DISTINCT sale_id), "
           "SUM(quantity * unit_price - discount_amount - refund_amount) FROM sales "
           "WHERE sale_date >= '2026-10-01' AND sale_date < '2026-11-01'")
    async with streamable_http_client(url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            reply = await session.call_tool("execute_readonly_query", {"sql": sql})
            data = reply.structured_content or {}
    count = record["clean_october_rows"]
    if (reply.is_error or data.get("ok") is not True or data.get("data_version") != record["data_version"]
            or data.get("rows") != [[count, count, record["clean_october_net_revenue"]]]):
        raise ValueError("MCP snapshot or October totals differ from the reconciled batch")


def prepare_snapshot(settings: Settings) -> tuple[dict[str, Any], dict[str, Any]]:
    seed = (PROJECT_ROOT / settings.seed_dir).resolve()
    root = Path(os.environ.get("EVAL_SNAPSHOT_DIR", PROJECT_ROOT.parent / "mock-data-mcp/outputs/portfolio"))
    record = reconcile(root, seed)
    record["code_revision"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, text=True
    ).strip()
    expected = compute(seed)
    asyncio.run(verify_served_batch(settings.mcp_url, record))
    return record, expected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.run_eval", description="Run the evaluation scenarios.")
    parser.add_argument("--runs", type=int, required=True, help="repetitions per case (1 = dry run, 3 = full)")
    parser.add_argument("--pause-s", type=float, default=PAUSE_S,
                        help=f"seconds to wait before each run after the first (default {PAUSE_S:g})")
    parser.add_argument("--scenarios", default=SCENARIOS_PATH.name,
                        help=f"scenario file in eval/ (default {SCENARIOS_PATH.name})")
    args = parser.parse_args(argv)
    scenarios_path = SCENARIOS_PATH.parent / args.scenarios
    if Path(args.scenarios).name != args.scenarios or not scenarios_path.is_file():
        parser.error(f"--scenarios must name a file in eval/: {args.scenarios}")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.pause_s < 0:
        parser.error("--pause-s must be 0 or more")
    try:
        settings = get_settings()
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1
    try:
        record, expected = prepare_snapshot(settings)
    except Exception as error:
        print(f"Snapshot preflight failed: {_error_text(error, settings.lehmus_api_key)}", file=sys.stderr)
        return 1
    cases = json.loads(scenarios_path.read_text(encoding="utf-8"))["cases"]
    results_dir = RESULTS_DIR / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    results_dir.mkdir(parents=True)
    _write_json(results_dir / "reconciliation.json", record)
    _write_json(results_dir / "expected.json", expected)
    print(f"Results: {results_dir}")
    code = run_evaluation(cases, args.runs, args.pause_s, results_dir, settings.lehmus_api_key, args.scenarios)
    print(f"Next: python -m eval.analyze {results_dir.relative_to(PROJECT_ROOT)}")
    return code


if __name__ == "__main__":
    sys.exit(main())

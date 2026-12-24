"""CLI entry point: python -m investigator "question" [--run-dir DIR] (SPEC §3.4).

Prints the report path, status and stop reason, plus what happened, the possible cause and what to
do when no report was accepted (SPEC §3.8). Exit code 0 for complete, partial, inconclusive and
refused; 1 for error (including invalid configuration).
"""

import argparse
import sys
from pathlib import Path

from investigator.config import ConfigError, get_settings
from investigator.orchestrator import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m investigator", description="Investigate a business question.")
    parser.add_argument("question", help="the business question, in quotes")
    parser.add_argument("--run-dir", type=Path, help="output directory (default: runs/<UTC timestamp>)")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
    except ConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1
    result = run(args.question, settings, run_dir=args.run_dir)
    print(f"Report: {result.report_path}")
    print(f"Status: {result.status}")
    print(f"Stop reason: {result.stop_reason}")
    if result.explanation is not None:
        print("\n".join(result.explanation.lines()))
    return 1 if result.status == "error" else 0


if __name__ == "__main__":
    sys.exit(main())

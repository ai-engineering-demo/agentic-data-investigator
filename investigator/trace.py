"""Append-only JSONL trace writer with redaction (SPEC §3.7).

One event per line. The API key is removed wherever it appears inside a string, and
the value of any `authorization` header is replaced, before anything reaches disk.
"""

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REDACTED = "***"
MAX_SQL_CHARS = 500
EVENTS = frozenset(
    {
        "run_start",
        "skills_loaded",
        "llm_call",
        "llm_retry",  # a model request failed with a transient error and will be sent again
        "llm_probe",  # a tiny request checking that the model answers again
        "tool_call",
        "answer_only",  # a worker reached its per-worker cap; its tools were removed for the rest of that run
        "delegate",
        "review",
        "submit",
        "gate_rejected",
        "budget_stop",
        "error",
        "run_end",
    }
)


class Trace:
    def __init__(self, path: Path, run_id: str, api_key: str) -> None:
        self.path = path
        self.run_id = run_id
        self._api_key = api_key
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, *, agent: str | None = None, **fields: Any) -> None:
        """Append one event, e.g. `write("tool_call", agent="analyst", tool="run_query")`."""
        if event not in EVENTS:
            raise ValueError(f"Unknown trace event: {event}")
        record = {
            "ts": datetime.now(UTC).isoformat(),
            "run_id": self.run_id,
            "agent": agent,
            "event": event,
            **fields,
        }
        record = self.redact(record)
        # Truncate after redaction so that a cut can never leave part of the key.
        args = record.get("args")
        if isinstance(args, dict) and isinstance(args.get("sql"), str):
            args["sql"] = args["sql"][:MAX_SQL_CHARS]
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")

    def redact(self, value: Any) -> Any:
        """Copy of `value` with the key removed from every string and `authorization` values replaced.

        Also used for `evidence.json` (SPEC §5), so both files follow one redaction rule.
        """
        if value is None or isinstance(value, bool | int | float):
            return value
        if isinstance(value, Mapping):
            return {
                self._redact_text(str(key)): REDACTED
                if str(key).lower() == "authorization"
                else self.redact(item)
                for key, item in value.items()
            }
        if isinstance(value, list | tuple):
            return [self.redact(item) for item in value]
        return self._redact_text(str(value))

    def _redact_text(self, text: str) -> str:
        return text.replace(self._api_key, REDACTED) if self._api_key else text

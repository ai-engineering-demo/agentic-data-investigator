"""One plain-language line for a recovery event of the trace (SPEC §3.6, §3.7).

The CLI prints it to stderr and the live page shows it, so a run that waits for the model does
not look frozen. Built only from structured fields, never from error text.
"""

from collections.abc import Mapping
from typing import Any

FAILURES = {"APITimeoutError": "no answer in time", "APIConnectionError": "no connection"}


def retry_notice(event: Mapping[str, Any]) -> str | None:
    """The notice for an `llm_retry` or `llm_probe` event; None for any other event."""
    match event["event"]:
        case "llm_retry":
            attempt, limit = event["attempt"], event["max_attempts"]
            return (f"Model request failed ({_failure(event)}), attempt {attempt} of {limit}. "
                    f"Attempt {attempt + 1} starts when the model answers a check.")
        case "llm_probe" if event["status"] == "ok":
            return "The model answers again. Sending the request again."
        case "llm_probe":
            return f"Check failed ({_failure(event)}), {event['since_failure_s']:.0f} s after the failed request."
    return None


def _failure(event: Mapping[str, Any]) -> str:
    if event.get("status_code") is not None:
        return f"HTTP {event['status_code']}"
    return FAILURES.get(event.get("error") or "", "unknown error")

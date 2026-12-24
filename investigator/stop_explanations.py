"""Explain a stop reason in plain language: what happened, possible cause, what to do (SPEC §3.8).

Uses only the stop reason and the structured detail recorded with it in `state.stop_detail`; it
never reads error text. A cause the detail does not prove is worded as possible or unknown.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from investigator.config import Settings

NO_EXPLANATION = frozenset({"submitted", "refused"})
CONFIGURED_LIMITS = ("max_rounds", "max_llm_calls", "max_tool_calls", "run_timeout_s")
REPORT_FAULT = "Keep trace.jsonl from the run folder and report the problem."
RUN_ONCE_MORE = f"Run the question once more. If it happens again: {REPORT_FAULT}"


@dataclass(frozen=True)
class StopExplanation:
    what_happened: str
    possible_cause: str
    what_to_do: str

    def lines(self) -> list[str]:
        return [
            f"What happened: {self.what_happened}",
            f"Possible cause: {self.possible_cause}",
            f"What to do: {self.what_to_do}",
        ]


def explain_stop(stop_reason: str, detail: Mapping[str, Any] | None, settings: Settings) -> StopExplanation | None:
    """The explanation of a stop reason; None when the Lead's report was accepted."""
    if stop_reason in NO_EXPLANATION:
        return None
    detail = detail or {}
    if stop_reason == "platform_unavailable":
        return _platform_unavailable(detail, settings.mcp_url)
    if stop_reason == "model_error":
        return _model_error(detail)
    limit = stop_reason.removeprefix("budget_")
    if limit != stop_reason and limit in CONFIGURED_LIMITS:
        name = limit.upper()
        return StopExplanation(
            f"The run used up its limit {name}={getattr(settings, limit):g}.",
            "The question needed more work than the limit allows. This is not necessarily a fault.",
            f"Read the partial report, then ask a narrower question or raise {name} in .env.",
        )
    return FIXED.get(stop_reason) or StopExplanation(
        "The program stopped unexpectedly.", "Unknown.", REPORT_FAULT
    )


def _platform_unavailable(detail: Mapping[str, Any], mcp_url: str) -> StopExplanation:
    if detail.get("session_opened") is not False:
        return StopExplanation(
            "A data request failed or the connection to the data platform was lost during the run.",
            "Unknown.",
            "Run `docker compose logs --tail 20` in mock-data-mcp to see why, then run the question again.",
        )
    parts = urlsplit(mcp_url)
    server = f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}"  # never print credentials or a query string
    return StopExplanation(
        f"Could not connect to the data platform at {server}{parts.path}.",
        "The container is not running, or MCP_URL is wrong.",
        f"Run `curl {server}/health`. If it fails, start mock-data-mcp (README, step 2).",
    )


def _model_error(detail: Mapping[str, Any]) -> StopExplanation:
    status = detail.get("status_code")
    if status in (401, 403):
        return StopExplanation(
            f"The model server refused access (HTTP {status}).",
            "The API key is wrong or expired, or it may not use this model.",
            "Check LEHMUS_API_KEY in .env.",
        )
    if status in (400, 404, 501):
        return StopExplanation(
            f"The model server did not accept the request (HTTP {status}).",
            "The model id or URL may be wrong, or the model may not support this kind of request.",
            "Check LEHMUS_BASE_URL, LEHMUS_MODEL and any per-agent model id in .env.",
        )
    if status in (408, 429) or (isinstance(status, int) and 500 <= status <= 599):
        return StopExplanation(
            f"The model server could not answer (HTTP {status}).",
            "The server is busy or failing.",
            "Wait a few minutes, then run the question again.",
        )
    if detail.get("error") == "APIConnectionError":
        return StopExplanation(
            "Could not connect to the model server.",
            "Possibly the VPN is off, the network is down or LEHMUS_BASE_URL is wrong.",
            "Check the VPN first, then the network and LEHMUS_BASE_URL in .env.",
        )
    return StopExplanation("A request to the model failed.", "Unknown.", REPORT_FAULT)


_CODE_LIMIT_ACTION = "Ask a narrower question. This limit is fixed in the code; .env cannot change it."
FIXED = {
    "data_version_mismatch": StopExplanation(
        "The data platform returned a missing, invalid or different data version during the run.",
        "The published data may have changed during the run, or the container may be outdated.",
        "Recreate the container (README, step 2), then run the question again.",
    ),
    "budget_llm_timeout_s": StopExplanation(
        "The model did not answer in time.",
        "Unknown. The model server may be busy, or the VPN or network may be down.",
        "Check the VPN, then run the question again later.",
    ),
    "budget_question_length": StopExplanation(
        "The question is longer than 4,096 bytes, so the run did not start.",
        "The question text is too long.",
        "Shorten the question.",
    ),
    "budget_context_tokens": StopExplanation(
        "The next model request would have been too large.",
        "The run collected more text than one model request may hold.",
        _CODE_LIMIT_ACTION,
    ),
    "budget_reply_tokens": StopExplanation(
        "A model reply was cut off at its length limit.",
        "The model wrote a longer reply than one request allows.",
        _CODE_LIMIT_ACTION,
    ),
    "invalid_output": StopExplanation(
        "The model gave an answer the program could not use.",
        "The model did not follow the required output format or steps.",
        RUN_ONCE_MORE,
    ),
    "gate_rejected": StopExplanation(
        "The model's report failed the program's checks twice.",
        "The model did not fix the problems the checks reported.",
        f"Read the partial report with care. {RUN_ONCE_MORE}",
    ),
}

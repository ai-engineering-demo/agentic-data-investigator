from typing import Any

import pytest

from investigator.retry_notice import retry_notice


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        ({"event": "llm_retry", "error": "InternalServerError", "status_code": 503, "attempt": 2, "max_attempts": 5},
         "Model request failed (HTTP 503), attempt 2 of 5. Attempt 3 starts when the model answers a check."),
        ({"event": "llm_probe", "status": "error", "error": "APIConnectionError", "status_code": None,
          "since_failure_s": 45.2}, "Check failed (no connection), 45 s after the failed request."),
        ({"event": "llm_probe", "status": "ok", "error": None, "status_code": None, "since_failure_s": 15.3},
         "The model answers again. Sending the request again."),
        ({"event": "llm_call", "status": "ok"}, None),
    ],
)
def test_retry_notice(event: dict[str, Any], expected: str | None) -> None:
    assert retry_notice(event) == expected

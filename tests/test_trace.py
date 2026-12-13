import json
from pathlib import Path

from investigator.trace import MAX_SQL_CHARS, Trace

KEY = "sk-test-0123456789abcdef"


def test_key_and_authorization_header_are_redacted(tmp_path: Path) -> None:
    trace = Trace(tmp_path / "trace.jsonl", "run-1", KEY)
    trace.write(
        "error",
        agent="lead",
        args={"headers": {"Authorization": "Bearer other-token"}, "note": f"key={KEY}"},
        status=ValueError(f"bad key {KEY}"),
    )
    text = trace.path.read_text(encoding="utf-8")
    assert KEY not in text
    assert "other-token" not in text
    record = json.loads(text)
    assert record["args"] == {"headers": {"Authorization": "***"}, "note": "key=***"}
    assert record["status"] == "bad key ***"


def test_events_are_appended_and_sql_is_truncated_after_redaction(tmp_path: Path) -> None:
    trace = Trace(tmp_path / "run" / "trace.jsonl", "run-1", KEY)
    trace.write("run_start")
    sql = "x" * (MAX_SQL_CHARS - 4) + KEY
    trace.write("tool_call", agent="analyst", tool="run_query", args={"sql": sql})
    first, second = [json.loads(line) for line in trace.path.read_text(encoding="utf-8").splitlines()]
    assert (first["event"], second["event"]) == ("run_start", "tool_call")
    assert len(second["args"]["sql"]) <= MAX_SQL_CHARS
    assert KEY[:4] not in second["args"]["sql"]

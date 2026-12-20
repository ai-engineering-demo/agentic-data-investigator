"""Portfolio context guards exercised through the real middleware and a scripted model."""

from dataclasses import replace
from pathlib import Path

import pytest
from agent_framework import ChatContext, Message, tool

from investigator.budget import BudgetExceeded
from investigator.config import load_settings
from investigator.context_limits import (
    CONTEXT_BUDGET,
    MAX_QUESTION_BYTES,
    MAX_REPLY_TOKENS,
    check_context,
    check_question,
)
from investigator.orchestrator import run
from tests.fake_llm import FakeLlm
from tests.test_config import make_env
from tests.test_orchestrator import QUESTION, fake_tools, submit_refused


def test_question_overflow_prevents_calls(tmp_path: Path) -> None:
    question = "á" * (MAX_QUESTION_BYTES // 2)
    check_question(question)
    with pytest.raises(BudgetExceeded, match="question_length"):
        check_question(question + "!")
    fake = FakeLlm({})
    settings = replace(load_settings(make_env()), portfolio=True)
    result = run(question + "!", settings, run_dir=tmp_path, make_client=fake.client, open_tools=fake_tools)
    assert (result.status, result.stop_reason) == ("partial", "budget_question_length")
    assert result.counters.llm_calls == 0 and not fake.requests


@pytest.mark.parametrize("portfolio", [True, False])
def test_reply_cap_sent_only_in_portfolio(tmp_path: Path, portfolio: bool) -> None:
    fake = FakeLlm({"lead": [submit_refused()]})
    settings = replace(load_settings(make_env()), portfolio=portfolio)
    result = run(QUESTION, settings, run_dir=tmp_path, make_client=fake.client, open_tools=fake_tools)
    assert result.status == "refused"
    assert fake.requests["lead"][0].get("max_output_tokens") == (MAX_REPLY_TOKENS if portfolio else None)


def test_budget_includes_tools_instructions_history_and_reply() -> None:
    fake = FakeLlm({})
    client = fake.client("lead")
    large = "x" * (CONTEXT_BUDGET - MAX_REPLY_TOKENS)

    @tool(description=large)
    def oversized_tool() -> str:
        return "unused"

    contexts = [
        ChatContext(client, [Message("user", ["question"])], {"instructions": large}),
        ChatContext(client, [Message("user", ["question"])], {"tools": [oversized_tool]}),
        ChatContext(client, [Message("assistant", [large]), Message("user", ["question"])], {}),
    ]
    for context in contexts:
        with pytest.raises(BudgetExceeded, match="context_tokens"):
            check_context(context)
    assert not fake.requests

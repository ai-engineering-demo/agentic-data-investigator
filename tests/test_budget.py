from collections.abc import Callable

import pytest

from investigator.budget import Budget, BudgetExceeded
from investigator.config import load_settings
from investigator.state import Counters
from tests.test_config import make_env


def make_budget(clock: Callable[[], float] = lambda: 0.0, **overrides: str) -> Budget:
    return Budget(load_settings(make_env(**overrides)), Counters(), clock)


def raised_limit(call: Callable[[], None]) -> str:
    with pytest.raises(BudgetExceeded) as error:
        call()
    return error.value.limit_name


def test_max_rounds() -> None:
    budget = make_budget(MAX_ROUNDS="1")
    budget.check_round()
    assert raised_limit(budget.check_round) == "max_rounds"
    assert budget.counters.rounds == 1


def test_max_llm_calls() -> None:
    budget = make_budget(MAX_LLM_CALLS="2")
    budget.check_llm_call()
    budget.check_llm_call()
    assert raised_limit(budget.check_llm_call) == "max_llm_calls"
    assert budget.counters.llm_calls == 2


def test_max_tool_calls() -> None:
    budget = make_budget(MAX_TOOL_CALLS="1")
    budget.check_tool_call("analyst", "list_tables")
    assert raised_limit(lambda: budget.check_tool_call("critic", "run_query")) == "max_tool_calls"


def test_analyst_cap_is_per_delegation() -> None:
    budget = make_budget(ANALYST_MAX_TOOL_CALLS="1")
    budget.check_round()
    budget.check_tool_call("analyst", "list_tables")
    assert raised_limit(lambda: budget.check_tool_call("analyst", "run_query")) == "analyst_max_tool_calls"
    assert budget.counters.tool_calls == 1
    budget.check_round()
    budget.check_tool_call("analyst", "run_query")


def test_critic_cap_counts_queries_per_review() -> None:
    budget = make_budget(CRITIC_MAX_QUERIES="1")
    budget.start_review()
    budget.check_tool_call("critic", "run_query")
    budget.check_tool_call("critic", "list_tables")  # not a query
    assert raised_limit(lambda: budget.check_tool_call("critic", "run_query")) == "critic_max_queries"
    budget.start_review()
    budget.check_tool_call("critic", "run_query")


def test_run_timeout() -> None:
    now = [0.0]
    budget = make_budget(clock=lambda: now[0], RUN_TIMEOUT_S="10")
    budget.check_llm_call()
    now[0] = 10.0
    assert raised_limit(budget.check_llm_call) == "run_timeout_s"

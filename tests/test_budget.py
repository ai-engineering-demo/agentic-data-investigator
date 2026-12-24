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


def test_critic_reserve_survives_delegations_and_reviews() -> None:
    budget = make_budget(MAX_TOOL_CALLS="30")
    for count in (10, 10, 7):
        budget.check_round()
        for _ in range(count):
            budget.check_tool_call("analyst", "run_query")
    assert raised_limit(lambda: budget.check_tool_call("analyst", "list_tables")) == "critic_reserve"
    assert budget.counters.tool_calls == 27 and budget.analyst_tool_calls == 7
    budget.start_review()
    budget.check_tool_call("critic", "run_query")
    # After a review the reserve still holds: a follow-up task cannot use the next review's calls.
    budget.check_round()
    assert raised_limit(lambda: budget.check_tool_call("analyst", "run_query")) == "critic_reserve"
    budget.start_review()
    budget.check_tool_call("critic", "run_query")
    budget.check_tool_call("critic", "run_query")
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


def test_default_recovery_limits_allow_five_attempts_that_time_out() -> None:
    now = [0.0]
    budget = make_budget(clock=lambda: now[0])
    for resends in range(4):
        assert budget.can_resend(resends)
        now[0] += 120.0  # LLM_TIMEOUT_S
        budget.stop_clock(failed_request_s=120.0)
        now[0] += 45.0  # the wait and the slowest answered probe: 15 s + 30 s
        budget.restart_clock()
        assert budget.recovery_left_s() > 0
    assert budget.elapsed_s() == 0.0
    assert not budget.can_resend(4)


def test_time_lost_to_a_failed_model_request_is_not_run_time() -> None:
    now = [0.0]
    budget = make_budget(clock=lambda: now[0], RUN_TIMEOUT_S="10", LLM_RECOVERY_MAX_S="5", LLM_RETRIES="1")
    now[0] = 3.0
    budget.stop_clock(failed_request_s=2.0)  # the request that just failed took 2 of these 3 s
    now[0] = 5.0
    assert (budget.elapsed_s(), budget.lost_s()) == (1.0, 4.0)
    budget.restart_clock()
    now[0] = 6.0
    assert (budget.elapsed_s(), budget.recovery_left_s()) == (2.0, 1.0)
    assert budget.can_resend(0) and not budget.can_resend(1)
    now[0] = 12.0  # wall time 12 s, run time 8 s
    budget.check_llm_call()

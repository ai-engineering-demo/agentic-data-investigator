"""Budget counters and limits for one run (SPEC §3.4, §3.6).

Every `check_*` method raises `BudgetExceeded` when the limit is already used up,
otherwise it counts the new unit of work. A refused unit is not counted.
The limit name is the lower-case name of the setting, e.g. `max_llm_calls`.
"""

import time
from collections.abc import Callable

from investigator.config import Settings
from investigator.state import Counters


class BudgetExceeded(Exception):
    def __init__(self, limit_name: str) -> None:
        super().__init__(f"Budget limit reached: {limit_name}")
        self.limit_name = limit_name


class Budget:
    def __init__(
        self,
        settings: Settings,
        counters: Counters,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self.counters = counters
        self._clock = clock
        self._started = clock()
        self.analyst_tool_calls = 0  # current delegation only
        self.critic_queries = 0  # current review only

    def elapsed_s(self) -> float:
        return self._clock() - self._started

    def check_run_time(self) -> None:
        if self.elapsed_s() >= self._settings.run_timeout_s:
            raise BudgetExceeded("run_timeout_s")

    def check_round(self) -> None:
        """Start one delegation to the Analyst."""
        self.check_run_time()
        if self.counters.rounds >= self._settings.max_rounds:
            raise BudgetExceeded("max_rounds")
        self.counters.rounds += 1
        self.analyst_tool_calls = 0

    def start_review(self) -> None:
        """Reset the per-review Critic query counter."""
        self.check_run_time()
        self.critic_queries = 0

    def check_llm_call(self) -> None:
        """Count one model request; a retry is a new request."""
        self.check_run_time()
        if self.counters.llm_calls >= self._settings.max_llm_calls:
            raise BudgetExceeded("max_llm_calls")
        self.counters.llm_calls += 1

    def check_tool_call(self, agent: str, tool: str) -> None:
        """Count one data tool call by `agent` ("analyst" or "critic").

        `max_tool_calls` stops the run. The two per-worker limits do not: the tool
        wrapper turns them into a structured error for the worker.
        """
        self.check_run_time()
        if self.counters.tool_calls >= self._settings.max_tool_calls:
            raise BudgetExceeded("max_tool_calls")
        if agent == "analyst":
            if self.analyst_tool_calls >= self._settings.analyst_max_tool_calls:
                raise BudgetExceeded("analyst_max_tool_calls")
            self.analyst_tool_calls += 1
        elif agent == "critic" and tool == "run_query":
            if self.critic_queries >= self._settings.critic_max_queries:
                raise BudgetExceeded("critic_max_queries")
            self.critic_queries += 1
        self.counters.tool_calls += 1

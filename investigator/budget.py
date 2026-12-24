"""Budget counters and limits for one run (SPEC §3.4, §3.6).

Every `check_*` method raises `BudgetExceeded` when the limit is already used up,
otherwise it counts the new unit of work. A refused unit is not counted.
Limit names match settings except for the derived `critic_reserve`.

Run time excludes the time lost to failed model requests and their recovery (SPEC §3.6):
the call-counting middleware stops the run clock while it waits for the model to answer
again, up to `LLM_RECOVERY_MAX_S` per run.
"""

import asyncio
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
        self._lost_s = 0.0  # time lost to failed model requests and finished recoveries
        self._stopped_at: float | None = None  # clock value when the run clock was stopped
        self.deadline: asyncio.Timeout | None = None  # the run's hard limit, set by the orchestrator
        self.analyst_tool_calls = 0  # current delegation only
        self.critic_queries = 0  # current review only
        # Kept for every review, not only the first: gate 4 can require a review after `revise`
        # (SPEC §3.6). Leave at least one discovery call even in a tiny run.
        self._critic_reserve = min(settings.critic_max_queries, settings.max_tool_calls - 1)

    def elapsed_s(self) -> float:
        """Run time so far: wall time minus the time lost to failed model requests."""
        now = self._stopped_at if self._stopped_at is not None else self._clock()
        return now - self._started - self._lost_s

    def lost_s(self) -> float:
        """Time lost so far to failed model requests and recovery; not run time."""
        stopped = self._clock() - self._stopped_at if self._stopped_at is not None else 0.0
        return self._lost_s + stopped

    def can_resend(self, resends: int) -> bool:
        """Whether a model request already sent again `resends` times may be recovered once more."""
        return resends < self._settings.llm_retries and self.recovery_left_s() > 0

    @property
    def max_attempts(self) -> int:
        """Most times one model request is sent: the first attempt plus the resends."""
        return self._settings.llm_retries + 1

    def recovery_left_s(self) -> float:
        return self._settings.llm_recovery_max_s - self.lost_s()

    def stop_clock(self, failed_request_s: float) -> None:
        """Stop the run clock after a failed model request; its own duration is not run time either.

        The run's hard deadline is lifted until `restart_clock`.
        """
        self._lost_s += failed_request_s
        self._stopped_at = self._clock()
        self._reschedule(None)

    def restart_clock(self) -> None:
        """Restart the run clock and re-arm the hard deadline for the run time that is left."""
        if self._stopped_at is None:
            return
        self._lost_s += self._clock() - self._stopped_at
        self._stopped_at = None
        self._reschedule(max(self._settings.run_timeout_s - self.elapsed_s(), 0.001))

    def _reschedule(self, remaining_s: float | None) -> None:
        """Move the hard deadline to `remaining_s` from now, or lift it (None)."""
        if self.deadline is None or self.deadline.expired():
            return
        self.deadline.reschedule(None if remaining_s is None else asyncio.get_running_loop().time() + remaining_s)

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
        """Reset the per-review query counter. The Critic reserve stays for later reviews."""
        self.check_run_time()
        self.critic_queries = 0

    def check_llm_call(self) -> None:
        """Count one model request. Sending it again after a transient error is not a new one (SPEC §3.6)."""
        self.check_run_time()
        if self.counters.llm_calls >= self._settings.max_llm_calls:
            raise BudgetExceeded("max_llm_calls")
        self.counters.llm_calls += 1

    def check_tool_call(self, agent: str, tool: str) -> None:
        """Count one data tool call by `agent` ("analyst" or "critic").

        Worker limits return control to the Lead. Only a run limit stops the run.
        """
        self.check_run_time()
        critic_query = agent == "critic" and tool == "run_query"
        # A fourth query after using the last reserved call must still allow a verdict.
        if critic_query and self.critic_queries >= self._settings.critic_max_queries:
            raise BudgetExceeded("critic_max_queries")
        if self.counters.tool_calls >= self._settings.max_tool_calls:
            raise BudgetExceeded("max_tool_calls")
        if agent == "analyst":
            if self._settings.max_tool_calls - self.counters.tool_calls <= self._critic_reserve:
                raise BudgetExceeded("critic_reserve")
            if self.analyst_tool_calls >= self._settings.analyst_max_tool_calls:
                raise BudgetExceeded("analyst_max_tool_calls")
            self.analyst_tool_calls += 1
        elif critic_query:
            self.critic_queries += 1
        self.counters.tool_calls += 1

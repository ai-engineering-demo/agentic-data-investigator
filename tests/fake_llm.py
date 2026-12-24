"""Scripted fake of the Lehmus Responses API for offline tests (SPEC §0.2 rule 4).

Each agent gets a real `OpenAIChatClient` whose HTTP transport is an in-process
`httpx2.MockTransport` (the probe method in docs/verified_facts.md, Appendix). The framework's
tool loop, middleware and response parsing run unchanged; only the model replies are scripted,
one step per model request, per agent. Outputs of this fake are never reported as system
results (SPEC §0.2 rule 4).

Example: `FakeLlm({"lead": [call("submit_report", report_json="{...}")]})`. One response that
requests several tools: `calls(call("run_query", ...), call("list_tables"))`.

Failures for the recovery path (SPEC §3.6): `failures={"analyst": [None, 503]}` gives the
outcome of each request of that agent in order (`None` = the scripted reply, an int = that HTTP
status, `"timeout"` = a read timeout). Probes are answered with "ready" unless `probe_failures`
says otherwise; they consume no scripted step and are counted in `probes`, not `requests`.
"""

import json
from typing import Any

import httpx2
from agent_framework.openai import OpenAIChatClient
from openai import AsyncOpenAI

from investigator.llm import PROBE_INPUT

Step = dict[str, Any]
Outcome = int | str | None  # HTTP status, "timeout", or None for the normal reply


def call(name: str, **arguments: Any) -> Step:
    """The model calls one tool with these arguments."""
    return {"type": "function_call", "name": name, "arguments": json.dumps(arguments)}


def calls(*steps: Step) -> Step:
    """The model requests several tools in one response, in this order."""
    return {"type": "batch", "items": list(steps)}


def say(content: str | dict[str, Any]) -> Step:
    """The model answers with text; a dict is sent as its JSON text."""
    return {"type": "message", "text": content if isinstance(content, str) else json.dumps(content)}


def _output_item(step: Step, number: int | str) -> dict[str, Any]:
    if step["type"] == "function_call":
        return {"type": "function_call", "id": f"fc_{number}", "call_id": f"call_{number}", "name": step["name"],
                "arguments": step["arguments"], "status": "completed"}
    return {"type": "message", "id": f"msg_{number}", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": step["text"], "annotations": []}]}


def _response(step: Step, number: int) -> dict[str, Any]:
    return {
        "id": f"resp_{number}", "object": "response", "created_at": 0, "model": "fake", "status": "completed",
        "output": ([_output_item(item, f"{number}_{index}") for index, item in enumerate(step["items"])]
                   if step["type"] == "batch" else [_output_item(step, number)]),
        "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
        "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
                  "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}},
    }


def _failure(request: httpx2.Request, outcomes: list[Outcome] | None) -> httpx2.Response | None:
    """The next scripted failure for a request, or None when it should get the normal reply."""
    outcome = outcomes.pop(0) if outcomes else None
    if outcome == "timeout":
        raise httpx2.ReadTimeout("fake read timeout", request=request)
    if isinstance(outcome, int):
        return httpx2.Response(outcome, json={"error": {"message": f"fake HTTP {outcome}"}})
    return None


class FakeLlm:
    """Scripted model replies per agent; records every request body the framework sent."""

    def __init__(
        self,
        scripts: dict[str, list[Step]],
        failures: dict[str, list[Outcome]] | None = None,
        probe_failures: dict[str, list[Outcome]] | None = None,
    ) -> None:
        self.scripts = {agent: list(steps) for agent, steps in scripts.items()}
        self.failures = {agent: list(outcomes) for agent, outcomes in (failures or {}).items()}
        self.probe_failures = {agent: list(outcomes) for agent, outcomes in (probe_failures or {}).items()}
        self.requests: dict[str, list[dict[str, Any]]] = {}
        self.probes: dict[str, int] = {}
        self._count = 0

    def client(self, agent: str) -> OpenAIChatClient:
        """Chat client for one agent, configured like `investigator.llm.build_chat_client`."""

        def handler(request: httpx2.Request) -> httpx2.Response:
            body = json.loads(request.content)
            if body.get("input") == PROBE_INPUT:
                self.probes[agent] = self.probes.get(agent, 0) + 1
                failed = _failure(request, self.probe_failures.get(agent))
                return failed or httpx2.Response(200, json=_response(say("ready"), 0))
            self.requests.setdefault(agent, []).append(body)
            failed = _failure(request, self.failures.get(agent))
            if failed is not None:
                return failed
            steps = self.scripts.get(agent)
            if not steps:  # 400, not 500: a test-script error must not be recovered as transient
                return httpx2.Response(400, json={"error": {"message": f"fake script for {agent} is exhausted"}})
            self._count += 1
            return httpx2.Response(200, json=_response(steps.pop(0), self._count))

        http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
        async_client = AsyncOpenAI(api_key="fake-key", base_url="https://fake.invalid/v1", max_retries=0,
                                   http_client=http_client)
        return OpenAIChatClient(model=f"fake-{agent}", async_client=async_client,
                                function_invocation_configuration={"allow_concurrent_invocation": False})

    def unused(self) -> dict[str, int]:
        """Number of scripted steps not consumed, per agent."""
        return {agent: len(steps) for agent, steps in self.scripts.items() if steps}

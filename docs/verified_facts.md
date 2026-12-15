# Verified facts

> **What:** library facts the code may rely on, each with a proof. **Why:** Microsoft Agent Framework changes class names and parameters between versions; code written from memory or from web examples is likely wrong (SPEC §0.2). **How to use:** before using an API in `investigator/`, find it here; if it is not here or marked `unknown`, verify it first and add it.
>
> Part A (stage 1): library API, verified on the installed packages with **no model call**. Part B (stage 2): behaviour on Lehmus and the real model.

## Terms

| Term | Meaning |
| --- | --- |
| Responses API | OpenAI HTTP API `POST <base_url>/responses`. Lehmus exposes an OpenAI-compatible version of it (checked in stage 2). |
| Chat client | Framework object that sends one request to the model API and parses the reply. Here: `OpenAIChatClient`. |
| Agent | Framework object = chat client + instructions + tools. `agent.run(...)` runs the model ↔ tool loop until the model returns text. |
| Function tool | A Python function the model may call. The framework builds a JSON schema from the type hints, runs the function, and sends the result back to the model. |
| Tool loop iteration | One model request inside `agent.run`. A run with one tool call needs 2 iterations: (1) model asks for the tool, (2) model reads the result and answers. |
| Middleware | A hook the framework calls around each model request (chat middleware) or each tool call (function middleware). |
| MCP | Model Context Protocol. final-sub exposes its 4 data tools as an MCP server. |
| Streamable HTTP | The MCP transport over HTTP used by final-sub at `MCP_URL` (`http://127.0.0.1:8000/mcp`). |

## Proof notation

- `SP/...` = `.venv/lib/python3.14/site-packages/...` (installed code of the pinned version), with line numbers.
- **Probe** = an offline script that runs the real framework against a **fake** Responses server (`httpx2.MockTransport`, see Appendix). No network, no Lehmus, no model. It proves what the framework *sends and does*; it proves nothing about how Lehmus or a model behaves (that is Part B).
- Web docs (learn.microsoft.com, modelcontextprotocol.io) are not versioned to these pins, so they were **not** used as proof. The installed source and its docstrings are the documentation for the pinned version.

## Part A: library API (stage 1)

### A.0 Installed versions (Python 3.14.4, venv `final-main/.venv`)

| Package (pinned in `requirements.txt`) | Version | Import name |
| --- | --- | --- |
| `agent-framework-core` | 1.27.0 | `agent_framework` |
| `agent-framework-openai` | 1.18.2 | `agent_framework.openai` (lazy re-export of `agent_framework_openai`) |
| `mcp` | 2.3.0 | `mcp` |
| `python-dotenv` | 1.2.4 | `dotenv` |
| `pandas` | 3.1.2 | `pandas` |
| `pytest` | 9.2.0 | `pytest` |
| `openai` (pinned directly: `llm.py` injects `AsyncOpenAI`, A1.5) | 3.68.0 | `openai` (HTTP library underneath: `httpx2`, not `httpx`) |

Proof: `.venv/bin/python -c "import importlib.metadata as m; ..."` and `.venv/bin/pip check` → "No broken requirements found." (output in the stage 1 report). The meta-package `agent-framework==1.27.0` was **not** installed: it only depends on `agent-framework-core[all]`, which pulls ~30 provider packages (Azure, Bedrock, Gemini, …) that this project does not use (proof: `pip install --dry-run --report - agent-framework==1.27.0`).

**Names that do not exist in 1.27.0** (common in older web examples): `ChatAgent`, `ai_function`, `AIFunction`, `AgentRunResponse`, `ChatMessage`. Proof: `getattr(agent_framework, name)` → missing. Use `Agent`, `tool`, `FunctionTool`, `AgentResponse`, `Message`.

### A.1 Agent Framework: OpenAI Responses client

| # | Fact | Proof |
| --- | --- | --- |
| A1.1 | Import: `from agent_framework.openai import OpenAIChatClient`. Despite the name, this is the **Responses API** client. The Chat Completions client is `OpenAIChatCompletionClient`. | `SP/agent_framework/openai/__init__.py:6-10` (docstring "OpenAIChatClient (Responses API)"); `SP/agent_framework_openai/_chat_client.py:4721-4728` |
| A1.2 | Constructor (keyword-only after `model`): `OpenAIChatClient(model=..., *, api_key=..., base_url=..., async_client=..., middleware=..., function_invocation_configuration=..., default_headers=..., ...)`. | `inspect.signature(OpenAIChatClient.__init__)`; `_chat_client.py:4838-4858` |
| A1.3 | `base_url` and `api_key` are passed straight into `openai.AsyncOpenAI(api_key=..., base_url=...)`. | `SP/agent_framework_openai/_shared.py:325-338` |
| A1.4 | **`base_url` must include `/v1`.** The SDK appends `/responses` to `base_url`. Probe: `base_url="https://example.invalid/v1"` → request sent to `https://example.invalid/v1/responses`. So `LEHMUS_BASE_URL=https://api.lehmus-ai.oulu.fi/v1` → `.../v1/responses`, the route tested by curl in PROMPTS step 0. | `SP/openai/resources/responses/responses.py:1432` (`"/responses"`); `SP/openai/_data_residency.py:15` (default `https://api.openai.com/v1`); Probe 3 |
| A1.5 | **`OpenAIChatClient` has no `timeout` parameter.** Only `RawOpenAIChatClient` has one, and that class has no tool loop or middleware (so it cannot run function tools). Verified way to set a timeout: build `AsyncOpenAI(api_key=..., base_url=..., timeout=<seconds>, max_retries=<n>)` and pass it as `async_client=`; the explicit `model=` is still used. Probe: injected client → `client.client.timeout == 120.0`, `client.model == "m"`. | `inspect.signature(...)` → `'timeout' in params` is `False` for `OpenAIChatClient`, `True` for `RawOpenAIChatClient`; `_chat_client.py:738-757, 795-796, 4838-4858`; Probe 8 |
| A1.6 | SDK defaults when not set: timeout `connect=5s, total=600s`; `max_retries=2`. | `SP/openai/_constants.py:7-8` |
| A1.7 | SDK retries are **invisible** to framework middleware: one `max_retries=1` call that got HTTP 500 then 200 made 2 HTTP requests but 1 chat-middleware call. Impact: set `max_retries=0` explicitly on the injected `AsyncOpenAI`, so that every resend is made by the harness, which traces it and applies its limits (SPEC §3.6, A4.9). | Probe 12 |
| A1.8 | Without explicit args the client reads `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_CHAT_MODEL`/`OPENAI_MODEL`. Our settings use `LEHMUS_*` names, so pass all values explicitly. | `_chat_client.py:4899-4910` |
| A1.9 | **Server-side conversation state by default.** `STORES_BY_DEFAULT = True`: in a tool loop the 2nd request sends `previous_response_id=<id of 1st response>` and only the new `function_call_output`, so the server must remember the 1st response. With `default_options={"store": False}` on the `Agent`, every request sends `store: false`, no `previous_response_id`, and the full history (`message`, `function_call`, `function_call_output`). Whether Lehmus supports `previous_response_id`: **unknown** (stage 2). | `_chat_client.py:625, 1254-1265`; `SP/agent_framework/_agents.py:1629-1633`; Probe 3 (`prev=resp_1`, input `['function_call_output']`); Probe 7 (`store=False prev=None input_types=['message','function_call','function_call_output']`) |
| A1.10 | Request body sent by the client: keys `include, input, instructions, model, stream, tool_choice, tools` (+ `previous_response_id` or `store` per A1.9). Agent instructions go in the top-level `instructions` field, not as a system message. Header `authorization` is sent. | Probe 3 |
| A1.11 | Errors: HTTP 500 and connection refused both raise `agent_framework.exceptions.ChatClientException`; the original `openai` error is in `__cause__` (`openai.InternalServerError` with `status_code=500`; `openai.APIConnectionError`). The attribute `inner_exception` was `None` in both probes, so use `__cause__`. | `_chat_client.py:875-890`; `SP/agent_framework/exceptions.py:79`; Probes 10-11 |
| A1.12 | Does Lehmus accept this request shape, tool definitions and `tool_choice`? **unknown** (stage 2). | — |
| A1.13 | **Probe request and per-request timeout.** `OpenAIChatClient.client` is the injected `AsyncOpenAI` and `.model` its model id (A1.5). `AsyncOpenAI.responses.create(model=..., input=..., store=False, timeout=<seconds>)` accepts a per-request `timeout`, so a probe can use a shorter limit than `LLM_TIMEOUT_S` on the same client. Errors from this direct call are the `openai` classes themselves, not wrapped in `ChatClientException`. `APITimeoutError` is a subclass of `APIConnectionError`; `RateLimitError` (429) and `InternalServerError` (5xx, including 501) are subclasses of `APIStatusError`, which has `status_code`. | `inspect.signature(AsyncResponses.create)` (`timeout`, `store`, `input`, `model` present); `__mro__` of the three errors; Probe 16 |

### A.2 Agent Framework: agents and function tools

| # | Fact | Proof |
| --- | --- | --- |
| A2.1 | Create an agent: `from agent_framework import Agent`; `Agent(client, instructions=None, *, name=None, description=None, tools=None, default_options=None, middleware=None, ...)`. | `inspect.signature(Agent.__init__)`; `SP/agent_framework/_agents.py:2157` |
| A2.2 | Typed function tool: decorate a sync or **async** function with `@tool` (`from agent_framework import tool`). Name = function name, description = docstring, parameters from type hints; `Annotated[int, pydantic.Field(description=...)]` adds a parameter description. Optional `@tool(name=..., description=..., max_invocations=...)`. Example `add(a: Annotated[int, Field(description="first")], b: int) -> int` → schema `{"name":"add","description":"Add two integers.","parameters":{"properties":{"a":{"description":"first","type":"integer",...},"b":{"type":"integer",...}},"required":["a","b"],...}}`. | `inspect.signature(tool)`; `SP/agent_framework/_tools.py:1897-1928`; Probe 2; Probe 5 (async tool) |
| A2.3 | Pass tools at construction (`Agent(..., tools=[add])`) or per run (`agent.run(..., tools=[...])`). | `inspect.signature(Agent.__init__)`, `inspect.signature(Agent.run)` |
| A2.4 | Run and read the final text: `response = await agent.run("question")` (non-streaming by default, `stream=False`) → `AgentResponse`. `response.text` = concatenation of the text of **all** `response.messages`. In the probe, messages were `['assistant', 'tool', 'assistant']` and `text == 'The sum is 5.'` (the function-call/tool messages had no text). If the model writes text *and* calls a tool in the same turn, that text would also be in `.text` (inferred from the code, not probed). For a strict "last answer", use the text of the last assistant message. | `SP/agent_framework/_types.py:3798-3801`; Probe 3 |
| A2.5 | `AgentResponse` attributes used later: `messages`, `text`, `usage_details`, `finish_reason`, `response_id`, `raw_representation`. | `_types.py:3679-3800` |
| A2.6 | Each `agent.run(...)` without a `session` is a fresh conversation (no history carried between runs). This matches SPEC §3.3 "each worker call starts a fresh conversation". | Probe 13: same agent, `run('q1')` then `run('q2')` → 2nd request `input` only `['q2']`, no `previous_response_id`; Probe 5: inner agent got only its task `hi` |
| A2.7 | **An ordinary exception raised inside a function tool does not stop the run.** The tool loop catches `Exception` and turns it into a tool-error result sent back to the model; only `MiddlewareFailure` and `UserInputRequiredException` propagate to the caller. Impact: a budget limit that must stop the run cannot be signalled by raising `BudgetExceeded` from a data tool; `investigator/mcp_tools.py` returns a structured error and sets `state.stop_reason` instead. Not probed. | `SP/agent_framework/_tools.py:2556-2563` (direct path) and `2692-2698` (middleware path) |

### A.3 Agent Framework: agent as a tool (A3)

| # | Fact | Proof |
| --- | --- | --- |
| A3.1 | **Native API exists:** `agent.as_tool(*, name=None, description=None, arg_name="task", arg_description=None, approval_mode="never_require", stream_callback=None, propagate_session=False) -> FunctionTool`. Schema: one required string argument `task`. Returns the sub-agent's `final_response.text`. | `inspect.signature(Agent.as_tool)`; `_agents.py:664-878`; Probe 6 (schema `{"properties":{"task":{"type":"string",...}},"required":["task"],"additionalProperties":false}`) |
| A3.2 | `as_tool` always runs the sub-agent with **`stream=True`** (streaming Responses). Whether Lehmus streams correctly: **unknown** (stage 2). The probe did not exercise streaming. | `_agents.py:829-834` |
| A3.3 | **Plain async function tool that runs another agent works** (the fallback in SPEC A3): `@tool async def ask_inner(task: str) -> str: return (await inner.run(task)).text`. Probe: outer called `ask_inner`, the inner agent ran (non-streaming), the tool output `"inner says hello"` was sent back to the outer model as `function_call_output`, final text `'outer got: inner says hello'`. This form also lets our code validate the worker JSON and store evidence before returning (SPEC §3.4 `agents.py`). | Probe 5 |

### A.4 Agent Framework: counting model calls, token usage, iteration caps

| # | Fact | Proof |
| --- | --- | --- |
| A4.1 | **Count every model call with chat middleware.** Subclass `agent_framework.ChatMiddleware` and implement `async def process(self, context: ChatContext, call_next) -> None` (call `await call_next()`); after `call_next()` `context.result` holds the `ChatResponse`. Register on the client (`OpenAIChatClient(..., middleware=[m])`) or on the agent (`Agent(..., middleware=[m])`). The tool loop calls it once per model request: 1 tool call → 2 calls (Probe 3, client-level; Probe 9, agent-level). A middleware on a client shared by two agents counted both agents' calls (Probe 5: outer 2 + inner 1 = 3). A decorator form `@chat_middleware` also exists (not probed). | `inspect.signature(ChatMiddleware.process)`; `SP/agent_framework/_middleware.py:1023-1083`; Probes 3, 5, 9 |
| A4.2 | Tool calls can be hooked the same way with `FunctionMiddleware.process(context: FunctionInvocationContext, call_next)` (signature verified, not probed). Our own tool functions can also count themselves. | `inspect.signature(FunctionMiddleware.process)` |
| A4.3 | **Token usage:** `AgentResponse.usage_details` is a dict (`UsageDetails`) with `input_token_count`, `output_token_count`, `total_token_count` (+ cache/reasoning counts), summed over all model calls in the run. Probe: 2 calls × (10 in, 5 out) → `input_token_count=20, output_token_count=10, total_token_count=30`. Filled from the Responses `usage` object; whether Lehmus returns `usage`: **unknown** (stage 2). | `_types.py:584`; `_chat_client.py:4690-4710`; `_tools.py:6106, 6198-6205`; Probe 3 |
| A4.4 | **Cap tool-loop iterations:** `OpenAIChatClient(..., function_invocation_configuration={"max_iterations": N, "max_function_calls": M})` (a `TypedDict`). Defaults: `max_iterations=40`, `max_function_calls=None` (unlimited), `max_consecutive_errors_per_request=3`, `allow_concurrent_invocation=True`. `max_iterations` caps model round-trips; `max_function_calls` caps tool executions and is checked **after** each batch of parallel calls (best effort). `max_duration_seconds` (default `None`) is a wall-clock budget for the whole tool loop: it is also checked only after each batch, so it does not interrupt a model call or tool that is running; when exceeded, tools are disabled and the model is asked for a text answer (same path as `max_function_calls`). Not probed. Impact: it can help `RUN_TIMEOUT_S` but cannot replace a hard timeout around the run. With the default `allow_concurrent_invocation=True`, the function calls of one model response run concurrently via `asyncio.gather`; `False` runs them one by one in model order (not probed). | `SP/agent_framework/_tools.py:110-111, 2109-2230` (`max_duration_seconds`: 2129-2139, 2168-2174; `allow_concurrent_invocation`: 2142-2144, 2908-2930); `inspect.signature(OpenAIChatClient.__init__)` |
| A4.5 | **When `max_iterations` is reached the framework makes one extra model call** with `tool_choice="none"` to force a text answer. Probe: `max_iterations=2`, model kept calling a tool → **3** model calls, last request `tool_choice: "none"`, text `'forced final'`. Impact: worst case per run = `max_iterations + 1` model calls; our budget must count via middleware (A4.1), not assume `max_iterations`. | `_tools.py:6077, 6169-6205`; Probe 4 |
| A4.6 | Because the cap is on the client, agents that need different caps need different client instances (or the per-run override, which was not verified: **unknown**). | `_chat_client.py:4838-4858` |
| A4.7 | An exception raised by **chat** middleware (before or after `call_next()`) is not caught by the tool loop: the model request in the loop has no `try/except`, so it propagates out of `agent.run`. `investigator/agents.py` uses this to stop a worker on `BudgetExceeded("max_llm_calls")`, and raises `RunStopped` there once `state.stop_reason` is set. Probe 14: the exception came out of the outer `agent.run` unchanged (not wrapped, `__cause__` `None`), and the model request it guarded was not sent. | `SP/agent_framework/_tools.py:6078-6092`; `SP/agent_framework/_middleware.py:1697-1700` (only `MiddlewareTermination` is caught); Probe 14 |
| A4.8 | For a non-streaming call, read `context.result` as `ChatResponse` (`from agent_framework import ChatResponse`). Iterate over `response.messages` and each `message.contents` in order. [CountLlmCalls](../investigator/agents.py) records `requested_tools` as the names of local `function_call` items, excluding informational and hosted calls. A single response can request multiple tools before any of them returns. Check the subsequent tool events for actual execution. | Probe 15 (stage 6); installed source: `SP/agent_framework/__init__.py:255-262`, `_middleware.py:653-656`, `_types.py:856-900,3270-3284`, `_tools.py:2711-2716,4894-4901,6078-6125` |
| A4.9 | **A chat middleware can send the same model request again** by calling `call_next()` a second time after the first call raised: the pipeline's last handler calls the client again with the same `context.messages` and options. Probe 16: agent-level middleware, `store=False`, fake server answered HTTP 503 then 200 → 1 middleware call, 2 HTTP requests with identical bodies, `ChatClientException` with `__cause__` `InternalServerError` (`status_code=503`) caught in between, final text returned normally. [CountLlmCalls](../investigator/agents.py) uses this to resend a request after a transient error (SPEC §3.6). | `SP/agent_framework/_middleware.py:1675-1697` (`final_wrapper` calls `final_handler(context)` on every call), `1868-1883` (`_final_handler`); Probe 16 |
| A4.10 | **The run's hard deadline can be lifted and re-armed** (Python 3.14 standard library): `asyncio.timeout(delay)` yields an `asyncio.Timeout`; `reschedule(None)` removes the deadline, `reschedule(when)` sets it to loop time `when`, `expired()` tells whether it already fired. Probe 17: deadline 0.2 s, `reschedule(None)`, slept 0.4 s without cancellation, then `reschedule(now + 0.1)` → `TimeoutError` after the `async with` block. [Budget](../investigator/budget.py) uses this to stop the run clock during recovery. | `inspect.signature(asyncio.Timeout.reschedule)` → `(self, when: float | None)`; Probe 17 |

### A.5 mcp SDK (2.3.0): Streamable HTTP client

| # | Fact | Proof |
| --- | --- | --- |
| A5.1 | Low-level session: `from mcp import ClientSession`; `from mcp.client.streamable_http import streamable_http_client`. `streamable_http_client(url, *, http_client=None, terminate_on_close=True, max_sse_event_size=1048576)` is an async context manager that yields a **2-tuple** `(read_stream, write_stream)`. | `inspect.signature(streamable_http_client)`; `SP/mcp/client/streamable_http.py:713`; Probe A (`tuple len: 2`) |
| A5.2 | Connect → initialize → list → call → close: `async with streamable_http_client(url) as (read, write): async with ClientSession(read, write) as session: await session.initialize(); await session.list_tools(); await session.call_tool(name, arguments)`. Leaving both `async with` blocks closes the session. Probe against the running final-sub: server `mock-data-platform`, protocol `2025-11-25`, tools `['list_tables', 'get_table_schema', 'get_table_sample', 'execute_readonly_query']`, then "closed cleanly". | `inspect.signature(ClientSession.initialize/list_tools/call_tool)`; `SP/mcp/client/session.py:388`; Probe A |
| A5.3 | High-level alternative: `from mcp import Client`; `async with Client(url) as client: await client.list_tools(); await client.call_tool(name, args)`. A string URL uses `streamable_http_client`; `__aenter__` calls `initialize()`. This is the form used by `final-sub/scripts/mcp_client_check.py` with the same `mcp==2.3.0`. | `SP/mcp/client/client.py:267-295, 463`; Probe C |
| A5.4 | `call_tool` returns `CallToolResult` with fields `content`, `structured_content`, `is_error`, `meta`, `result_type`. ClientSession's annotation also allows `InputRequiredResult` (not seen with final-sub). | `mcp.types.CallToolResult.model_fields`; `inspect.signature(ClientSession.call_tool)` |
| A5.5 | Successful query: `execute_readonly_query({"sql": "SELECT COUNT(*) AS n FROM sales"})` → `is_error=False`, `structured_content={'ok': True, 'columns': ['n'], 'rows': [[289]], 'row_count': 1, 'truncated': False}`. | Probe A |
| A5.6 | Rejected argument (missing `table` for `get_table_schema`) → `is_error=True`, `structured_content=None`, error only as text in `content` (`"Error executing tool get_table_schema: 1 validation error ..."`). This confirms SPEC §3.5 rule 2 (check `is_error` first). | Probe A |
| A5.7 | Timeouts: `ClientSession(read, write, read_timeout_seconds=...)`, `Client(url, read_timeout_seconds=...)`, and per call `call_tool(..., read_timeout_seconds=...)`. On expiry they raise `MCPError(REQUEST_TIMEOUT)` (docstring of `send_request`). **They do not bound a hung server:** the clock starts only after the request is handed to the transport (`jsonrpc_dispatcher.py:408-416`), and the transport sends notifications inline in `post_writer` (`streamable_http.py:682`), so one stalled POST blocks every later write and the clock never starts. Stage 4 test with a stalling proxy: `read_timeout_seconds=2` → no return after 12 s. `asyncio.timeout(...)` around `call_tool` does fire; the caller-cancel path then waits up to 5 s more for a shielded courtesy-cancel write (`_ABANDON_WRITE_TIMEOUT = 5`, `jsonrpc_dispatcher.py:73`): measured 7.0 s for a 2 s timeout. `mcp_tools.py` uses `asyncio.timeout(remaining run time)`. | `inspect.signature(...)`; `SP/mcp/client/session.py:540-586`; `tests/test_mcp_tools.py::test_stalled_server_stops_at_run_timeout` |
| A5.8 | **Connection refused** (`http://127.0.0.1:1/mcp`): both forms fail in ~0.01 s with `builtins.ExceptionGroup` ("unhandled errors in a TaskGroup (1 sub-exception)") whose sub-exception is `httpx2.ConnectError: All connection attempts failed`. Impact: catch `ExceptionGroup` (or `except* httpx2.ConnectError`), not `ConnectionRefusedError` or `httpx.ConnectError`. **Connection lost mid-run** (stage 4, local TCP proxy in front of final-sub, all connections aborted after one successful call): the next `call_tool` does not raise an `Exception`; the transport's task group fails (`httpx2.ConnectError`), **cancels** the caller (`CancelledError`, a `BaseException`) and raises an `ExceptionGroup` when the session blocks exit. `open_mcp_tools` therefore maps an exit failure of a cancelled body to `PlatformUnavailable` and sets `state.stop_reason`; earlier evidence is kept. Stage 4 probe (scratch script, not kept): a `KeyError` raised by the caller's body inside the open `streamable_http_client` + `ClientSession` blocks came out as `ExceptionGroup(ExceptionGroup(KeyError))`, so `open_mcp_tools` re-raises the original exception after closing the session. | Probes B, C; `tests/test_mcp_tools.py::test_connection_lost_mid_run_gives_platform_unavailable` |
| A5.9 | Calling MCP from inside the framework's event loop (A5 in SPEC): **unknown** until stage 2. | — |
| A5.10 | A `CallToolResult` can be built directly with keyword arguments, e.g. `CallToolResult(content=[], structured_content={...}, is_error=False)`; `CallToolResult(content=[TextContent(type="text", text="bad")], is_error=True)` gives `structured_content=None`. `tests/test_orchestrator.py` uses this for its fake MCP session. | `.venv/bin/python -I -c "from mcp.types import CallToolResult; ..."` (stage 6) |

### A.6 python-dotenv

| # | Fact | Proof |
| --- | --- | --- |
| A6.1 | `dotenv_values(dotenv_path=None, stream=None, verbose=False, interpolate=True, encoding='utf-8') -> dict[str, str | None]` parses a `.env` file without changing `os.environ`. `investigator/config.py` uses it and overlays `os.environ`, so a variable set in the shell wins over `.env`. | `inspect.signature(dotenv.dotenv_values)` |

## Part B: behaviour on Lehmus (stage 2)

> **What:** results of `scripts/spike_lehmus.py` against the real Lehmus API and the running final-sub. **Why:** Part A proves what the framework sends; only a real run proves what Lehmus and each model accept. **Result:** with `store: False`, `Qwen3.8-27B` passed all 7 checks; `Gemma4 31B` passed checks 1–4 and failed check 5; `Qwen3.6-35B-A3B` failed check 2. The human chooses the model (PROMPTS step 2).

### B.0 Runs

All runs: 2026-12-13, host `api.lehmus-ai.oulu.fi`, route `POST /v1/responses` (A1.4), `OpenAIChatClient` with an injected `AsyncOpenAI(timeout=120.0, max_retries=0)` (A1.5, A1.7), `max_iterations=5` (A4.4). An agent-level `ChatMiddleware` (A4.1) counts each model request **before** it is sent; the script stops a model at its first failed check (SPEC §0.1 rule 5) and never retries.

| Run | Command | Agent options | Models | LLM calls counted | HTTP requests sent |
| --- | --- | --- | --- | --- | --- |
| 1 | `.venv/bin/python scripts/spike_lehmus.py` | default (tool loop uses `previous_response_id`, A1.9) | `Qwen3.8-27B` | 3 | 3 |
| 2 | `... spike_lehmus.py ctraxdkjuwfrlivzrhgt jwwqblcgkizlhxjjbkcp --checks 1,2,3 --max-llm-calls 22` | `store: False` | `Qwen3.8-27B`, `ctraxdkjuwfrlivzrhgt` (Qwen3.6-35B-A3B), `jwwqblcgkizlhxjjbkcp` (Gemma4 31B) | 17 | 16 (B6) |
| 3 | `... spike_lehmus.py jwwqblcgkizlhxjjbkcp --checks 4,5,6,7 --max-llm-calls 20` | `store: False` | `Qwen3.8-27B`, Gemma4 31B | 17 | 17 |
| | | | **Stage total** | **37 / 40** | **36** |

Model choice for runs 2–3: `Qwen3.8-27B` (current `LEHMUS_MODEL`), Qwen3.6-35B-A3B (SPEC A2 fallback 2) and Gemma4 31B in place of GPT OSS 120B, which `GET /v1/models` does not list (B8). Qwen3.8-Flash-Next-NVFP4 and Muse Glimmer 30B NVFP4 were not tested (budget).

Token usage fields (from `AgentResponse.usage_details`, A4.3): `input_token_count` = tokens the model read (instructions + input + tool schemas + replayed history); `output_token_count` = tokens it wrote; `total_token_count` = input + output; `cache_read_input_token_count` = part of the input served from the server's prompt cache. Example, Qwen3.8-27B check 1: 83 in + 8 out = 91 total. Values below are "in / out / total" summed over the non-streamed requests of one check.

### B.1 Results per check

| # | Check (assumption) | Qwen3.8-27B | Gemma4 31B | Qwen3.6-35B-A3B |
| --- | --- | --- | --- | --- |
| 1 | Plain request (A1) | PASS; `The capital of Finland is Helsinki.`; 0.41 s; 83 / 8 / 91 | PASS; same text; 0.41 s; 86 / 8 / 94 | PASS; text starts with `\n\n`; 1.41 s; 81 / 136 / 217 |
| 2 | Tool `add(a: int, b: int)` (A2) | Run 1 (default options): **FAIL**, HTTP 501 (B.2). Run 2 (`store: False`): PASS; raw args `{"a": 1234, "b": 5678}`; answer `6912`; 2 requests, 1.13 s; 920 / 59 / 979 | PASS; raw args `{"a": 1234, "b": 5678}`; 2 requests, 1.96 s; 367 / 42 / 409 | **FAIL** before the 2nd request was sent (B.2); 1 request, 3.55 s; 415 / 356 / 771 |
| 3 | `get_value` → `get_value` → `multiply` (A2) | PASS; each call from a separate model turn; raw args `{"key": "pointer"}`, `{"key": "unit_price_b"}`, `{"a": 3.75, "b": 6.2}`; answer `23.25`; 4 requests, 2.76 s; 2566 / 144 / 2710 | PASS; same 3 calls and answer; 4 requests, 3.66 s; 1184 / 78 / 1262 | not run |
| 4 | Agent as tool (A3) | PASS both. Native `as_tool()`: tool arg `{"task": "What is the reference code?"}`, tool result `The reference code is ZQ-4471-MAPLE.`, final `The code is ZQ-4471-MAPLE`, 1.50 s. Plain async tool: same result, 1.25 s. 6 requests (outer 2 + inner 1, twice) | PASS both; final `The code is ZQ-4471-MAPLE.`; native 2.60 s, plain 2.58 s; 6 requests | not run |
| 5 | JSON `{"verdict", "issues"}` (A4) | PASS on first try: `{"verdict": "revise", "issues": [...]}` (15% vs 10%); 1 request, 1.81 s; 140 / 105 / 245 | **FAIL**: both replies wrapped in a ```` ```json ```` fence, so `json.loads` failed at char 0 (B.2); 2 requests, 6.66 s | not run |
| 6 | MCP in the framework's event loop (A5) | PASS; direct `execute_readonly_query` → `{'ok': True, 'columns': ['count_star()'], 'rows': [[289]], 'row_count': 1, 'truncated': False}` in 0.07 s (connect + init + list + call); agent SQL `SELECT COUNT(*) AS row_count FROM sales;`; answer `There are **289 rows** ...`; 2 requests, 1.15 s; 895 / 51 / 946 | not run (stopped at 5) | not run |
| 7 | Prompt size / context (A7) | largest spike instructions 161 chars; `max_model_len` 262144 (B8); 0 requests | not run; `max_model_len` 131072 from the run-2 listing (B8) | not run; `max_model_len` 131072 (B8) |

Latency per model, over all non-streamed requests: **Qwen3.8-27B** 15 requests, mean 0.64 s, max 1.81 s; **Gemma4 31B** 14 requests, mean 1.22 s, max 3.33 s; **Qwen3.6-35B-A3B** 2 requests, 1.40 s and 3.55 s. A6 estimate = 25 calls × mean: Qwen3.8-27B 25 × 0.64 s = 16 s; Gemma4 25 × 1.22 s = 31 s; both far below `RUN_TIMEOUT_S=600`. Caveat: spike prompts are small (≤ 161 chars of instructions); real prompts with skills and evidence will be longer.

### B.2 Exact errors

Run 1, Qwen3.8-27B, check 2, 2nd request (default options):
```text
agent_framework.exceptions.ChatClientException: ("<class 'agent_framework_openai._chat_client.OpenAIChatClient'> service failed to complete the prompt: Error code: 501 - previous_response_id is not supported", InternalServerError('Error code: 501 - previous_response_id is not supported'))
    caused by: openai.InternalServerError: Error code: 501 - previous_response_id is not supported [status_code=501, body={'message': 'previous_response_id is not supported', 'type': 'invalid_request_error'}]
```

Run 2, Qwen3.6-35B-A3B, check 2, before the 2nd request (`store: False`):
```text
agent_framework.exceptions.ChatClientInvalidRequestException: Stateless replay cannot reconstruct reasoning item(s) rs_a26f201684aad0ca for call(s) chatcmpl-tool-9ae0c30c4225b6a8 because required reasoning replay data is missing or invalid. Use service-side continuation or explicitly configured atomic compaction to exclude each complete reasoning/tool-call group.
```

Run 3, Gemma4 31B, check 5 (first reply and the reply after one correction were identical):
```text
CheckFailed: invalid after one correction: Expecting value: line 1 column 1 (char 0); first='```json\n{"verdict": "reject", "issues": [{"claim": "Revenue grew by 10% from 200 to 230", "problem": "The arithmetic is incorrect; a growth from 200 to 230 is a 15% increase, not 10%."}]}\n```'
```

### B.3 Facts established

| # | Fact | Proof |
| --- | --- | --- |
| B1 | Lehmus accepts the framework's Responses request (A1.10) with and without function tool definitions, and returns a `usage` object that the framework maps to `usage_details` (answers the `unknown` in A4.3 and A1.12). | All three models, check 1–2 first request: HTTP 200 |
| B2 | **Lehmus rejects `previous_response_id`** with HTTP 501, body `{'message': 'previous_response_id is not supported', 'type': 'invalid_request_error'}` (answers A1.9). The framework's default tool loop therefore cannot finish any tool call on Lehmus. It surfaces as `ChatClientException` with `__cause__` `openai.InternalServerError` (`status_code=501`), as in A1.11. | B.2, run 1 |
| B3 | **With `Agent(..., default_options={"store": False})` the tool loop works on Lehmus**: each request replays the full history, and Lehmus accepts the `store`, `function_call` and `function_call_output` input items. Impact: input tokens grow with each loop step (Qwen3.8-27B check 3: 568 → 613 → 661 → 724 input tokens). | Runs 2–3, checks 2–4 and 6 |
| B4 | Qwen3.8-27B and Gemma4 31B send function arguments with JSON types matching the schema (`int` for `add`, numbers for `multiply`, strings for `get_value`/`task`) and continue after tool results over 3 dependent steps. | B.1 checks 2–3, raw `function_call` arguments |
| B5 | **Agent as tool works both ways on Lehmus** (native `as_tool()` with a streamed inner run, and a plain async function tool calling `inner.run()`). With `as_tool()` the inner run is streamed: the middleware sees it (counted), but `context.result` is a stream, so per-request latency (0.0 s) and token usage (`None`) are not available from the middleware. The plain function tool gives the inner run's usage normally. | Run 3 check 4, `llm_call` lines with `streamed: True, usage: None` |
| B6 | **Qwen3.6-35B-A3B cannot run a tool loop with `store: False` in this framework version.** Its response contains a reasoning item without replayable encrypted content; the framework refuses to build the next stateless request (`_validate_reasoning_groups_for_stateless_replay`, called at `SP/agent_framework_openai/_chat_client.py:1894`, defined at 1915, raises at 2005; with `store: False` it adds `include: ["reasoning.encrypted_content"]`, lines 1772-1776). The error is raised during request preparation, so the counted 2nd request was **not** sent. Together with B2, neither continuation mode works for this model. | B.2, run 2; installed source |
| B7 | Qwen3.8-27B returned strict JSON on the first try; Gemma4 31B wrapped valid-looking JSON in a markdown fence both times, also after one correction message naming the parse error. | B.1 check 5, B.2 |
| B8 | `GET /v1/models` (no LLM call) lists 5 chat models with `max_model_len`: `Qwen3.8-27B` 262144, `Qwen3.8-Flash-Next-NVFP4` 262144, `ctraxdkjuwfrlivzrhgt` (Qwen3.6-35B-A3B) 131072, `jwwqblcgkizlhxjjbkcp` (Gemma4 31B) 131072, `Muse-Glimmer-30B-NVFP4` 131072. **GPT OSS 120B (`azsydsttjnlbfjbgqnwd`) is not listed.** Whether it is still served: `unknown` (not called). | `AsyncOpenAI(...).models.list()` output, 2026-12-13 |
| B9 | Calling MCP (`ClientSession` over Streamable HTTP) from inside an async function tool, while the agent runs in the same event loop, works (answers A5.9). | Run 3 check 6 |
| B10 | No HTTP 429, timeout or connection error occurred in 36 requests; the slowest request took 3.55 s (timeout is 120 s). | Runs 1–3 output |

### B.4 Go/no-go table

| Assumption | Checks | Qwen3.8-27B | Gemma4 31B | Qwen3.6-35B-A3B |
| --- | --- | --- | --- | --- |
| A1 Responses client + tool loop | 1, 2 | **go with `store: False`** (default `previous_response_id`: no-go, B2) | go with `store: False` | **no-go** (B2, B6) |
| A2 Typed calls, ≥ 3 steps | 2, 3 | **go** | go | not verified |
| A3 Agent as tool | 4 | **go** (native and plain) | go (native and plain) | not verified |
| A4 Parseable JSON | 5 | **go** (first try) | **no-go** with strict `json.loads` (markdown fence, B7) | not verified |
| A5 MCP from the framework's event loop | 6 | **go** | not verified | not verified |
| A6 25 × mean latency ≤ `RUN_TIMEOUT_S` | all | **go only on spike prompts**: 16 s; real-prompt estimate below | go on spike prompts: 31 s | not verified |
| A7 Context fits the largest prompt | 7 | context 262144 tokens; real prompt size `unknown` until prompts exist (stage 5–6) | context 131072 | context 131072 |

**Limits of this spike** (read before relying on B.4):

- Each check ran **once** per model, with instructions of at most 161 characters. Results that may not hold for real prompts (stages 5–6): first-try strict JSON (B7), typed tool arguments (B4), and latency.
- **B6 risk for `Qwen3.8-27B` (not verified):** in the spike it reported 0 reasoning tokens and the tool loop worked. If it returns a reasoning item without replayable encrypted content on longer prompts, the framework stops the run with the same `ChatClientInvalidRequestException` as in B6. Stage 5 must check for this error.
- **A6 with longer outputs (estimate, not measured):** output speed in check 5 was 105 tokens / 1.81 s ≈ 58 tokens/s (Qwen3.8-27B, including reading the input). Time per call ≈ output tokens ÷ 58. If a real call writes 400–1000 tokens: 6.9–17 s per call; 25 calls ≈ 172–431 s (2.9–7.2 min), below `RUN_TIMEOUT_S=600` but with little margin. Real output sizes are measured in stage 5.

## Appendix: offline probe method

The probes ran from a scratch directory (not part of the repo) with `.venv/bin/python -I`, `OPENAI_API_KEY`/`OPENAI_BASE_URL` unset, and dummy key `dummy-key`. Core setup:

```python
import httpx2
from openai import AsyncOpenAI
from agent_framework import Agent, ChatMiddleware, tool
from agent_framework.openai import OpenAIChatClient

def handler(request: httpx2.Request) -> httpx2.Response:
    REQUESTS.append({"url": str(request.url), "body": json.loads(request.content)})
    return httpx2.Response(200, json=response(SCRIPT.pop(0), len(REQUESTS)))  # scripted Responses JSON

http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
oa = AsyncOpenAI(api_key="dummy-key", base_url="https://example.invalid/v1", timeout=7.0,
                 max_retries=0, http_client=http)
client = OpenAIChatClient(model="fake-model", async_client=oa, middleware=[CountCalls()])
```

`SCRIPT` holds the outputs the fake server returns in order (a `function_call` item, then a `message` item with `output_text`), each with `usage = {input_tokens: 10, output_tokens: 5, total_tokens: 15}`. MCP probes A–C used the real final-sub container at `http://127.0.0.1:8000/mcp` (read-only `SELECT COUNT(*)` and a schema call with a missing argument) and the closed port `http://127.0.0.1:1/mcp`.

| Probe | What it ran | Key output |
| --- | --- | --- |
| 2 | `add.to_json_schema_spec()` | schema in A2.2 |
| 3 | agent + `add`; script: call `add(2,3)`, then text | `text='The sum is 5.'`, 2 model calls, usage 20/10/30, URL `.../v1/responses`, req1 `prev=resp_1` |
| 4 | `max_iterations=2`, model keeps calling the tool | 3 model calls, last `tool_choice: none` |
| 5 | outer agent with plain async tool running inner agent | `'outer got: inner says hello'`, 3 model calls |
| 6 | `inner.as_tool(name="inner_tool")` | `FunctionTool`, schema with `task` |
| 7 | probe 3 with `default_options={"store": False}` | no `previous_response_id`, full history replayed |
| 8 | `OpenAIChatClient(model="m", async_client=AsyncOpenAI(timeout=120.0))` | `timeout 120.0`, `model m`, `max_retries 2` |
| 9 | chat middleware on `Agent` instead of client | 2 calls |
| 10–11 | fake HTTP 500 / `httpx2.ConnectError` | `ChatClientException`, `__cause__` `InternalServerError` / `APIConnectionError` |
| 12 | `max_retries=1`, 500 then 200 | 2 HTTP requests, 1 middleware call |
| 13 | same agent run twice without session | 2nd request has only `q2` |
| A | real final-sub via `ClientSession` | tool list, `COUNT(*)=289`, missing-arg `is_error=True` |
| B, C | closed port via `ClientSession` / `Client` | `ExceptionGroup` → `httpx2.ConnectError` |
| 14 | (stage 6) outer agent with a plain async tool running an inner agent and a tool that sets a stop flag; agent-level chat middleware raises a custom exception before `call_next()` once the flag is set | exception propagated out of the outer `agent.run` unchanged; 3 HTTP requests (outer, inner, outer), the guarded 4th request not sent |
| 15 | (stage 6) agent with one tool `ping` and `CountLlmCalls`; fake server script: call `ping`, then text | `llm_call` events: `requested_tools=['ping']`, then `[]`; `usage` present in both |
| 16 | (stage 9) agent-level chat middleware that calls `call_next()` again after `ChatClientException`; fake server: HTTP 503, then a text answer | text `done`, 1 middleware call, 2 HTTP requests, bodies equal, caught `InternalServerError` 503; a direct `client.client.responses.create(model, input, store=False, timeout=1.0)` against HTTP 503 raised `InternalServerError` 503, not a `ChatClientException`, with body keys `input, model, store` |
| 17 | (stage 9) `async with asyncio.timeout(0.2) as t`: `t.reschedule(None)`, sleep 0.4 s, `t.reschedule(now + 0.1)`, sleep 0.5 s | no cancellation during the first sleep, `when()` `None`; `TimeoutError` after the block |

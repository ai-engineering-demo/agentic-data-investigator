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
| A1.7 | SDK retries are **invisible** to framework middleware: one `max_retries=1` call that got HTTP 500 then 200 made 2 HTTP requests but 1 chat-middleware call. Impact: to count "LLM calls including retries" (SPEC §3.4 budget) and to allow at most one retry (SPEC §0.1 rule 5), set `max_retries` explicitly on the injected `AsyncOpenAI` (0 = harness owns the single retry). | Probe 12 |
| A1.8 | Without explicit args the client reads `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_CHAT_MODEL`/`OPENAI_MODEL`. Our settings use `LEHMUS_*` names, so pass all values explicitly. | `_chat_client.py:4899-4910` |
| A1.9 | **Server-side conversation state by default.** `STORES_BY_DEFAULT = True`: in a tool loop the 2nd request sends `previous_response_id=<id of 1st response>` and only the new `function_call_output`, so the server must remember the 1st response. With `default_options={"store": False}` on the `Agent`, every request sends `store: false`, no `previous_response_id`, and the full history (`message`, `function_call`, `function_call_output`). Whether Lehmus supports `previous_response_id`: **unknown** (stage 2). | `_chat_client.py:625, 1254-1265`; `SP/agent_framework/_agents.py:1629-1633`; Probe 3 (`prev=resp_1`, input `['function_call_output']`); Probe 7 (`store=False prev=None input_types=['message','function_call','function_call_output']`) |
| A1.10 | Request body sent by the client: keys `include, input, instructions, model, stream, tool_choice, tools` (+ `previous_response_id` or `store` per A1.9). Agent instructions go in the top-level `instructions` field, not as a system message. Header `authorization` is sent. | Probe 3 |
| A1.11 | Errors: HTTP 500 and connection refused both raise `agent_framework.exceptions.ChatClientException`; the original `openai` error is in `__cause__` (`openai.InternalServerError` with `status_code=500`; `openai.APIConnectionError`). The attribute `inner_exception` was `None` in both probes, so use `__cause__`. | `_chat_client.py:875-890`; `SP/agent_framework/exceptions.py:79`; Probes 10-11 |
| A1.12 | Does Lehmus accept this request shape, tool definitions and `tool_choice`? **unknown** (stage 2). | — |

### A.2 Agent Framework: agents and function tools

| # | Fact | Proof |
| --- | --- | --- |
| A2.1 | Create an agent: `from agent_framework import Agent`; `Agent(client, instructions=None, *, name=None, description=None, tools=None, default_options=None, middleware=None, ...)`. | `inspect.signature(Agent.__init__)`; `SP/agent_framework/_agents.py:2157` |
| A2.2 | Typed function tool: decorate a sync or **async** function with `@tool` (`from agent_framework import tool`). Name = function name, description = docstring, parameters from type hints; `Annotated[int, pydantic.Field(description=...)]` adds a parameter description. Optional `@tool(name=..., description=..., max_invocations=...)`. Example `add(a: Annotated[int, Field(description="first")], b: int) -> int` → schema `{"name":"add","description":"Add two integers.","parameters":{"properties":{"a":{"description":"first","type":"integer",...},"b":{"type":"integer",...}},"required":["a","b"],...}}`. | `inspect.signature(tool)`; `SP/agent_framework/_tools.py:1897-1928`; Probe 2; Probe 5 (async tool) |
| A2.3 | Pass tools at construction (`Agent(..., tools=[add])`) or per run (`agent.run(..., tools=[...])`). | `inspect.signature(Agent.__init__)`, `inspect.signature(Agent.run)` |
| A2.4 | Run and read the final text: `response = await agent.run("question")` (non-streaming by default, `stream=False`) → `AgentResponse`. `response.text` = concatenation of the text of **all** `response.messages`. In the probe, messages were `['assistant', 'tool', 'assistant']` and `text == 'The sum is 5.'` (the function-call/tool messages had no text). If the model writes text *and* calls a tool in the same turn, that text would also be in `.text` (inferred from the code, not probed). For a strict "last answer", use the text of the last assistant message. | `SP/agent_framework/_types.py:3798-3801`; Probe 3 |
| A2.5 | `AgentResponse` attributes used later: `messages`, `text`, `usage_details`, `finish_reason`, `response_id`, `raw_representation`. | `_types.py:3679-3800` |
| A2.6 | Each `agent.run(...)` without a `session` is a fresh conversation (no history carried between runs). This matches SPEC §3.3 "each worker call starts a fresh conversation". | Probe 13: same agent, `run('q1')` then `run('q2')` → 2nd request `input` only `['q2']`, no `previous_response_id`; Probe 5: inner agent got only its task `hi` |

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
| A4.4 | **Cap tool-loop iterations:** `OpenAIChatClient(..., function_invocation_configuration={"max_iterations": N, "max_function_calls": M})` (a `TypedDict`). Defaults: `max_iterations=40`, `max_function_calls=None` (unlimited), `max_consecutive_errors_per_request=3`, `allow_concurrent_invocation=True`. `max_iterations` caps model round-trips; `max_function_calls` caps tool executions and is checked **after** each batch of parallel calls (best effort). | `SP/agent_framework/_tools.py:110-111, 2109-2230`; `inspect.signature(OpenAIChatClient.__init__)` |
| A4.5 | **When `max_iterations` is reached the framework makes one extra model call** with `tool_choice="none"` to force a text answer. Probe: `max_iterations=2`, model kept calling a tool → **3** model calls, last request `tool_choice: "none"`, text `'forced final'`. Impact: worst case per run = `max_iterations + 1` model calls; our budget must count via middleware (A4.1), not assume `max_iterations`. | `_tools.py:6077, 6169-6205`; Probe 4 |
| A4.6 | Because the cap is on the client, agents that need different caps need different client instances (or the per-run override, which was not verified: **unknown**). | `_chat_client.py:4838-4858` |

### A.5 mcp SDK (2.3.0): Streamable HTTP client

| # | Fact | Proof |
| --- | --- | --- |
| A5.1 | Low-level session: `from mcp import ClientSession`; `from mcp.client.streamable_http import streamable_http_client`. `streamable_http_client(url, *, http_client=None, terminate_on_close=True, max_sse_event_size=1048576)` is an async context manager that yields a **2-tuple** `(read_stream, write_stream)`. | `inspect.signature(streamable_http_client)`; `SP/mcp/client/streamable_http.py:713`; Probe A (`tuple len: 2`) |
| A5.2 | Connect → initialize → list → call → close: `async with streamable_http_client(url) as (read, write): async with ClientSession(read, write) as session: await session.initialize(); await session.list_tools(); await session.call_tool(name, arguments)`. Leaving both `async with` blocks closes the session. Probe against the running final-sub: server `mock-data-platform`, protocol `2025-11-25`, tools `['list_tables', 'get_table_schema', 'get_table_sample', 'execute_readonly_query']`, then "closed cleanly". | `inspect.signature(ClientSession.initialize/list_tools/call_tool)`; `SP/mcp/client/session.py:388`; Probe A |
| A5.3 | High-level alternative: `from mcp import Client`; `async with Client(url) as client: await client.list_tools(); await client.call_tool(name, args)`. A string URL uses `streamable_http_client`; `__aenter__` calls `initialize()`. This is the form used by `final-sub/scripts/mcp_client_check.py` with the same `mcp==2.3.0`. | `SP/mcp/client/client.py:267-295, 463`; Probe C |
| A5.4 | `call_tool` returns `CallToolResult` with fields `content`, `structured_content`, `is_error`, `meta`, `result_type`. ClientSession's annotation also allows `InputRequiredResult` (not seen with final-sub). | `mcp.types.CallToolResult.model_fields`; `inspect.signature(ClientSession.call_tool)` |
| A5.5 | Successful query: `execute_readonly_query({"sql": "SELECT COUNT(*) AS n FROM sales"})` → `is_error=False`, `structured_content={'ok': True, 'columns': ['n'], 'rows': [[289]], 'row_count': 1, 'truncated': False}`. | Probe A |
| A5.6 | Rejected argument (missing `table` for `get_table_schema`) → `is_error=True`, `structured_content=None`, error only as text in `content` (`"Error executing tool get_table_schema: 1 validation error ..."`). This confirms SPEC §3.5 rule 2 (check `is_error` first). | Probe A |
| A5.7 | Timeouts: `ClientSession(read, write, read_timeout_seconds=...)`, `Client(url, read_timeout_seconds=...)`, and per call `call_tool(..., read_timeout_seconds=...)`. Behaviour when they fire: **unknown** (not probed). | `inspect.signature(...)` |
| A5.8 | **Connection refused** (`http://127.0.0.1:1/mcp`): both forms fail in ~0.01 s with `builtins.ExceptionGroup` ("unhandled errors in a TaskGroup (1 sub-exception)") whose sub-exception is `httpx2.ConnectError: All connection attempts failed`. Impact: catch `ExceptionGroup` (or `except* httpx2.ConnectError`), not `ConnectionRefusedError` or `httpx.ConnectError`. Failure of a session that was open and then lost mid-run: **unknown** (stage 4). | Probes B, C |
| A5.9 | Calling MCP from inside the framework's event loop (A5 in SPEC): **unknown** until stage 2. | — |

### A.6 python-dotenv

| # | Fact | Proof |
| --- | --- | --- |
| A6.1 | `dotenv_values(dotenv_path=None, stream=None, verbose=False, interpolate=True, encoding='utf-8') -> dict[str, str | None]` parses a `.env` file without changing `os.environ`. `investigator/config.py` uses it and overlays `os.environ`, so a variable set in the shell wins over `.env`. | `inspect.signature(dotenv.dotenv_values)` |

## Part B: behaviour on Lehmus (stage 2)

Not started. Filled in stage 2.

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

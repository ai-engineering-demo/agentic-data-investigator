"""Build the framework chat client for Lehmus from settings (SPEC §3.4).

The only module that touches provider settings (base URL, key, model id, timeout), and the
one that knows which provider errors are transient (SPEC §3.6, recovery from model errors).
"""

from agent_framework.exceptions import ChatClientException
from agent_framework.openai import OpenAIChatClient
from openai import APIConnectionError, APIStatusError, AsyncOpenAI

from investigator.config import Settings

# HTTP statuses worth sending again. 501 is left out: Lehmus uses it for an unsupported
# request feature (docs/verified_facts.md B2), which a resend cannot fix.
TRANSIENT_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
PROBE_INPUT = "Reply with one word: ready"


def agent_model(settings: Settings, agent: str) -> str:
    """Model id for one agent ("lead", "analyst" or "critic"); per-agent ids default to LEHMUS_MODEL."""
    return {"lead": settings.lead_model, "analyst": settings.analyst_model, "critic": settings.critic_model}[agent]


def build_chat_client(settings: Settings, model: str) -> OpenAIChatClient:
    """Responses API client for one agent's model.

    `OpenAIChatClient` has no timeout parameter, so the timeout is set on an injected
    `AsyncOpenAI`; `max_retries=0` because SDK retries are invisible to the call-counting
    middleware (docs/verified_facts.md A1.5, A1.7), which owns the resends. Tool calls of one
    model response run one by one in model order (A4.4, SPEC §3.6).
    """
    async_client = AsyncOpenAI(
        api_key=settings.lehmus_api_key,
        base_url=settings.lehmus_base_url,
        timeout=settings.llm_timeout_s,
        max_retries=0,
    )
    return OpenAIChatClient(
        model=model,
        async_client=async_client,
        function_invocation_configuration={"allow_concurrent_invocation": False},
    )


def _provider_error(error: BaseException) -> BaseException:
    """The `openai` error behind a framework error (A1.11), or the error itself."""
    if isinstance(error, ChatClientException) and error.__cause__ is not None:
        return error.__cause__
    return error


def is_transient(error: BaseException) -> bool:
    """True for a failure that a later identical request may not hit: a timeout, a lost
    connection, or HTTP 408, 429, 500, 502, 503 or 504."""
    cause = _provider_error(error)
    if isinstance(cause, APIConnectionError):  # APITimeoutError is a subclass
        return True
    return isinstance(cause, APIStatusError) and cause.status_code in TRANSIENT_STATUS_CODES


def error_fields(error: BaseException) -> dict[str, str | int | None]:
    """Trace fields for a failed request: the provider error class and the HTTP status, if any."""
    cause = _provider_error(error)
    status_code = cause.status_code if isinstance(cause, APIStatusError) else None
    return {"error": type(cause).__name__, "status_code": status_code}


async def probe(client: OpenAIChatClient, timeout_s: float) -> None:
    """Send one tiny request to the client's model; raise the SDK error if it gets no answer.

    Used after a failed model request to see whether the model answers again before the
    failed request is sent again (SPEC §3.6). Same API and `store=False` as the agents (A1).
    """
    await client.client.responses.create(model=client.model, input=PROBE_INPUT, store=False, timeout=timeout_s)

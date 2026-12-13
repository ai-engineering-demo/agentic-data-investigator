"""Build the framework chat client for Lehmus from settings (SPEC §3.4).

The only module that touches provider settings (base URL, key, model id, timeout).
"""

from agent_framework.openai import OpenAIChatClient
from openai import AsyncOpenAI

from investigator.config import Settings


def agent_model(settings: Settings, agent: str) -> str:
    """Model id for one agent ("lead", "analyst" or "critic"); per-agent ids default to LEHMUS_MODEL."""
    return {"lead": settings.lead_model, "analyst": settings.analyst_model, "critic": settings.critic_model}[agent]


def build_chat_client(settings: Settings, model: str) -> OpenAIChatClient:
    """Responses API client for one agent's model.

    `OpenAIChatClient` has no timeout parameter, so the timeout is set on an injected
    `AsyncOpenAI`; `max_retries=0` because SDK retries are invisible to the call-counting
    middleware (docs/verified_facts.md A1.5, A1.7). Tool calls of one model response run
    one by one in model order (A4.4, SPEC §3.6).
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

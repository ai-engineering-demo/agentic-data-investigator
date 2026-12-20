"""Portfolio-only request limits. No model or tokenizer calls are needed."""

import json

from agent_framework import ChatContext

from investigator.budget import BudgetExceeded

# Use half the smallest measured context (verified_facts B8), including the reply.
CONTEXT_BUDGET = 131_072 // 2
MAX_REPLY_TOKENS = 4_096
MAX_QUESTION_BYTES = 4_096


def check_question(question: str) -> None:
    if len(question.encode("utf-8")) > MAX_QUESTION_BYTES:
        raise BudgetExceeded("question_length")


def check_context(context: ChatContext) -> None:
    """Budget one token per serialized UTF-8 byte as a conservative estimate."""
    options = dict(context.options or {})
    payload = {
        "instructions": options.get("instructions"),
        "messages": [message.to_dict() for message in context.messages],
        "tools": [tool.to_json_schema_spec() for tool in options.get("tools") or []],
    }
    estimated_input = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    if estimated_input + MAX_REPLY_TOKENS > CONTEXT_BUDGET:
        raise BudgetExceeded("context_tokens")
    # OpenAIChatClient maps this option to Responses max_output_tokens.
    options["max_tokens"] = MAX_REPLY_TOKENS
    context.options = options

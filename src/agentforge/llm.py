"""Thin wrapper around the DeepSeek chat API (OpenAI-compatible)."""

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, ValidationError

BASE_URL = "https://api.deepseek.com"

_client = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class LLMResponse:
    text: str
    # Each call: {"id": str, "name": str, "arguments": str (raw JSON from the model)}
    tool_calls: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class StructuredOutputError(ValueError):
    """The model's reply did not match the schema. `usage` is still reported."""

    def __init__(self, message: str, usage: "Usage"):
        super().__init__(message)
        self.usage = usage


def _get_client():
    global _client
    if _client is None:
        load_dotenv()
        api_key = os.environ.get("LLM_API_KEY")
        if not api_key:
            raise RuntimeError("LLM_API_KEY is not set; add it to .env")
        _client = OpenAI(api_key=api_key, base_url=BASE_URL, timeout=120, max_retries=2)
    return _client


def _model():
    load_dotenv()
    model = os.environ.get("LLM_MODEL")
    if not model:
        raise RuntimeError("LLM_MODEL is not set; add it to .env")
    return model


def _usage(response):
    if response.usage is None:
        return Usage()
    return Usage(response.usage.prompt_tokens, response.usage.completion_tokens)


def chat(messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
    """Send one chat request. `tools` are OpenAI-style function schemas."""
    kwargs = {"model": _model(), "messages": messages}
    if tools:
        kwargs["tools"] = tools
    response = _get_client().chat.completions.create(**kwargs)
    message = response.choices[0].message
    tool_calls = [
        {
            "id": call.id,
            "name": call.function.name,
            "arguments": call.function.arguments,
        }
        for call in message.tool_calls or []
    ]
    usage = _usage(response)
    return LLMResponse(
        text=message.content or "",
        tool_calls=tool_calls,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
    )


def structured(
    messages: list[dict], schema: type[BaseModel]
) -> tuple[BaseModel, Usage]:
    """Get a reply that matches `schema` by forcing a call to a tool whose parameters are it."""
    name = schema.__name__
    tool = {
        "type": "function",
        "function": {
            "name": name,
            "description": f"Submit the answer as a {name} object.",
            "parameters": schema.model_json_schema(),
        },
    }
    response = _get_client().chat.completions.create(
        model=_model(),
        messages=messages,
        tools=[tool],
        tool_choice={"type": "function", "function": {"name": name}},
    )
    usage = _usage(response)
    calls = response.choices[0].message.tool_calls or []
    if not calls:
        raise StructuredOutputError(f"model did not return a {name} tool call", usage)
    try:
        return schema.model_validate_json(calls[0].function.arguments), usage
    except ValidationError as exc:
        raise StructuredOutputError(f"invalid {name}: {exc}", usage) from exc

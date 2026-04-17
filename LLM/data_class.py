from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


Role = Literal["system", "user", "assistant", "tool"]


@dataclass(slots=True)
class LLMMessage:
    """
    A single message in a chat-style LLM conversation.

    Attributes:
        role:
            The role of the speaker. This should usually be one of:
            - "system": high-level instruction for model behavior
            - "user": end-user request
            - "assistant": prior assistant response
            - "tool": tool or function output
        content:
            The text content of the message.
    """

    role: Role
    content: str


@dataclass(slots=True)
class LLMRequest:
    """
    Universal request object for any LLM provider.

    This is the normalized input shape used by the application.
    Provider-specific adapters should convert this into the vendor's
    request format.

    Attributes:
        messages:
            Ordered conversation messages sent to the model.
        model:
            Explicit model name to use. If None, the provider or client
            may apply its default model.
        temperature:
            Sampling temperature. Lower values are more deterministic.
        max_tokens:
            Maximum number of output tokens to generate. None means the
            provider default is used.
        response_format:
            Optional structured output hint, such as a JSON schema or
            provider-specific response mode.
        metadata:
            Arbitrary internal metadata used for routing, tracing,
            logging, analytics, or downstream task context.
    """

    messages: list[LLMMessage]
    model: str | None = None
    temperature: float = 0.1
    max_tokens: int | None = None
    response_format: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class LLMTask:
    name: str
    system_context: str | None = None
    task_prompt: str = ""
    constraints: list[str] = field(default_factory=list)
    context_blocks: list[str] = field(default_factory=list)
    response_schema: dict[str, Any] | None = None
    model: str | None = None
    temperature: float = 0.1
    max_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

@dataclass(slots=True)
class LLMTaskResult:
    response: LLMResponse
    parsed_json: dict[str, Any] | None = None


@dataclass(slots=True)
class LLMUsage:
    """
    Normalized token usage information returned by an LLM provider.

    Attributes:
        input_tokens:
            Number of input/prompt tokens consumed.
        output_tokens:
            Number of output/completion tokens produced.
        total_tokens:
            Total token count for the request if reported by provider.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


@dataclass(slots=True)
class LLMResponse:
    """
    Universal response object returned from any LLM provider.

    Attributes:
        content:
            The main text content returned by the model.
        model:
            The model name actually used.
        provider:
            The provider name, such as 'openai', 'anthropic', or 'local'.
        usage:
            Optional normalized token usage information.
        raw:
            Optional raw provider response for debugging or auditing.
    """

    content: str
    model: str
    provider: str
    usage: LLMUsage | None = None
    raw: Any = None



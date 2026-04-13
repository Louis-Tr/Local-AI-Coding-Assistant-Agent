from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import json
from abc import ABC, abstractmethod

from app.LLM.data_class import LLMRequest, LLMResponse, LLMUsage, LLMMessage, LLMTask, LLMTaskResult


class LLMProvider(Protocol):
    """
    Structural interface for any concrete LLM provider.

    Any provider implementation that exposes `provider_name` and
    `generate()` with the same signature can be used anywhere this
    protocol is expected.

    Example implementers:
        - OpenAIProvider
        - AnthropicProvider
        - OllamaProvider
        - MockLLMProvider
    """

    provider_name: str

    def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Execute a model request and return a normalized response.

        Args:
            request:
                The universal request object.

        Returns:
            A normalized LLMResponse instance.
        """
        ...


class BaseLLMProvider(ABC):
    """
    Optional abstract base class for provider implementations.

    Use this when you want explicit inheritance rather than relying only
    on Protocol-based structural typing.
    """

    provider_name: str

    @abstractmethod
    def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Execute a model request and return a normalized response.
        """
        raise NotImplementedError


class MockLLMProvider(BaseLLMProvider):
    """
    Simple fake provider for tests and local development.

    This provider always returns a predefined response and never calls
    an external model service.
    """

    provider_name = "mock"

    def __init__(
        self,
        response_text: str,
        *,
        model_name: str = "mock-model",
    ) -> None:
        """
        Initialize the mock provider.

        Args:
            response_text:
                The fixed content returned for every request.
            model_name:
                The reported model name in responses.
        """
        self.response_text = response_text
        self.model_name = model_name

    def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Return a deterministic fake response.

        Args:
            request:
                The incoming request. Included in `raw` for debugging.

        Returns:
            A normalized LLMResponse with the fixed content.
        """
        return LLMResponse(
            content=self.response_text,
            model=request.model or self.model_name,
            provider=self.provider_name,
            usage=LLMUsage(input_tokens=0, output_tokens=0, total_tokens=0),
            raw={
                "request": request,
            },
        )

import json
from dataclasses import dataclass
from typing import Any


class LLMClient:
    """
    Communication intermediary between agents and model providers.

    The agent defines the task, context, and constraints.
    The client builds the request, calls the provider,
    and parses the response back into normalized output.
    """

    def __init__(
        self,
        provider: LLMProvider,
        default_model: str | None = None,
    ) -> None:
        self.provider = provider
        self.default_model = default_model

    def run_task(self, task: LLMTask) -> LLMTaskResult:
        request = self._build_request(task)
        response = self.provider.generate(request)

        parsed_json: dict[str, Any] | None = None
        if task.response_schema is not None:
            parsed_json = self._parse_json_response(response.content)

        return LLMTaskResult(
            response=response,
            parsed_json=parsed_json,
        )

    def _build_request(self, task: LLMTask) -> LLMRequest:
        messages = self._build_messages(task)

        return LLMRequest(
            messages=messages,
            model=task.model or self.default_model,
            temperature=task.temperature,
            max_tokens=task.max_tokens,
            response_format=task.response_schema,
            metadata={
                "task_name": task.name,
                **task.metadata,
            },
        )

    def _build_messages(self, task: LLMTask) -> list[LLMMessage]:
        messages: list[LLMMessage] = []

        if task.system_context:
            messages.append(
                LLMMessage(role="system", content=task.system_context)
            )

        user_parts: list[str] = []

        if task.context_blocks:
            user_parts.append("Context:")
            for block in task.context_blocks:
                user_parts.append(block)

        if task.constraints:
            user_parts.append("Constraints:")
            for constraint in task.constraints:
                user_parts.append(f"- {constraint}")

        user_parts.append("Task:")
        user_parts.append(task.task_prompt)

        messages.append(
            LLMMessage(role="user", content="\n".join(user_parts))
        )

        return messages

    def _parse_json_response(self, text: str) -> dict[str, Any] | None:
        text = text.strip()
        if not text:
            return None

        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return self._extract_json_object(text)

    def _extract_json_object(self, text: str) -> dict[str, Any] | None:
        start = text.find("{")
        end = text.rfind("}")

        if start == -1 or end == -1 or end <= start:
            return None

        candidate = text[start:end + 1]

        try:
            parsed = json.loads(candidate)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
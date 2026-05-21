from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Protocol, Any
import re

from LLM.data_class import LLMRequest, LLMResponse, LLMUsage


class LLMProvider(Protocol):
    """
    Structural interface for any concrete LLM provider.

    Any object with:
    - provider_name: str
    - generate(request: LLMRequest) -> LLMResponse

    can be used as a provider.
    """

    provider_name: str

    def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Execute a normalized LLM request and return a normalized response.
        """
        ...


class BaseLLMProvider(ABC):
    """
    Optional abstract base class for explicit provider inheritance.

    Use this when you want all real providers to inherit from a shared base.
    """

    provider_name: str

    @abstractmethod
    def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Execute a normalized LLM request and return a normalized response.
        """
        raise NotImplementedError


class MockLLMProvider(BaseLLMProvider):
    """
    Deterministic fake provider for tests and local development.

    This provider never calls a real API. It always returns the same
    response content.
    """

    provider_name = "mock"

    def __init__(
        self,
        response_text: str,
        *,
        model_name: str = "mock-model",
    ) -> None:
        """
        Args:
            response_text:
                The fixed text content to return for every request.
            model_name:
                The model name reported in the returned LLMResponse.
        """
        self.response_text = response_text
        self.model_name = model_name

    def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Return a deterministic normalized response.
        """
        return LLMResponse(
            content=self.response_text,
            model=request.model or self.model_name,
            provider=self.provider_name,
            usage=LLMUsage(input_tokens=0, output_tokens=0, total_tokens=0),
            raw={"request": request},
        )


class OpenAIProvider(BaseLLMProvider):
    """
    OpenAI implementation of the universal LLM provider interface.

    This adapter converts the project's normalized `LLMRequest`
    into an OpenAI Responses API call, then normalizes the result
    back into `LLMResponse`.
    """

    provider_name = "openai"

    def __init__(
        self,
        api_key: str,
        default_model: str,
    ) -> None:
        """
        Args:
            api_key:
                OpenAI API key.
            default_model:
                Default model to use when request.model is not set.
        """
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key)
        self.default_model = default_model

    def generate(self, request: LLMRequest) -> LLMResponse:
        """
        Execute a normalized LLMRequest against OpenAI.

        Args:
            request:
                Universal request object used across the project.

        Returns:
            Normalized LLMResponse.
        """
        model = request.model or self.default_model
        input_messages = self._to_openai_input(request)

        kwargs = {
            "model": model,
            "input": input_messages,
        }

        if request.max_tokens is not None:
            kwargs["max_output_tokens"] = request.max_tokens

        if request.temperature is not None and not model.startswith("gpt-5"):
            kwargs["temperature"] = request.temperature

        if request.response_format is not None:
            schema_name = self._safe_schema_name(
                str(request.metadata.get("task_name", "structured_output"))
            )

            kwargs["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "schema": request.response_format,
                    "strict": True,
                }
            }

        response = self.client.responses.create(**kwargs)

        content = self._extract_text(response)
        usage = self._extract_usage(response)

        return LLMResponse(
            content=content,
            model=model,
            provider=self.provider_name,
            usage=usage,
            raw=response,
        )

    def _to_openai_input(self, request: LLMRequest) -> list[dict[str, Any]]:
        """
        Convert internal messages into OpenAI Responses API input format.
        """
        converted: list[dict[str, Any]] = []

        for message in request.messages:
            converted.append(
                {
                    "role": message.role,
                    "content": [
                        {
                            "type": "input_text",
                            "text": message.content,
                        }
                    ],
                }
            )

        return converted

    def _extract_text(self, response: Any) -> str:
        """
        Best-effort extraction of text from an OpenAI response.
        """
        # Most convenient field when available
        output_text = getattr(response, "output_text", None)
        if isinstance(output_text, str) and output_text.strip():
            return output_text

        # Fallback: walk response.output structure
        output = getattr(response, "output", None)
        if not output:
            return ""

        texts: list[str] = []

        for item in output:
            content_blocks = getattr(item, "content", None)
            if not content_blocks:
                continue

            for block in content_blocks:
                text_value = getattr(block, "text", None)
                if isinstance(text_value, str) and text_value:
                    texts.append(text_value)

        return "\n".join(texts).strip()

    def _extract_usage(self, response: Any) -> LLMUsage | None:
        """
        Normalize token usage from OpenAI response.
        """
        usage = getattr(response, "usage", None)
        if usage is None:
            return None

        input_tokens = getattr(usage, "input_tokens", 0) or 0
        output_tokens = getattr(usage, "output_tokens", 0) or 0
        total_tokens = getattr(usage, "total_tokens", 0) or (
            input_tokens + output_tokens
        )

        return LLMUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

    def _safe_schema_name(self, name: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", name).strip("_")
        return cleaned or "structured_output"

class LMStudioProvider(BaseLLMProvider):
    provider_name = "lmstudio"

    BASE_URL = "http://127.0.0.1:1234/v1"
    API_KEY = "lm-studio"
    MODEL = "qwen2.5-coder-3b-instruct"

    def __init__(self) -> None:
        from openai import OpenAI

        self.client = OpenAI(
            base_url=self.BASE_URL,
            api_key=self.API_KEY,
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        model = self.MODEL

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": msg.role, "content": msg.content}
                for msg in request.messages
            ],
            "temperature": 0,
        }

        if request.max_tokens is not None:
            kwargs["max_tokens"] = request.max_tokens

        if request.response_format is not None:
            schema_name = self._safe_schema_name(
                str(request.metadata.get("task_name", "structured_output"))
            )

            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "schema": request.response_format,
                    "strict": True,
                },
            }

        response = self.client.chat.completions.create(**kwargs)

        return LLMResponse(
            content=response.choices[0].message.content or "",
            model=model,
            provider=self.provider_name,
            raw=response,
        )

    def _safe_schema_name(self, name: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", name).strip("_")
        return cleaned or "structured_output"
from __future__ import annotations

from typing import Any

from openai import OpenAI

from app.llm.base import BaseLLMProvider, LLMRequest, LLMResponse, LLMUsage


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

        response = self.client.responses.create(
            model=model,
            input=input_messages,
            temperature=request.temperature,
            max_output_tokens=request.max_tokens,
        )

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
        total_tokens = getattr(usage, "total_tokens", 0) or (input_tokens + output_tokens)

        return LLMUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )
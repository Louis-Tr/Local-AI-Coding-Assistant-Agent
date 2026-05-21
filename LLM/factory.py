from __future__ import annotations

from typing import Any

from LLM.client import LLMClient
from LLM.provider import OpenAIProvider, MockLLMProvider, LMStudioProvider


def build_llm_client(
    *,
    provider_name: str = "openai",
    api_key: str | None = None,
    default_model: str | None = None,
    strict_json: bool = True,
    max_retries: int = 1,
    mock_response_text: str = "{}",
) -> LLMClient:

    if provider_name == "openai":
        if not api_key:
            raise ValueError("api_key is required for OpenAI provider")
        if not default_model:
            raise ValueError("default_model is required for OpenAI provider")

        provider = OpenAIProvider(
            api_key=api_key,
            default_model=default_model,
        )
    elif provider_name == "mock":
        provider = MockLLMProvider(
            response_text=mock_response_text,
            model_name=default_model or "mock-model",
        )
    elif provider_name == "lmstudio":
        provider = LMStudioProvider()
    else:
        raise ValueError(f"Unsupported provider: {provider_name}")

    return LLMClient(
        provider=provider,
        default_model=default_model,
        strict_json=strict_json,
        max_retries=max_retries,
    )

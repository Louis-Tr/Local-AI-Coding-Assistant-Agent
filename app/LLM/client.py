from __future__ import annotations

import json
from typing import Any

from app.LLM.data_class import (
    LLMMessage,
    LLMRequest,
    LLMResponse,
    LLMTask,
    LLMTaskResult,
)
from app.LLM.provider import LLMProvider


class LLMClient:
    """
    Agent-facing communication intermediary between agents and LLM providers.

    Responsibilities:
    - accept an LLMTask from an agent
    - build the normalized LLMRequest
    - call the provider
    - parse JSON response when expected
    - return normalized LLMTaskResult back to the agent

    The agent owns:
    - task intent
    - context
    - constraints
    - expected output schema
    - model preference

    The client owns:
    - request construction
    - provider invocation
    - response parsing
    - optional retry behavior for strict JSON tasks
    """

    def __init__(
        self,
        provider: LLMProvider,
        default_model: str | None = None,
        *,
        strict_json: bool = False,
        max_retries: int = 1,
    ) -> None:
        """
        Args:
            provider:
                Concrete provider implementation.
            default_model:
                Default model used when task.model is not set.
            strict_json:
                If True, JSON tasks retry when parsing fails.
            max_retries:
                Number of retries after the initial attempt.
        """
        self.provider = provider
        self.default_model = default_model
        self.strict_json = strict_json
        self.max_retries = max_retries

    def run_task(self, task: LLMTask) -> LLMTaskResult:
        """
        Execute one agent-defined task.

        Flow:
        1. Build request from task
        2. Send request to provider
        3. Parse JSON if expected
        4. Retry if strict JSON is enabled and parsing fails

        Returns:
            Normalized LLMTaskResult.
        """
        request = self._build_request(task)
        last_response: LLMResponse | None = None

        for _ in range(self.max_retries + 1):
            response = self.provider.generate(request)
            last_response = response

            parsed_json: dict[str, Any] | None = None
            if self._expects_json(task):
                parsed_json = self._parse_json_response(response.content)

                if parsed_json is not None:
                    return LLMTaskResult(
                        response=response,
                        parsed_json=parsed_json,
                    )

                if self.strict_json:
                    continue

            return LLMTaskResult(
                response=response,
                parsed_json=parsed_json,
            )

        return LLMTaskResult(
            response=last_response,
            parsed_json=None,
        )

    def _expects_json(self, task: LLMTask) -> bool:
        """
        Determine whether this task expects structured JSON output.

        Current rule:
        - response_schema is present, or
        - metadata contains expect_json=True
        """
        return task.response_schema is not None or bool(
            task.metadata.get("expect_json", False)
        )

    def _build_request(self, task: LLMTask) -> LLMRequest:
        """
        Convert an LLMTask into a normalized LLMRequest.
        """
        return LLMRequest(
            messages=self._build_messages(task),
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
        """
        Convert task fields into chat messages.

        Layout:
        - optional system message from task.system_context
        - one user message containing:
          - context blocks
          - constraints
          - actual task prompt
        """
        messages: list[LLMMessage] = []

        if task.system_context:
            messages.append(
                LLMMessage(role="system", content=task.system_context)
            )

        user_parts: list[str] = []

        if task.context_blocks:
            user_parts.append("Context:")
            user_parts.extend(task.context_blocks)

        if task.constraints:
            user_parts.append("Constraints:")
            user_parts.extend(f"- {constraint}" for constraint in task.constraints)

        user_parts.append("Task:")
        user_parts.append(task.task_prompt)

        messages.append(
            LLMMessage(role="user", content="\n".join(user_parts))
        )

        return messages

    def _parse_json_response(self, text: str) -> dict[str, Any] | None:
        """
        Parse response text as a JSON object.

        Returns:
            Parsed dict if successful, else None.
        """
        text = text.strip()
        if not text:
            return None

        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return self._extract_json_object(text)

    def _extract_json_object(self, text: str) -> dict[str, Any] | None:
        """
        Best-effort extraction of the first top-level JSON object from text.

        Useful when the model returns prose around the JSON.
        """
        start = text.find("{")
        end = text.rfind("}")

        if start == -1 or end == -1 or end <= start:
            return None

        candidate = text[start : end + 1]

        try:
            parsed = json.loads(candidate)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
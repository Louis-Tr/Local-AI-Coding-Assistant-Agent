from __future__ import annotations

import json
from typing import Any, Mapping


def extract_json_text(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end >= start:
        return cleaned[start : end + 1]
    return cleaned


def run_llm_json(
    *,
    llm_client: Any,
    model: str,
    name: str,
    system_context: str,
    task_prompt: str,
    response_schema: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Supports the user's existing LLMClient.run_task(LLMTask) interface, but also
    accepts simpler clients with complete_json/chat_json/complete/chat methods.

    Return:
    - parsed JSON object
    - serializable raw response metadata
    """
    try:
        from LLM.data_class import LLMTask  # type: ignore

        if hasattr(llm_client, "run_task"):
            task = LLMTask(
                name=name,
                system_context=system_context,
                task_prompt=task_prompt,
                response_schema=response_schema,
                model=model,
                metadata={"expect_json": True},
            )
            result = llm_client.run_task(task)
            parsed = result.parsed_json or {}
            raw = {
                "content": str(getattr(result.response, "content", "")),
                "model": str(getattr(result.response, "model", "")),
                "provider": str(getattr(result.response, "provider", "")),
                "parsed_json": parsed,
            }
            if not isinstance(parsed, Mapping):
                raise ValueError(f"{name} must return a JSON object.")
            return dict(parsed), raw
    except ImportError:
        pass

    messages = [
        {"role": "system", "content": system_context},
        {"role": "user", "content": task_prompt},
    ]

    if hasattr(llm_client, "complete_json"):
        result = llm_client.complete_json(model=model, messages=messages, response_schema=response_schema)
    elif hasattr(llm_client, "chat_json"):
        result = llm_client.chat_json(model=model, messages=messages, response_schema=response_schema)
    elif hasattr(llm_client, "complete"):
        result = llm_client.complete(model=model, messages=messages)
    elif hasattr(llm_client, "chat"):
        result = llm_client.chat(model=model, messages=messages)
    else:
        raise RuntimeError("Unsupported LLM client interface.")

    if isinstance(result, Mapping):
        return dict(result), {"parsed_json": dict(result), "content": ""}

    parsed = json.loads(extract_json_text(str(result)))
    if not isinstance(parsed, Mapping):
        raise ValueError(f"{name} must return a JSON object.")
    return dict(parsed), {"parsed_json": parsed, "content": str(result)}

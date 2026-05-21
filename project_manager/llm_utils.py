from __future__ import annotations

import json
import os
from tkinter.constants import RAISED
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
    """Run a JSON-only LLM task against several common client interfaces."""
    try:
        from LLM.data_class import LLMTask  # type: ignore

        if hasattr(llm_client, "run_task"):
            task = LLMTask(
                name=name,
                system_context=system_context,
                task_prompt=task_prompt,
                response_schema=response_schema,
                model=model,
                temperature=0.1,
                metadata={"expect_json": True},
            )
            result = llm_client.run_task(task)
            parsed = getattr(result, "parsed_json", None)
            if parsed is None and isinstance(result, Mapping):
                parsed = result.get("parsed_json", result)
            if not isinstance(parsed, Mapping):
                raise ValueError(f"{name} must return a JSON object.")
            return dict(parsed), {"parsed_json": dict(parsed), "raw": str(result)}
    except ImportError:
        pass

    messages = [
        {"role": "system", "content": system_context},
        {"role": "user", "content": task_prompt},
    ]
    if hasattr(llm_client, "complete_json"):
        result = llm_client.complete_json(
            model=model,
            messages=messages,
            response_schema=response_schema,
            name=name,
        )
    elif hasattr(llm_client, "chat_json"):
        result = llm_client.chat_json(
            model=model,
            messages=messages,
            response_schema=response_schema,
            name=name,
        )
    elif hasattr(llm_client, "complete"):
        result = llm_client.complete(model=model, messages=messages)
    elif hasattr(llm_client, "chat"):
        result = llm_client.chat(model=model, messages=messages)
    else:
        raise RuntimeError("Unsupported LLM client interface.")

    if isinstance(result, Mapping):
        return dict(result), {"parsed_json": dict(result), "raw": result}

    parsed = json.loads(extract_json_text(str(result)))
    if not isinstance(parsed, Mapping):
        raise ValueError(f"{name} must return a JSON object.")
    return dict(parsed), {"parsed_json": parsed, "raw": str(result)}


def build_default_llm_client(
    *, api_key: str = "", default_model: str = "", provider: str = "openai"
) -> Any:
    from LLM.factory import build_llm_client  # type: ignore

    if provider == "openai":
        if api_key == "":
            raise ValueError("Missing api_key parameter.")
        api_key = os.environ.get("LLM_API_KEY")
        return build_llm_client(
            api_key=api_key, default_model=default_model, provider_name="openai"
        )

    elif provider == "lmstudio":
        return build_llm_client(provider_name="lmstudio")

    else:
        raise ValueError("Missing default LLM client interface.")

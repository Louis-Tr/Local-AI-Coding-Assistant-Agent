from typing import Any, Literal
from pydantic import BaseModel, Field


TaskType = Literal["general", "coding", "analysis", "rewrite", "agent"]


class PromptInput(BaseModel):
    raw_prompt: str
    user_goal: str | None = None
    constraints: list[str] = Field(default_factory=list)
    context: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    target_model: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

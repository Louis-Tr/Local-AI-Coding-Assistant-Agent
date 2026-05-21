from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .config import ProjectConfig
from .contracts import (
    CodingTaskResult,
    ContextPackage,
    ExecutionReadyTask,
    Operation,
)
from .llm_utils import build_default_llm_client, run_llm_json


@dataclass(slots=True)
class CodingAgent:
    """
    Generates code for exactly one unit task.

    This agent does not write to disk. It returns proposed file changes for an external
    UI, executor, or approval layer to apply.
    """

    llm_client: Any
    config: Any

    @classmethod
    def build(
        cls,
        *,
        project_config: ProjectConfig,
        llm_client: Any | None = None,
    ) -> "CodingAgent":
        if llm_client is None:
            llm_client = build_default_llm_client(
                api_key=project_config.openai_api_key,
                default_model=project_config.context_agent.model,
                provider=project_config.default_llm_provider,
            )
        return cls(llm_client=llm_client, config=project_config.coding_agent)

    def generate_code(
        self,
        *,
        task: ExecutionReadyTask,
        context_package: ContextPackage,
    ) -> CodingTaskResult:
        prompt = f"""
You are the CodingAgent for a deterministic web/app coding workflow.

Generate code for exactly one unit task.
Do not modify files directly. Return proposed code changes as JSON only.

Execution-ready unit task:
{json.dumps(task.to_payload(), ensure_ascii=False, indent=2)}

Context package:
{context_package.assembled_context[:26000]}

Core rules:
- Only implement the single unit task.
- Do not silently add unrelated feature work.
- Respect layer, target_type, operation, target path, files_to_edit, files_to_create, dependencies, and completion_checks.
- Return full file content for CREATE operations.
- For MODIFY/REGISTER/TEST operations, return a precise diff or full replacement content.
- Do not invent extra files unless they are explicitly listed in files_to_create.
- Do not treat blocked staged coding results as usable generated code.

Important CREATE-task rule:
- If operation is "create", the target file is expected to be missing from the index.
- Missing target file alone is not a reason to block.
- If no existing project convention exists, create the smallest self-contained implementation that satisfies the unit task and state assumptions in notes.
- Use local style from available nearby files when possible.
- If the task explicitly names fields, exports, function names, route names, or completion checks, those are sufficient ground truth for CREATE.

Dependency rule:
- If a dependency file is not present yet but is listed in task.dependencies, input_contracts, output_contracts, or staged generated code, you may reference that expected dependency.
- State the assumption in notes.
- Do not block solely because a future dependency file is not indexed yet.

Block only when:
- The target path is missing or ambiguous.
- The programming language cannot be inferred from the target path.
- The requested change cannot satisfy completion_checks.
- The task requires modifying an existing file but that file content is absent.
- The task is not actually a single unit task.
- The task requires secrets, credentials, external services, or unavailable runtime facts.

Expected output:
- status must be "generated" if you can produce the requested file/diff under the above rules.
- status must be "blocked" only if code generation would be unsafe or impossible.
- changes must contain proposed file changes when status is "generated".
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.coding.generate_unit",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=CodingTaskResult.strict_json_schema(),
        )

        parsed["task_id"] = task.task_id
        result = CodingTaskResult.model_validate(parsed)

        if task.operation == Operation.CREATE and result.status == "blocked":
            return self._retry_create_task_with_assumptions(
                task=task,
                context_package=context_package,
                blocked_result=result,
            )

        return result

    def _retry_create_task_with_assumptions(
        self,
        *,
        task: ExecutionReadyTask,
        context_package: ContextPackage,
        blocked_result: CodingTaskResult,
    ) -> CodingTaskResult:
        prompt = f"""
You previously blocked a CREATE unit task.

Retry with this corrected rule:
A CREATE task is allowed to create a new file even when the file is not indexed.
If the repository has no existing convention, create a minimal convention and state assumptions.

Execution-ready unit task:
{json.dumps(task.to_payload(), ensure_ascii=False, indent=2)}

Previous blocked result:
{json.dumps(blocked_result.to_payload(), ensure_ascii=False, indent=2)}

Context package:
{context_package.assembled_context[:18000]}

Generate the requested CREATE file now unless:
- target path is missing,
- language cannot be inferred,
- completion_checks cannot be satisfied.

Return JSON only.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.coding.retry_create_unit",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=CodingTaskResult.strict_json_schema(),
        )

        parsed["task_id"] = task.task_id
        return CodingTaskResult.model_validate(parsed)

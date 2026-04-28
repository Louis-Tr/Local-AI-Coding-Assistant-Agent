# Scoped Project Manager Module

Core rule:

```text
User controls request scope.
Manager never infers or upgrades scope.
System only checks whether a task is executable as a unit task.
```

## Files

- `contracts.py`: all shared data shapes and strict OpenAI-compatible JSON schemas.
- `llm_utils.py`: LLM JSON-call adapter.
- `unit_task_rules.py`: deterministic unit-task rule engine.
- `context_management_agent.py`: scoped context retrieval + quality review.
- `task_decomposition_agent.py`: exactly one-level-lower decomposition.
- `manager_agent.py`: orchestration loop.
- `config.py`: config data shapes.
- `factory.py`: builds and wires all agents.

## LLM calls

1. `ContextManagementAgent._plan_context`
   - schema: `ContextRetrievalPlan`
2. `ContextManagementAgent._review_quality`
   - schema: `ContextQualityReview`
3. `ManagerAgent._optimize_task`
   - schema: `RequestOptimizationResult`
4. `TaskDecompositionAgent.decompose_one_level`
   - schema: `DecompositionResult`

The deterministic unit-task rule engine does not call LLM.

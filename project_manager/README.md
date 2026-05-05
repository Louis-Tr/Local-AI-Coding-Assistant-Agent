# Deterministic Web/App Project Manager

Core rule:

```text
User does not provide scope.
Manager infers starting TaskLevel from global project context.
LLM proposes analysis/decomposition.
Deterministic router/validator decides workflow.
CodingAgent only receives atomic_change tasks.
```

## Workflow

```text
raw user request
→ ContextManagementAgent.gather_global_context()
→ ManagerAgent._analyze_request()
→ root TaskNode(task_level inferred)
→ deterministic route
→ one-level decomposition when needed
→ per-task context retrieval from rewritten indexing system
→ atomic readiness validation
→ CodingAgent.generate_code() for atomic_change only
→ TaskManagementAgent.accept_atomic_tasks()
→ FinalWorkflowResult
```

## Deterministic model

```text
TaskLevel: request | feature | change_set | atomic_change
AppLayer: frontend | backend | database | shared | test | config | infra | unknown
TargetType: route | service | repository | schema | dto | component | hook | state | api_client | migration | table | test_case | config | registration | package | ...
Operation: create | modify | delete | register | validate | test | inspect | rename | move | refactor | none
```

## Required indexing system

This manager expects the rewritten web/app indexing controller with:

```python
get_agent_context(task_description, task_level, layers, target_types, ...)
retrieve_context(ContextRetrievalRequest)
get_project_structure()
get_project_context()
get_layer_context(layer)
get_file_context(path)
get_symbol_context(symbol)
get_route_context(route_path, route_method=None)
get_schema_context(schema_name)
get_table_context(table_name)
search_by_target(...)
```

## Changed files

```text
contracts.py
context_management_agent.py
manager_agent.py
task_decomposition_agent.py
task_management_agent.py
coding_agent.py
factory.py
README.md
```

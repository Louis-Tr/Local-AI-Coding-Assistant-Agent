# Deterministic Web/App Project Manager

Core rule:

```text
User does not provide scope.
Manager infers starting TaskLevel from global project context.
Manager returns exactly one next_artifact:
- ready_to_execute_task
- feature_decompose_plan
- system_decompose_plan
```

## Workflow

```text
raw user request
→ ContextManagementAgent.gather_global_context()
→ ManagerAgent._analyze_request()
→ root TaskNode(task_level inferred: system | feature | unit)
→ deterministic route

unit
  → context retrieval
  → unit readiness validation
  → CodingAgent.generate_code()

feature
  → FeatureDecomposePlanResult
  → ordered unit tasks with local_id + depends_on
  → dependency planner
  → CodingAgent.generate_code()

system
  → SystemDecomposePlanResult
  → ordered feature/module tasks with local_id + depends_on
  → each feature decomposes into ordered unit tasks
  → dependency planner
  → CodingAgent.generate_code()
```

## Deterministic model

```text
TaskLevel: system | feature | unit
AppLayer: frontend | backend | database | shared | test | config | infra | unknown
TargetType: route | service | repository | schema | dto | component | hook | state | api_client | migration | table | test_case | config | registration | package | ...
Operation: create | modify | delete | register | validate | test | inspect | rename | move | refactor | none
```

## Dependency contract

Decomposition outputs must include:

```text
local_id: stable id local to the decomposition result
depends_on: list of sibling local_id values
ordered_*_local_ids: topological order of all children
```

Manager resolves `depends_on` into runtime `depends_on_task_ids`.
AtomicDependencyPlanner then validates/finalizes execution order before code generation.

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

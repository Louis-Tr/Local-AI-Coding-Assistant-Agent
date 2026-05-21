# Local AI Coding Assistant Agent

This repository contains a **deterministic indexing + multi-agent planning pipeline** for turning a natural-language coding request into execution-ready atomic tasks (and optional generated code proposals).

## Architecture Overview

The system is organized into clear layers:

1. **Configuration Layer**
   - `sample_config.json` (example runtime config)
   - `common/config.py` (config models)
   - `controller/config_controller.py` (config loading/validation)

2. **Indexing Layer**
   - `indexing/` package scans and indexes your project.
   - Main responsibilities:
     - scan files/routes/schemas/symbols
     - build normalized index artifacts
     - provide retrieval-ready context for agents

3. **Project Manager / Agent Orchestration Layer**
   - `project_manager/` package
   - Key agents:
     - `context_management_agent.py`: chooses relevant indexed context for each task.
     - `task_decomposition_agent.py`: decomposes request -> feature -> change_set -> atomic_change.
     - `task_management_agent.py`: validates execution readiness and ordering.
     - `atomic_dependency_planner.py`: resolves atomic task dependencies.
     - `coding_agent.py`: generates structured code-change proposals per atomic task.
     - `manager_agent.py`: coordinates the end-to-end workflow.

4. **Controller Layer**
   - `controller/build_controller.py` builds the pipeline from config.
   - Exposes a unified entrypoint used by scripts/tests.

5. **App / Test Harness Layer**
   - `global_test.py`: end-to-end smoke test runner for indexing + manager flow.
   - `tests/`: strict and integration-style tests.
   - `app/`: UI/demo integration helpers.

---

## End-to-End Flow

When you run the pipeline (for example via `global_test.py`):

1. Load runtime configuration.
2. Build controllers/agents.
3. Run indexing on your target repository.
4. Accept a raw user request.
5. Decompose into hierarchical tasks.
6. Resolve dependencies and execution readiness.
7. Optionally generate code proposals for atomic tasks.
8. Write full result payload to `output.json`.

---

## How to Set `sample_config.json`

Before running `global_test.py`, update `sample_config.json`:

### 1) Point `repo_root` to a real local target path

`indexing_config.repo_root` must be the codebase you want indexed.

Example (Linux/macOS):
```json
"repo_root": "/workspace/Local-AI-Coding-Assistant-Agent/simple_project/backend"
```

Example (Windows):
```json
"repo_root": "D:\\Local-AI-Coding-Assistant-Agent\\simple_project\\backend"
```

### 2) Provide an API key

Set `openai_api_key` to a valid key:
```json
"openai_api_key": "sk-..."
```

### 3) (Optional) Tune models per agent

You can keep defaults or switch model names in each `*_agent.model` block.

### 4) Keep output dirs writable

These should typically work unchanged:
- `indexing_config.index_store_dir`: `.index`
- `snapshot_dir`: `.snapshots`

---

## How to Run `global_test`

From repository root:

```bash
python global_test.py
```

What it does:
- builds pipeline with `BuildController.build_pipeline_from_file(config_path="sample_config.json")`
- runs indexing
- executes a sample request (`"Create a new route that allow modify an item"`)
- prints decomposition/context summaries
- writes full JSON output to `output.json`

If successful, inspect:
- terminal logs for index + agent status
- `output.json` for machine-readable result payload

---

## Running the test suite

```bash
pytest -q
```

This includes fixture-driven checks under `tests/` and indexing-focused validations.

---

## Notes

- `sample_config.json` is an example template; do not commit real secrets.
- If indexing fails, verify `repo_root` exists and is accessible.
- If agent calls fail, verify `openai_api_key` and selected model names.

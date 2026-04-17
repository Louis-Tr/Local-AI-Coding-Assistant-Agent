# Strict Indexing Engine Fixture

This package contains:

1. `simple_project/`:
   A tiny deterministic repo with known structure.

2. `tests/`:
   Strict golden tests designed to verify the indexing engine output against
   exact expectations for this fixture project.

## Goal

This does **not** prove the engine is "100% correct" for every real project.
It does prove that for this fixture repo, the engine matches a fully specified
expected structure.

## Run

```bash
pytest -q
```

## Mock UI for Project Manager + Index Engine

You can run a local terminal-based mock UI (no API key required) to validate
the connection between `project_manager` agents and `indexing_engine`:

```bash
python app/mock_ui.py
```

Available commands:

- `/scope small|medium|large` to change decomposition scope.
- `/reindex` to force `IndexEngine.build_indexes()`.
- `/quit` to exit.

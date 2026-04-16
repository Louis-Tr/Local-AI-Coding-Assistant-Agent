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

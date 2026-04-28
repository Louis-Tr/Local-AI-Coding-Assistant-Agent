from __future__ import annotations

from dataclasses import dataclass

import pytest

pytest.importorskip("openai")
pytest.importorskip("pydantic")

from controller.build_controller import NewIndexContextAdapter


@dataclass
class _Snapshot:
    nodes_by_path: dict[str, object]


class _Repo:
    def __init__(self, snapshot: _Snapshot) -> None:
        self._snapshot = snapshot

    def read_snapshot(self) -> _Snapshot:
        return self._snapshot


def test_new_index_context_adapter_returns_scoped_matches(tmp_path) -> None:
    snapshot = _Snapshot(nodes_by_path={
        "simple_project/api/routes.py": {"kind": "file"},
        "simple_project/main.py": {"kind": "file"},
    })
    adapter = NewIndexContextAdapter(repository=_Repo(snapshot), repo_root=tmp_path)

    result = adapter.retrieve("routes", scope="file")

    assert result["scope"] == "file"
    assert result["matches"]
    assert result["matches"][0]["path"].endswith("routes.py")

from __future__ import annotations

from indexing.retrieval.retrieval_engine import RetrievalEngine


class _DummyReadView:
    pass


def test_normalize_scope_aliases() -> None:
    engine = RetrievalEngine(read_view=_DummyReadView())

    assert engine._normalize_scope("project") == "project_structure"
    assert engine._normalize_scope("method") == "function"
    assert engine._normalize_scope("DIRECTORY") == "module"


def test_clean_scoped_query_removes_prefix() -> None:
    engine = RetrievalEngine(read_view=_DummyReadView())

    assert engine._clean_scoped_query("file api/routes.py", "file") == "api/routes.py"
    assert engine._clean_scoped_query("function validate_token", "function") == "validate_token"

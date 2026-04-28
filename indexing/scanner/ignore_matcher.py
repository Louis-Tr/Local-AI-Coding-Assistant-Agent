from __future__ import annotations

import fnmatch
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class IgnoreMatcher:
    """Deterministic repo ignore matcher.

    Keeps lockfiles because they are package dependency evidence.
    Supports simple ordered .gitignore patterns with last-match-wins negation.
    """

    DEFAULT_IGNORES: tuple[str, ...] = (
        ".git/", ".hg/", ".svn/",
        "node_modules/", ".venv/", "venv/", "__pycache__/",
        ".mypy_cache/", ".pytest_cache/", ".ruff_cache/",
        "dist/", "build/", "target/", "out/", ".next/", ".nuxt/",
        ".idea/", ".vscode/",
        ".super_agent/", ".super-agent/",
        "*.pyc", "*.pyo", "*.class", "*.o", "*.so", "*.dll", "*.dylib",
        "*.png", "*.jpg", "*.jpeg", "*.gif", "*.webp", "*.ico", "*.pdf",
        "*.zip", "*.tar", "*.gz", "*.7z", "*.rar",
    )

    def __init__(self, extra_patterns: tuple[str, ...] = (), use_gitignore: bool = True) -> None:
        self.extra_patterns = extra_patterns
        self.use_gitignore = use_gitignore

    def load_patterns(self, repo_root: Path) -> tuple[str, ...]:
        patterns: list[str] = list(self.DEFAULT_IGNORES)
        patterns.extend(self.extra_patterns)
        if self.use_gitignore:
            gitignore = repo_root / ".gitignore"
            if gitignore.exists():
                patterns.extend(self._parse_gitignore(gitignore))
        normalized = tuple(pattern.strip() for pattern in patterns if pattern.strip())
        logger.info("Ignore patterns loaded count=%s", len(normalized))
        return normalized

    def is_ignored(self, relative_path: str, is_dir: bool, patterns: tuple[str, ...]) -> bool:
        normalized = relative_path.replace("\\", "/").strip("/")
        if not normalized:
            return False
        ignored = False
        for raw in patterns:
            pattern = raw.strip()
            if not pattern or pattern.startswith("#"):
                continue
            negated = pattern.startswith("!")
            if negated:
                pattern = pattern[1:].strip()
            if not pattern:
                continue
            if self._matches(normalized, is_dir, pattern):
                ignored = not negated
        return ignored

    def may_contain_reincluded_child(self, relative_dir_path: str, patterns: tuple[str, ...]) -> bool:
        normalized_dir = relative_dir_path.replace("\\", "/").strip("/")
        prefix = normalized_dir + "/"
        for raw in patterns:
            pattern = raw.strip()
            if not pattern.startswith("!"):
                continue
            clean = pattern[1:].strip().lstrip("/")
            if clean.startswith(prefix) or clean.startswith("**/" + prefix):
                return True
        return False

    def _matches(self, normalized: str, is_dir: bool, pattern: str) -> bool:
        anchored = pattern.startswith("/")
        directory_pattern = pattern.rstrip().endswith("/")
        clean = pattern.lstrip("/").rstrip("/")
        if not clean:
            return False
        name = Path(normalized).name
        if directory_pattern:
            return normalized == clean or normalized.startswith(clean + "/") or f"/{clean}/" in f"/{normalized}/"
        if anchored:
            return fnmatch.fnmatch(normalized, clean)
        return fnmatch.fnmatch(normalized, clean) or fnmatch.fnmatch(name, clean) or fnmatch.fnmatch(normalized, f"**/{clean}")

    def _parse_gitignore(self, gitignore_path: Path) -> list[str]:
        patterns: list[str] = []
        for line in gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                patterns.append(stripped)
        return patterns

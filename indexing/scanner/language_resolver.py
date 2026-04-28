from __future__ import annotations

from pathlib import Path


class LanguageResolver:
    DEFAULT_EXTENSION_TO_LANGUAGE: dict[str, str] = {
        ".py": "python", ".pyi": "python",
        ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
        ".ts": "typescript", ".tsx": "typescript",
        ".java": "java", ".kt": "kotlin", ".kts": "kotlin",
        ".go": "go", ".rs": "rust",
        ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp",
        ".cs": "csharp", ".rb": "ruby", ".php": "php", ".swift": "swift", ".scala": "scala",
        ".sql": "sql", ".json": "json", ".jsonc": "jsonc", ".yaml": "yaml", ".yml": "yaml",
        ".toml": "toml", ".ini": "ini", ".env": "env", ".md": "markdown", ".mdx": "mdx",
        ".html": "html", ".css": "css", ".scss": "scss", ".xml": "xml", ".properties": "properties",
        ".gradle": "gradle", ".lock": "lockfile", ".sum": "checksum",
    }

    SPECIAL_FILENAMES: dict[str, str] = {
        "dockerfile": "dockerfile", "makefile": "makefile", "jenkinsfile": "groovy",
        "requirements.txt": "requirements", "pipfile": "pipfile", "pipfile.lock": "lockfile", "poetry.lock": "lockfile",
        "package.json": "json", "package-lock.json": "lockfile", "yarn.lock": "lockfile", "pnpm-lock.yaml": "lockfile",
        "tsconfig.json": "json", "pyproject.toml": "toml", "cargo.toml": "toml", "cargo.lock": "lockfile",
        "go.mod": "gomod", "go.sum": "checksum", "pom.xml": "xml", "build.gradle": "gradle", "build.gradle.kts": "kotlin",
        "gradle.properties": "properties", "composer.json": "json", "composer.lock": "lockfile", "gemfile": "ruby", "gemfile.lock": "lockfile",
        ".env": "env", ".env.example": "env",
    }

    def __init__(self, supported_languages: set[str] | None = None) -> None:
        self.supported_languages = supported_languages

    def resolve(self, path: Path) -> str | None:
        language = self.SPECIAL_FILENAMES.get(path.name.casefold()) or self.DEFAULT_EXTENSION_TO_LANGUAGE.get(path.suffix.casefold())
        if language is None:
            return None
        if self.supported_languages is not None and language not in self.supported_languages:
            return None
        return language

    def infer_file_role(self, relative_path: str, language: str | None) -> str | None:
        """Heuristic metadata only. Never use as deterministic graph truth."""
        path = relative_path.casefold()
        name = Path(relative_path).name.casefold()
        if language in {"json", "yaml", "toml", "ini", "env", "xml", "properties", "gradle", "gomod", "requirements", "pipfile", "lockfile", "checksum"}:
            return "config"
        if "test" in path or "spec" in path or name.startswith("test_"):
            return "test"
        if "route" in path or "routes" in path or "controller" in path:
            return "route"
        if "service" in path or "services" in path:
            return "service"
        if "repository" in path or "/repo" in path or "dao" in path:
            return "repo"
        if "schema" in path or "model" in path or "dto" in path or "contract" in path:
            return "schema"
        if "component" in path or name.endswith((".tsx", ".jsx")):
            return "component"
        if "util" in path or "helper" in path:
            return "util"
        return None

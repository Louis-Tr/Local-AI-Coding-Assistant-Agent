from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath, Path

from app.ContextExtractor.context_type import ModuleContext, ExtractionSource, SourceFile, ProjectNotes, FileNote
from app.ContextExtractor.file_scanner import ProjectFileScanner
from app.LLM.client import LLMClient
from app.LLM.data_class import LLMTask

# =========================
# Important-note extractor
# =========================

class ProjectNoteExtractor:
    _CONFIG_MARKERS = {
        "package.json": "node_package",
        "tsconfig.json": "typescript_config",
        "dockerfile": "docker",
        "docker-compose.yml": "docker_compose",
        "docker-compose.yaml": "docker_compose",
        "compose.yml": "docker_compose",
        "compose.yaml": "docker_compose",
        "requirements.txt": "python_requirements",
        "pyproject.toml": "python_project",
        "poetry.lock": "python_poetry",
        ".env": "env_file",
        ".github/workflows": "github_actions",
        "nginx": "nginx",
        ".tf": "terraform",
        "schema.prisma": "prisma",
        "schema.sql": "sql_schema",
    }

    _TECH_PATTERNS = {
        "fastify": "fastify",
        "express": "express",
        "react": "react",
        "next": "nextjs",
        "expo": "expo",
        "react-native": "react_native",
        "postgres": "postgres",
        "pg": "postgres",
        "prisma": "prisma",
        "drizzle": "drizzle",
        "typeorm": "typeorm",
        "sequelize": "sequelize",
        "cognito": "cognito",
        "s3": "s3",
        "redis": "redis",
        "websocket": "websocket",
        "socket": "socket",
        "terraform": "terraform",
        "kubernetes": "kubernetes",
        "nginx": "nginx",
    }

    def extract(self, source: ExtractionSource) -> ProjectNotes:
        notes = ProjectNotes(project_name=source.project_name)
        for file in source.files:
            notes.file_notes.append(self._extract_file_note(file))
        return notes

    def _extract_file_note(self, file: SourceFile) -> FileNote:
        path = PurePosixPath(file.path)
        filename = path.name
        extension = path.suffix.lower()
        top_level_dir = path.parts[0] if path.parts else ""

        note = FileNote(
            path=file.path,
            extension=extension,
            top_level_dir=top_level_dir,
            filename=filename,
        )

        lowered_path = file.path.lower()
        lowered_content = file.content.lower()

        note.config_markers = self._extract_config_markers(lowered_path, filename.lower())
        note.tech_markers = self._extract_tech_markers(lowered_content, lowered_path)

        if extension == ".py":
            self._extract_python_symbols(note, file.content)
        else:
            self._extract_generic_symbols(note, file.content)

        note.summary = self._build_summary(note)
        return note

    def _extract_config_markers(self, lowered_path: str, lowered_filename: str) -> list[str]:
        markers: set[str] = set()
        for key, value in self._CONFIG_MARKERS.items():
            if key in lowered_path or key == lowered_filename:
                markers.add(value)
        return sorted(markers)

    def _extract_tech_markers(self, lowered_content: str, lowered_path: str) -> list[str]:
        markers: set[str] = set()
        for pattern, label in self._TECH_PATTERNS.items():
            if pattern in lowered_content or pattern in lowered_path:
                markers.add(label)
        return sorted(markers)

    def _extract_python_symbols(self, note: FileNote, content: str) -> None:
        try:
            tree = ast.parse(content)
        except SyntaxError:
            self._extract_generic_symbols(note, content)
            return

        imports: set[str] = set()
        functions: list[str] = []
        classes: list[str] = []
        definitions: list[str] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module:
                    imports.add(module)
            elif isinstance(node, ast.FunctionDef):
                functions.append(node.name)
                definitions.append(f"function:{node.name}")
            elif isinstance(node, ast.AsyncFunctionDef):
                functions.append(node.name)
                definitions.append(f"async_function:{node.name}")
            elif isinstance(node, ast.ClassDef):
                classes.append(node.name)
                definitions.append(f"class:{node.name}")

        note.imports = sorted(imports)
        note.functions = functions
        note.classes = classes
        note.definitions = definitions

    def _extract_generic_symbols(self, note: FileNote, content: str) -> None:
        imports = set(re.findall(r'import\s+([@\w\-/\.]+)', content))
        imports.update(re.findall(r'from\s+([@\w\-/\.]+)\s+import', content))

        functions = re.findall(
            r'(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)',
            content,
        )
        classes = re.findall(r'class\s+([A-Za-z_][A-Za-z0-9_]*)', content)

        const_funcs = re.findall(
            r'(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s*)?\(',
            content,
        )
        arrow_funcs = re.findall(
            r'(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s*)?.*?=>',
            content,
        )

        all_functions = list(dict.fromkeys(functions + const_funcs + arrow_funcs))
        definitions = [f"function:{name}" for name in all_functions]
        definitions += [f"class:{name}" for name in classes]

        note.imports = sorted(imports)
        note.functions = all_functions
        note.classes = classes
        note.definitions = definitions

    def _build_summary(self, note: FileNote) -> str:
        parts: list[str] = []

        if note.config_markers:
            parts.append(f"config={','.join(note.config_markers)}")
        if note.tech_markers:
            parts.append(f"tech={','.join(note.tech_markers[:8])}")
        if note.functions:
            parts.append(f"functions={','.join(note.functions[:8])}")
        if note.classes:
            parts.append(f"classes={','.join(note.classes[:6])}")

        return " | ".join(parts)


# =========================
# Module candidate extraction
# =========================

@dataclass
class ModuleCandidate:
    top_level_dir: str
    file_count: int
    sample_files: list[str] = field(default_factory=list)
    config_markers: list[str] = field(default_factory=list)
    tech_markers: list[str] = field(default_factory=list)
    notable_filenames: list[str] = field(default_factory=list)


class ModuleCandidateExtractor:
    """
    Cheap deterministic extractor.

    It does not create ModuleContext.
    It only extracts candidate module evidence for the LLM.
    """

    def extract(self, notes: ProjectNotes) -> list[ModuleCandidate]:
        candidates: list[ModuleCandidate] = []

        for top_level_dir in notes.top_level_dirs():
            file_notes = notes.files_for_top_level_dir(top_level_dir)

            config_markers = sorted({m for n in file_notes for m in n.config_markers})
            tech_markers = sorted({m for n in file_notes for m in n.tech_markers})
            notable_filenames = sorted({n.filename for n in file_notes[:20]})
            sample_files = [n.path for n in file_notes[:12]]

            candidates.append(
                ModuleCandidate(
                    top_level_dir=top_level_dir,
                    file_count=len(file_notes),
                    sample_files=sample_files,
                    config_markers=config_markers,
                    tech_markers=tech_markers,
                    notable_filenames=notable_filenames,
                )
            )

        return candidates


# =========================
# LLM builder
# =========================

class LLMModuleContextBuilder:
    """
    Use deterministic candidate data + file notes to ask the model
    for final ModuleContext output.
    """

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client

    def build(
        self,
        source: ExtractionSource,
        notes: ProjectNotes,
        candidates: list[ModuleCandidate],
    ) -> list[ModuleContext]:
        payload = {
            "project_name": source.project_name,
            "project_description": source.description,
            "user_input": source.user_input,
            "top_level_dirs": notes.top_level_dirs(),
            "module_candidates": [
                {
                    "top_level_dir": c.top_level_dir,
                    "file_count": c.file_count,
                    "sample_files": c.sample_files,
                    "config_markers": c.config_markers,
                    "tech_markers": c.tech_markers,
                    "notable_filenames": c.notable_filenames,
                }
                for c in candidates
            ],
        }

        task = LLMTask(
            name="module_extraction",
            system_context=(
                "You are a software architecture analyzer. "
                "Identify the major project modules from compact repository evidence. "
                "A module is a large independently understandable component such as backend, frontend, mobile, database, infrastructure, cicd, worker. "
                "Return only JSON."
            ),
            context_blocks=[json.dumps(payload, indent=2)],
            constraints=[
                "Only infer modules supported by the evidence.",
                "A project usually has only a few modules.",
                "Do not invent deep low-level components as modules.",
                "Each module must include: name, description, purpose, responsibilities, dependencies, exposed_interfaces, owned_data.",
                "Return a JSON object with key 'modules'.",
            ],
            task_prompt=(
                "Extract the final project modules from the evidence and return "
                "a JSON object: {'modules': [ ... ]}."
            ),
            response_schema={"type": "object"},
            temperature=0.0,
            metadata={"expect_json": True},
        )

        result = self.llm_client.run_task(task)
        parsed = result.parsed_json or {}
        raw_modules = parsed.get("modules", [])

        contexts: list[ModuleContext] = []
        for item in raw_modules:
            if not isinstance(item, dict):
                continue

            contexts.append(
                ModuleContext(
                    name=str(item.get("name", "")).strip(),
                    description=str(item.get("description", "")).strip(),
                    purpose=str(item.get("purpose", "")).strip(),
                    responsibilities=self._to_str_list(item.get("responsibilities")),
                    dependencies=self._to_str_list(item.get("dependencies")),
                    exposed_interfaces=self._to_str_list(item.get("exposed_interfaces")),
                    owned_data=self._to_str_list(item.get("owned_data")),
                )
            )

        return contexts

    def _to_str_list(self, value: object) -> list[str]:
        if not isinstance(value, list):
            return []

        result: list[str] = []
        for item in value:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    result.append(text)

        return sorted(set(result))


# =========================
# High-level extractor
# =========================

class ModuleExtractor:
    """
    Hybrid module extractor:
    1. deterministic note extraction
    2. deterministic candidate extraction
    3. LLM final context generation
    """

    def __init__(
        self,
        llm_builder: LLMModuleContextBuilder,
        note_extractor: ProjectNoteExtractor | None = None,
        candidate_extractor: ModuleCandidateExtractor | None = None,
        file_scanner: ProjectFileScanner | None = None,
    ) -> None:
        self.note_extractor = note_extractor or ProjectNoteExtractor()
        self.candidate_extractor = candidate_extractor or ModuleCandidateExtractor()
        self.llm_builder = llm_builder
        self.file_scanner = file_scanner or ProjectFileScanner()

    def extract(self, source: ExtractionSource) -> list[ModuleContext]:
        notes = self.note_extractor.extract(source)
        candidates = self.candidate_extractor.extract(notes)
        return self.llm_builder.build(source, notes, candidates)

    def extract_from_path(
        self,
        project_root: str | Path,
        *,
        project_name: str | None = None,
    ) -> list[ModuleContext]:
        source = self.file_scanner.scan(
            project_root=project_root,
            project_name=project_name,
        )
        return self.extract(source)
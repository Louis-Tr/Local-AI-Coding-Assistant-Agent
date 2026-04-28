from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BuildReport:
    run_id: str
    run_type: str
    repo_root: str
    scanned_files: int
    extracted_files: int
    deleted_files: int
    objects: int
    functions: int
    schemas: int
    routes: int
    edges: int
    warnings: tuple[str, ...] = ()

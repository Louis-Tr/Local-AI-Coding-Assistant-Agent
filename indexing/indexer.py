from __future__ import annotations

from .extractor import StructuralExtractor
from .models import BuildReport, IndexingConfig
from .scanner import RepositoryScanner
from .storage import SQLiteIndexStore


class IndexingEngine:
    def __init__(self, config: IndexingConfig, store: SQLiteIndexStore) -> None:
        self.config = config
        self.store = store
        self.scanner = RepositoryScanner(config)
        self.extractor = StructuralExtractor(config.repo_path)

    def run_indexing(self) -> BuildReport:
        run_type = "incremental" if self.store.has_successful_run() else "fresh"
        return self._run(run_type=run_type)

    def rebuild_index(self) -> BuildReport:
        return self._run(run_type="full")

    def _run(self, run_type: str) -> BuildReport:
        run_id = self.store.begin_run(run_type, self.config.repo_path)
        warnings: list[str] = []
        try:
            scanned = self.scanner.scan()
            old_hashes = self.store.file_hashes()
            new_hashes = {f.rel_path: f.source_hash for f in scanned}
            changed_files = sum(1 for path, h in new_hashes.items() if old_hashes.get(path) != h)
            deleted_files = sum(1 for path in old_hashes if path not in new_hashes)

            nodes, containment, dependencies, file_rows, extract_warnings = self.extractor.extract(scanned)
            warnings.extend(extract_warnings)

            self.store.replace_index(
                files=file_rows,
                nodes=nodes,
                containment=containment,
                dependencies=dependencies,
            )

            status = "success"
            self.store.complete_run(
                run_id,
                status=status,
                scanned_files=len(scanned),
                indexed_files=len(file_rows),
                changed_files=changed_files,
                deleted_files=deleted_files,
                warnings=warnings,
            )
            return BuildReport(
                run_id=run_id,
                run_type=run_type,
                status=status,
                scanned_files=len(scanned),
                indexed_files=len(file_rows),
                changed_files=changed_files,
                deleted_files=deleted_files,
                nodes=len(nodes),
                containment_edges=len(containment),
                dependency_edges=len(dependencies),
                warnings=warnings,
            )
        except Exception as exc:
            warnings.append(str(exc))
            self.store.complete_run(
                run_id,
                status="failed",
                scanned_files=0,
                indexed_files=0,
                changed_files=0,
                deleted_files=0,
                warnings=warnings,
            )
            raise

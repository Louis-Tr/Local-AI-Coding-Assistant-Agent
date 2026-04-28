from __future__ import annotations

import logging
from pathlib import Path

from indexing.extract import StructuralExtractor
from indexing.model import NormalizationEngine
from indexing.scanner import FileStatus, RepositoryScanner
from indexing.storage import IndexRepository

from .models import BuildReport

logger = logging.getLogger(__name__)


class IndexBuildCoordinator:
    """Orchestrates scan -> extract -> normalize -> persist."""

    def __init__(
        self,
        repository: IndexRepository,
        scanner: RepositoryScanner | None = None,
        extractor: StructuralExtractor | None = None,
        normalizer: NormalizationEngine | None = None,
    ) -> None:
        self.repository = repository
        self.scanner = scanner or RepositoryScanner()
        self.extractor = extractor or StructuralExtractor()
        self.normalizer = normalizer or NormalizationEngine()

    def build_full(self, repo_root: Path) -> BuildReport:
        return self._build(repo_root, "full", force_extract_all=True)

    def build_incremental(self, repo_root: Path) -> BuildReport:
        return self._build(repo_root, "incremental", force_extract_all=False)

    def _build(self, repo_root: Path, run_type: str, force_extract_all: bool) -> BuildReport:
        run_id = self.repository.begin_run(str(repo_root.resolve()), run_type)
        try:
            snapshot = self.repository.read_snapshot()
            scan = self.scanner.scan(repo_root, snapshot.nodes_by_path)
            to_extract = scan.indexable_files if force_extract_all else scan.changed_or_new_files
            logger.info("Build extraction selected files=%s force_all=%s", len(to_extract), force_extract_all)
            extracted = []
            for record in to_extract:
                if record.status == FileStatus.UNCHANGED and not force_extract_all:
                    continue
                try:
                    content = Path(record.absolute_path).read_text(encoding="utf-8", errors="replace")
                    extracted.append(self.extractor.extract_file(record, content))
                except OSError as exc:
                    logger.warning("Failed to read file for extraction path=%s error=%s", record.path, exc)
            delta = self.normalizer.normalize(scan, extracted)
            self.repository.apply_delta(delta, run_id)
            self.repository.mark_run_complete(run_id)
            return BuildReport(
                run_id=run_id,
                run_type=run_type,
                repo_root=scan.repo_root,
                scanned_files=len(scan.indexable_files),
                extracted_files=len(extracted),
                deleted_files=len(scan.deleted_files),
                objects=len(delta.code_objects),
                functions=len(delta.functions),
                schemas=len(delta.schemas),
                routes=len(delta.routes),
                edges=len(delta.edges),
                warnings=tuple(scan.warnings) + tuple(delta.warnings),
            )
        except Exception as exc:
            self.repository.mark_run_failed(run_id, str(exc))
            raise

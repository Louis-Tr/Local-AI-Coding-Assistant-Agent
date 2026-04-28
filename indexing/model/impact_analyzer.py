from __future__ import annotations

import logging
from dataclasses import dataclass

from indexing.scanner.models import ScanResult
from indexing.storage.models import SnapshotReadModel

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ImpactSet:
    changed_file_paths: tuple[str, ...]
    deleted_file_paths: tuple[str, ...]
    impacted_file_paths: tuple[str, ...]


class ImpactAnalyzer:
    def analyze(self, scan_result: ScanResult, snapshot: SnapshotReadModel) -> ImpactSet:
        changed = tuple(f.path for f in scan_result.changed_or_new_files)
        deleted = tuple(f.path for f in scan_result.deleted_files)
        impacted = tuple(sorted(set(changed) | set(deleted)))
        logger.info("Impact analysis completed changed=%s deleted=%s impacted=%s", len(changed), len(deleted), len(impacted))
        return ImpactSet(changed, deleted, impacted)

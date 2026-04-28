from __future__ import annotations

from indexing.extract.structural_extractor import StructuralExtractor
from indexing.scanner.repository_scanner import RepositoryScanner


def test_extraction_detects_functions_and_routes(simple_repo):
    scanner = RepositoryScanner()
    scan = scanner.scan(simple_repo)
    extractor = StructuralExtractor()

    file_contents = {
        record: open(record.absolute_path, "r", encoding="utf-8").read()
        for record in scan.files
    }
    results = extractor.extract_files(file_contents)

    by_path = {item.file_path: item for item in results}
    route_file = by_path["api/routes.py"]
    main_file = by_path["main.py"]

    assert any(symbol.name == "health_check" for symbol in route_file.symbols)
    assert any(route.path == "/health" for route in route_file.routes)
    assert any(symbol.name == "app" or symbol.name == "main" for symbol in main_file.symbols) or main_file.imports

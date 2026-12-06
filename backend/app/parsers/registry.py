from __future__ import annotations

from pathlib import Path

from app.analyzers.scanner import ScannedFile
from app.parsers.base import FileParseResult, ParsedSymbol
from app.parsers.java_parser import parse_java_file
from app.parsers.js_ts_parser import parse_js_ts_file
from app.parsers.python_parser import parse_python_file


def parse_scanned_file(scanned: ScannedFile) -> FileParseResult:
    content = scanned.content or ""
    try:
        if scanned.language == "Python":
            return parse_python_file(scanned.rel_path, content, is_test=scanned.is_test)
        if scanned.language in ("JavaScript", "TypeScript"):
            return parse_js_ts_file(scanned.rel_path, content, is_test=scanned.is_test)
        if scanned.language == "Java":
            return parse_java_file(scanned.rel_path, content, is_test=scanned.is_test)
    except Exception as exc:
        return FileParseResult(
            file_path=scanned.rel_path,
            language=scanned.language,
            parse_status="error",
            parse_error=f"Parser exception: {exc}",
            symbols=[
                ParsedSymbol(
                    name=Path(scanned.rel_path).name,
                    qualified_name=scanned.rel_path,
                    symbol_type="file",
                    file_path=scanned.rel_path,
                    start_line=1,
                    end_line=max(scanned.line_count, 1),
                    signature=scanned.rel_path,
                )
            ],
        )

    # Partial / metadata-only files still get a file node so inventory is complete
    return FileParseResult(
        file_path=scanned.rel_path,
        language=scanned.language,
        parse_status=scanned.parser_support,
        symbols=[
            ParsedSymbol(
                name=Path(scanned.rel_path).name,
                qualified_name=scanned.rel_path,
                symbol_type="file",
                file_path=scanned.rel_path,
                start_line=1,
                end_line=max(scanned.line_count, 1),
                signature=scanned.rel_path,
            )
        ],
    )

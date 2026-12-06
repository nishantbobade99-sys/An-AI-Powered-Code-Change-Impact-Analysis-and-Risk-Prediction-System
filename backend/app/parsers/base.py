from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


def make_symbol_uid(file_path: str, symbol_type: str, qualified_name: str) -> str:
    return f"{file_path}::{symbol_type}::{qualified_name}"


@dataclass
class ParsedSymbol:
    name: str
    qualified_name: str
    symbol_type: str  # file | module | function | class | method | api_endpoint | db_model | test_case
    file_path: str
    start_line: int
    end_line: int
    signature: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def symbol_uid(self) -> str:
        return make_symbol_uid(self.file_path, self.symbol_type, self.qualified_name)


@dataclass
class ParsedImport:
    source_file: str
    module_specifier: str
    imported_names: List[str] = field(default_factory=list)
    aliases: Dict[str, str] = field(default_factory=dict)
    is_relative: bool = False
    relative_level: int = 0
    line: int = 1
    raw_statement: str = ""


@dataclass
class ParsedCall:
    source_file: str
    caller_qualified_name: str
    callee_name: str
    qualifier: Optional[str] = None
    line: int = 1
    evidence: str = ""


@dataclass
class ParsedInheritance:
    source_file: str
    class_qualified_name: str
    base_name: str
    relation_type: str = "INHERITS"  # INHERITS | IMPLEMENTS
    line: int = 1


@dataclass
class FileParseResult:
    file_path: str
    language: str
    parse_status: str = "parsed"  # parsed | partial | unsupported | error
    parse_error: Optional[str] = None
    package_name: Optional[str] = None
    symbols: List[ParsedSymbol] = field(default_factory=list)
    imports: List[ParsedImport] = field(default_factory=list)
    calls: List[ParsedCall] = field(default_factory=list)
    inheritances: List[ParsedInheritance] = field(default_factory=list)
    exports: List[str] = field(default_factory=list)
    detected_frameworks: List[Dict[str, str]] = field(default_factory=list)

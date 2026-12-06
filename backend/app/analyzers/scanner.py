from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from app.core.config import get_settings
from app.utils.files import (
    normalize_rel_path,
    safe_read_text,
    sha256_file,
    should_ignore_path,
)

settings = get_settings()

EXTENSION_LANGUAGE_MAP: Dict[str, str] = {
    ".py": "Python",
    ".pyw": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".h": "C/C++",
    ".c": "C",
    ".cs": "C#",
    ".php": "PHP",
    ".rb": "Ruby",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".sql": "SQL",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".xml": "XML",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".md": "Markdown",
    ".sh": "Shell",
}

FULL_PARSER_LANGUAGES = {"Python", "JavaScript", "TypeScript", "Java"}
PARTIAL_PARSER_LANGUAGES = {"JSON", "YAML", "TOML", "XML", "SQL", "HTML", "CSS", "SCSS", "Markdown"}

CONFIG_FILENAMES = {
    "package.json",
    "tsconfig.json",
    "pyproject.toml",
    "requirements.txt",
    "setup.py",
    "setup.cfg",
    "pipfile",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "docker-compose.yml",
    "docker-compose.yaml",
    "dockerfile",
    ".env.example",
    "alembic.ini",
    "vite.config.ts",
    "vite.config.js",
    "jest.config.js",
    "jest.config.ts",
    "vitest.config.ts",
    "pytest.ini",
}

ENTRY_POINT_NAMES = {
    "main.py",
    "app.py",
    "server.py",
    "wsgi.py",
    "asgi.py",
    "manage.py",
    "index.js",
    "index.ts",
    "main.ts",
    "main.tsx",
    "app.tsx",
    "server.js",
    "server.ts",
    "application.java",
}


@dataclass
class ScannedFile:
    rel_path: str
    abs_path: Path
    language: str
    file_hash: str
    size_bytes: int
    line_count: int
    is_test: bool
    is_config: bool
    is_entry_point: bool
    parser_support: str
    content: Optional[str] = None


@dataclass
class DetectedFrameworkInfo:
    name: str
    category: str
    language: str
    confidence: str
    evidence_file: str


@dataclass
class ProjectScanResult:
    files: List[ScannedFile] = field(default_factory=list)
    skipped_files: List[Dict[str, str]] = field(default_factory=list)
    languages: List[Dict] = field(default_factory=list)
    frameworks: List[DetectedFrameworkInfo] = field(default_factory=list)
    dependencies_manifest: List[Dict[str, str]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def detect_language(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in EXTENSION_LANGUAGE_MAP:
        return EXTENSION_LANGUAGE_MAP[ext]
    name_lower = path.name.lower()
    if name_lower == "dockerfile":
        return "Docker"
    if name_lower == "makefile":
        return "Makefile"
    return "Other"


def is_test_file(rel_path: str, language: str) -> bool:
    norm = normalize_rel_path(rel_path).lower()
    parts = norm.split("/")
    filename = parts[-1]
    if any(seg in ("tests", "test", "__tests__", "spec", "specs") for seg in parts[:-1]):
        return True
    if "src/test/" in norm:
        return True
    if language == "Python":
        return filename.startswith("test_") or filename.endswith("_test.py")
    if language in ("JavaScript", "TypeScript"):
        return any(
            filename.endswith(suffix)
            for suffix in (".test.ts", ".test.tsx", ".test.js", ".test.jsx", ".spec.ts", ".spec.tsx", ".spec.js", ".spec.jsx")
        )
    if language == "Java":
        return filename.endswith("test.java") or filename.endswith("tests.java")
    return False


def _detect_frameworks_from_manifests(
    files: List[ScannedFile],
) -> Tuple[List[DetectedFrameworkInfo], List[Dict[str, str]]]:
    frameworks: List[DetectedFrameworkInfo] = []
    deps: List[Dict[str, str]] = []
    seen_fw: Set[Tuple[str, str]] = set()

    def add_fw(name: str, category: str, language: str, confidence: str, evidence_file: str):
        key = (name.lower(), evidence_file)
        if key not in seen_fw:
            seen_fw.add(key)
            frameworks.append(
                DetectedFrameworkInfo(
                    name=name,
                    category=category,
                    language=language,
                    confidence=confidence,
                    evidence_file=evidence_file,
                )
            )

    for f in files:
        fname = Path(f.rel_path).name.lower()
        content = f.content or ""
        if not content:
            continue

        if fname == "package.json":
            try:
                pkg = json.loads(content)
                all_deps = {}
                all_deps.update(pkg.get("dependencies") or {})
                all_deps.update(pkg.get("devDependencies") or {})
                for pkg_name, ver in all_deps.items():
                    deps.append({"ecosystem": "npm", "name": pkg_name, "version": str(ver), "source": f.rel_path})
                lower_deps = {k.lower(): k for k in all_deps.keys()}
                mapping = [
                    ("react", "React", "frontend", "JavaScript/TypeScript"),
                    ("next", "Next.js", "web", "TypeScript"),
                    ("express", "Express", "web", "JavaScript/TypeScript"),
                    ("fastify", "Fastify", "web", "JavaScript/TypeScript"),
                    ("@nestjs/core", "NestJS", "web", "TypeScript"),
                    ("vite", "Vite", "build", "JavaScript/TypeScript"),
                    ("jest", "Jest", "test", "JavaScript/TypeScript"),
                    ("vitest", "Vitest", "test", "JavaScript/TypeScript"),
                    ("prisma", "Prisma", "orm", "TypeScript"),
                    ("typeorm", "TypeORM", "orm", "TypeScript"),
                    ("tailwindcss", "Tailwind CSS", "frontend", "CSS"),
                ]
                for dep_key, fw_name, cat, lang in mapping:
                    if dep_key in lower_deps:
                        add_fw(fw_name, cat, lang, "confirmed", f.rel_path)
            except json.JSONDecodeError:
                pass

        elif fname in ("requirements.txt", "pyproject.toml"):
            lines = content.splitlines()
            for line in lines:
                clean = line.strip()
                if not clean or clean.startswith("#") or clean.startswith("["):
                    continue
                m = re.match(r'^"?([A-Za-z0-9_.-]+)', clean)
                if m:
                    pkg_name = m.group(1)
                    deps.append({"ecosystem": "pypi", "name": pkg_name, "version": clean, "source": f.rel_path})
            lower_text = content.lower()
            py_mapping = [
                ("fastapi", "FastAPI", "web"),
                ("flask", "Flask", "web"),
                ("django", "Django", "web"),
                ("sqlalchemy", "SQLAlchemy", "orm"),
                ("pydantic", "Pydantic", "other"),
                ("pytest", "Pytest", "test"),
                ("celery", "Celery", "other"),
            ]
            for dep_key, fw_name, cat in py_mapping:
                if re.search(rf"\b{re.escape(dep_key)}\b", lower_text):
                    add_fw(fw_name, cat, "Python", "confirmed", f.rel_path)

        elif fname in ("pom.xml", "build.gradle", "build.gradle.kts"):
            lower_text = content.lower()
            java_mapping = [
                ("spring-boot", "Spring Boot", "web"),
                ("spring-webmvc", "Spring MVC", "web"),
                ("spring-data-jpa", "Spring Data JPA", "orm"),
                ("hibernate", "Hibernate", "orm"),
                ("junit", "JUnit", "test"),
            ]
            for dep_key, fw_name, cat in java_mapping:
                if dep_key in lower_text:
                    add_fw(fw_name, cat, "Java", "confirmed", f.rel_path)
            # Extract simple maven dependencies
            for dep_match in re.finditer(r"<artifactId>([^<]+)</artifactId>", content):
                deps.append({"ecosystem": "maven", "name": dep_match.group(1), "version": "", "source": f.rel_path})

    return frameworks, deps


def scan_project_directory(
    project_root: Path,
    ignored_dirs: Optional[List[str]] = None,
) -> ProjectScanResult:
    ignored_set = set(ignored_dirs or settings.DEFAULT_IGNORED_DIRS)
    result = ProjectScanResult()

    language_counts: Dict[str, Dict[str, int]] = {}
    unsupported_langs: Set[str] = set()

    for path in sorted(project_root.rglob("*")):
        if path.is_dir():
            continue
        if path.is_symlink():
            result.skipped_files.append({"path": str(path), "reason": "Symbolic link skipped"})
            continue

        rel_path = normalize_rel_path(str(path.relative_to(project_root)))
        if should_ignore_path(rel_path, ignored_set):
            result.skipped_files.append({"path": rel_path, "reason": "Ignored directory"})
            continue

        language = detect_language(path)
        size_bytes = path.stat().st_size
        text = safe_read_text(path)
        if text is None:
            result.skipped_files.append(
                {"path": rel_path, "reason": "Binary or oversized file (>1.5 MB)"}
            )
            continue

        line_count = len(text.splitlines()) if text else 0
        file_hash = sha256_file(path)
        fname_lower = path.name.lower()
        is_cfg = fname_lower in CONFIG_FILENAMES or fname_lower.endswith((".ini", ".cfg", ".toml", ".yaml", ".yml"))
        is_entry = fname_lower in ENTRY_POINT_NAMES
        is_tst = is_test_file(rel_path, language)

        if language in FULL_PARSER_LANGUAGES:
            support = "full"
        elif language in PARTIAL_PARSER_LANGUAGES:
            support = "partial"
        else:
            support = "metadata_only"
            if language != "Other":
                unsupported_langs.add(language)

        scanned = ScannedFile(
            rel_path=rel_path,
            abs_path=path,
            language=language,
            file_hash=file_hash,
            size_bytes=size_bytes,
            line_count=line_count,
            is_test=is_tst,
            is_config=is_cfg,
            is_entry_point=is_entry,
            parser_support=support,
            content=text,
        )
        result.files.append(scanned)

        bucket = language_counts.setdefault(language, {"file_count": 0, "line_count": 0, "support": support})
        bucket["file_count"] += 1
        bucket["line_count"] += line_count

    total_files = max(len(result.files), 1)
    for lang, stats in sorted(language_counts.items(), key=lambda kv: (-kv[1]["file_count"], kv[0])):
        result.languages.append(
            {
                "language": lang,
                "file_count": stats["file_count"],
                "line_count": stats["line_count"],
                "percentage": round((stats["file_count"] / total_files) * 100.0, 2),
                "parser_support": stats["support"],
            }
        )

    frameworks, deps = _detect_frameworks_from_manifests(result.files)
    result.frameworks = frameworks
    result.dependencies_manifest = deps

    if unsupported_langs:
        langs_str = ", ".join(sorted(unsupported_langs))
        result.warnings.append(
            f"Deep AST symbol/dependency extraction is currently limited to Python, JavaScript, TypeScript, and Java. "
            f"Files in [{langs_str}] were inventoried for metadata only."
        )

    return result

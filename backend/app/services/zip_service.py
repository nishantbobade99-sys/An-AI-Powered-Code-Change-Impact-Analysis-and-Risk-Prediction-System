from __future__ import annotations

import shutil
import stat
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import List, Set

from app.core.config import get_settings
from app.utils.files import normalize_rel_path, sha256_bytes, should_ignore_path

settings = get_settings()

ZIP_MAGIC_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


class ZipSecurityError(ValueError):
    """Raised when an uploaded ZIP archive fails validation or security checks."""


@dataclass
class ExtractedZipResult:
    workspace_dir: Path
    project_root: Path
    archive_hash: str
    file_count: int
    total_size_bytes: int
    ignored_count: int


def validate_zip_signature(file_bytes: bytes, filename: str) -> None:
    if not filename.lower().endswith(".zip"):
        raise ZipSecurityError("Only .zip archive files are accepted.")
    if len(file_bytes) < 4:
        raise ZipSecurityError("Uploaded file is empty or corrupted.")
    max_zip_bytes = settings.MAX_ZIP_SIZE_MB * 1024 * 1024
    if len(file_bytes) > max_zip_bytes:
        raise ZipSecurityError(
            f"ZIP archive exceeds maximum allowed size of {settings.MAX_ZIP_SIZE_MB} MB."
        )
    if not any(file_bytes.startswith(sig) for sig in ZIP_MAGIC_SIGNATURES):
        raise ZipSecurityError("Invalid ZIP file signature.")


def detect_project_root(extracted_dir: Path) -> Path:
    """
    If a ZIP wraps everything inside a single top-level directory (e.g., repo-main/),
    descend into it unless it looks like a source folder without project files.
    """
    entries = [p for p in extracted_dir.iterdir() if p.name != "__MACOSX"]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extracted_dir


def extract_zip_securely(
    file_bytes: bytes,
    filename: str,
    project_id: str,
    version_id: str,
    ignored_dirs: List[str] | None = None,
) -> ExtractedZipResult:
    """
    Extract an uploaded ZIP archive into an isolated workspace with strict defenses:
    - Zip Slip / path traversal prevention
    - Symlink rejection
    - ZIP bomb detection (uncompressed size, compression ratio, file count, nesting depth)
    """
    validate_zip_signature(file_bytes, filename)
    archive_hash = sha256_bytes(file_bytes)
    ignored_set: Set[str] = set(ignored_dirs or settings.DEFAULT_IGNORED_DIRS)

    workspace_dir = settings.storage_path / "snapshots" / project_id / version_id
    if workspace_dir.exists():
        shutil.rmtree(workspace_dir, ignore_errors=True)
    workspace_dir.mkdir(parents=True, exist_ok=True)

    tmp_zip = workspace_dir / f"_upload_{uuid.uuid4().hex}.zip"
    tmp_zip.write_bytes(file_bytes)

    extract_dir = workspace_dir / "source"
    extract_dir.mkdir(parents=True, exist_ok=True)

    max_extracted_bytes = settings.MAX_EXTRACTED_SIZE_MB * 1024 * 1024
    max_files = settings.MAX_FILES_COUNT
    max_depth = settings.MAX_NESTING_DEPTH

    total_uncompressed = 0
    extracted_files = 0
    ignored_files = 0

    try:
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_files * 2:
                raise ZipSecurityError(
                    f"Archive contains too many entries ({len(infos)} > {max_files * 2})."
                )

            for info in infos:
                # Reject symlinks via Unix mode bits in external_attr
                unix_mode = info.external_attr >> 16
                if stat.S_ISLNK(unix_mode):
                    raise ZipSecurityError(
                        f"Archive rejected: symbolic link detected ({info.filename})."
                    )

                raw_name = info.filename.replace("\\", "/")
                if raw_name.startswith("/") or (len(raw_name) >= 2 and raw_name[1] == ":"):
                    raise ZipSecurityError(f"Absolute path detected in archive: {info.filename}")

                posix_parts = PurePosixPath(raw_name).parts
                if ".." in posix_parts:
                    raise ZipSecurityError(f"Path traversal detected in archive: {info.filename}")

                if len(posix_parts) > max_depth:
                    raise ZipSecurityError(
                        f"Directory nesting depth exceeds limit ({max_depth}): {info.filename}"
                    )

                if info.is_dir():
                    continue

                rel_norm = normalize_rel_path(raw_name)
                if not rel_norm or rel_norm.startswith("__MACOSX/"):
                    continue

                if should_ignore_path(rel_norm, ignored_set):
                    ignored_files += 1
                    continue

                # Check declared and actual size limits
                total_uncompressed += info.file_size
                if total_uncompressed > max_extracted_bytes:
                    raise ZipSecurityError(
                        f"Extracted content exceeds {settings.MAX_EXTRACTED_SIZE_MB} MB limit."
                    )

                if info.compress_size > 0 and (info.file_size / info.compress_size) > 100 and info.file_size > 10_000_000:
                    raise ZipSecurityError("Suspicious compression ratio detected (possible ZIP bomb).")

                extracted_files += 1
                if extracted_files > max_files:
                    raise ZipSecurityError(f"File count exceeds maximum limit of {max_files}.")

                dest_path = (extract_dir / rel_norm).resolve()
                extract_root_res = extract_dir.resolve()
                if not str(dest_path).startswith(str(extract_root_res)):
                    raise ZipSecurityError(f"Zip Slip attempt blocked: {info.filename}")

                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest_path.open("wb") as dst:
                    written = 0
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > max_extracted_bytes:
                            raise ZipSecurityError("Actual decompressed size exceeded limit.")
                        dst.write(chunk)
    except zipfile.BadZipFile as exc:
        shutil.rmtree(workspace_dir, ignore_errors=True)
        raise ZipSecurityError("Corrupted or invalid ZIP archive.") from exc
    except ZipSecurityError:
        shutil.rmtree(workspace_dir, ignore_errors=True)
        raise
    finally:
        tmp_zip.unlink(missing_ok=True)

    if extracted_files == 0:
        shutil.rmtree(workspace_dir, ignore_errors=True)
        raise ZipSecurityError("Archive contains no extractable source files.")

    project_root = detect_project_root(extract_dir)
    return ExtractedZipResult(
        workspace_dir=workspace_dir,
        project_root=project_root,
        archive_hash=archive_hash,
        file_count=extracted_files,
        total_size_bytes=total_uncompressed,
        ignored_count=ignored_files,
    )

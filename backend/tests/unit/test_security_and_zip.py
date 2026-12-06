from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Dict

from app.core.security import validate_github_repo_url
from app.services.zip_service import ZipSecurityError, extract_zip_securely


def make_zip_bytes(files: Dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def test_github_url_validation_accepts_valid_urls():
    norm, owner, repo = validate_github_repo_url("https://github.com/fastapi/fastapi.git")
    assert norm == "https://github.com/fastapi/fastapi"
    assert owner == "fastapi"
    assert repo == "fastapi"


def test_github_url_validation_blocks_ssrf_and_invalid_schemes():
    invalid_urls = [
        "http://github.com/owner/repo",
        "https://127.0.0.1/owner/repo",
        "https://localhost/owner/repo",
        "https://169.254.169.254/latest/meta-data",
        "https://user:pass@github.com/owner/repo",
        "https://github.com/owner/repo?token=abc",
        "https://evil.com/owner/repo",
        "https://github.com/../etc",
    ]
    for bad in invalid_urls:
        try:
            validate_github_repo_url(bad)
            assert False, f"Expected ValueError for {bad}"
        except ValueError:
            pass


def test_zip_slip_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../evil.py", "print('pwned')")
    try:
        extract_zip_securely(buf.getvalue(), "evil.zip", "p1", "v1")
        assert False, "Expected ZipSecurityError"
    except ZipSecurityError as exc:
        assert "traversal" in str(exc).lower()


def test_zip_symlink_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("link.py")
        info.create_system = 3
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    try:
        extract_zip_securely(buf.getvalue(), "symlink.zip", "p1", "v1")
        assert False, "Expected ZipSecurityError"
    except ZipSecurityError as exc:
        assert "symbolic link" in str(exc).lower()


def test_zip_non_zip_signature_rejected():
    try:
        extract_zip_securely(b"NOTAZIPCONTENT", "fake.zip", "p1", "v1")
        assert False, "Expected ZipSecurityError"
    except ZipSecurityError as exc:
        assert "signature" in str(exc).lower()


def test_zip_root_detection_and_ignore_dirs():
    data = make_zip_bytes(
        {
            "my-repo-main/src/app.py": "def run():\n    return 1\n",
            "my-repo-main/node_modules/pkg/index.js": "module.exports = {};\n",
            "my-repo-main/.git/HEAD": "ref: refs/heads/main\n",
        }
    )
    res = extract_zip_securely(data, "my-repo.zip", "proj_test_root", "v1")
    assert res.project_root.name == "my-repo-main"
    assert (res.project_root / "src" / "app.py").exists()
    assert not (res.project_root / "node_modules").exists()
    assert res.file_count == 1

from __future__ import annotations

import base64
import hashlib
import ipaddress
import re
import secrets
import socket
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple
from urllib.parse import urlparse

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

settings = get_settings()

JWT_ALGORITHM = "HS256"

# Strict GitHub URL pattern: https://github.com/owner/repo(.git)?
GITHUB_REPO_RE = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
GITHUB_OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
ALLOWED_GITHUB_HOSTS = {"github.com", "api.github.com", "codeload.github.com"}


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def create_access_token(
    subject: str,
    session_jti: Optional[str] = None,
    expires_delta: Optional[timedelta] = None,
) -> Tuple[str, str, datetime]:
    jti = session_jti or secrets.token_urlsafe(24)
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload: dict[str, Any] = {
        "sub": subject,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, jti, expire


def decode_access_token(token: str) -> Optional[dict[str, Any]]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None


def _get_fernet() -> Fernet:
    raw = settings.TOKEN_ENCRYPTION_KEY.strip()
    if raw:
        try:
            return Fernet(raw.encode("utf-8"))
        except Exception:
            pass
    # Derive deterministic 32-byte Fernet key from SECRET_KEY when TOKEN_ENCRYPTION_KEY is unset
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


def is_private_or_reserved_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
        return (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        )
    except ValueError:
        return True


def validate_github_repo_url(url: str, resolve_dns: bool = False) -> Tuple[str, str, str]:
    """
    Validate a GitHub repository URL strictly to prevent SSRF.
    Returns (normalized_url, owner, repo).
    Raises ValueError on invalid or unsafe URLs.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("Repository URL is required.")

    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError("Only HTTPS GitHub URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("Credentials in repository URLs are not permitted.")
    if parsed.port not in (None, 443):
        raise ValueError("Non-standard ports are not permitted.")
    hostname = (parsed.hostname or "").lower()
    if hostname != "github.com":
        raise ValueError("Only github.com repository URLs are supported.")
    if parsed.query or parsed.fragment:
        raise ValueError("Query parameters and fragments are not permitted in repository URLs.")

    match = GITHUB_REPO_RE.match(cleaned)
    if not match:
        raise ValueError(
            "Invalid GitHub repository URL format. Expected https://github.com/<owner>/<repository>."
        )

    owner = match.group("owner")
    repo = match.group("repo")
    if owner in (".", "..") or repo in (".", ".."):
        raise ValueError("Invalid repository owner or name.")
    if not GITHUB_OWNER_REPO_RE.match(owner) or not GITHUB_OWNER_REPO_RE.match(repo):
        raise ValueError("Invalid characters in GitHub owner or repository name.")

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
            for info in infos:
                ip_addr = info[4][0]
                if is_private_or_reserved_ip(ip_addr):
                    raise ValueError("Resolved IP address is private or reserved (SSRF protection).")
        except socket.gaierror:
            # DNS resolution may be unavailable in offline tests; host allowlist still protects
            pass

    normalized = f"https://github.com/{owner}/{repo}"
    return normalized, owner, repo


def validate_outbound_github_api_url(url: str) -> str:
    """Validate any outbound GitHub API or archive URL against host allowlist."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError("Only HTTPS requests are permitted.")
    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_GITHUB_HOSTS:
        raise ValueError(f"Host '{hostname}' is not in the GitHub allowlist.")
    return url

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import get_settings
from app.core.security import validate_github_repo_url, validate_outbound_github_api_url
from app.services.zip_service import ExtractedZipResult, extract_zip_securely

settings = get_settings()


class GitHubIntegrationError(RuntimeError):
    """Raised when GitHub API validation or download fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class GitHubService:
    """
    SSRF-hardened GitHub REST API client.
    - Strictly validates github.com repository URLs and allowlisted API/codeload hosts.
    - Disables automatic HTTP redirects to arbitrary hosts; only follows redirects to allowlisted GitHub hosts.
    - Handles GitHub rate limits explicitly without exposing access tokens.
    """

    def __init__(self, access_token: Optional[str] = None) -> None:
        self.access_token = (access_token or "").strip() or None
        self.api_base = settings.GITHUB_API_BASE_URL.rstrip("/")

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "ImpactIQ-Analyzer/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def _request(self, method: str, url: str, params: Optional[dict] = None) -> httpx.Response:
        validate_outbound_github_api_url(url)
        timeout = httpx.Timeout(settings.GITHUB_REQUEST_TIMEOUT_SECONDS)
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            resp = client.request(method, url, headers=self._headers(), params=params)
            # Handle safe redirects only within GitHub allowlist (up to 3 hops)
            hops = 0
            while resp.is_redirect and hops < 3:
                location = resp.headers.get("location", "")
                validate_outbound_github_api_url(location)
                resp = client.request(method, location, headers=self._headers())
                hops += 1

        if resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0":
            reset_ts = resp.headers.get("X-RateLimit-Reset", "soon")
            raise GitHubIntegrationError(
                f"GitHub API rate limit exceeded (resets at epoch {reset_ts}). "
                "Provide a personal access token in your profile for higher limits.",
                status_code=429,
            )
        if resp.status_code == 404:
            raise GitHubIntegrationError(
                "Repository or ref not found on GitHub (or private without a valid access token).",
                status_code=404,
            )
        if resp.status_code == 401:
            raise GitHubIntegrationError(
                "GitHub authentication failed. Check your personal access token.",
                status_code=401,
            )
        if resp.status_code >= 400:
            raise GitHubIntegrationError(
                f"GitHub API error ({resp.status_code}): {resp.text[:240]}",
                status_code=502,
            )
        return resp

    def validate_and_fetch_metadata(self, repo_url: str) -> Dict[str, Any]:
        normalized_url, owner, repo = validate_github_repo_url(repo_url, resolve_dns=True)
        resp = self._request("GET", f"{self.api_base}/repos/{owner}/{repo}")
        data = resp.json()

        size_kb = int(data.get("size") or 0)
        if size_kb > settings.GITHUB_MAX_REPO_SIZE_KB:
            raise GitHubIntegrationError(
                f"Repository size ({size_kb} KB) exceeds limit ({settings.GITHUB_MAX_REPO_SIZE_KB} KB).",
                status_code=413,
            )

        return {
            "normalized_url": normalized_url,
            "owner": owner,
            "repo_name": repo,
            "full_name": data.get("full_name", f"{owner}/{repo}"),
            "description": data.get("description") or "",
            "default_branch": data.get("default_branch") or "main",
            "is_private": bool(data.get("private", False)),
            "size_kb": size_kb,
            "stargazers_count": int(data.get("stargazers_count") or 0),
            "language": data.get("language") or "Unknown",
            "html_url": data.get("html_url", normalized_url),
        }

    def list_branches(self, owner: str, repo: str, limit: int = 30) -> List[Dict[str, Any]]:
        resp = self._request(
            "GET",
            f"{self.api_base}/repos/{owner}/{repo}/branches",
            params={"per_page": min(limit, 100)},
        )
        return [
            {
                "name": item["name"],
                "commit_sha": item["commit"]["sha"],
                "protected": bool(item.get("protected", False)),
            }
            for item in resp.json()
        ]

    def list_commits(
        self, owner: str, repo: str, branch: Optional[str] = None, limit: int = 25
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"per_page": min(limit, 100)}
        if branch:
            params["sha"] = branch
        resp = self._request("GET", f"{self.api_base}/repos/{owner}/{repo}/commits", params=params)
        commits = []
        for item in resp.json():
            commit_info = item.get("commit", {})
            author_info = commit_info.get("author", {})
            commits.append(
                {
                    "sha": item["sha"],
                    "short_sha": item["sha"][:7],
                    "message": (commit_info.get("message") or "").splitlines()[0][:140],
                    "author": author_info.get("name") or "Unknown",
                    "date": author_info.get("date"),
                }
            )
        return commits

    def list_pull_requests(
        self, owner: str, repo: str, state: str = "open", limit: int = 20
    ) -> List[Dict[str, Any]]:
        resp = self._request(
            "GET",
            f"{self.api_base}/repos/{owner}/{repo}/pulls",
            params={"state": state, "per_page": min(limit, 50)},
        )
        prs = []
        for pr in resp.json():
            prs.append(
                {
                    "number": pr["number"],
                    "title": pr["title"],
                    "state": pr["state"],
                    "base_ref": pr["base"]["ref"],
                    "base_sha": pr["base"]["sha"],
                    "head_ref": pr["head"]["ref"],
                    "head_sha": pr["head"]["sha"],
                    "user": (pr.get("user") or {}).get("login", "unknown"),
                    "updated_at": pr.get("updated_at"),
                }
            )
        return prs

    def get_pull_request(self, owner: str, repo: str, pr_number: int) -> Dict[str, Any]:
        resp = self._request("GET", f"{self.api_base}/repos/{owner}/{repo}/pulls/{pr_number}")
        pr = resp.json()
        return {
            "number": pr["number"],
            "title": pr["title"],
            "state": pr["state"],
            "base_ref": pr["base"]["ref"],
            "base_sha": pr["base"]["sha"],
            "head_ref": pr["head"]["ref"],
            "head_sha": pr["head"]["sha"],
        }

    def compare_refs(
        self, owner: str, repo: str, base_ref: str, head_ref: str
    ) -> Dict[str, Any]:
        resp = self._request(
            "GET", f"{self.api_base}/repos/{owner}/{repo}/compare/{base_ref}...{head_ref}"
        )
        data = resp.json()
        files = []
        for f in data.get("files", []):
            files.append(
                {
                    "filename": f["filename"],
                    "previous_filename": f.get("previous_filename"),
                    "status": f["status"],
                    "additions": int(f.get("additions") or 0),
                    "deletions": int(f.get("deletions") or 0),
                    "changes": int(f.get("changes") or 0),
                    "patch": f.get("patch") or "",
                }
            )
        return {
            "status": data.get("status"),
            "ahead_by": int(data.get("ahead_by") or 0),
            "behind_by": int(data.get("behind_by") or 0),
            "total_commits": int(data.get("total_commits") or 0),
            "base_commit_sha": (data.get("base_commit") or {}).get("sha"),
            "merge_base_sha": (data.get("merge_base_commit") or {}).get("sha"),
            "files": files,
        }

    def download_ref_snapshot(
        self,
        owner: str,
        repo: str,
        ref: str,
        project_id: str,
        version_id: str,
        ignored_dirs: Optional[List[str]] = None,
    ) -> ExtractedZipResult:
        """Download GitHub zipball for a branch/commit ref and extract via secure ZIP pipeline."""
        zip_url = f"{self.api_base}/repos/{owner}/{repo}/zipball/{ref}"
        resp = self._request("GET", zip_url)
        return extract_zip_securely(
            file_bytes=resp.content,
            filename=f"{repo}-{ref}.zip",
            project_id=project_id,
            version_id=version_id,
            ignored_dirs=ignored_dirs,
        )

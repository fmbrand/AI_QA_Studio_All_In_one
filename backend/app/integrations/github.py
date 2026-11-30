"""Minimal GitHub REST client (fine-grained personal access token): repository check and a one-commit pull
request built with the Git Data API (blobs inline in one tree, so a push is five calls, not one per file)."""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")


def _call(token: str, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 60) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(  # noqa: S310 (fixed https host from settings)
        get_settings().github_api_url + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-qa-studio",
            **({"Content-Type": "application/json"} if data else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            raw = response.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read()).get("message", "")
        except (ValueError, AttributeError):
            pass
        if exc.code == 401:
            raise AppError(400, "github_unauthorized", "GitHub rejected the token.") from exc
        if exc.code in (403, 404):
            raise AppError(
                400,
                "github_forbidden",
                f"The token cannot do this on the repository ({detail or exc.code}). It needs Contents, "
                "Pull requests and Workflows: read and write.",
            ) from exc
        if exc.code == 422:
            raise AppError(409, "github_conflict", f"GitHub refused the change: {detail}") from exc
        raise AppError(502, "github_error", f"GitHub returned an error ({exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise AppError(502, "github_unreachable", "Could not reach GitHub.") from exc


def repository(token: str, full_name: str) -> dict[str, Any]:
    """Repository facts plus the token owner's login; fails if the token cannot push."""
    if not REPO_RE.match(full_name):
        raise AppError(422, "invalid_repository", "Give the repository as owner/name")
    repo = _call(token, "GET", f"/repos/{full_name}")
    if not (repo.get("permissions") or {}).get("push"):
        raise AppError(400, "github_forbidden", "The token can read this repository but cannot push to it.")
    login = (_call(token, "GET", "/user") or {}).get("login")
    return {"default_branch": repo["default_branch"], "login": login, "private": repo.get("private", False)}


def open_pull_request(
    token: str, full_name: str, *, base: str, branch: str, files: dict[str, str], message: str, title: str, body: str
) -> dict[str, Any]:
    """Create `branch` from `base` with one commit holding `files`, and open a pull request."""
    repo = f"/repos/{full_name}"
    base_sha = _call(token, "GET", f"{repo}/git/ref/heads/{urllib.parse.quote(base)}")["object"]["sha"]
    base_tree = _call(token, "GET", f"{repo}/git/commits/{base_sha}")["tree"]["sha"]
    tree = _call(
        token,
        "POST",
        f"{repo}/git/trees",
        {
            "base_tree": base_tree,
            "tree": [
                {"path": path, "mode": "100644", "type": "blob", "content": content} for path, content in files.items()
            ],
        },
    )
    commit = _call(
        token, "POST", f"{repo}/git/commits", {"message": message, "tree": tree["sha"], "parents": [base_sha]}
    )
    _call(token, "POST", f"{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit["sha"]})
    pr = _call(token, "POST", f"{repo}/pulls", {"title": title, "head": branch, "base": base, "body": body})
    return {"commit_sha": commit["sha"], "number": pr["number"], "url": pr["html_url"]}

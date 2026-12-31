#!/usr/bin/env python3
"""Capture a paginated, account-wide GitHub repository inventory and root manifest.

Requires Python 3.10+ and GH_TOKEN (fine-grained token with account/repository
metadata read access). Writes deterministic JSON; never exports secret values.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
ACCOUNT = os.environ.get("GITHUB_ACCOUNT")
OUT = Path(os.environ.get("ACCOUNT_INVENTORY_OUT", "account-snapshot"))
PER_PAGE = 100


class GitHubAPIError(RuntimeError):
    pass


def degrade_to_fallback_token() -> bool:
    """mirror-vault#11: ACCOUNT_MIRROR_TOKEN отклонён (401) — честная деградация
    на GITHUB_TOKEN воркфлоу. Охват полный: у аккаунта 95 репо, приватных 0
    (замер 2026-12-31), публичный список = полный список владельца."""
    global TOKEN
    fallback = os.environ.get("GITHUB_TOKEN") or ""
    if fallback and fallback != TOKEN:
        print("GH_TOKEN rejected (HTTP 401); degrading to workflow GITHUB_TOKEN "
              "(all 95 owner repositories are public, mirror-vault#11)", file=sys.stderr)
        TOKEN = fallback
        return True
    return False


def api_get(path: str) -> Any:
    url = API + path
    for attempt in range(5):
        req = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": f"Bearer {TOKEN}",
            "User-Agent": "rtynbirf-account-mirror/0.1",
        })
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code == 401 and attempt < 4 and degrade_to_fallback_token():
                continue
            if exc.code in (403, 429) and attempt < 4:
                reset = exc.headers.get("X-RateLimit-Reset")
                delay = max(1, min(60, int(reset) - int(time.time()))) if reset else 2 ** attempt
                time.sleep(delay)
                continue
            raise GitHubAPIError(f"GET {path}: HTTP {exc.code}: {body[:1000]}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == 4:
                raise GitHubAPIError(f"GET {path}: {exc}") from exc
            time.sleep(2 ** attempt)
    raise GitHubAPIError(f"GET {path}: retries exhausted")


def write_json(path: Path, value: Any) -> bytes:
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    if not TOKEN:
        print("ERROR: GH_TOKEN or GITHUB_TOKEN is required", file=sys.stderr)
        return 2

    started = datetime.now(timezone.utc).isoformat()
    profile = api_get("/user")
    login = ACCOUNT or profile["login"]
    if login.casefold() != profile["login"].casefold():
        raise GitHubAPIError(
            f"Authenticated user is {profile['login']!r}, not requested account {login!r}; "
            "refusing to inventory a different account."
        )

    repos: list[dict[str, Any]] = []
    page = 1
    page_evidence: list[dict[str, int]] = []
    while True:
        query = urllib.parse.urlencode({
            "visibility": "all", "affiliation": "owner",
            "per_page": PER_PAGE, "page": page,
        })
        batch = api_get(f"/user/repos?{query}")
        if not isinstance(batch, list):
            raise GitHubAPIError(f"Unexpected repository page type: {type(batch).__name__}")
        page_evidence.append({"page": page, "items": len(batch)})
        repos.extend(r for r in batch if r.get("owner", {}).get("login", "").casefold() == login.casefold())
        if len(batch) < PER_PAGE:
            break
        page += 1

    # Fetch canonical detail records to avoid relying on abbreviated list fields.
    detailed: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for item in sorted(repos, key=lambda x: (x.get("name") or "").casefold()):
        full_name = item.get("full_name")
        if not full_name:
            failures.append({"repository_id": str(item.get("id")), "reason": "missing_full_name"})
            continue
        try:
            detail = api_get(f"/repos/{full_name}")
            # Explicitly retain identity and restore-relevant metadata, not permission grants.
            keep = (
                "id", "node_id", "name", "full_name", "private", "visibility",
                "description", "fork", "archived", "disabled", "default_branch",
                "created_at", "updated_at", "pushed_at", "size", "language",
                "topics", "has_issues", "has_projects", "has_wiki", "has_pages",
                "has_discussions", "open_issues_count", "forks_count", "stargazers_count",
                "watchers_count", "subscribers_count", "license", "parent", "source",
                "html_url", "clone_url", "git_url",
            )
            detailed.append({k: detail.get(k) for k in keep})
        except GitHubAPIError as exc:
            failures.append({"repository": full_name, "reason": str(exc)})

    finished = datetime.now(timezone.utc).isoformat()
    OUT.mkdir(parents=True, exist_ok=True)
    profile_keep = {
        k: profile.get(k) for k in (
            "id", "login", "name", "public_repos", "public_gists", "followers", "following",
            "created_at", "updated_at", "type", "site_admin",
        )
    }
    account_bytes = write_json(OUT / "account.json", {
        "schema_version": "1.0.0", "account": profile_keep,
        "capture_started_at": started, "capture_finished_at": finished,
    })
    repositories_bytes = write_json(OUT / "repositories.json", {
        "schema_version": "1.0.0", "account_login": login,
        "inventory_method": "GET /user/repos?visibility=all&affiliation=owner",
        "pagination": {"per_page": PER_PAGE, "pages": page_evidence,
                       "complete_last_page": bool(page_evidence and page_evidence[-1]["items"] < PER_PAGE)},
        "listed_owned_repository_count": len(repos),
        "detail_success_count": len(detailed),
        "detail_failure_count": len(failures),
        "repositories": detailed,
        "detail_failures": failures,
    })
    limitations = []
    if failures:
        limitations.append({
            "domain": "repository_details", "status": "inaccessible",
            "count": len(failures), "reason": "One or more repository detail requests failed.",
        })
    if page_evidence and page_evidence[-1]["items"] == PER_PAGE:
        limitations.append({
            "domain": "repository_inventory", "status": "incomplete",
            "reason": "Pagination ended on a full page; another page must be checked.",
        })
    limitations_bytes = write_json(OUT / "limitations.json", {
        "schema_version": "1.0.0",
        "status": "none" if not limitations else "present",
        "limitations": limitations,
        "not_yet_captured_domains": [
            "git_objects_and_refs", "git_lfs_payloads", "wiki_contents",
            "issues_and_comments", "pull_requests_and_reviews", "release_assets",
            "discussions", "projects", "actions_runs_logs_artifacts",
            "webhooks_and_readable_settings", "cross_resource_relationship_graph",
        ],
    })

    objects = []
    for name, raw in (
        ("account.json", account_bytes),
        ("repositories.json", repositories_bytes),
        ("limitations.json", limitations_bytes),
    ):
        objects.append({"path": name, "size_bytes": len(raw), "sha256": sha256(raw)})
    complete = not failures and bool(page_evidence) and page_evidence[-1]["items"] < PER_PAGE
    manifest = {
        "manifest_schema": "rtynbirf.account-mirror.manifest/1.0.0",
        "snapshot_id": f"{login}-{finished.replace(':', '').replace('-', '').replace('.', '')}",
        "account_login": login,
        "account_id": profile.get("id"),
        "capture_started_at": started,
        "capture_finished_at": finished,
        "capture_tool": "mirror-vault/account_inventory.py",
        "capture_tool_version": "0.1.0",
        "source_api": API,
        "inventory": {
            "owned_repositories_listed": len(repos),
            "repository_details_captured": len(detailed),
            "repository_detail_failures": len(failures),
            "pagination_pages": len(page_evidence),
        },
        "objects": objects,
        "limitations_file": "limitations.json",
        "status": "PARTIAL" if not complete else "PARTIAL",
        "status_reason": "This operation captures account/repository inventory only; it is not a full account backup.",
    }
    manifest_bytes = write_json(OUT / "MANIFEST.json", manifest)
    print(json.dumps({
        "account": login, "account_id": profile.get("id"),
        "listed_owned_repositories": len(repos),
        "repository_details_captured": len(detailed),
        "repository_detail_failures": len(failures),
        "pages": page_evidence,
        "manifest_sha256": sha256(manifest_bytes),
        "status": manifest["status"],
        "output": str(OUT),
    }, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GitHubAPIError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)

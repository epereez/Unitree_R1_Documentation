"""Collector for github.com/unitreerobotics: R1 files in repositories, plus issues.

API budget (unauthenticated: 60 requests/hour):
  * 2 calls per repository (repo info + recursive file tree),
  * file contents come from raw.githubusercontent.com (not API-limited),
  * 1 search call per 100 issues + 1 call per issue that has comments.
Set GITHUB_TOKEN to raise the limit to 5000/hour.
"""
from __future__ import annotations

import posixpath
from typing import Callable, Dict, Iterable, List, Optional
from urllib.parse import quote, urlencode

from .. import config
from ..http import Fetcher, HTTPError, RateLimited
from ..relevance import is_r1_path, is_r1_text

Log = Callable[[str], None]
API = "https://api.github.com"
DOC_EXT = (".md", ".rst", ".txt")
SKIP_DIRS = ("third_party/", "thirdparty/", "3rdparty/", "node_modules/", ".github/", "vendor/")


def list_org_repos(fetcher: Fetcher, org: str = config.GITHUB_ORG) -> List[str]:
    names: List[str] = []
    for page in range(1, 11):
        batch = fetcher.get_json(f"{API}/orgs/{org}/repos?per_page=100&page={page}")
        if not batch:
            break
        names += [r["name"] for r in batch if not r.get("archived") and not r.get("fork")]
    return names


def is_text_file(path: str) -> bool:
    name = posixpath.basename(path)
    return name in config.TEXT_FILENAMES or path.lower().endswith(config.TEXT_EXTENSIONS)


def select_files(tree: Iterable[dict]) -> List[dict]:
    """Candidate files: R1 paths (any text type) and documentation files (checked later)."""
    out = []
    for t in tree:
        if t.get("type") != "blob":
            continue
        path = t["path"]
        low = path.lower()
        if any(low.startswith(d) or "/" + d in low for d in SKIP_DIRS):
            continue
        if not is_text_file(path) or t.get("size", 0) > config.MAX_FILE_BYTES:
            continue
        r1_path = is_r1_path(path)
        is_doc = low.endswith(DOC_EXT) or posixpath.basename(path).upper().startswith("README")
        if r1_path or is_doc:
            out.append({"path": path, "sha": t.get("sha"), "size": t.get("size", 0),
                        "r1_path": r1_path, "is_doc": is_doc})
    return out


def collect_repos(fetcher: Fetcher, existing: Iterable[dict] = (), *,
                  repos: Optional[Iterable[str]] = None, org: str = config.GITHUB_ORG,
                  log: Log = print) -> List[dict]:
    cache: Dict[str, dict] = {r["key"]: r for r in existing}
    repos = list(repos) if repos is not None else list(config.GITHUB_REPOS)
    repos = [r for r in repos if r not in config.EXCLUDED_REPOS]
    records: List[dict] = []
    fetched = reused = 0

    for repo in repos:
        try:
            info = fetcher.get_json(f"{API}/repos/{org}/{repo}")
            branch = info.get("default_branch") or "main"
            tree = fetcher.get_json(f"{API}/repos/{org}/{repo}/git/trees/{quote(branch)}?recursive=1")
        except RateLimited:
            log("  ! GitHub API rate limit reached; set GITHUB_TOKEN for more. Keeping cached files.")
            done = {r["repo"] for r in records}
            records.extend(r for r in cache.values() if r["repo"] not in done
                           and r["repo"] in repos)
            break
        except (HTTPError, OSError) as e:
            log(f"  ! {repo}: {e}")
            records.extend(r for r in cache.values() if r["repo"] == repo)
            continue

        files = select_files(tree.get("tree", []))
        kept = 0
        for f in files:
            key = f"{repo}/{f['path']}"
            old = cache.get(key)
            if old and old.get("sha") == f["sha"]:
                content = old["content"]
                reused += 1
            else:
                raw = (f"https://raw.githubusercontent.com/{org}/{repo}/"
                       f"{quote(branch)}/{quote(f['path'])}")
                try:
                    content = fetcher.get_text(raw)
                    fetched += 1
                except (HTTPError, OSError) as e:
                    log(f"  ! {key}: {e}")
                    continue
            if not f["r1_path"] and not is_r1_text(content):
                continue  # a doc file that never mentions the R1
            kept += 1
            records.append({
                "key": key,
                "repo": repo,
                "path": f["path"],
                "branch": branch,
                "sha": f["sha"],
                "kind": "doc" if f["is_doc"] else "code",
                "url": f"https://github.com/{org}/{repo}/blob/{quote(branch)}/{quote(f['path'])}",
                "content": content,
            })
        log(f"  {repo}: {kept} R1 files" + (" (tree truncated)" if tree.get("truncated") else ""))
    log(f"  github files: {fetched} fetched, {reused} unchanged")
    return records


def collect_issues(fetcher: Fetcher, existing: Iterable[dict] = (), *,
                   org: str = config.GITHUB_ORG, with_comments: bool = True,
                   log: Log = print) -> List[dict]:
    cache: Dict[str, dict] = {r["key"]: r for r in existing}
    records: List[dict] = []
    q = f"org:{org} R1 in:title,body"
    comments_ok = with_comments
    for page in range(1, 11):
        url = f"{API}/search/issues?" + urlencode({"q": q, "per_page": 100, "page": page})
        try:
            res = fetcher.get_json(url)
        except (RateLimited, HTTPError, OSError) as e:
            log(f"  ! issue search: {e}")
            if not records:
                return list(cache.values())
            break
        items = res.get("items") or []
        for it in items:
            title, body = it.get("title") or "", it.get("body") or ""
            if not is_r1_text(title + "\n" + body):
                continue  # e.g. only about the R1-7A arm
            repo = it["repository_url"].rsplit("/", 1)[-1]
            key = f"{repo}#{it['number']}"
            old = cache.get(key)
            comments: List[str] = []
            if old and old.get("updated") == it.get("updated_at"):
                comments = old.get("comments", [])
            elif comments_ok and it.get("comments"):
                try:
                    data = fetcher.get_json(it["comments_url"] + "?per_page=100")
                    comments = [c.get("body") or "" for c in data]
                except RateLimited:
                    log("  ! rate limit reached; remaining issues indexed without comments")
                    comments_ok = False
                    comments = old.get("comments", []) if old else []
                except (HTTPError, OSError):
                    comments = old.get("comments", []) if old else []
            records.append({
                "key": key,
                "repo": repo,
                "number": it["number"],
                "title": title,
                "state": it.get("state", ""),
                "is_pr": "pull_request" in it,
                "labels": [lb.get("name", "") for lb in it.get("labels", [])],
                "updated": it.get("updated_at", ""),
                "url": it.get("html_url", ""),
                "body": body,
                "comments": comments,
            })
        if len(items) < 100:
            break
    log(f"  issues: {len(records)} about the R1")
    return records

"""Collector for support.unitree.com (Unitree Document Center).

The site is a single-page app backed by two hosts:
  * robot-api.unitree.com/doc?space=..&locale=..   -> page tree (JSON)
  * doc-cdn.unitree.com/<group>/<id>/<locale>/...   -> page text (Markdown)

The page-tree API sits behind a firewall that refuses non-browser clients
(HTTP 567). The page text is served openly. So the page list comes from the
API when it answers, and otherwise from a bundled list (data/support_manifest.json).

Rules this collector keeps:
  * it identifies itself honestly (User-Agent "r1docs/…"),
  * it waits between requests and only re-downloads pages that changed,
  * if a server refuses access it stops at once and keeps what it already had.
"""
from __future__ import annotations

import json
import time
from importlib import resources
from typing import Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urlencode

from .. import config
from ..http import Fetcher, HTTPError, Refused
from ..relevance import is_r1_text

Log = Callable[[str], None]
CDN = "https://doc-cdn.unitree.com"


def tree_url(space: str, locale: str) -> str:
    return config.SUPPORT_API + "?" + urlencode({"space": space, "locale": locale})


def page_url(space: str, locale: str, path: str) -> str:
    return f"{config.SUPPORT_SITE}/{locale}/{quote(space)}/{quote(path)}"


def content_url(group: int, page_id: int, locale: str) -> str:
    return f"{CDN}/{group}/{page_id}/{locale}/{group}_{page_id}_{locale}"


# --------------------------------------------------------------------------
# Page lists
# --------------------------------------------------------------------------
def flatten(nodes: Iterable[dict], parents: Optional[List[str]] = None) -> List[dict]:
    parents = parents or []
    out: List[dict] = []
    for n in nodes:
        out.append({"node": n, "parents": list(parents)})
        out.extend(flatten(n.get("children") or [], parents + [n.get("name", "")]))
    return out


def fetch_tree(fetcher: Fetcher, space: str, locale: str) -> List[dict]:
    data = fetcher.get_json(tree_url(space, locale))
    if not isinstance(data, dict) or data.get("code") != 100 or not data.get("data"):
        raise ValueError(f"unexpected tree response for {space}/{locale}: {str(data)[:200]}")
    return flatten(data["data"].get("directory") or [])


_MANIFEST: Optional[dict] = None


def load_manifest() -> dict:
    global _MANIFEST
    if _MANIFEST is None:
        text = resources.files("r1docs").joinpath("data/support_manifest.json").read_text("utf-8")
        _MANIFEST = json.loads(text)
    return _MANIFEST


def manifest_tree(space: str, locale: str, manifest: Optional[dict] = None) -> List[dict]:
    """Same shape as fetch_tree(), built from the bundled page list."""
    manifest = manifest or load_manifest()
    entry = next((s for s in manifest["spaces"] if s["space"] == space), None)
    if entry is None:
        return []
    li = 0 if locale == "en" else 1
    pages = entry["pages"]
    out: List[dict] = []
    for pid, path, parent, name_en, name_zh, upd_en, upd_zh in pages:
        chain: List[str] = []
        p = parent
        while p >= 0:
            chain.insert(0, (pages[p][3], pages[p][4])[li] or pages[p][3])
            p = pages[p][2]
        out.append({"node": {"name": (name_en, name_zh)[li] or name_en, "path": path,
                             "updateTime": (upd_en, upd_zh)[li],
                             "url": content_url(entry["group"], pid, locale)},
                    "parents": chain})
    return out


# --------------------------------------------------------------------------
# Collection
# --------------------------------------------------------------------------
class _Stop(Exception):
    pass


def collect(fetcher: Fetcher, existing: Iterable[dict] = (), *,
            spaces_full: Iterable[str] = config.SUPPORT_SPACES_FULL,
            spaces_filtered: Iterable[str] = config.SUPPORT_SPACES_FILTERED,
            locales: Iterable[str] = config.LOCALES,
            manifest: Optional[dict] = None,
            log: Log = print) -> List[dict]:
    """Return one record per (space, page, locale). Unchanged pages are reused."""
    cache: Dict[str, dict] = {r["key"]: r for r in existing}
    records: Dict[str, dict] = {}
    stats = {"fetched": 0, "unchanged": 0, "skipped": 0}
    api_ok = True
    locales = list(locales)
    jobs = [(s, False) for s in spaces_full] + [(s, True) for s in spaces_filtered]

    def page_list(space: str, locale: str) -> Tuple[List[dict], str]:
        nonlocal api_ok
        if api_ok:
            try:
                return fetch_tree(fetcher, space, locale), "api"
            except Refused as e:
                api_ok = False
                gen = (manifest or load_manifest()).get("generated", "?")
                log(f"  Unitree's page-list API refused automated access (HTTP {e.status}); "
                    f"using the bundled page list from {gen}. Pages added after that are missing "
                    "until the list is refreshed (see CONTRIBUTING.md).")
            except (HTTPError, ValueError, OSError) as e:
                log(f"  ! page list for {space} [{locale}]: {e}; using the bundled list")
        return manifest_tree(space, locale, manifest), "manifest"

    def fetch_page(item: dict, space: str, locale: str, filtered: bool, source: str) -> None:
        node, parents = item["node"], item["parents"]
        path = node.get("path") or node.get("name") or ""
        key = f"{space}/{path}/{locale}"
        updated = node.get("updateTime") or ""
        url = node.get("url") or ""
        old = cache.get(key)
        if old and old.get("excluded") and not filtered:
            # Skipped earlier as "not about the R1", but this space is now always
            # included: the cached copy has no text, so download it afresh.
            old = None
        same_listing = bool(old) and old.get("updated") == updated and old.get("content_url") == url

        if same_listing and old.get("excluded"):
            stats["skipped"] += 1
            records[key] = old
            return
        content, etag, lm = (old or {}).get("content", ""), (old or {}).get("etag", ""), (old or {}).get("last_modified", "")
        fetched_at = (old or {}).get("fetched_at")
        if same_listing and source == "api":
            stats["unchanged"] += 1      # the API's updateTime is trustworthy
        elif url:
            try:
                r = fetcher.get(url, etag=etag if old else "", last_modified=lm if old else "")
            except Refused as e:
                raise _Stop(f"  ! doc-cdn.unitree.com refused access (HTTP {e.status}). "
                            "Stopping here and keeping what was downloaded before.") from None
            except (HTTPError, OSError) as e:
                log(f"  ! {key}: {e}")
                r = None
            if r is not None and r.status == 304:
                stats["unchanged"] += 1
            elif r is not None:
                content, etag, lm = r.text, r.etag, r.last_modified
                fetched_at = int(time.time())
                stats["fetched"] += 1

        excluded = filtered and not (is_r1_text(content) or is_r1_text(node.get("name", "")))
        if excluded:
            stats["skipped"] += 1
        records[key] = {
            "key": key, "space": space, "locale": locale, "path": path,
            "name": node.get("name", path), "breadcrumb": parents, "updated": updated,
            "content_url": url, "url": page_url(space, locale, path),
            "content": "" if excluded else content, "excluded": excluded,
            "etag": etag, "last_modified": lm, "fetched_at": fetched_at, "list_source": source,
        }

    try:
        for space, filtered in jobs:
            listed: Dict[str, List[dict]] = {}
            for locale in locales:
                items, source = page_list(space, locale)
                listed[locale] = items
                if locale == "en" or "en" not in locales:
                    todo = items
                else:
                    # Chinese copies are only needed when they are newer than the
                    # English page, or when there is no English text at all.
                    en = {i["node"].get("path"): i["node"] for i in listed.get("en", [])}
                    todo = []
                    for it in items:
                        p = it["node"].get("path")
                        en_node = en.get(p)
                        en_rec = records.get(f"{space}/{p}/en")
                        newer = en_node is not None and \
                            (it["node"].get("updateTime") or "")[:10] > (en_node.get("updateTime") or "")[:10]
                        if en_node is None or newer or not (en_rec and en_rec.get("content", "").strip()):
                            todo.append(it)
                log(f"  {space} [{locale}]: {len(todo)} pages ({source})")
                for it in todo:
                    fetch_page(it, space, locale, filtered, source)
    except _Stop as stop:
        log(str(stop))
        for k, v in cache.items():
            records.setdefault(k, v)

    log(f"  support: {stats['fetched']} downloaded, {stats['unchanged']} unchanged, "
        f"{stats['skipped']} not about the R1")
    return list(records.values())

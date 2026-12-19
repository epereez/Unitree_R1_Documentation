"""Collector for support.unitree.com (Unitree Document Center).

The site is a single-page app. Its data comes from two endpoints:
  * {SUPPORT_API}?space=<space>&locale=<en|zh>  -> page tree (JSON)
  * each tree node's `url`                       -> page body (Markdown)
"""
from __future__ import annotations

import time
from typing import Callable, Dict, Iterable, List, Optional
from urllib.parse import quote, urlencode

from .. import config
from ..http import Fetcher, HTTPError
from ..relevance import is_r1_text

Log = Callable[[str], None]


def tree_url(space: str, locale: str) -> str:
    return config.SUPPORT_API + "?" + urlencode({"space": space, "locale": locale})


def page_url(space: str, locale: str, path: str) -> str:
    return f"{config.SUPPORT_SITE}/{locale}/{quote(space)}/{quote(path)}"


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


def collect(fetcher: Fetcher, existing: Iterable[dict] = (), *,
            spaces_full: Iterable[str] = config.SUPPORT_SPACES_FULL,
            spaces_filtered: Iterable[str] = config.SUPPORT_SPACES_FILTERED,
            locales: Iterable[str] = config.LOCALES,
            log: Log = print) -> List[dict]:
    """Return one record per (space, page, locale). Unchanged pages are reused."""
    cache: Dict[str, dict] = {r["key"]: r for r in existing}
    records: List[dict] = []
    jobs = [(s, False) for s in spaces_full] + [(s, True) for s in spaces_filtered]
    fetched = reused = skipped = 0

    for space, filtered in jobs:
        for locale in locales:
            try:
                pages = fetch_tree(fetcher, space, locale)
            except (HTTPError, ValueError, OSError) as e:
                log(f"  ! {space} [{locale}]: {e}")
                # keep whatever we had before for this space/locale
                records.extend(r for r in cache.values()
                               if r["space"] == space and r["locale"] == locale)
                continue
            log(f"  {space} [{locale}]: {len(pages)} pages")
            for item in pages:
                node, parents = item["node"], item["parents"]
                path = node.get("path") or node.get("name") or ""
                key = f"{space}/{path}/{locale}"
                updated = node.get("updateTime") or ""
                old = cache.get(key)
                fetched_at = old.get("fetched_at") if old else None
                unchanged = bool(old) and old.get("updated") == updated \
                    and old.get("content_url") == node.get("url")
                if unchanged and old.get("excluded"):
                    skipped += 1
                    records.append(old)  # remember it so it isn't downloaded again
                    continue
                if unchanged:
                    content = old.get("content", "")
                    reused += 1
                else:
                    content = ""
                    if node.get("url"):
                        try:
                            content = fetcher.get_text(node["url"])
                            fetched_at = int(time.time())
                            fetched += 1
                        except (HTTPError, OSError) as e:
                            log(f"  ! {key}: {e}")
                            if old:
                                content = old.get("content", "")
                excluded = filtered and not (is_r1_text(content) or is_r1_text(node.get("name", "")))
                if excluded:
                    skipped += 1
                    content = ""  # not about the R1: keep only the marker
                records.append({
                    "excluded": excluded,
                    "key": key,
                    "space": space,
                    "locale": locale,
                    "path": path,
                    "name": node.get("name", path),
                    "breadcrumb": parents,
                    "updated": updated,
                    "content_url": node.get("url", ""),
                    "url": page_url(space, locale, path),
                    "content": content,
                    "fetched_at": fetched_at,
                })
    log(f"  support: {fetched} fetched, {reused} unchanged, {skipped} not about R1")
    return records

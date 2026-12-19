"""Raw records from every collector -> one list of uniform chunks.

Chunk schema (all sources):
    id, doc_id, source ("support" | "github" | "issue"), url, title, heading,
    section_path [..], text, lang ("en" | "zh"), updated
  plus source-specific keys: space/locale (support), repo/path/kind (github),
  repo/number/state (issue). Translated chunks also keep text_orig.
"""
from __future__ import annotations

from typing import Dict, Iterable, List

from .textproc import chunk_code, chunk_markdown, clean_markdown

MARKDOWN_EXT = (".md", ".rst", ".txt")


def support_chunks(records: Iterable[dict]) -> List[dict]:
    records = [r for r in records if not r.get("excluded")]
    by_page: Dict[tuple, Dict[str, dict]] = {}
    for r in records:
        by_page.setdefault((r["space"], r["path"]), {})[r["locale"]] = r

    chunks: List[dict] = []
    for (space, path), versions in sorted(by_page.items()):
        en, zh = versions.get("en"), versions.get("zh")
        use: List[dict] = []
        en_text = clean_markdown(en["content"]) if en else ""
        if en and en_text:
            use.append(en)
        # Index the Chinese page too when English is missing, or when the
        # Chinese page was updated later (it may contain newer information).
        if zh and zh.get("content"):
            newer = en is not None and (zh.get("updated") or "")[:10] > (en.get("updated") or "")[:10]
            if not en_text or newer:
                use.append(zh)
        for r in use:
            text = en_text if r is en else clean_markdown(r["content"])
            if not text:
                continue
            base = {
                "source": "support",
                "url": r["url"],
                "space": space,
                "locale": r["locale"],
                "updated": r.get("updated", ""),
            }
            if r is zh and en_text:
                base["newer_than_en"] = True
            title = r.get("name") or path
            crumbs = [b for b in r.get("breadcrumb", []) if b]
            for c in chunk_markdown(text, doc_id=f"support:{r['key']}", title=title, base=base):
                c["section_path"] = crumbs + c["section_path"]
                chunks.append(c)
    return chunks


def github_chunks(records: Iterable[dict]) -> List[dict]:
    chunks: List[dict] = []
    for r in records:
        content = r.get("content") or ""
        if not content.strip():
            continue
        title = f"{r['repo']}/{r['path']}"
        base = {"source": "github", "url": r["url"], "repo": r["repo"], "path": r["path"],
                "kind": r.get("kind", "code"), "updated": r.get("sha", "")[:12]}
        doc_id = f"github:{r['key']}"
        if r["path"].lower().endswith(MARKDOWN_EXT) or r.get("kind") == "doc":
            chunks += chunk_markdown(clean_markdown(content), doc_id=doc_id, title=title, base=base)
        else:
            for c in chunk_code(content, doc_id=doc_id, title=title, base=base):
                c["url"] = f"{r['url']}#L{c['line_start']}"
                chunks.append(c)
    return chunks


def issue_chunks(records: Iterable[dict]) -> List[dict]:
    chunks: List[dict] = []
    for r in records:
        parts = [r.get("body") or ""]
        for i, cm in enumerate(r.get("comments") or [], 1):
            parts.append(f"## Comment {i}\n\n{cm}")
        text = clean_markdown("\n\n".join(parts))
        if not text:
            continue
        kind = "pull request" if r.get("is_pr") else "issue"
        title = f"{r['repo']}#{r['number']}: {r['title']}"
        base = {"source": "issue", "url": r["url"], "repo": r["repo"], "number": r["number"],
                "state": r.get("state", ""), "kind": kind, "updated": r.get("updated", "")[:10]}
        chunks += chunk_markdown(text, doc_id=f"issue:{r['key']}", title=title, base=base)
    return chunks


def build_chunks(support: Iterable[dict] = (), github: Iterable[dict] = (),
                 issues: Iterable[dict] = ()) -> List[dict]:
    chunks = support_chunks(support) + github_chunks(github) + issue_chunks(issues)
    seen = set()
    unique = []
    for c in chunks:
        if c["id"] not in seen:
            seen.add(c["id"])
            unique.append(c)
    return unique

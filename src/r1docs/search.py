"""High-level search API used by the CLI and the web server."""
from __future__ import annotations

import gzip
import json
import os
import time
from collections import Counter
from pathlib import Path
from typing import Iterable, List, Optional

from .config import Paths
from .index import BM25Index, kind_of, snippet
from .store import read_jsonl


class NoIndex(Exception):
    pass


class Searcher:
    def __init__(self, chunks: List[dict], index: Optional[BM25Index] = None):
        t = time.perf_counter()
        self.index = index or BM25Index(chunks)
        self.build_seconds = time.perf_counter() - t

    def save(self, paths: Paths) -> None:
        """Store the computed index so later searches start instantly."""
        tmp = Path(str(paths.index) + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(self.index.to_dict(), f, separators=(",", ":"))
        os.replace(tmp, paths.index)

    @classmethod
    def load(cls, paths: Paths) -> "Searcher":
        if not Path(paths.chunks).exists():
            raise NoIndex(
                f"No index found at {paths.chunks}.\n"
                "Run `r1docs update` to build one, or `r1docs download` for a prebuilt one."
            )
        chunks = read_jsonl(paths.chunks)
        if Path(paths.index).exists():
            try:
                with gzip.open(paths.index, "rt", encoding="utf-8") as f:
                    return cls(chunks, BM25Index.from_dict(chunks, json.load(f)))
            except (ValueError, OSError, KeyError):
                pass  # stale or corrupt: rebuild below
        searcher = cls(chunks)
        try:
            searcher.save(paths)
        except OSError:
            pass
        return searcher

    def search(self, query: str, k: int = 10, sources: Optional[Iterable[str]] = None) -> List[dict]:
        out = []
        for h in self.index.search(query, k=k, sources=sources):
            c = h.chunk
            out.append({
                "score": round(h.score, 3),
                "source": kind_of(c),
                "title": c.get("title", ""),
                "section": " > ".join(c.get("section_path", [])),
                "url": c.get("url", ""),
                "snippet": snippet(c.get("text", ""), h.terms),
                "lang": c.get("locale") or c.get("lang", "en"),
                "translated": bool(c.get("translated")),
                "newer_than_en": bool(c.get("newer_than_en")),
                "updated": c.get("updated", ""),
                "terms": h.terms,
            })
        return out

    def stats(self) -> dict:
        kinds = Counter(kind_of(c) for c in self.index.chunks)
        docs = len({c.get("doc_id") for c in self.index.chunks})
        return {"chunks": len(self.index), "documents": docs, "by_source": dict(kinds),
                "terms": len(self.index.postings)}

"""High-level search API used by the CLI and the web server."""
from __future__ import annotations

import gzip
import json
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .config import Paths
from .index import BM25Index, kind_of, snippet
from .store import read_jsonl
from .tokenize import tokenize

MODES = ("auto", "keyword", "hybrid")
# Meaning-only matches must be about as similar as the best one; otherwise an
# embedding model always "finds" something, even for unrelated queries.
SEM_MARGIN = 0.12


def _before_title(c: dict) -> List[str]:
    sp = c.get("section_path") or []
    title = c.get("title", "")
    return sp[:sp.index(title)] if title in sp else []


class NoIndex(Exception):
    pass


class Searcher:
    def __init__(self, chunks: List[dict], index: Optional[BM25Index] = None, semantic=None):
        t = time.perf_counter()
        self.index = index or BM25Index(chunks)
        self.build_seconds = time.perf_counter() - t
        self.chunks = self.index.chunks
        self.semantic = semantic
        self.doc_chunks: Dict[str, List[int]] = defaultdict(list)
        for i, c in enumerate(self.chunks):
            self.doc_chunks[c.get("doc_id", str(i))].append(i)
        self._allowed_cache: Dict[tuple, List[int]] = {}

    # ------------------------------------------------------------------ storage
    def save(self, paths: Paths) -> None:
        """Store the computed index so later searches start instantly."""
        tmp = Path(str(paths.index) + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(self.index.to_dict(), f, separators=(",", ":"))
        os.replace(tmp, paths.index)

    @classmethod
    def load(cls, paths: Paths, semantic: bool = True, log=lambda *_: None) -> "Searcher":
        if not Path(paths.chunks).exists():
            raise NoIndex(
                f"No index found at {paths.chunks}.\n"
                "Run `r1docs update` to build one, or `r1docs download` for a prebuilt one."
            )
        chunks = read_jsonl(paths.chunks)
        index = None
        if Path(paths.index).exists():
            try:
                with gzip.open(paths.index, "rt", encoding="utf-8") as f:
                    index = BM25Index.from_dict(chunks, json.load(f))
            except (ValueError, OSError, KeyError):
                index = None  # stale or corrupt: rebuild below
        sem = None
        if semantic:
            try:
                from .semantic import SemanticIndex, Unavailable

                try:
                    sem = SemanticIndex.load(paths.root, chunks)
                except Unavailable:
                    sem = None
                    if SemanticIndex.files(paths.root)[0].exists():
                        log('Semantic index found, but its packages are missing: '
                            'pip install "unitree-r1-docs[semantic]"')
            except Exception as e:  # never let the optional part break search
                log(f"Semantic search disabled: {e}")
                sem = None
        searcher = cls(chunks, index, sem)
        if index is None:
            try:
                searcher.save(paths)
            except OSError:
                pass
        return searcher

    # ------------------------------------------------------------------ search
    def _allowed(self, sources: Optional[Iterable[str]]) -> Optional[List[int]]:
        if not sources:
            return None
        key = tuple(sorted(sources))
        if key not in self._allowed_cache:
            s = set(key)
            self._allowed_cache[key] = [i for i in range(len(self.chunks)) if self.index.allowed(i, s)]
        return self._allowed_cache[key]

    def search(self, query: str, k: int = 10, sources: Optional[Iterable[str]] = None,
               mode: str = "auto", per_doc: int = 2) -> List[dict]:
        sources = list(sources) if sources else None
        ranked, matched = self.index.rank(query, sources=sources)
        use_sem = self.semantic is not None and mode in ("auto", "hybrid") and query.strip()

        how: Dict[int, str] = {}
        if use_sem:
            from .semantic import rrf

            kw = [i for _, i in ranked[:100]]
            try:
                sem_hits = self.semantic.search(query, k=100, allowed=self._allowed(sources))
            except Exception as e:  # model can't load (offline, blocked, broken install)
                print(f"r1docs: semantic search unavailable ({e}); using keyword search.",
                      file=sys.stderr)
                self.semantic = None
                return self.search(query, k=k, sources=sources, mode="keyword", per_doc=per_doc)
            best = sem_hits[0][0] if sem_hits else 0.0
            sem = [i for sim, i in sem_hits if sim >= best - SEM_MARGIN]
            fused = rrf([kw, sem])
            order = sorted(fused, key=lambda i: -fused[i])
            scores = fused
            kw_set, sem_set = set(kw[:30]), set(sem[:30])
            for i in order:
                how[i] = "both" if (i in kw_set and i in sem_set) else ("keyword" if i in kw_set else "meaning")
        else:
            order = [i for _, i in ranked]
            scores = {i: s for s, i in ranked}

        q_terms = [t for t in tokenize(query) if len(t) > 1]
        out: List[dict] = []
        per: Counter = Counter()
        for i in order:
            c = self.chunks[i]
            doc = c.get("doc_id", i)
            if per[doc] >= per_doc:
                continue
            per[doc] += 1
            terms = sorted(matched.get(i) or {t for t in q_terms if t in c.get("text", "").lower()})
            out.append(self._result(c, scores[i], terms, how.get(i, "keyword")))
            if len(out) >= k:
                break
        return out

    def _result(self, c: dict, score: float, terms: List[str], how: str) -> dict:
        return {
            "id": c.get("id"),
            "doc_id": c.get("doc_id"),
            "score": round(score, 4),
            "source": kind_of(c),
            "title": c.get("title", ""),
            "section": " > ".join(c.get("section_path", [])),
            "url": c.get("url", ""),
            "snippet": snippet(c.get("text", ""), terms),
            "text": c.get("text", ""),
            "text_orig": c.get("text_orig", ""),
            "lang": c.get("locale") or c.get("lang", "en"),
            "translated": bool(c.get("translated")),
            "newer_than_en": bool(c.get("newer_than_en")),
            "updated": c.get("updated", ""),
            "terms": terms,
            "match": how,
        }

    # ---------------------------------------------------------------- documents
    def document(self, doc_id: str, query: str = "") -> Optional[dict]:
        """Every section of one document, in order, for the local viewer."""
        idxs = self.doc_chunks.get(doc_id)
        if not idxs:
            return None
        chunks = [self.chunks[i] for i in idxs]
        first = chunks[0]
        terms = [t for t in tokenize(query) if len(t) > 1]
        kind = kind_of(first)
        doc = {
            "doc_id": doc_id,
            "title": first.get("title", ""),
            "source": kind,
            "url": first.get("url", "").split("#L")[0],
            "updated": first.get("updated", ""),
            "lang": first.get("locale") or first.get("lang", "en"),
            "translated": any(c.get("translated") for c in chunks),
            "breadcrumb": _before_title(first),
            "terms": terms,
        }
        if kind == "github-code":
            # Code windows overlap; stitch them back into one file.
            lines: Dict[int, str] = {}
            windows = []
            for c in chunks:
                start = c.get("line_start", 1)
                body = c.get("text", "").split("\n")
                for j, line in enumerate(body):
                    lines.setdefault(start + j, line)
                windows.append({"id": c["id"], "line_start": start, "line_end": start + len(body) - 1})
            last = max(lines) if lines else 0
            doc["code"] = "\n".join(lines.get(n, "") for n in range(1, last + 1))
            doc["windows"] = windows
            return doc
        title = first.get("title", "")
        sections = []
        for c in chunks:
            sp = c.get("section_path") or []
            path = sp[sp.index(title) + 1:] if title in sp else list(sp)
            text = c.get("text", "")
            sections.append({
                "id": c["id"],
                "path": path,
                "heading": c.get("heading", ""),
                "text": text,
                "text_orig": c.get("text_orig", ""),
                "matches": bool(terms) and any(t in text.lower() for t in terms),
            })
        doc["sections"] = sections
        return doc

    def stats(self) -> dict:
        kinds = Counter(kind_of(c) for c in self.chunks)
        out = {"chunks": len(self.index), "documents": len(self.doc_chunks),
               "by_source": dict(kinds), "terms": len(self.index.postings),
               "semantic": self.semantic.model if self.semantic is not None else None}
        return out

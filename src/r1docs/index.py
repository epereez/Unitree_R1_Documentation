"""BM25F ranking (BM25 over weighted fields) in pure Python.

BM25 is TF-IDF with two fixes: repeated words saturate (k1) and long chunks
are not favoured just for being long (b). The "F" means a word in a heading
counts for more than the same word in the body.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .synonyms import expand
from .tokenize import tokenize

FIELD_WEIGHTS = {"title": 3.0, "body": 1.0}
FIELD_B = {"title": 0.5, "body": 0.75}
K1 = 1.2

# Mild prior so code windows don't drown out explanations.
SOURCE_PRIOR = {"support": 1.0, "github-doc": 0.95, "issue": 0.9, "github-code": 0.8}


def title_text(c: dict) -> str:
    parts = list(c.get("section_path") or [])
    if c.get("repo"):
        parts.append(c["repo"])
    if c.get("path"):
        parts.append(c["path"])
    return " \n ".join(parts)


def kind_of(c: dict) -> str:
    src = c.get("source", "")
    if src == "github":
        return "github-code" if c.get("kind") == "code" else "github-doc"
    return src


@dataclass
class Hit:
    score: float
    chunk: dict
    terms: List[str]
    index: int = -1


INDEX_FORMAT = 1


class BM25Index:
    def to_dict(self) -> dict:
        return {"format": INDEX_FORMAT, "n": self.n,
                "postings": {t: [x for pair in p for x in (pair[0], round(pair[1], 4))]
                             for t, p in self.postings.items()}}

    @classmethod
    def from_dict(cls, chunks: Sequence[dict], data: dict) -> "BM25Index":
        if data.get("format") != INDEX_FORMAT or data.get("n") != len(chunks):
            raise ValueError("index does not match chunks")
        self = cls.__new__(cls)
        self.chunks = list(chunks)
        self.n = len(self.chunks)
        self.postings = {t: list(zip(flat[0::2], flat[1::2])) for t, flat in data["postings"].items()}
        self._finish()
        return self

    def _finish(self) -> None:
        n = self.n
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5))
                    for t, p in self.postings.items()}
        # used for the exact-phrase bonus: headings count, so short pages whose
        # title is the phrase (e.g. video tutorials) aren't outranked by long text
        self._lower_text = [(title_text(c) + " \n " + c.get("text", "")).lower() for c in self.chunks]

    def __init__(self, chunks: Sequence[dict]):
        self.chunks = list(chunks)
        n = len(self.chunks)
        field_tokens: List[Dict[str, List[str]]] = []
        totals = Counter()
        for c in self.chunks:
            ft = {"title": tokenize(title_text(c)), "body": tokenize(c.get("text", ""))}
            field_tokens.append(ft)
            for f, toks in ft.items():
                totals[f] += len(toks)
        avg = {f: (totals[f] / n if n else 1.0) or 1.0 for f in FIELD_WEIGHTS}

        postings: Dict[str, List[Tuple[int, float]]] = defaultdict(list)
        for i, ft in enumerate(field_tokens):
            counts = {f: Counter(toks) for f, toks in ft.items()}
            norms = {f: 1 - FIELD_B[f] + FIELD_B[f] * len(ft[f]) / avg[f] for f in ft}
            terms = set(counts["title"]) | set(counts["body"])
            for t in terms:
                w = sum(FIELD_WEIGHTS[f] * counts[f][t] / norms[f] for f in counts)
                postings[t].append((i, w))
        self.postings = dict(postings)
        self.n = n
        self._finish()

    def __len__(self) -> int:
        return self.n

    def allowed(self, i: int, sources: Optional[set]) -> bool:
        if not sources:
            return True
        c = self.chunks[i]
        return kind_of(c) in sources or c.get("source") in sources

    def rank(self, query: str, *, sources: Optional[Iterable[str]] = None,
             synonyms: bool = True) -> Tuple[List[Tuple[float, int]], Dict[int, set]]:
        """All matching chunks as (score, chunk index), best first, plus matched terms."""
        q_tokens = tokenize(query)
        if not q_tokens:
            return [], {}
        weights = expand(q_tokens) if synonyms else {t: 1.0 for t in q_tokens}
        allowed = set(sources) if sources else None

        scores: Dict[int, float] = defaultdict(float)
        matched: Dict[int, set] = defaultdict(set)
        for t, qw in weights.items():
            plist = self.postings.get(t)
            if not plist:
                continue
            idf = self.idf[t]
            for i, tf in plist:
                scores[i] += qw * idf * tf * (K1 + 1) / (tf + K1)
                if qw >= 1.0:
                    matched[i].add(t)

        phrase = query.strip().lower()
        typed = {t for t, w in weights.items() if w >= 1.0}
        ranked: List[Tuple[float, int]] = []
        for i, s in scores.items():
            if not self.allowed(i, allowed):
                continue
            c = self.chunks[i]
            s *= SOURCE_PRIOR.get(kind_of(c), 1.0)
            # reward chunks that contain more of the typed words
            if typed:
                s *= 0.5 + 0.5 * len(matched[i]) / len(typed)
            if len(phrase) > 3 and " " in phrase and phrase in self._lower_text[i]:
                s *= 1.3
            if c.get("stale_translation"):
                s *= 0.9
            ranked.append((s, i))
        ranked.sort(reverse=True)
        return ranked, matched

    def search(self, query: str, k: int = 10, *, sources: Optional[Iterable[str]] = None,
               per_doc: int = 2, synonyms: bool = True) -> List[Hit]:
        ranked, matched = self.rank(query, sources=sources, synonyms=synonyms)
        hits: List[Hit] = []
        per: Counter = Counter()
        for s, i in ranked:
            doc = self.chunks[i].get("doc_id", i)
            if per[doc] >= per_doc:
                continue
            per[doc] += 1
            hits.append(Hit(s, self.chunks[i], sorted(matched[i]), i))
            if len(hits) >= k:
                break
        return hits


_SENT = re.compile(r"\n+|(?<=[.!?。！？])\s+")


def snippet(text: str, terms: Sequence[str], width: int = 320) -> str:
    """The window of `text` that contains the most query terms."""
    text = text.strip()
    if len(text) <= width:
        return text
    low = text.lower()
    keys = [t for t in terms if len(t) > 1]
    if not keys:
        return text[:width].rstrip() + "…"
    best, best_pos = -1, 0
    step = max(20, width // 6)
    for pos in range(0, max(1, len(text) - width // 2), step):
        win = low[pos:pos + width]
        sc = sum(win.count(k) for k in keys) + 2 * sum(1 for k in keys if k in win)
        if sc > best:
            best, best_pos = sc, pos
    start = best_pos
    nl = text.rfind("\n", max(0, start - 60), start)
    if nl != -1:
        start = nl + 1
    out = text[start:start + width].strip()
    return ("…" if start > 0 else "") + out + ("…" if start + width < len(text) else "")

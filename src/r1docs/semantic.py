"""Optional semantic search: dense embeddings fused with BM25.

Keyword search can't connect "restore the jetson" with "Docking Station System
Recovery": they share no words. An embedding model maps both to nearby vectors.
Results from both rankers are merged with reciprocal rank fusion (RRF), so exact
matches (error codes, IPs, function names) keep winning where BM25 is best.

Install:  pip install "unitree-r1-docs[semantic]"   (fastembed: ONNX, no PyTorch)
Build:    r1docs build --semantic
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
# Use this one if you don't translate Chinese pages:
MULTILINGUAL_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
RRF_K = 60


class Unavailable(Exception):
    pass


def _np():
    try:
        import numpy as np  # type: ignore

        return np
    except ImportError as e:
        raise Unavailable('Semantic search needs: pip install "unitree-r1-docs[semantic]"') from e


def passage_text(c: dict) -> str:
    head = " > ".join(c.get("section_path") or [])
    return (head + "\n" + c.get("text", ""))[:2000]


def text_key(c: dict) -> str:
    return hashlib.sha1(passage_text(c).encode("utf-8")).hexdigest()[:16]


class Embedder:
    """What the index needs from a model. Tests pass a fake one."""

    name: str

    def passages(self, texts: Sequence[str]):  # -> np.ndarray [n, d]
        raise NotImplementedError

    def query(self, text: str):  # -> np.ndarray [d]
        raise NotImplementedError


class FastEmbedder(Embedder):
    def __init__(self, model_name: str = DEFAULT_MODEL):
        try:
            from fastembed import TextEmbedding  # type: ignore
        except ImportError as e:
            raise Unavailable('Semantic search needs: pip install "unitree-r1-docs[semantic]"') from e
        self.name = model_name
        self.model = TextEmbedding(model_name=model_name)

    def passages(self, texts):
        np = _np()
        return np.array(list(self.model.passage_embed(list(texts), batch_size=32)), dtype="float32")

    def query(self, text):
        np = _np()
        return np.array(next(iter(self.model.query_embed(text))), dtype="float32")


def _normalize(m):
    np = _np()
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.maximum(norms, 1e-12)


class SemanticIndex:
    def __init__(self, vectors, model: str, embedder: Optional[Embedder] = None):
        self.vectors = _normalize(vectors.astype("float32"))
        self.model = model
        self._embedder = embedder

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = FastEmbedder(self.model)
        return self._embedder

    def search(self, query: str, k: int = 60, allowed: Optional[Iterable[int]] = None
               ) -> List[Tuple[float, int]]:
        np = _np()
        q = _normalize(self.embedder.query(query)[None, :])[0]
        sims = self.vectors @ q
        if allowed is not None:
            mask = np.full(sims.shape, -np.inf, dtype="float32")
            idx = np.fromiter(allowed, dtype=np.int64)
            if idx.size:
                mask[idx] = 0.0
            sims = sims + mask
        k = min(k, len(sims))
        if k <= 0:
            return []
        top = np.argpartition(-sims, k - 1)[:k]
        top = top[np.argsort(-sims[top])]
        return [(float(sims[i]), int(i)) for i in top if np.isfinite(sims[i])]

    # ------------------------------------------------------------------ storage
    @staticmethod
    def files(root: Path) -> Tuple[Path, Path]:
        return Path(root) / "embeddings.npy", Path(root) / "embeddings.json"

    @classmethod
    def load(cls, root: Path, chunks: Sequence[dict],
             embedder: Optional[Embedder] = None) -> Optional["SemanticIndex"]:
        """The saved index, if it exists and matches the chunks; otherwise None."""
        vec_path, meta_path = cls.files(root)
        if not vec_path.exists() or not meta_path.exists():
            return None
        np = _np()
        meta = json.loads(meta_path.read_text("utf-8"))
        if meta.get("keys") != [text_key(c) for c in chunks]:
            return None  # chunks changed since; run `r1docs build --semantic`
        return cls(np.load(vec_path), meta["model"], embedder)


def build(chunks: Sequence[dict], root: Path, embedder: Embedder,
          log: Callable[[str], None] = print) -> SemanticIndex:
    """Embed every chunk, reusing vectors of unchanged text from the last build."""
    np = _np()
    vec_path, meta_path = SemanticIndex.files(root)
    keys = [text_key(c) for c in chunks]
    old: Dict[str, object] = {}
    if vec_path.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text("utf-8"))
        if meta.get("model") == embedder.name:
            vecs = np.load(vec_path)
            old = {k: vecs[i] for i, k in enumerate(meta.get("keys", [])) if i < len(vecs)}

    todo = [i for i, k in enumerate(keys) if k not in old]
    log(f"  embedding {len(todo)} new sections with {embedder.name} "
        f"({len(chunks) - len(todo)} reused)")
    fresh: Dict[int, object] = {}
    batch = 256
    for b in range(0, len(todo), batch):
        ids = todo[b:b + batch]
        vecs = embedder.passages([passage_text(chunks[i]) for i in ids])
        for i, v in zip(ids, vecs):
            fresh[i] = v
        if len(todo) > batch:
            log(f"    {min(b + batch, len(todo))}/{len(todo)}")

    if chunks:
        dim = len(next(iter(fresh.values()))) if fresh else len(next(iter(old.values())))
    else:
        dim = 1
    matrix = np.zeros((len(chunks), dim), dtype="float32")
    for i, k in enumerate(keys):
        matrix[i] = fresh[i] if i in fresh else old[k]

    Path(root).mkdir(parents=True, exist_ok=True)
    tmp = vec_path.with_name("embeddings.tmp.npy")
    np.save(tmp, matrix.astype("float16"))
    os.replace(tmp, vec_path)
    meta_path.write_text(json.dumps({"model": embedder.name, "keys": keys}), "utf-8")
    return SemanticIndex(matrix, embedder.name, embedder)


def rrf(rankings: Iterable[Sequence[int]], k: int = RRF_K) -> Dict[int, float]:
    """Reciprocal rank fusion: score(d) = sum over rankers of 1 / (k + rank)."""
    out: Dict[int, float] = {}
    for ranking in rankings:
        for rank, i in enumerate(ranking):
            out[i] = out.get(i, 0.0) + 1.0 / (k + rank + 1)
    return out

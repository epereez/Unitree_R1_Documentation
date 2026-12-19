import json
import re
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from r1docs.normalize import build_chunks
from r1docs.search import Searcher
from r1docs.server import make_handler


@pytest.fixture
def searcher(raw):
    return Searcher(build_chunks(*raw))


# ---------------------------------------------------------------- document viewer
def test_document_has_every_section_in_order(searcher):
    hit = searcher.search("backup", k=1)[0]
    doc = searcher.document(hit["doc_id"], "backup")
    assert doc["title"] == "Backup and Recovery"
    assert doc["breadcrumb"] == ["EDU Expansion Module"]
    assert doc["url"].startswith("https://support.unitree.com/")
    ids = [s["id"] for s in doc["sections"]]
    assert hit["id"] in ids
    text = "\n".join(s["text"] for s in doc["sections"])
    # the complete page is there, not just a snippet
    assert "sudo dd if=/dev/sdc" in text and "bzip2 -dc nx.img.bz2" in text
    assert "4 to 5 hours is also normal" in text
    paths = [s["path"] for s in doc["sections"]]
    assert ["Docking Station System Backup and Recovery", "System Backup"] in paths
    assert any(s["matches"] for s in doc["sections"])


def test_results_carry_full_section_text(searcher):
    r = searcher.search("backup", k=3)
    assert all(len(x["text"]) >= len(x["snippet"].strip("…")) - 2 for x in r)
    assert r[0]["doc_id"] and r[0]["id"]


def test_code_document_is_stitched_back_together():
    lines = [f"line {i}" for i in range(1, 201)]
    raw_files = [{"key": "sdk/big.py", "repo": "sdk", "path": "example/r1/big.py", "branch": "main",
                  "sha": "x", "kind": "code", "url": "https://github.com/o/sdk/blob/main/example/r1/big.py",
                  "content": "\n".join(lines)}]
    s = Searcher(build_chunks([], raw_files, []))
    hit = s.search("line 150", k=1)[0]
    doc = s.document(hit["doc_id"], "line")
    assert doc["code"].split("\n") == lines
    assert doc["url"] == "https://github.com/o/sdk/blob/main/example/r1/big.py"
    w = next(w for w in doc["windows"] if w["id"] == hit["id"])
    assert w["line_start"] <= 150 <= w["line_end"]


def test_unknown_document(searcher):
    assert searcher.document("nope") is None


def test_doc_api(searcher):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(searcher))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        port = httpd.server_address[1]
        hit = searcher.search("backup", k=1)[0]
        q = urllib.parse.urlencode({"id": hit["doc_id"], "q": "backup"})
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/doc?{q}") as r:
            doc = json.loads(r.read())
        assert doc["title"] == "Backup and Recovery"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/doc?id=missing")
    finally:
        httpd.shutdown()


# ------------------------------------------------------------------ semantic search
np = pytest.importorskip("numpy")

from r1docs import semantic  # noqa: E402

CONCEPTS = [
    ("backup", "recovery", "restore", "image", "duplicate", "dd"),
    ("walk", "loco", "locomotion", "move", "velocity"),
    ("hand", "dex3", "finger", "gripper"),
    ("power", "battery", "startup", "boot"),
]


class FakeEmbedder(semantic.Embedder):
    """Bag-of-concepts vectors: words in the same group land on the same axis."""
    name = "fake-concepts"

    def __init__(self):
        self.calls = 0

    def _vec(self, text):
        words = re.findall(r"[a-z0-9]+", text.lower())
        v = np.array([sum(words.count(w) for w in g) for g in CONCEPTS] + [0.01], dtype="float32")
        return v

    def passages(self, texts):
        self.calls += len(texts)
        return np.stack([self._vec(t) for t in texts])

    def query(self, text):
        return self._vec(text)


def test_rrf_prefers_items_ranked_by_both():
    fused = semantic.rrf([[1, 2, 3], [3, 1, 4]])
    order = sorted(fused, key=lambda i: -fused[i])
    assert order[0] == 1 and order[1] == 3 and set(order) == {1, 2, 3, 4}


def test_meaning_finds_section_without_shared_words(raw, tmp_path):
    chunks = build_chunks(*raw)
    sem = semantic.build(chunks, tmp_path, FakeEmbedder(), log=lambda *_: None)
    s = Searcher(chunks, semantic=sem)
    # "duplicate" appears nowhere in the docs or the synonym list: keyword search can't find the backup page
    assert not any(r["title"] == "Backup and Recovery" for r in s.search("duplicate", k=5, mode="keyword"))
    res = s.search("duplicate", k=5, mode="hybrid")
    top = res[0]
    assert top["title"] == "Backup and Recovery" and top["match"] == "meaning"


def test_hybrid_keeps_exact_matches_on_top(raw, tmp_path):
    chunks = build_chunks(*raw)
    s = Searcher(chunks, semantic=semantic.build(chunks, tmp_path, FakeEmbedder(), log=lambda *_: None))
    assert s.search("192.168.123.164", k=1, mode="hybrid")[0]["title"] == "About R1"


def test_hybrid_respects_source_filter(raw, tmp_path):
    chunks = build_chunks(*raw)
    s = Searcher(chunks, semantic=semantic.build(chunks, tmp_path, FakeEmbedder(), log=lambda *_: None))
    res = s.search("restore backup", k=10, sources=["issue"], mode="hybrid")
    assert res and all(r["source"] == "issue" for r in res)


def test_embeddings_are_reused_and_validated(raw, tmp_path):
    chunks = build_chunks(*raw)
    e1 = FakeEmbedder()
    semantic.build(chunks, tmp_path, e1, log=lambda *_: None)
    assert e1.calls == len(chunks)
    e2 = FakeEmbedder()
    semantic.build(chunks, tmp_path, e2, log=lambda *_: None)
    assert e2.calls == 0                                  # nothing changed, nothing embedded
    loaded = semantic.SemanticIndex.load(tmp_path, chunks, FakeEmbedder())
    assert loaded is not None and loaded.vectors.shape[0] == len(chunks)
    assert semantic.SemanticIndex.load(tmp_path, chunks[:-1]) is None   # stale -> ignored


def test_weak_meaning_matches_are_dropped(raw, tmp_path):
    chunks = build_chunks(*raw)
    s = Searcher(chunks, semantic=semantic.build(chunks, tmp_path, FakeEmbedder(), log=lambda *_: None))
    res = s.search("duplicate", k=10, mode="hybrid")
    assert res and all(r["title"] == "Backup and Recovery" for r in res)


def test_search_falls_back_to_keywords_when_model_cannot_load(raw, tmp_path):
    chunks = build_chunks(*raw)
    sem = semantic.build(chunks, tmp_path, FakeEmbedder(), log=lambda *_: None)

    class Offline(FakeEmbedder):
        def query(self, text):
            raise ValueError("Could not load model from any source")

    sem._embedder = Offline()
    s = Searcher(chunks, semantic=sem)
    res = s.search("backup", k=3)
    assert res and res[0]["title"] == "Backup and Recovery"
    assert s.semantic is None          # switched off for the rest of the session
    assert s.stats()["semantic"] is None

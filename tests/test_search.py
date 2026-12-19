import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from conftest import FakeFetcher
from test_github import repo_routes
from test_support import collect, routes

from r1docs import cli
from r1docs.collectors import github as gh
from r1docs.config import Paths
from r1docs.normalize import build_chunks
from r1docs.search import Searcher
from r1docs.server import make_handler
from r1docs.store import write_jsonl
from r1docs.translate import TranslationCache, translate_chunks


@pytest.fixture(scope="module")
def raw():
    sup = collect(FakeFetcher(routes()))
    repos = gh.collect_repos(FakeFetcher(repo_routes()), repos=["unitree_sdk2_python"], log=lambda *_: None)
    issues = [{"key": "unitree_sdk2_python#194", "repo": "unitree_sdk2_python", "number": 194,
               "title": "[R1] wave hand not working", "state": "open", "is_pr": False, "labels": [],
               "updated": "2026-12-01", "url": "https://github.com/x/194",
               "body": "Basic locomotion works but wave hand does nothing on my R1.",
               "comments": ["You need firmware 1.2 for arm actions."]}]
    return sup, repos, issues


@pytest.fixture(scope="module")
def searcher(raw):
    return Searcher(build_chunks(*raw))


def top(searcher, q, **kw):
    res = searcher.search(q, k=5, **kw)
    assert res, q
    return res[0]


def test_backup_query_finds_backup_page(searcher):
    r = top(searcher, "how do I backup the jetson")
    assert r["title"] == "Backup and Recovery"
    assert "EDU Expansion Module" in r["section"]


def test_exact_ip_query(searcher):
    r = top(searcher, "192.168.123.164")
    assert r["title"] == "About R1"


def test_key_combo_query(searcher):
    r = top(searcher, "L2+B damping")
    assert r["title"] in ("Quick Start", "快速开始")


def test_code_query(searcher):
    r = top(searcher, "r1 loco client python example")
    assert r["source"] == "github-code"
    assert r["url"].endswith("#L1")


def test_issue_query(searcher):
    r = top(searcher, "wave hand not working")
    assert r["source"] == "issue"


def test_source_filter(searcher):
    res = searcher.search("R1", k=20, sources=["issue"])
    assert res and all(r["source"] == "issue" for r in res)


def test_newer_chinese_page_is_indexed(searcher):
    res = searcher.search("阻尼模式", k=5)
    assert res and res[0]["lang"] == "zh"
    assert res[0]["newer_than_en"]


def test_translation_replaces_only_chinese_spans(raw):
    chunks = build_chunks(*raw)
    cache = TranslationCache(Paths("/nonexistent").translations)
    cache.save = lambda: None
    sent = []
    n = translate_chunks(chunks, lambda texts: sent.extend(texts) or ["EN" for _ in texts], cache,
                         log=lambda *_: None)
    assert n > 0
    # whole Chinese sentences are sent, code/latin around them is not
    assert "长按 [L2+B] 超过5秒切换到阻尼模式。新增：腕部相机标定说明。" in sent
    zh = [c for c in chunks if c.get("translated") and "阻尼" in c.get("text_orig", "")]
    assert zh and "阻尼" not in zh[0]["text"]
    en_chunks = [c for c in chunks if c.get("locale") == "en"]
    assert not any(c.get("translated") for c in en_chunks)

    # code with a Chinese comment: only the comment changes
    code = [{"text": "int mode = 0;  // 0 为阻尼模式", "title": "x.cpp"}]
    translate_chunks(code, lambda t: ["is damping mode" if s == "为阻尼模式" else s for s in t], cache,
                     log=lambda *_: None)
    assert code[0]["text"] == "int mode = 0;  // 0 is damping mode"


def test_empty_query(searcher):
    assert searcher.search("   ") == []
    assert searcher.search("the of and") == []


def test_server_api(searcher):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(searcher))
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        port = httpd.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/search?q=backup&k=3") as r:
            data = json.loads(r.read())
        assert data["results"][0]["title"] == "Backup and Recovery"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
            assert b"Unitree R1 docs search" in r.read()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stats") as r:
            assert json.loads(r.read())["chunks"] > 0
    finally:
        httpd.shutdown()


def test_cli_build_search_pack(raw, tmp_path, capsys):
    paths = Paths(tmp_path).ensure()
    sup, repos, issues = raw
    write_jsonl(paths.support, sup)
    write_jsonl(paths.github, repos)
    write_jsonl(paths.issues, issues)
    cli.main(["--data-dir", str(tmp_path), "build"])
    cli.main(["--data-dir", str(tmp_path), "search", "backup", "nvme", "-k", "2"])
    out = capsys.readouterr().out
    assert "Index ready" in out and "Backup and Recovery" in out
    zpath = tmp_path / "idx.zip"
    cli.main(["--data-dir", str(tmp_path), "pack", "-o", str(zpath)])
    assert zpath.exists()

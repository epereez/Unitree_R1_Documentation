import functools
import threading
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from r1docs import cli
from r1docs.config import Paths
from r1docs.search import Searcher
from r1docs.store import write_jsonl


@pytest.fixture
def built(raw, tmp_path):
    root = tmp_path / "maintainer"
    paths = Paths(root).ensure()
    sup, repos, issues = raw
    write_jsonl(paths.support, sup)
    write_jsonl(paths.github, repos)
    write_jsonl(paths.issues, issues)
    cli.main(["--data-dir", str(root), "build"])
    return root


@pytest.fixture
def http_dir(tmp_path):
    """Serves tmp_path/www over HTTP, standing in for GitHub releases."""
    www = tmp_path / "www"
    www.mkdir()
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(www))
    handler.log_message = lambda *a: None
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield www, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_release_url_uses_fixed_tag():
    assert cli.index_url("epereez/Unitree_R1_Documentation") == \
        "https://github.com/epereez/Unitree_R1_Documentation/releases/download/index-latest/r1docs-index.zip"


def test_pack_then_download_gives_a_working_index(built, http_dir, tmp_path, capsys):
    www, base = http_dir
    cli.main(["--data-dir", str(built), "pack", "-o", str(www / "r1docs-index.zip")])
    names = zipfile.ZipFile(www / "r1docs-index.zip").namelist()
    assert {"chunks.jsonl.gz", "index.json.gz", "manifest.json"} <= set(names)

    user = tmp_path / "user"
    cli.main(["--data-dir", str(user), "download", "--url", f"{base}/r1docs-index.zip"])
    out = capsys.readouterr().out
    assert "documents" in out
    s = Searcher.load(Paths(user))
    assert s.search("backup", k=1)[0]["title"] == "Backup and Recovery"


def test_download_not_published_yet(http_dir, tmp_path):
    _, base = http_dir
    with pytest.raises(SystemExit) as e:
        cli.main(["--data-dir", str(tmp_path / "u"), "download", "--url", f"{base}/missing.zip"])
    assert "No prebuilt index" in str(e.value)


def test_download_rejects_garbage(http_dir, tmp_path):
    www, base = http_dir
    (www / "bad.zip").write_bytes(b"not a zip")
    with pytest.raises(SystemExit) as e:
        cli.main(["--data-dir", str(tmp_path / "u"), "download", "--url", f"{base}/bad.zip"])
    assert "not a valid index" in str(e.value)


def test_pack_includes_only_matching_embeddings(built, tmp_path, capsys):
    np = pytest.importorskip("numpy")
    from r1docs import semantic
    from r1docs.store import read_jsonl
    from test_viewer_semantic import FakeEmbedder

    chunks = read_jsonl(Paths(built).chunks)
    semantic.build(chunks, built, FakeEmbedder(), log=lambda *_: None)
    zp = tmp_path / "a.zip"
    cli.main(["--data-dir", str(built), "pack", "-o", str(zp)])
    assert "embeddings.npy" in zipfile.ZipFile(zp).namelist()
    assert "semantic search (fake-concepts)" in capsys.readouterr().out

    semantic.build(chunks[:-1], built, FakeEmbedder(), log=lambda *_: None)   # now stale
    zp2 = tmp_path / "b.zip"
    cli.main(["--data-dir", str(built), "pack", "-o", str(zp2)])
    assert "embeddings.npy" not in zipfile.ZipFile(zp2).namelist()
    assert "out of date" in capsys.readouterr().out
    assert np is not None


def test_data_dir_works_before_or_after_the_command(tmp_path):
    parser = cli.build_parser()
    for argv in (["--data-dir", str(tmp_path), "stats"], ["stats", "--data-dir", str(tmp_path)],
                 ["download", "--data-dir", str(tmp_path), "--url", "http://x/y.zip"]):
        assert str(parser.parse_args(argv).data_dir) == str(tmp_path)
    assert parser.parse_args(["stats"]).data_dir is None

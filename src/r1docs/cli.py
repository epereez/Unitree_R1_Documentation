"""Command line interface:  r1docs <command> [options]"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import textwrap
import time
import zipfile
from pathlib import Path
from typing import List, Optional

from . import __version__, config
from .collectors import github as gh
from .collectors import support
from .config import Paths
from .http import Fetcher
from .normalize import build_chunks
from .search import NoIndex, Searcher
from .store import read_jsonl, write_jsonl

SOURCES = ("support", "github", "issues")
ASSET_NAME = "r1docs-index.zip"


def _fetcher(args) -> Fetcher:
    token = getattr(args, "github_token", None) or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    return Fetcher(delay=args.delay, github_token=token)


def cmd_collect(args) -> None:
    paths = Paths(args.data_dir).ensure()
    fetcher = _fetcher(args)
    wanted = args.sources.split(",") if args.sources else list(SOURCES)
    if "support" in wanted:
        print("Collecting support.unitree.com …")
        recs = support.collect(fetcher, read_jsonl(paths.support))
        write_jsonl(paths.support, recs)
    if "github" in wanted:
        print("Collecting GitHub repositories …")
        repos = None
        if args.all_repos:
            repos = gh.list_org_repos(fetcher)
            print(f"  {len(repos)} repositories in {config.GITHUB_ORG}")
        recs = gh.collect_repos(fetcher, read_jsonl(paths.github), repos=repos)
        write_jsonl(paths.github, recs)
    if "issues" in wanted:
        print("Collecting GitHub issues …")
        recs = gh.collect_issues(fetcher, read_jsonl(paths.issues), with_comments=not args.no_comments)
        write_jsonl(paths.issues, recs)


def cmd_build(args) -> None:
    paths = Paths(args.data_dir).ensure()
    chunks = build_chunks(read_jsonl(paths.support), read_jsonl(paths.github), read_jsonl(paths.issues))
    if not chunks:
        sys.exit("Nothing to index yet. Run `r1docs collect` first.")
    if args.translate:
        from .translate import TranslationCache, marian_backend, translate_chunks

        print("Translating Chinese text to English …")
        n = translate_chunks(chunks, marian_backend(), TranslationCache(paths.translations))
        print(f"  {n} chunks translated")
    else:
        from .translate import TranslationCache, translate_chunks

        # Reuse earlier translations for free even without the backend installed.
        cache = TranslationCache(paths.translations)
        if cache.data:
            translate_chunks(chunks, None, cache, log=lambda *_: None)
    write_jsonl(paths.chunks, chunks)
    searcher = Searcher(chunks)
    searcher.save(paths)
    if args.semantic:
        from .semantic import FastEmbedder, Unavailable, build

        print("Building the semantic index …")
        try:
            searcher.semantic = build(chunks, paths.root, FastEmbedder(args.embed_model))
        except Unavailable as e:
            sys.exit(str(e))
    else:
        from .semantic import SemanticIndex, Unavailable

        if SemanticIndex.files(paths.root)[0].exists():
            try:
                stale = SemanticIndex.load(paths.root, chunks) is None
            except Unavailable:
                stale = False
            if stale:
                print("Note: the semantic index no longer matches; rebuild with `r1docs build --semantic`.")
    s = searcher.stats()
    print(f"Index ready: {s['documents']} documents, {s['chunks']} sections "
          f"({', '.join(f'{k}: {v}' for k, v in sorted(s['by_source'].items()))})")
    print(f"Saved to {paths.chunks}")


def cmd_update(args) -> None:
    cmd_collect(args)
    cmd_build(args)


def _load(args) -> Searcher:
    try:
        return Searcher.load(Paths(args.data_dir), log=lambda m: print(m, file=sys.stderr))
    except NoIndex as e:
        sys.exit(str(e))


def cmd_search(args) -> None:
    searcher = _load(args)
    query = " ".join(args.query)
    sources = args.source.split(",") if args.source else None
    results = searcher.search(query, k=args.k, sources=sources, mode=args.mode)
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    if not results:
        print("No results.")
        return
    width = 100
    for i, r in enumerate(results, 1):
        tags = [r["source"]]
        if r.get("match") == "meaning":
            tags.append("matched by meaning")
        if r["lang"] == "zh":
            tags.append("translated" if r["translated"] else "Chinese")
        print(f"\n{i}. {r['title']}  [{', '.join(tags)}]")
        print(f"   {r['section']}")
        print(f"   {r['url']}")
        snippet = " ".join(r["snippet"].replace("```", " ").split())
        for line in textwrap.wrap(snippet, width - 6)[:4]:
            print("     " + line)


def cmd_serve(args) -> None:
    from .server import serve

    searcher = _load(args)
    serve(searcher, host=args.host, port=args.port)


def cmd_mcp(args) -> None:
    from .mcp import main as mcp_main

    mcp_main(Paths(args.data_dir), semantic=not args.no_semantic)


def cmd_stats(args) -> None:
    paths = Paths(args.data_dir)
    print(f"Data folder: {paths.root}")
    print(json.dumps(_load(args).stats(), indent=2))


def cmd_pack(args) -> None:
    from .semantic import text_key

    paths = Paths(args.data_dir)
    if not paths.chunks.exists():
        sys.exit("Build the index first (r1docs build).")
    out = Path(args.output or ASSET_NAME)
    searcher = Searcher.load(paths, semantic=False)
    stats = searcher.stats()
    # Ship embeddings only if they were built from exactly these chunks.
    emb_vec, emb_meta = paths.root / "embeddings.npy", paths.root / "embeddings.json"
    model = None
    if emb_vec.exists() and emb_meta.exists():
        meta = json.loads(emb_meta.read_text("utf-8"))
        if meta.get("keys") == [text_key(c) for c in searcher.chunks]:
            model = meta.get("model")
        else:
            print("Note: the semantic index is out of date and was left out. "
                  "Run `r1docs build --semantic` first to include it.")
    stats["semantic"] = model
    manifest = {"built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "version": __version__, **stats}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(paths.chunks, "chunks.jsonl.gz")
        if not paths.index.exists():
            searcher.save(paths)
        z.write(paths.index, "index.json.gz")
        if model:
            z.write(emb_vec, "embeddings.npy")
            z.write(emb_meta, "embeddings.json")
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
    size = out.stat().st_size / 1e6
    print(f"Wrote {out} ({size:.1f} MB): {stats['documents']} documents, {stats['chunks']} sections"
          + (f", semantic search ({model})" if model else ""))


INDEX_TAG = "index-latest"
MAX_DOWNLOAD = 500 * 1024 * 1024


def index_url(repo: str, tag: str = INDEX_TAG) -> str:
    """Direct download link of the prebuilt index (no GitHub API, no rate limit)."""
    return f"https://github.com/{repo}/releases/download/{tag}/{ASSET_NAME}"


def cmd_download(args) -> None:
    import urllib.error
    import urllib.request

    paths = Paths(args.data_dir).ensure()
    url = args.url or index_url(args.repo or config.PROJECT_REPO, args.tag)
    print(f"Downloading {url} …")
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=300, context=Fetcher(delay=0)._ctx) as r:
            data = r.read(MAX_DOWNLOAD + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            sys.exit("No prebuilt index has been published there yet. "
                     "Build your own with `r1docs update`.")
        sys.exit(f"Download failed: HTTP {e.code}")
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Download failed: {e}")
    if len(data) > MAX_DOWNLOAD:
        sys.exit("Download is larger than expected; refusing to use it.")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        sys.exit("The download is not a valid index archive.")
    with z:
        if "chunks.jsonl.gz" not in z.namelist():
            sys.exit("Unexpected archive contents.")
        # Only these four names are ever written, so the archive can't place files elsewhere.
        for name, dest in (("chunks.jsonl.gz", paths.chunks), ("index.json.gz", paths.index),
                           ("embeddings.npy", paths.root / "embeddings.npy"),
                           ("embeddings.json", paths.root / "embeddings.json")):
            if name in z.namelist():
                tmp = dest.with_name(dest.name + ".download.tmp")
                tmp.write_bytes(z.read(name))
                os.replace(tmp, dest)
            elif dest.exists() and name != "chunks.jsonl.gz":
                dest.unlink()  # would not match the new chunks
        if "manifest.json" in z.namelist():
            m = json.loads(z.read("manifest.json"))
            print(f"Index built {m.get('built')}: {m.get('documents')} documents, {m.get('chunks')} sections"
                  + (" (with semantic search)" if "embeddings.npy" in z.namelist() else ""))
    print(f"Saved to {paths.root}. Try: r1docs serve")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="r1docs", description="Search everything about the Unitree R1.")
    p.add_argument("--version", action="version", version=f"r1docs {__version__}")
    p.add_argument("--data-dir", type=Path, default=None,
                   help=f"where data is kept (default: {config.default_data_dir()}; or set R1DOCS_HOME)")
    sub = p.add_subparsers(dest="cmd", required=True)
    # Accept --data-dir after the command too (`r1docs download --data-dir X`).
    # SUPPRESS keeps a value given before the command from being reset.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS,
                        help="where data is kept (same as the global option)")
    _add = sub.add_parser
    sub.add_parser = lambda *a, **kw: _add(*a, parents=[common], **kw)

    def net(sp):
        sp.add_argument("--sources", help="comma list of: support,github,issues (default: all)")
        sp.add_argument("--all-repos", action="store_true",
                        help="scan every unitreerobotics repository, not just the known R1 ones")
        sp.add_argument("--no-comments", action="store_true", help="skip issue comments (saves API calls)")
        sp.add_argument("--github-token", help="GitHub token (or set GITHUB_TOKEN)")
        sp.add_argument("--delay", type=float, default=config.REQUEST_DELAY,
                        help="seconds between requests to the same host")

    def build_opts(sp):
        sp.add_argument("--translate", action="store_true",
                        help='translate Chinese to English (needs: pip install "unitree-r1-docs[translate]")')
        sp.add_argument("--semantic", action="store_true",
                        help='also build embeddings for meaning-based search '
                             '(needs: pip install "unitree-r1-docs[semantic]")')
        sp.add_argument("--embed-model", default="BAAI/bge-small-en-v1.5",
                        help="fastembed model for --semantic (multilingual option: "
                             "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)")

    sp = sub.add_parser("update", help="collect everything and rebuild the index")
    net(sp); build_opts(sp); sp.set_defaults(func=cmd_update)
    sp = sub.add_parser("collect", help="download / refresh raw documents")
    net(sp); sp.set_defaults(func=cmd_collect)
    sp = sub.add_parser("build", help="clean, chunk (and translate) into the search index")
    build_opts(sp); sp.set_defaults(func=cmd_build)

    sp = sub.add_parser("search", help="search from the terminal")
    sp.add_argument("query", nargs="+")
    sp.add_argument("-k", type=int, default=8, help="number of results")
    sp.add_argument("--source", help="filter: support,github-doc,github-code,issue")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--mode", choices=("auto", "keyword", "hybrid"), default="auto",
                    help="auto = hybrid when a semantic index exists, else keyword")
    sp.set_defaults(func=cmd_search)

    sp = sub.add_parser("serve", help="open the web search page")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8765)
    sp.set_defaults(func=cmd_serve)

    sp = sub.add_parser("mcp", help="run as an MCP server so AI assistants can search the docs")
    sp.add_argument("--no-semantic", action="store_true", help="keyword search only (faster start)")
    sp.set_defaults(func=cmd_mcp)

    sp = sub.add_parser("stats", help="show what is indexed")
    sp.set_defaults(func=cmd_stats)
    sp = sub.add_parser("download", help="download a prebuilt index from GitHub releases")
    sp.add_argument("--repo", help=f"owner/name (default: {config.PROJECT_REPO})")
    sp.add_argument("--tag", default=INDEX_TAG, help=f"release tag (default: {INDEX_TAG})")
    sp.add_argument("--url", help="download the index zip from this URL instead")
    sp.set_defaults(func=cmd_download)
    sp = sub.add_parser("pack", help="zip the index for a GitHub release")
    sp.add_argument("-o", "--output")
    sp.set_defaults(func=cmd_pack)
    return p


def main(argv: Optional[List[str]] = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except BrokenPipeError:  # output piped into `head`, `more`, … which closed early
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass


if __name__ == "__main__":
    main()

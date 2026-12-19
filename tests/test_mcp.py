import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from r1docs import mcp
from r1docs.config import Paths
from r1docs.normalize import build_chunks
from r1docs.search import Searcher
from r1docs.store import write_jsonl

MODERN = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
          "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
          "io.modelcontextprotocol/clientCapabilities": {}}


@pytest.fixture
def server(raw, tmp_path):
    tools = mcp.Tools(Paths(tmp_path))
    tools._searcher = Searcher(build_chunks(*raw))
    return mcp.Server(tools)


def call(server, method, params=None, mid=1):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return server.handle(msg)


def tool(server, name, args, modern=False):
    params = {"name": name, "arguments": args}
    if modern:
        params["_meta"] = MODERN
    r = call(server, "tools/call", params)
    return r["result"]


# ------------------------------------------------------------------ protocol
def test_legacy_initialize(server):
    r = call(server, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "old", "version": "1"}})["result"]
    assert r["protocolVersion"] == "2025-06-18"
    assert "tools" in r["capabilities"] and r["serverInfo"]["name"] == "r1docs"
    assert "resultType" not in r
    # unknown legacy version -> server proposes its newest legacy version
    r = call(server, "initialize", {"protocolVersion": "2024-01-01"})["result"]
    assert r["protocolVersion"] == mcp.LEGACY_VERSIONS[0]


def test_notifications_get_no_reply(server):
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_modern_discover_and_result_type(server):
    r = call(server, "server/discover", {"_meta": MODERN})["result"]
    assert "2026-07-28" in r["supportedVersions"] and r["resultType"] == "complete"
    assert r["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "r1docs"
    r = call(server, "tools/list", {"_meta": MODERN})["result"]
    assert {t["name"] for t in r["tools"]} == {"search_r1_docs", "read_r1_document", "r1_docs_info"}
    assert r["resultType"] == "complete"
    # caching hints are required on these two results in the modern protocol
    assert r["ttlMs"] >= 0 and r["cacheScope"] == "public"
    d = call(server, "server/discover", {"_meta": MODERN})["result"]
    assert d["ttlMs"] >= 0 and d["cacheScope"] == "public"
    legacy = call(server, "tools/list")["result"]
    assert "ttlMs" not in legacy and "resultType" not in legacy


def test_unsupported_modern_version(server):
    r = call(server, "tools/list", {"_meta": dict(MODERN, **{
        "io.modelcontextprotocol/protocolVersion": "2099-01-01"})})
    assert r["error"]["code"] == -32022
    assert r["error"]["data"]["requested"] == "2099-01-01"
    assert "2026-07-28" in r["error"]["data"]["supported"]


def test_unknown_method_and_tool(server):
    assert call(server, "resources/list")["error"]["code"] == -32601
    r = call(server, "tools/call", {"name": "rm_rf", "arguments": {}})
    assert r["error"]["code"] == -32602


def test_tool_schemas_are_valid_shapes():
    for t in mcp.TOOLS:
        assert t["inputSchema"]["type"] == "object"
        assert t["annotations"]["readOnlyHint"] is True
        assert all(c.isalnum() or c in "_-." for c in t["name"])


# --------------------------------------------------------------------- tools
def test_search_tool_returns_full_sections_with_sources(server):
    r = tool(server, "search_r1_docs", {"query": "how do I backup the jetson", "limit": 3})
    assert r["isError"] is False
    text = r["content"][0]["text"]
    assert "Backup and Recovery" in text
    assert "https://support.unitree.com/home/en/R1_developer/Backup%20and%20Recovery" in text
    assert "sudo dd" in text            # the actual instructions, not a teaser
    assert "doc_id: support:" in text and "section_id:" in text


def test_search_tool_filters_and_validates(server):
    r = tool(server, "search_r1_docs", {"query": "wave hand", "sources": ["issue"]}, modern=True)
    assert r["resultType"] == "complete"
    assert "(issue" in r["content"][0]["text"]
    assert tool(server, "search_r1_docs", {"query": "x", "sources": ["web"]})["isError"] is True
    assert tool(server, "search_r1_docs", {"query": "  "})["isError"] is True
    assert tool(server, "search_r1_docs", {"query": "x", "bogus": 1})["isError"] is True


def test_no_results_message(server):
    r = tool(server, "search_r1_docs", {"query": "zzqx flibbertigibbet"})
    assert r["isError"] is False and "No R1 documentation matched" in r["content"][0]["text"]


def test_read_document_whole_and_in_parts(server, monkeypatch):
    first = server.tools.searcher.search("backup", k=1)[0]
    text = tool(server, "read_r1_document", {"doc_id": first["doc_id"]})["content"][0]["text"]
    assert text.startswith("# Backup and Recovery")
    assert "## Docking Station System Backup and Recovery" in text
    assert "### System Backup" in text and "bzip2 -dc" in text
    assert "Document continues" not in text

    monkeypatch.setattr(mcp, "DOC_BUDGET", 50)
    part = tool(server, "read_r1_document", {"doc_id": first["doc_id"]})["content"][0]["text"]
    assert "Document continues" in part
    next_id = part.rsplit("section_id=", 1)[1].rstrip("]")
    rest = tool(server, "read_r1_document", {"doc_id": first["doc_id"], "section_id": next_id})
    assert rest["isError"] is False


def test_read_document_errors(server):
    assert tool(server, "read_r1_document", {"doc_id": "nope"})["isError"] is True
    first = server.tools.searcher.search("backup", k=1)[0]
    assert tool(server, "read_r1_document", {"doc_id": first["doc_id"], "section_id": "x"})["isError"] is True


def test_info_tool(server):
    text = tool(server, "r1_docs_info", {})["content"][0]["text"]
    assert "documents" in text and "official support-site sections" in text


def test_missing_index_is_a_helpful_tool_error(tmp_path):
    s = mcp.Server(mcp.Tools(Paths(tmp_path)))
    r = tool(s, "search_r1_docs", {"query": "backup"})
    assert r["isError"] is True and "r1docs update" in r["content"][0]["text"]


# --------------------------------------------------------------------- stdio
def test_stdio_framing(server):
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-11-25"}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        "this is not json",
        json.dumps([{"jsonrpc": "2.0", "id": 9, "method": "ping"}]),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "search_r1_docs", "arguments": {"query": "阻尼模式"}}}),
    ]
    out = io.BytesIO()
    mcp.serve_stdio(server, io.BytesIO(("\n".join(lines) + "\n").encode()), out)
    replies = [json.loads(l) for l in out.getvalue().decode().splitlines()]
    assert [r.get("id") for r in replies] == [1, None, None, 2]
    assert replies[1]["error"]["code"] == -32700 and replies[2]["error"]["code"] == -32600
    assert "快速开始" in replies[3]["result"]["content"][0]["text"]


def test_end_to_end_subprocess(raw, tmp_path):
    """Launch `python -m r1docs mcp` exactly like an AI client would."""
    paths = Paths(tmp_path).ensure()
    sup, repos, issues = raw
    write_jsonl(paths.support, sup)
    write_jsonl(paths.github, repos)
    write_jsonl(paths.issues, issues)
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = dict(os.environ, PYTHONPATH=src + os.pathsep + os.environ.get("PYTHONPATH", ""))
    subprocess.run([sys.executable, "-m", "r1docs", "--data-dir", str(tmp_path), "build"],
                   check=True, env=env, capture_output=True)
    msgs = [
        {"jsonrpc": "2.0", "id": "d", "method": "server/discover", "params": {"_meta": MODERN}},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "_meta": MODERN, "name": "search_r1_docs", "arguments": {"query": "backup nvme", "limit": 2}}},
    ]
    p = subprocess.run([sys.executable, "-m", "r1docs", "--data-dir", str(tmp_path), "mcp"],
                       input="".join(json.dumps(m) + "\n" for m in msgs).encode(),
                       capture_output=True, env=env, timeout=60)
    out_lines = p.stdout.decode("utf-8").splitlines()
    replies = [json.loads(l) for l in out_lines]      # stdout is pure JSON-RPC
    assert len(replies) == 2 and b"\r\n" not in p.stdout
    assert replies[0]["result"]["supportedVersions"][0] == "2026-07-28"
    assert "Backup and Recovery" in replies[1]["result"]["content"][0]["text"]
    assert b"r1docs MCP server" in p.stderr

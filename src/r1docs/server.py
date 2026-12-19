"""Local web UI + JSON API, standard library only.

    GET /                      search page
    GET /api/search?q=...&k=10&source=support,github-doc,github-code,issue&mode=auto|keyword|hybrid
    GET /api/doc?id=<doc_id>&q=...   whole document, for the built-in viewer
    GET /api/stats
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlparse

from .search import MODES, Searcher


def _page() -> bytes:
    return resources.files("r1docs").joinpath("web/index.html").read_bytes()


def make_handler(searcher: Searcher):
    page = _page()

    class Handler(BaseHTTPRequestHandler):
        server_version = "r1docs"

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            qs = parse_qs(url.query)
            if url.path in ("/", "/index.html"):
                self._send(200, page, "text/html; charset=utf-8")
            elif url.path == "/api/search":
                q = (qs.get("q") or [""])[0][:500]
                try:
                    k = max(1, min(50, int((qs.get("k") or ["10"])[0])))
                except ValueError:
                    k = 10
                src = [s for s in (qs.get("source") or [""])[0].split(",") if s]
                mode = (qs.get("mode") or ["auto"])[0]
                if mode not in MODES:
                    mode = "auto"
                self._json({"query": q, "results": searcher.search(q, k=k, sources=src or None, mode=mode)})
            elif url.path == "/api/doc":
                doc = searcher.document((qs.get("id") or [""])[0], (qs.get("q") or [""])[0][:500])
                if doc is None:
                    self._json({"error": "document not found"}, 404)
                else:
                    self._json(doc)
            elif url.path == "/api/stats":
                self._json(searcher.stats())
            else:
                self._json({"error": "not found"}, 404)

        def log_message(self, fmt, *args):  # keep the console quiet
            pass

    return Handler


def serve(searcher: Searcher, host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(searcher))
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    print(f"R1 docs search running at http://{shown}:{port}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()

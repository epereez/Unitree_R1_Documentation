"""Tiny HTTP client on top of urllib: retries, backoff, conditional requests,
per-host politeness, and a clear stop when a server refuses access."""
from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Dict, Optional
from urllib.parse import urlparse

from . import config

RETRY_STATUS = {500, 502, 503, 504}
# 567 is what Unitree's firewall answers when it rejects automated clients.
REFUSED_STATUS = {401, 403, 451, 567}


class HTTPError(Exception):
    def __init__(self, url: str, status: int, body: str = ""):
        super().__init__(f"HTTP {status} for {url}")
        self.url = url
        self.status = status
        self.body = body


class RateLimited(HTTPError):
    """GitHub API rate limit reached."""


class Refused(HTTPError):
    """The server refuses this client. Never retried, never worked around."""


@dataclass
class Response:
    status: int            # 200, or 304 when a conditional request found no change
    text: str
    etag: str = ""
    last_modified: str = ""


def _ssl_context() -> ssl.SSLContext:
    # The system's certificates come first: on university/company networks the
    # proxy's certificate lives there (or in SSL_CERT_FILE), and certifi lacks it.
    # Some Python installs (python.org builds on macOS) have no system
    # certificates at all; only then fall back to certifi.
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca"):
        try:
            import certifi  # type: ignore

            ctx.load_verify_locations(cafile=certifi.where())
        except Exception:
            pass
    return ctx


class Fetcher:
    def __init__(self, delay: float = config.REQUEST_DELAY, retries: int = 3,
                 timeout: float = 30.0, github_token: Optional[str] = None):
        self.delay = delay
        self.retries = retries
        self.timeout = timeout
        self.github_token = github_token
        self._last: Dict[str, float] = {}
        self._ctx = _ssl_context()

    def _wait(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            gap = time.monotonic() - last
            if gap < self.delay:
                time.sleep(self.delay - gap)
        self._last[host] = time.monotonic()

    def get(self, url: str, etag: str = "", last_modified: str = "") -> Response:
        host = urlparse(url).netloc
        hdrs = {"User-Agent": config.USER_AGENT}
        if self.github_token and host in ("api.github.com", "raw.githubusercontent.com"):
            hdrs["Authorization"] = "Bearer " + self.github_token
        if host == "api.github.com":
            hdrs["Accept"] = "application/vnd.github+json"
        if etag:
            hdrs["If-None-Match"] = etag
        if last_modified:
            hdrs["If-Modified-Since"] = last_modified

        err: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            self._wait(host)
            req = urllib.request.Request(url, headers=hdrs)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout, context=self._ctx) as r:
                    return Response(r.status, r.read().decode("utf-8", errors="replace"),
                                    r.headers.get("ETag", ""), r.headers.get("Last-Modified", ""))
            except urllib.error.HTTPError as e:
                if e.code == 304:
                    return Response(304, "", etag, last_modified)
                body = e.read().decode("utf-8", errors="replace")[:500]
                if host == "api.github.com" and e.code in (403, 429) and (
                    "rate limit" in body.lower() or e.headers.get("X-RateLimit-Remaining") == "0"
                ):
                    raise RateLimited(url, e.code, body) from None
                if e.code in REFUSED_STATUS:
                    raise Refused(url, e.code, body) from None
                if e.code not in RETRY_STATUS and e.code != 429:
                    raise HTTPError(url, e.code, body) from None
                err = HTTPError(url, e.code, body)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                err = e
            time.sleep(min(2 ** attempt, 10))
        raise err if err else RuntimeError(url)

    def get_text(self, url: str) -> str:
        return self.get(url).text

    def get_json(self, url: str):
        return json.loads(self.get_text(url))

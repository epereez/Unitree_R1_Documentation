import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from r1docs.http import HTTPError, Refused, Response  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


class FakeFetcher:
    """Serves canned responses by URL and records every request."""

    def __init__(self, routes, refuse=(), etags=None):
        self.routes = dict(routes)
        self.refuse = set(refuse)        # URL prefixes answered with HTTP 567
        self.etags = dict(etags or {})   # url -> etag; matching If-None-Match gives 304
        self.calls = []
        self.not_modified = 0

    def get(self, url, etag="", last_modified=""):
        self.calls.append(url)
        if any(url.startswith(p) for p in self.refuse):
            raise Refused(url, 567)
        if url not in self.routes:
            raise HTTPError(url, 404)
        tag = self.etags.get(url, "")
        if etag and tag and etag == tag:
            self.not_modified += 1
            return Response(304, "", etag, "")
        v = self.routes[url]
        return Response(200, v if isinstance(v, str) else json.dumps(v), tag, "")

    def get_text(self, url, headers=None):
        return self.get(url).text

    def get_json(self, url):
        return json.loads(self.get_text(url))


def fixture_text(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.fixture
def fake():
    return FakeFetcher

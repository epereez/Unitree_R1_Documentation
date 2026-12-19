import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from r1docs.http import HTTPError  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


class FakeFetcher:
    """Serves canned responses by URL and records every request."""

    def __init__(self, routes):
        self.routes = dict(routes)
        self.calls = []

    def get_text(self, url, headers=None):
        self.calls.append(url)
        if url not in self.routes:
            raise HTTPError(url, 404)
        v = self.routes[url]
        return v if isinstance(v, str) else json.dumps(v)

    def get_json(self, url):
        return json.loads(self.get_text(url))


def fixture_text(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.fixture
def fake():
    return FakeFetcher

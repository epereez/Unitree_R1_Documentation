from conftest import FakeFetcher

from r1docs.collectors import github as gh
from r1docs.http import RateLimited

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com/unitreerobotics"


def repo_routes(loco_sha="a1"):
    tree = {"truncated": False, "tree": [
        {"type": "blob", "path": "README.md", "sha": "r0", "size": 300},
        {"type": "blob", "path": "docs/g1.md", "sha": "g0", "size": 100},
        {"type": "blob", "path": "example/r1/high_level/r1_loco_client_example.py", "sha": loco_sha, "size": 500},
        {"type": "blob", "path": "example/r1/audio/test.wav", "sha": "w", "size": 132246},
        {"type": "blob", "path": "example/g1/g1_loco.py", "sha": "g1", "size": 500},
        {"type": "blob", "path": "third_party/r1/x.h", "sha": "t", "size": 10},
        {"type": "tree", "path": "example/r1", "sha": "d"},
    ]}
    return {
        f"{API}/repos/unitreerobotics/unitree_sdk2_python": {"default_branch": "master"},
        f"{API}/repos/unitreerobotics/unitree_sdk2_python/git/trees/master?recursive=1": tree,
        f"{RAW}/unitree_sdk2_python/master/README.md": "# SDK\n\nExamples for G1, H1 and R1 robots.",
        f"{RAW}/unitree_sdk2_python/master/docs/g1.md": "# G1 only\n\nNothing about the other robot.",
        f"{RAW}/unitree_sdk2_python/master/example/r1/high_level/r1_loco_client_example.py":
            "from unitree_sdk2py.r1.loco.r1_loco_client import LocoClient\n# walk forward\nclient.Move(0.3, 0, 0)\n",
    }


def test_repo_collector_selects_r1_files():
    f = FakeFetcher(repo_routes())
    recs = gh.collect_repos(f, repos=["unitree_sdk2_python"], log=lambda *_: None)
    paths = {r["path"]: r for r in recs}
    assert set(paths) == {"README.md", "example/r1/high_level/r1_loco_client_example.py"}
    assert paths["README.md"]["kind"] == "doc"
    assert paths["example/r1/high_level/r1_loco_client_example.py"]["kind"] == "code"
    assert paths["README.md"]["url"] == \
        "https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/README.md"


def test_repo_collector_reuses_unchanged_files():
    first = gh.collect_repos(FakeFetcher(repo_routes()), repos=["unitree_sdk2_python"], log=lambda *_: None)
    f = FakeFetcher(repo_routes())
    gh.collect_repos(f, first, repos=["unitree_sdk2_python"], log=lambda *_: None)
    raw_calls = [u for u in f.calls if u.startswith(RAW)]
    assert raw_calls == [f"{RAW}/unitree_sdk2_python/master/docs/g1.md"]  # not cached: not R1


def test_arm_repos_are_excluded():
    f = FakeFetcher({})
    assert gh.collect_repos(f, repos=["R1-7A", "r1-7a_sdk"], log=lambda *_: None) == []
    assert f.calls == []


def test_rate_limit_keeps_cache():
    first = gh.collect_repos(FakeFetcher(repo_routes()), repos=["unitree_sdk2_python"], log=lambda *_: None)

    class Limited(FakeFetcher):
        def get_text(self, url, headers=None):
            raise RateLimited(url, 403, "rate limit")

    again = gh.collect_repos(Limited({}), first, repos=["unitree_sdk2_python"], log=lambda *_: None)
    assert {r["key"] for r in again} == {r["key"] for r in first}


def test_issues_skip_arm_only_and_fetch_comments():
    items = [
        {"number": 194, "title": "[R1] wave hand not working", "body": "r1_loco_client_example.py",
         "comments": 1, "comments_url": f"{API}/repos/unitreerobotics/unitree_sdk2_python/issues/194/comments",
         "repository_url": f"{API}/repos/unitreerobotics/unitree_sdk2_python", "state": "open",
         "updated_at": "2026-12-01T00:00:00Z", "html_url": "https://github.com/x/194", "labels": []},
        {"number": 340, "title": "Support for the Standalone Unitree R1-7A Robotic Arm", "body": "arm",
         "comments": 0, "comments_url": "", "state": "open", "updated_at": "", "html_url": "", "labels": [],
         "repository_url": f"{API}/repos/unitreerobotics/xr_teleoperate"},
    ]
    from urllib.parse import urlencode
    q = urlencode({"q": "org:unitreerobotics R1 in:title,body", "per_page": 100, "page": 1})
    f = FakeFetcher({
        f"{API}/search/issues?{q}": {"items": items},
        items[0]["comments_url"] + "?per_page=100": [{"body": "Update the firmware first."}],
    })
    recs = gh.collect_issues(f, log=lambda *_: None)
    assert [r["key"] for r in recs] == ["unitree_sdk2_python#194"]
    assert recs[0]["comments"] == ["Update the firmware first."]

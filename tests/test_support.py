from conftest import FakeFetcher, fixture_text

from r1docs.collectors import support

CDN = "https://doc-cdn.unitree.com/27"


def node(name, path, nid, locale, updated, children=()):
    return {"children": list(children), "description": "", "name": name, "path": path,
            "spaceType": 1, "title": "", "updateTime": updated,
            "url": f"{CDN}/{nid}/{locale}/27_{nid}_{locale}"}


def r1_tree(locale, qs_updated):
    names = {"en": ("About R1", "Operational Guidance", "Quick Start", "R1 Unboxing Video",
                    "EDU Expansion Module", "Backup and Recovery"),
             "zh": ("关于R1", "操作指南", "快速开始", "R1开箱视频", "EDU扩展模块", "备份与恢复")}[locale]
    return {"code": 100, "data": {"locale": locale, "name": "R1", "path": "R1_developer", "type": 1,
        "directory": [
            node(names[0], "about_R1", 1135, locale, "2026-11-13 19:52:17"),
            node(names[1], "Operational_guidance", 1136, locale, "2026-05-20 17:54:28", [
                node(names[2], "quick_start", 1144, locale, qs_updated),
                node(names[3], "unboxing", 1249, locale, "2026-04-23 14:45:49"),
            ]),
            node(names[4], "edu_expansion", 1250, locale, "2026-05-27 17:21:05", [
                node(names[5], "Backup and Recovery", 1564, locale, "2026-09-15 09:58:06"),
            ]),
        ]}}


def teleop_tree():
    return {"code": 100, "data": {"locale": "en", "name": "Teleoperation", "path": "Teleoperation",
        "type": 1, "directory": [
            node("R1 Teleoperation", "r1_tele", 900, "en", "2026-08-01 10:00:00"),
            node("G1 Teleoperation", "g1_tele", 901, "en", "2026-08-01 10:00:00"),
        ]}}


def routes():
    r = {
        support.tree_url("R1_developer", "en"): r1_tree("en", "2026-06-30 15:01:46"),
        support.tree_url("R1_developer", "zh"): r1_tree("zh", "2026-10-02 11:00:00"),
        support.tree_url("Teleoperation", "en"): teleop_tree(),
        f"{CDN}/1135/en/27_1135_en": fixture_text("about_en.md"),
        f"{CDN}/1136/en/27_1136_en": "",
        f"{CDN}/1144/en/27_1144_en": fixture_text("quick_start_en.md"),
        f"{CDN}/1144/zh/27_1144_zh": fixture_text("quick_start_zh.md"),
        f"{CDN}/1249/en/27_1249_en": fixture_text("video_en.md"),
        f"{CDN}/1250/en/27_1250_en": "",
        f"{CDN}/1564/en/27_1564_en": fixture_text("backup_en.md"),
        f"{CDN}/900/en/27_900_en": fixture_text("teleop_r1.md"),
        f"{CDN}/901/en/27_901_en": fixture_text("teleop_g1.md"),
    }
    for nid in (1135, 1136, 1249, 1250, 1564):
        r.setdefault(f"{CDN}/{nid}/zh/27_{nid}_zh", "")
    return r


def collect(fetcher, existing=()):
    return support.collect(fetcher, existing, spaces_full=["R1_developer"],
                           spaces_filtered=["Teleoperation"], locales=["en", "zh"],
                           manifest=MANIFEST, log=lambda *_: None)


def test_collect_full_and_filtered_spaces():
    f = FakeFetcher(routes())
    recs = collect(f)
    keys = {r["key"] for r in recs if not r.get("excluded")}
    assert "R1_developer/Backup and Recovery/en" in keys
    assert "Teleoperation/r1_tele/en" in keys
    # mentions only the R1 *button* -> not about the R1 robot
    assert "Teleoperation/g1_tele/en" not in keys
    backup = next(r for r in recs if r["key"] == "R1_developer/Backup and Recovery/en")
    assert backup["breadcrumb"] == ["EDU Expansion Module"]
    assert backup["url"] == "https://support.unitree.com/home/en/R1_developer/Backup%20and%20Recovery"
    assert "dd if=/dev/sdc" in backup["content"]


def test_unchanged_pages_are_not_refetched():
    f1 = FakeFetcher(routes())
    first = collect(f1)
    f2 = FakeFetcher(routes())
    second = collect(f2, first)
    page_calls = [u for u in f2.calls if u.startswith(CDN)]
    assert page_calls == []  # only the trees were requested
    assert {r["key"] for r in second} == {r["key"] for r in first}


def test_space_failure_keeps_cached_pages():
    first = collect(FakeFetcher(routes()))
    broken = routes()
    del broken[support.tree_url("R1_developer", "en")]
    second = collect(FakeFetcher(broken), first)
    assert any(r["key"] == "R1_developer/Backup and Recovery/en" for r in second)


# ---------------------------------------------------------------------------
# Fallback: the page-list API refuses automated clients (HTTP 567)
# ---------------------------------------------------------------------------
MANIFEST = {"spaces": [
    {"space": "R1_developer", "group": 27, "pages": [
        [1135, "about_R1", -1, "About R1", "关于R1", "2026-11-13", "2026-11-13"],
        [1144, "quick_start", -1, "Quick Start", "快速开始", "2026-06-30", "2026-10-02"],
        [1250, "edu_expansion", -1, "EDU Expansion Module", "EDU拓展模块", "2026-05-27", "2026-03-30"],
        [1564, "Backup and Recovery", 2, "Backup and Recovery", "系统备份与恢复", "2026-09-15", "2026-09-15"],
    ]},
    {"space": "Teleoperation", "group": 14, "pages": [
        [900, "r1_tele", -1, "R1 Teleoperation", "R1 遥操作", "2026-08-01", "2026-08-01"],
        [901, "g1_tele", -1, "G1 Teleoperation", "G1 遥操作", "2026-08-01", "2026-08-01"],
    ]},
]}


def cdn_routes():
    r = routes()
    r["https://doc-cdn.unitree.com/14/900/en/14_900_en"] = fixture_text("teleop_r1.md")
    r["https://doc-cdn.unitree.com/14/901/en/14_901_en"] = fixture_text("teleop_g1.md")
    return r


def collect_manifest(fetcher, existing=()):
    return support.collect(fetcher, existing, spaces_full=["R1_developer"],
                           spaces_filtered=["Teleoperation"], locales=["en", "zh"],
                           manifest=MANIFEST, log=lambda *_: None)


API = "https://robot-api.unitree.com/"


def test_refused_api_falls_back_to_bundled_list():
    f = FakeFetcher(cdn_routes(), refuse=[API])
    recs = {r["key"]: r for r in collect_manifest(f) if not r.get("excluded")}
    backup = recs["R1_developer/Backup and Recovery/en"]
    assert "dd if=/dev/sdc" in backup["content"]
    assert backup["breadcrumb"] == ["EDU Expansion Module"]
    assert backup["list_source"] == "manifest"
    assert "Teleoperation/r1_tele/en" in recs and "Teleoperation/g1_tele/en" not in recs
    # the API was asked exactly once, then never again
    assert sum(u.startswith(API) for u in f.calls) == 1


def test_chinese_copy_only_fetched_when_newer():
    f = FakeFetcher(cdn_routes(), refuse=[API])
    keys = {r["key"] for r in collect_manifest(f)}
    assert "R1_developer/quick_start/zh" in keys          # zh updated later than en
    assert "R1_developer/Backup and Recovery/zh" not in keys
    assert "https://doc-cdn.unitree.com/27/1564/zh/27_1564_zh" not in f.calls


def test_conditional_requests_on_rerun():
    etags = {u: '"v1"' for u in cdn_routes() if u.startswith("https://doc-cdn")}
    first = collect_manifest(FakeFetcher(cdn_routes(), refuse=[API], etags=etags))
    f = FakeFetcher(cdn_routes(), refuse=[API], etags=etags)
    second = {r["key"]: r for r in collect_manifest(f, first)}
    assert f.not_modified >= 4                            # pages answered 304
    assert "dd if=/dev/sdc" in second["R1_developer/Backup and Recovery/en"]["content"]


def test_cdn_refusal_stops_and_keeps_cache():
    first = collect_manifest(FakeFetcher(cdn_routes(), refuse=[API]))
    f = FakeFetcher(cdn_routes(), refuse=[API, "https://doc-cdn.unitree.com/"])
    second = {r["key"]: r for r in collect_manifest(f, first)}
    cdn_calls = [u for u in f.calls if u.startswith("https://doc-cdn")]
    assert len(cdn_calls) == 1                            # stopped at the first refusal
    assert "dd if=/dev/sdc" in second["R1_developer/Backup and Recovery/en"]["content"]


def test_bundled_manifest_is_valid():
    m = support.load_manifest()
    spaces = {s["space"] for s in m["spaces"]}
    assert "R1_developer" in spaces and "R1-A_developer" in spaces
    tree = support.manifest_tree("R1_developer", "en")
    backup = next(t for t in tree if t["node"]["path"] == "Backup and Recovery")
    assert backup["parents"] == ["EDU Expansion Module"]
    assert backup["node"]["url"] == "https://doc-cdn.unitree.com/27/1564/en/27_1564_en"


def test_space_moved_to_always_included_is_fetched_again():
    etags = {u: '"v1"' for u in cdn_routes() if u.startswith("https://doc-cdn")}
    first = collect_manifest(FakeFetcher(cdn_routes(), refuse=[API], etags=etags))
    g1 = next(r for r in first if r["key"] == "Teleoperation/g1_tele/en")
    assert g1["excluded"] and g1["content"] == ""          # filtered out: no R1 mention
    f = FakeFetcher(cdn_routes(), refuse=[API], etags=etags)
    second = support.collect(f, first, spaces_full=["R1_developer", "Teleoperation"],
                             spaces_filtered=[], locales=["en", "zh"],
                             manifest=MANIFEST, log=lambda *_: None)
    g1 = next(r for r in second if r["key"] == "Teleoperation/g1_tele/en")
    assert not g1["excluded"] and "G1 teleoperation" in g1["content"]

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
                           log=lambda *_: None)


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

from conftest import fixture_text

from r1docs.relevance import is_r1_path, is_r1_text, r1_mentions
from r1docs.textproc import chunk_code, chunk_markdown, clean_markdown, detect_lang
from r1docs.tokenize import tokenize


def test_tokenize_keeps_robot_names_ips_and_key_combos():
    toks = tokenize("Connect the R1 to 192.168.123.164 and hold L2+B on the Dex3-1 hand")
    assert "r1" in toks
    assert "192.168.123.164" in toks
    assert "l2+b" in toks
    assert "dex3" in toks


def test_tokenize_splits_identifiers_but_keeps_whole():
    toks = tokenize("r1_loco_client.py LowCmd_ unitree_sdk2py")
    assert "r1_loco_client.py" in toks
    assert {"loco", "client", "low", "cmd"} <= set(toks)


def test_tokenize_chinese_bigrams():
    assert tokenize("阻尼模式") == ["阻尼", "尼模", "模式"]


def test_relevance_excludes_arm_and_buttons():
    assert is_r1_text("The R1 humanoid has 26 DOF")
    assert is_r1_text("python r1_loco_client_example.py")
    assert not is_r1_text("Support for the standalone R1-7A robotic arm")
    assert not is_r1_text("Press R1+X, then L1/R1 to switch")
    assert r1_mentions("R1-A and R1-EDU and R10") == 2


def test_r1_paths():
    assert is_r1_path("example/r1/high_level/r1_loco_client_example.cpp")
    assert is_r1_path("src/assets/robots/unitree_r1/r1_constants.py")
    assert is_r1_path("skills/r1d-chess/README.md")
    assert not is_r1_path("robots/r1_7a_description/R1_7a.urdf")
    assert not is_r1_path("example/g1/high_level/g1_loco_client.cpp")


def test_clean_markdown_removes_noise_and_keeps_content():
    text = clean_markdown(fixture_text("about_en.md"))
    assert "<style>" not in text and "width:500px" not in text
    assert "Note: Unitree Humanoid Robot Development Tips:" in text
    assert "!!!" not in text
    assert "Total DOF | 20 | 26" in text
    assert "0x200" in text and "<td>" not in text
    assert "192.168.123.164" in text


def test_video_pages_keep_link():
    text = clean_markdown(fixture_text("video_en.md"))
    assert "[video] https://doc-cdn.unitree.com/static/2026/4/23/36e4.mp4" in text


def test_chunks_follow_headings_not_code_comments():
    text = clean_markdown(fixture_text("backup_en.md"))
    chunks = chunk_markdown(text, doc_id="d", title="Backup and Recovery", base={"source": "support"})
    headings = [c["heading"] for c in chunks]
    assert "System Backup" in headings and "System Recovery" in headings
    # "# run on the host PC" is a shell comment inside a code block, not a heading
    assert not any("host PC" in h for h in headings)
    backup = next(c for c in chunks if c["heading"] == "System Backup")
    assert "sudo dd if=/dev/sdc" in backup["text"]
    assert backup["section_path"][0] == "Backup and Recovery"
    assert len({c["id"] for c in chunks}) == len(chunks)


def test_small_sections_are_merged():
    md = "# A\n\nshort\n\n## B\n\n" + "long text " * 40
    chunks = chunk_markdown(md, doc_id="d", title="T", base={})
    assert len(chunks) == 1
    assert "short" in chunks[0]["text"] and "long text" in chunks[0]["text"]


def test_chunk_code_windows():
    code = "\n".join(f"line {i}" for i in range(200))
    chunks = chunk_code(code, doc_id="d", title="f.py", base={}, window=80, overlap=10)
    assert [c["line_start"] for c in chunks] == [1, 71, 141]


def test_detect_lang():
    assert detect_lang("长按 L2+B 超过5秒切换到阻尼模式") == "zh"
    assert detect_lang("Hold L2+B for 5 seconds") == "en"

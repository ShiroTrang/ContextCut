# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from contextcut_ai import guide

EXPECTED = ["workflow", "editing-rules", "software", "games", "styles/gaming", "styles/vlog", "styles/montage", "styles/series",
            "patterns/irony-cut", "patterns/meanwhile", "patterns/beat-montage", "patterns/reaction-zoom", "patterns/subtitles"]
PRESETS = ["freeze_red", "freeze_bw", "flash", "glitch", "shake"]


def test_expected_topics():
    names = [t.name for t in guide.load_topics()]
    assert sorted(names) == sorted(EXPECTED)
    assert names[:3] == ["workflow", "editing-rules", "software"]


def test_every_topic_has_front_matter():
    for t in guide.load_topics():
        assert t.title and t.summary, t.name
        assert t.body.startswith("# "), t.name
        assert "\r" not in t.body


def test_find_topic_aliases():
    assert guide.find_topic("styles/gaming").name == "styles/gaming"
    assert guide.find_topic("gaming").name == "styles/gaming"
    assert guide.find_topic("gaming.md").name == "styles/gaming"
    assert guide.find_topic(" Patterns/Irony-Cut ").name == "patterns/irony-cut"
    assert guide.find_topic("irony-cut").name == "patterns/irony-cut"
    assert guide.find_topic("nope") is None


def test_editing_rules_cover_design_8_6():
    body = guide.find_topic("editing-rules").body
    for phrase in ["Chỉ chuyển khi có lý do", "trọn vẹn", "Nhân trước, quả sau", "Trong lúc đó:", "1,5 giây",
                   "giữa một từ", "Không bịa", "lố", "hạn mức"]:
        assert phrase in body, phrase


def test_scream_cut_guidance():
    pattern = "patterns/beat-montage"
    assert pattern in guide.instructions()
    rules = guide.find_topic("editing-rules").body
    assert pattern in rules and "tiếng hét" in rules and "tràng cười" in rules
    montage = guide.find_topic(pattern).body
    for phrase in ["track_map", "audio_stream", "at_f = end_f - (out_f - in_f)", "allow_cut", "gain_db"]:
        assert phrase in montage, phrase


def test_style_topics_vlog_and_montage():
    assert guide.find_topic("vlog").name == "styles/vlog"
    assert guide.find_topic("montage").name == "styles/montage"
    assert guide.find_topic("beat-montage").name == "patterns/beat-montage"
    vlog = guide.find_topic("styles/vlog").body
    for phrase in ["lời thoại", "get_transcript", "visual_preset", "[start_f, end_f)", "flash", "Content ID"]:
        assert phrase in vlog, phrase
    montage = guide.find_topic("styles/montage").body
    for phrase in ["beat_montage", "patterns/beat-montage", "tiếng hét", "tràng cười", "phản ứng thật", "[start_f, end_f)",
                   "không tính", "Không lặp `flash`", "Myinstants", "Content ID"]:
        assert phrase in montage, phrase
    for preset in PRESETS:
        assert f"`{preset}`" in montage, preset


def test_visual_preset_documented():
    software = guide.find_topic("software").body
    row = next(line for line in software.splitlines() if line.startswith("| `visual_preset`"))
    for phrase in ["`clip_id`", "`start_f`", "`end_f`", "`preset`", "`reason`", "không tính", "linked", "3 frame"]:
        assert phrase in row, phrase
    for preset in PRESETS:
        assert f"`{preset}`" in row, preset
    assert "`visual_preset`" in next(line for line in software.splitlines() if line.startswith("| `apply_operations`"))
    rules = guide.find_topic("editing-rules").body
    assert "visual_preset" in rules and "phản ứng thật" in rules and "flash" in rules


def test_new_style_prose_has_no_dash_colon_semicolon():
    for name in ["styles/vlog", "styles/montage"]:
        topic = guide.find_topic(name)
        assert "—" not in topic.body, name
        for line in topic.body.splitlines():
            prose = "".join(part for i, part in enumerate(line.split("`")) if i % 2 == 0)
            assert ":" not in prose and ";" not in prose, (name, line)


def test_software_explains_frames():
    body = guide.find_topic("software").body
    for phrase in ["[start_f, end_f)", "base_revision", "stale_cursor", "frame × den / num", "linked"]:
        assert phrase in body, phrase


def test_instructions_short():
    text = guide.instructions()
    assert len(text) <= 1500
    assert "get_guide" in text and "Mở ContextCut trước" in text
    assert not text.startswith("---")


def test_index_lists_all_topics():
    index = guide.index_text()
    for name in EXPECTED:
        assert f"- {name}:" in index


def test_guide_dir_env_override(tmp_path, monkeypatch):
    (tmp_path / "instructions.md").write_text("Ngắn.\n", encoding="utf-8")
    (tmp_path / "x.md").write_bytes("---\r\ntitle: X\r\nsummary: s\r\n---\r\n# X\r\nthân\r\n".encode())
    monkeypatch.setenv("CONTEXTCUT_GUIDE_DIR", str(tmp_path))
    [topic] = guide.load_topics()
    assert (topic.name, topic.title, topic.summary, topic.body) == ("x", "X", "s", "# X\nthân\n")
    assert guide.instructions() == "Ngắn."


def test_guide_covers_transcripts_and_subtitles():
    instructions = guide.instructions()
    for phrase in ["get_transcript", "add_subtitles"]:
        assert phrase in instructions, phrase
    assert "Chưa nghe lời thoại" not in instructions
    workflow = guide.find_topic("workflow").body
    for phrase in ["transcribe", "get_job", "get_transcript", "add_subtitles", "dung lượng"]:
        assert phrase in workflow, phrase
    software = guide.find_topic("software").body
    for phrase in ["track_map", "clear_subtitles", "uppercase", "speakers.json", "Lưu project trước", "on=\"source\""]:
        assert phrase in software, phrase

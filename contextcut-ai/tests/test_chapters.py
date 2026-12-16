# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from contextcut_ai import outline
from contextcut_ai.chapters import export_chapters, frames_for_seconds, propose_outline, timestamp

FPS60 = {"num": 60, "den": 1}


def tl(duration_f, fps=FPS60, guides=None):
    return {"fps": fps, "sequence": {"duration_f": duration_f}, "guides": guides or []}


def span(start, end, day, rec="a.mkv", src=0):
    return {"start_f": start, "end_f": end, "day": day, "recording": rec, "src_in_f": src}


def seg(seg_id, title, ranges, status="approved"):
    return {"id": seg_id, "title": title, "status": status, "ranges": [
        {"recording": r, "start_f": s, "end_f": e} for r, s, e in ranges]}


def test_ntsc_timestamps_are_integer_exact():
    fps = (30000, 1001)
    assert frames_for_seconds(10, fps) == 300  # 299.7 -> 300
    assert timestamp(17982, fps) == "09:59"  # 599.9994 s, floor
    assert timestamp(17983, fps) == "10:00"
    assert timestamp(108000, (30000, 1001)) == "1:00:03"


def test_days_only_and_first_is_zero():
    spans = [span(0, 3600, 1), span(3600, 7200, 2, src=3600), span(7200, 10800, 3, src=7200)]
    out = export_chapters(tl(10800), None, spans)
    assert out["ready"] is True
    assert out["text"].splitlines() == ["00:00 Ngày 1", "01:00 Ngày 2", "02:00 Ngày 3"]
    assert [c["kind"] for c in out["chapters"]] == ["day"] * 3


def test_events_follow_actual_cuts_trim_reuse_and_skip_rejected():
    # Timeline: day1 src 0-6000 at 0; day2 rec b src 1000-4000 at 6000; reuse of a src 600-1800 at 9000.
    spans = [span(0, 6000, 1), span(6000, 9000, 2, rec="b.mkv", src=1000), span(9000, 10200, 2, src=600)]
    data = {"segments": [
        seg("s1", "Xây cối xay\ngió", [("a.mkv", 1200, 2400)]),            # in span 1 at 1200, reused at 9600
        seg("s2", "Bị creeper nổ", [("b.mkv", 0, 1600), ("a.mkv", 100000, 100500)]),  # trimmed: starts at 6000
        seg("s3", "Cắt bỏ", [("b.mkv", 3000, 3500)], status="rejected"),
        seg("s4", "Không còn", [("a.mkv", 50000, 51000)]),
        seg("s5", "Đề xuất", [("a.mkv", 3000, 4000)], status="proposed"),
    ]}
    out = export_chapters(tl(10200), data, spans)
    titles = [(c["timestamp"], c["title"], c["kind"]) for c in out["chapters"]]
    assert titles == [("00:00", "Ngày 1", "day"), ("00:20", "Xây cối xay gió", "event"),
                      ("01:40", "Ngày 2 · Bị creeper nổ", "event")]
    assert out["ready"] is True
    assert any("Không còn" in w for w in out["warnings"])
    assert any("đề xuất" in w for w in out["warnings"])
    assert "Cắt bỏ" not in out["text"]


def test_cross_session_same_title_deduped():
    spans = [span(0, 3000, 1), span(3000, 6000, 1, rec="b.mkv"), span(6000, 9000, 2, src=3000)]
    data = {"segments": [seg("x", "Trận rồng", [("a.mkv", 1200, 3000)]),
                         seg("y", "Trận rồng", [("b.mkv", 0, 3000)])]}
    out = export_chapters(tl(9000), data, spans)
    assert [c["title"] for c in out["chapters"]] == ["Ngày 1", "Trận rồng", "Ngày 2"]


def test_close_chapters_merge_and_short_last_dropped_not_ready():
    spans = [span(0, 300, 1), span(300, 1200, 2, src=300)]  # day 2 only 5 s after day 1
    out = export_chapters(tl(1200), None, spans)
    assert out["ready"] is False
    assert len(out["chapters"]) == 1 and out["chapters"][0]["start_f"] == 0
    assert any("YouTube" in w for w in out["warnings"])


def test_final_chapter_too_short_is_dropped():
    spans = [span(0, 1200, 1), span(1200, 2400, 2, src=1200), span(2400, 3600, 3, src=2400), span(3600, 3900, 4, src=3600)]
    out = export_chapters(tl(3900), None, spans)
    assert [c["title"] for c in out["chapters"]] == ["Ngày 1", "Ngày 2", "Ngày 3"]
    assert out["ready"] is True


def test_guides_and_intro_when_no_day():
    guides = [{"f": 1200, "comment": "Chương: Hang\nđộng", "category": 0}, {"f": 2400, "comment": "Hook", "category": 0},
              {"f": 3000, "comment": "chapter: Kết", "category": 0}]
    spans = [span(0, 4200, None)]
    out = export_chapters(tl(4200, guides=guides), None, spans)
    assert out["text"].splitlines() == ["00:00 Mở đầu", "00:20 Hang động", "00:50 Kết"]


def test_event_snaps_to_zero_when_within_10s():
    spans = [span(0, 3600, None), span(3600, 7200, 2, src=3600)]
    data = {"segments": [seg("h", "Mở màn", [("a.mkv", 120, 600)]), seg("k", "Kết", [("a.mkv", 6000, 7000)])]}
    out = export_chapters(tl(7200), data, spans)
    assert out["chapters"][0] == {**out["chapters"][0], "start_f": 0, "title": "Mở màn", "timestamp": "00:00"}
    assert [c["title"] for c in out["chapters"]] == ["Mở màn", "Ngày 2", "Kết"]


def test_propose_outline_valid_and_chronological():
    spans = [span(0, 600, 2, src=5000), span(600, 1200, 2, src=5600), span(1200, 1800, None, src=0),
             span(1800, 2400, 1, rec="b.mkv", src=100), span(2400, 2430, 1, rec="b.mkv", src=9000)]
    segments = propose_outline(spans, FPS60)
    assert [s["id"] for s in segments] == ["day-1", "day-2"]
    assert segments[0]["ranges"] == [{"recording": "b.mkv", "start_f": 100, "end_f": 700, "note": ""}]
    assert segments[1]["ranges"] == [{"recording": "a.mkv", "start_f": 5000, "end_f": 6200, "note": ""}]
    assert all(s["status"] == "proposed" for s in segments)
    assert outline.validate({"version": 1, "title": "", "game": "minecraft-create", "segments": segments}) == []

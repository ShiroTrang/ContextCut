# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import copy

from contextcut_ai import captions

FPS = 50.0  # 1 frame = 20 ms


def seg(speaker, words, track=2, flags=None):
    """words: [(chữ, frame đầu, frame cuối[, p])] đã ở frame timeline (như các câu đã kẹp của add_subtitles)."""
    ws = [{"w": w[0], "start_f": w[1], "end_f": w[2], "p": w[3] if len(w) > 3 else 0.9} for w in words]
    return {"recording": "4", "track": track, "speaker": speaker, "start_f": ws[0]["start_f"], "end_f": ws[-1]["end_f"],
            "text": " ".join(w[0] for w in words), "words": ws, "partial": False, "flags": flags or []}


def even(text, start=0, step=15, dur=12, pause_at=None, pause=0):
    """Từ đều nhau (khoảng hở cố định 3 frame); `pause` frame chèn trước từ thứ `pause_at`."""
    out = []
    for i, w in enumerate(text.split()):
        a = start + i * step + (pause if pause_at is not None and i >= pause_at else 0)
        out.append((w, a, a + dur))
    return out


def texts(segments):
    return [line["text"] for line in captions.build_lines(segments, FPS, keep_words=True)]


def test_split_avoids_connector_at_line_end():
    # cân độ dài nhất là ngắt sau "và"; dời một từ để "và" mở dòng sau
    assert texts([seg("Nhan", even("ê tụi mày coi chừng cái hố đó và đừng có nhảy xuống dưới đó nha"))]) == [
        "ê tụi mày coi chừng cái hố đó", "và đừng có nhảy xuống dưới đó nha"]


def test_split_avoids_orphan_particle_at_line_start():
    # cân độ dài nhất là ngắt trước "ơi"; tiểu từ ở lại với lời gọi
    assert texts([seg("Nhan", even("nhanh lên nhanh lên nè thằng khoa ơi nó tới sát sau lưng mày rồi đó"))]) == [
        "nhanh lên nhanh lên nè thằng khoa ơi", "nó tới sát sau lưng mày rồi đó"]


def test_real_pause_still_beats_phrase_rule():
    words = even("ê tụi mày coi chừng cái hố đó và đừng có nhảy xuống dưới đó nha", pause_at=9, pause=20)
    assert texts([seg("Nhan", words)]) == ["ê tụi mày coi chừng cái hố đó và", "đừng có nhảy xuống dưới đó nha"]


def test_review_flags_only_fast_or_uncertain_lines():
    fast = seg("Nhan", even("chạy lẹ lên tụi mày ơi nó tới rồi", step=5, dur=5))  # 33 ký tự trong 0,9 s
    calm = seg("Nhan", even("ừ để tao coi", start=200))
    guess = seg("Nhan", [(w, a, b, 0.25 if w == "lâu" else 0.9)
                         for w, a, b in even("bán đầu lâu được ba trăm đô", start=400)])  # ASR đoán "lâu", p thấp
    segments = [fast, calm, guess]
    lines = captions.build_lines(segments, FPS, keep_words=True)
    assert [line["text"] for line in lines] == ["chạy lẹ lên tụi mày ơi nó tới rồi", "ừ để tao coi",
                                                "bán đầu lâu được ba trăm đô"]
    before, seg_before = copy.deepcopy(lines), copy.deepcopy(segments)
    review = captions.review_lines(lines, segments, FPS)
    assert review == [
        {"index": 0, "cps": 36.7, "reasons": ["fast_reading"]},
        {"index": 2, "cps": 13.2, "reasons": ["low_conf"], "words": [{"w": "lâu", "start_f": 430, "end_f": 442, "p": 0.25}]},
    ]
    assert lines == before and segments == seg_before  # không sửa chữ, không sửa giờ


def test_review_finds_evidence_in_merged_overlap_line():
    nhan = seg("Nhan", [("ơi", 50, 60), ("chạy", 60, 75), ("đi", 75, 100)])
    ban = seg("bạn bè", [("ơi", 62, 80, 0.2), ("chờ", 80, 120)], track=3)
    lines = captions.build_lines([nhan, ban], FPS, keep_words=True)
    assert [line["text"] for line in lines] == ["– ơi chạy đi\n– ơi chờ"]
    assert captions.review_lines(lines, [nhan, ban], FPS) == [
        {"index": 0, "cps": 12.1, "reasons": ["low_conf"], "words": [{"w": "ơi", "start_f": 62, "end_f": 80, "p": 0.2}]}]


def test_review_uses_words_left_after_clipping_and_flag_fallback():
    # câu mang cờ low_conf nhưng từ p thấp đã bị kẹp khỏi khoảng: các từ còn lại đều chắc → không cờ
    clipped = seg("Nhan", even("tao đang ở dưới hầm"), flags=["low_conf"])
    assert captions.review_lines(captions.build_lines([clipped], FPS, keep_words=True), [clipped], FPS) == []
    # transcript không có p mà câu có cờ low_conf → vẫn báo, không có bằng chứng từ
    no_p = seg("Nhan", [(w, a, b, None) for w, a, b in even("mua cái ly")], flags=["low_conf"])
    [item] = captions.review_lines(captions.build_lines([no_p], FPS, keep_words=True), [no_p], FPS)
    assert item["reasons"] == ["low_conf"] and "words" not in item


def test_review_caps_evidence_to_lowest_p():
    words = [(w, a, b, 0.1 + i * 0.03) for i, (w, a, b) in enumerate(even("một hai ba bốn năm sáu bảy"))]
    s = seg("Nhan", words)
    [item] = captions.review_lines(captions.build_lines([s], FPS, keep_words=True), [s], FPS, max_words=3)
    assert [w["w"] for w in item["words"]] == ["một", "hai", "ba"]

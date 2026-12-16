# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""day_hud: phân tích chữ Day/Ngày chặt và cache theo frame, không cần model hay ffmpeg."""

from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from contextcut_ai.analysis import day_hud  # noqa: E402
from contextcut_ai.vision import FrameError  # noqa: E402


@pytest.mark.parametrize("text, day", [
    ("Local Difficulty: 2.25 // 0.00 (Day 2)", 2),
    ("(Day 3)", 3),
    ("day: 12", 12),
    ("Ngày 7", 7),
    ("NGAY 4", 4),
])
def test_parse_ok(text, day):
    got = day_hud.parse_day([(text, 0.95)])
    assert got["status"] == "ok" and got["day"] == day


@pytest.mark.parametrize("text", ["Today 2", "Day two", "Dav 2", "Day 2.5", "Day 2a", "Holiday 3", ""])
def test_parse_rejects(text):
    got = day_hud.parse_day([(text, 0.99)])
    assert got["day"] is None and got["status"] == "no_match"


def test_parse_low_confidence_keeps_raw():
    got = day_hud.parse_day([("(Day 5)", 0.4)])
    assert got == dict(got, day=None, raw_day=5, status="low_confidence")


def test_parse_ambiguous():
    got = day_hud.parse_day([("(Day 2)", 0.9), ("Day 3", 0.95)])
    assert got["status"] == "ambiguous" and got["day"] is None and got["candidates"] == [2, 3]


def test_parse_same_value_twice_ok():
    assert day_hud.parse_day([("Day 2", 0.8), ("(Day 2)", 0.9)])["day"] == 2


def test_parse_day_zero_preserved():
    got = day_hud.parse_day([("(Day 0)", 0.9)])
    assert got["day"] == 0 and got["status"] == "day_zero"


@pytest.mark.parametrize("params", [
    dict(frames=[]), dict(frames=list(range(121))), dict(frames=[-1]), dict(frames=[1.5]),
    dict(frames=[1], rect=[0.9, 0.5, 0.5, 0.1]), dict(frames=[1], fps={"num": 0, "den": 1}),
])
def test_validate_rejects(params):
    base = dict(fps={"num": 60, "den": 1}, frames=[1])
    with pytest.raises(day_hud.DayHudError):
        day_hud._validate(base | params)


class Fake:
    """extract ghi JPEG trắng; ocr trả văn bản theo frame nguồn hiện tại."""

    def __init__(self, texts):
        self.texts, self.extracted, self.ocr_calls, self.current = texts, [], 0, []

    def extract(self, path, indices, fps, width, out):
        out.mkdir(parents=True, exist_ok=True)
        result = {}
        for s in indices:
            self.extracted.append(s)
            if self.texts.get(s) is FrameError:
                result[s] = FrameError(f"hỏng {s}")
                continue
            p = out / f"{s}-{width}.jpg"
            cv2.imwrite(str(p), np.full((108, 192, 3), 255, np.uint8))
            result[s] = p
        self.current = list(indices)
        return result

    def ocr(self, crop):
        assert crop.shape[0] >= day_hud.MIN_CROP_HEIGHT
        s = self.current.pop(0) if self.current else None
        # pop theo thứ tự batch: scan OCR lần lượt từng frame
        while s is not None and self.texts.get(s) is FrameError:
            s = self.current.pop(0) if self.current else None
        self.ocr_calls += 1
        text = self.texts.get(s)
        return [] if text is None else [(text, 0.93)]


def _params(tmp_path, frames, **kw):
    return dict(path=str(tmp_path / "Gaming.mkv"), hash="abc", recording="gaming", companion=str(tmp_path / "c"),
                fps={"num": 30, "den": 1}, frames=frames, **kw)


def test_scan_and_resume(tmp_path):
    # project 30 fps, nguồn 60 fps: frame project f → nguồn 2f
    fake = Fake({2 * 18300: "Local Difficulty: 1.5 // 0.00 (Day 2)", 2 * 27630: "(Day 3)", 2 * 10: "F3 off"})
    kw = dict(ocr=fake.ocr, extract=fake.extract, source_fps=Fraction(60), source_size=(1920, 1080))
    out = day_hud.scan(_params(tmp_path, [18300, 27630, 10]), lambda *a, **k: None, **kw)
    by = {s["source_f"]: s for s in out["samples"]}
    assert by[18300]["day"] == 2 and by[27630]["day"] == 3 and by[10]["status"] == "no_match"
    assert by[18300]["source_index"] == 36600 and by[18300]["lines"][0]["text"].endswith("(Day 2)")
    assert out["days_seen"] == [2, 3] and out["cached"] == 0
    # không giữ ảnh, không đụng recordings.json
    assert not list(Path(out["cache"]).parent.glob("frames-*"))
    assert not list(tmp_path.rglob("recordings.json"))
    # chạy lại: lấy cache, không trích/OCR thêm; frame mới chỉ đọc phần thiếu
    calls = fake.ocr_calls
    again = day_hud.scan(_params(tmp_path, [27630, 18300, 5]), lambda *a, **k: None, **kw)
    assert fake.ocr_calls == calls + 1 and again["cached"] == 2
    assert [s["source_f"] for s in again["samples"]] == [27630, 18300, 5]
    # đổi rect → cache khác
    other = day_hud.scan(_params(tmp_path, [18300], rect=[0.25, 0.55, 0.2, 0.08]), lambda *a, **k: None, **kw)
    assert other["cache"] != out["cache"] and other["cached"] == 0


def test_scan_frame_error_not_cached(tmp_path):
    fake = Fake({20: FrameError, 40: "(Day 9)"})
    kw = dict(ocr=fake.ocr, extract=fake.extract, source_fps=Fraction(60), source_size=(1920, 1080))
    out = day_hud.scan(_params(tmp_path, [10, 20]), lambda *a, **k: None, **kw)
    by = {s["source_f"]: s for s in out["samples"]}
    assert by[10]["status"] == "error" and by[10]["day"] is None
    assert by[20]["day"] == 9
    again = day_hud.scan(_params(tmp_path, [10, 20]), lambda *a, **k: None, **kw)
    assert again["cached"] == 1


def test_f3_requires_complete_number_and_closing_parenthesis():
    # Two adjacent digits at three UI scales. Cropped digits must never become a shorter day.
    blank = np.zeros((8, 1), np.uint8)
    bitmap = np.hstack([day_hud._PREFIX, np.pad(day_hud._DIGITS[2], ((0, 1), (0, 0))), blank,
                        np.pad(day_hud._DIGITS[3], ((0, 1), (0, 0))), blank,
                        np.pad(day_hud._CLOSE, ((0, 1), (0, 0)))])
    for scale in (1, 2, 4):
        pixels = np.kron(bitmap, np.ones((scale, scale), np.uint8)) * 220
        crop = cv2.cvtColor(pixels, cv2.COLOR_GRAY2RGB)
        crop[:, :, 2] //= 2  # nền làm giảm kênh lam nhưng chữ vẫn sáng
        assert day_hud.parse_day(day_hud._pixel_day(crop))["day"] == 23
        assert day_hud._pixel_day(crop[:, :-scale]) == []

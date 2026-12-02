# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import shutil
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from contextcut_ai.analysis import video_scan
from contextcut_ai.analysis.events import make_event
from contextcut_ai.game_presets import GamePreset
from contextcut_ai.paths import ToolMissing, find_tool


@pytest.fixture
def ffmpeg():
    try:
        find_tool("ffprobe")
        return find_tool("ffmpeg")
    except ToolMissing as exc:
        pytest.skip(str(exc))


def _drawtext(ffmpeg, folder):
    filters = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, check=True).stdout
    if b" drawtext " not in filters:
        return None
    font = ""
    for path in (Path("C:/Windows/Fonts/arial.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")):
        if path.is_file():
            shutil.copyfile(path, folder / "video-test.ttf")
            font = ":fontfile=video-test.ttf"
            break
    return f"drawtext=text=YOU DIED:fontsize=72:fontcolor=white:x=(w-tw)/2:y=(h-th)/2{font}"


def test_video_scan_cut_color_ocr_and_unicode(ffmpeg, tmp_path):
    folder = tmp_path / "bản ghi thử"
    folder.mkdir()
    path = folder / "quét khung.mkv"
    label = _drawtext(ffmpeg, folder) or "drawbox=x=160:y=150:w=320:h=60:color=white:t=fill"
    filters = ("testsrc2=s=640x360:r=30:d=3[a];"
               f"color=c=red:s=640x360:r=30:d=5,{label}:enable='gte(t,2)*lt(t,3)'[b];"
               "[a][b]concat=n=2:v=1:a=0")
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", filters,
                    "-c:v", "ffv1", str(path)], cwd=folder, check=True, capture_output=True)
    preset = GamePreset.model_validate({
        "id": "test", "name": "Bản thử",
        "events": [
            {"id": "red", "kind": "death", "label": "Đỏ",
             "detector": {"type": "color", "rect": [0, 0, 1, 1], "hue": [340, 20],
                          "hue_fraction_min": 0.35, "min_duration_s": 1}},
            {"id": "text", "kind": "death", "label": "Chữ",
             "detector": {"type": "ocr", "rect": [0.2, 0.2, 0.6, 0.6], "keywords": ["YOU DIED"],
                          "min_duration_s": 60}},
        ],
    })

    def fake_ocr(frame):
        assert frame.shape == (216, 384, 3)
        red = frame[..., 0] > 240
        white = (frame > 240).all(axis=-1)
        return [("You D!ed!", 0.9), ("Chữ khác", 0.99)] if red.mean() > 0.9 and white.any() else []

    progress = []
    events = video_scan.scan(path, preset, report=progress.append, ocr=fake_ocr)
    cut, = [event for event in events if event["kind"] == "scene_cut"]
    assert cut["start_s"] == pytest.approx(3, abs=0.6)
    color, text = [event for event in events if event["kind"] == "death"]
    assert color["start_s"] == pytest.approx(3, abs=0.6)
    assert color["end_s"] == 8
    assert text["start_s"] == 5
    assert text["end_s"] == 6
    assert text["score"] == 0.72
    assert text["detail"] == {"event": "text", "label": "Chữ", "text": "You D!ed!"}
    assert progress[0] == 0 and progress == sorted(progress) and progress[-1] <= 1

    with closing(video_scan.iter_frames(path, 2, 638, hwaccel=None)) as frames:
        stamp, frame = next(frames)
        assert stamp == 0 and frame.shape == (358, 638, 3) and frame.dtype == np.uint8


@pytest.mark.parametrize(("resume_s", "rect", "expected"), [
    (80, [0, 0, 1, 1], [(10, 80)]),
    (30, [0, 0, 1, 1], []),
    (90, [0, 0, 1, 1], [(10, 83)]),
    (80, [0, 0, 0, 1], [(0, 83)]),
])
def test_video_scan_absent_ocr(ffmpeg, tmp_path, resume_s, rect, expected):
    path = tmp_path / "hud.mkv"
    filters = ("color=c=black:s=64x48:r=2:d=83,"
               f"drawbox=c=white:t=fill:enable='lt(t,10)+gte(t,{resume_s})'")
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", filters,
                    "-c:v", "ffv1", str(path)], check=True, capture_output=True)
    preset = GamePreset.model_validate({
        "id": "test", "name": "Bản thử", "scan": {"width": 64},
        "events": [
            {"id": "hud", "kind": "death", "label": "Mất HUD", "score": 0.8,
             "detector": {"type": "ocr", "rect": rect, "keywords": ["INVENTORY"], "every_s": 2,
                          "absent": True, "min_duration_s": 60}},
        ],
    })

    def fake_ocr(crop):
        assert crop.size
        return [("2 Inventory", 0.5)] if crop.mean() > 240 else [("Chữ khác", 0.99)]

    events = video_scan.scan(path, preset, ocr=fake_ocr)
    assert [event for event in events if event["kind"] == "death"] == [
        make_event("death", start, end, peak_s=start, score=0.8, event="hud", label="Mất HUD", absent=True)
        for start, end in expected
    ]


def test_auto_falls_back_only_before_first_frame_and_closes(monkeypatch):
    from io import BytesIO

    processes = []

    class Process:
        def __init__(self, cmd, **kwargs):
            self.stdout = BytesIO(b"" if "-hwaccel" in cmd else bytes(12))
            self.code = 1 if "-hwaccel" in cmd else None
            self.killed = False
            processes.append(self)

        def wait(self):
            return self.code

        def poll(self):
            return self.code

        def kill(self):
            self.killed = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stdout.close()

    monkeypatch.setattr(video_scan.subprocess, "Popen", Process)
    monkeypatch.setattr(video_scan.paths, "find_tool", lambda name: name)
    monkeypatch.setattr(video_scan.media, "probe", lambda path: SimpleNamespace(
        video=SimpleNamespace(width=2, height=2)))
    with closing(video_scan.iter_frames("fake.mkv", 2, 2)) as frames:
        stamp, frame = next(frames)
        assert stamp == 0 and frame.shape == (2, 2, 3)
    cuda, cpu = processes
    assert not cuda.killed and cpu.killed
    assert all(process.stdout.closed for process in processes)


@pytest.mark.parametrize(("text", "keyword", "matched"), [
    ("YOU DIED!", "YOU DIED", True),
    ("OUDIED", "YOU DIED", True),
    ("ShiroDayoo was slain by Ignivorus", "SLAIN BY", True),
    ("ShiroDayoo was slan by Ignivorus", "SLAIN BY", True),
    ("ShiroDayoo was slaxin by Ignivorus", "SLAIN BY", True),
    ("Respawn", "RESPAWN", True),
    ("DEADLINE 3 DAYS", "YOU DIED", False),
    ("Quandaden", "DEAD", False),
    ("Press F3 now", "F3", False),
])
def test_ocr_keyword_matching(text, keyword, matched):
    lines = [(text, 0.9)]
    result = video_scan._ocr_match(lines, [video_scan._normalize(keyword)], 0.8)
    assert result == (lines[0] if matched else None)


def test_ocr_engine_options_and_pixel_boxes(monkeypatch):
    sizes = []

    class Engine:
        def __init__(self, *, det_limit_type, det_limit_side_len):
            assert det_limit_type == "max"
            sizes.append(det_limit_side_len)

        def __call__(self, image, *, use_cls):
            assert use_cls is False
            assert image.flags.c_contiguous
            assert image[0, 0].tolist() == [3, 2, 1]
            return [([[40, 10], [60, 35], [50, 60], [10, 50]], "RESPAWN", 0.9)], None

    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=Engine))
    video_scan.rapid_ocr.cache_clear()
    video_scan.rapid_ocr_boxes.cache_clear()
    try:
        frame = np.full((64, 64, 3), (1, 2, 3), dtype=np.uint8)
        assert video_scan.rapid_ocr()(frame) == [("RESPAWN", 0.9)]
        assert video_scan.rapid_ocr(640) is video_scan.rapid_ocr(640)
        assert video_scan.rapid_ocr_boxes()(frame) == [("RESPAWN", 0.9, (10.0, 10.0, 60.0, 60.0))]
        assert sizes == [480, 640, 960]
    finally:
        video_scan.rapid_ocr.cache_clear()
        video_scan.rapid_ocr_boxes.cache_clear()


@pytest.mark.parametrize("target", ["ocr", "audio_template"])
def test_confirmation_keeps_only_nearby_hits(monkeypatch, target):
    detector = {"type": "ocr", "rect": [0, 0, 1, 1], "keywords": ["YOU DIED"]}
    if target == "audio_template":
        detector = {"type": "audio_template", "role": "game", "template": "chết.wav"}
    preset = GamePreset.model_validate({
        "id": "test", "name": "Bản thử", "scan": {"fps": 1},
        "events": [
            {"id": "red", "kind": "death", "label": "Đỏ", "min_gap_s": 10,
             "confirm": {"event": "witness", "within_s": 2},
             "detector": {"type": "color", "rect": [0, 0, 1, 1], "hue": [340, 20]}},
            {"id": "witness", "kind": "death", "label": "Xác nhận", "detector": detector},
        ],
    })

    def frames(*args):
        for t in range(10):
            rgb = (255, 0, 0) if t in (1, 8) else (255, 255, 255) if t == 4 else (0, 0, 0)
            yield t, np.full((2, 2, 3), rgb, dtype=np.uint8)

    monkeypatch.setattr(video_scan, "iter_frames", frames)
    monkeypatch.setattr(video_scan.media, "probe", lambda path: SimpleNamespace(duration_s=10))

    def ocr(frame):
        return [("YOU DIED", 0.9)] if (frame == 255).all() else []

    evidence = [make_event("death", 4, 5, event="witness")] if target == "audio_template" else None
    events = video_scan.scan("fake.mkv", preset, ocr=ocr, template_hits=evidence)
    red, = [event for event in events if event["detail"].get("event") == "red"]
    assert (red["start_s"], red["end_s"]) == (1, 2)


@pytest.mark.parametrize(("threshold", "gap", "starts"), [
    (0.5, 2.0, [2, 5, 8]),
    (0.65, 2.0, [2, 5]),
    (0.5, 0.0, [1, 2, 3, 5, 8]),
])
def test_scene_cut_threshold_and_gap(monkeypatch, threshold, gap, starts):
    preset = GamePreset.model_validate({"id": "test", "name": "Bản thử",
                                        "scan": {"scene_cut_min": threshold, "scene_cut_min_gap_s": gap}})
    frame = np.zeros((2, 2, 3), dtype=np.uint8)
    angles = np.cumsum([0, 0.8, 1.0, 0.9, 1.0, 0.8])
    histograms = iter(np.column_stack((np.cos(angles), np.sin(angles))))
    monkeypatch.setattr(video_scan, "iter_frames", lambda *args: ((t, frame) for t in (0, 1, 2, 3, 5, 8)))
    monkeypatch.setattr(video_scan, "_histogram", lambda *args: next(histograms))
    monkeypatch.setattr(video_scan.media, "probe", lambda path: SimpleNamespace(duration_s=10))
    events = video_scan.scan("fake.mkv", preset)
    assert [(event["start_s"], event["peak_s"], event["end_s"]) for event in events] == [
        (start, start, start + 0.5) for start in starts
    ]
    assert next(event["score"] for event in events if event["start_s"] == 2) == 0.678


@pytest.mark.slow
def test_real_ocr(ffmpeg, tmp_path):
    pytest.importorskip("rapidocr_onnxruntime", exc_type=ImportError)
    label = _drawtext(ffmpeg, tmp_path)
    if not label:
        pytest.skip("FFmpeg thiếu bộ lọc drawtext")
    path = tmp_path / "khung OCR.mkv"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color=c=black:s=640x360:r=2:d=1,{label}", "-c:v", "ffv1", str(path)],
                   cwd=tmp_path, check=True, capture_output=True)
    with closing(video_scan.iter_frames(path, 2, 640, hwaccel=None)) as frames:
        _, frame = next(frames)
        assert any("YOU DIED" in text.upper() and confidence > 0.5
                   for text, confidence in video_scan.rapid_ocr()(frame))

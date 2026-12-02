# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import shutil
import subprocess
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

from contextcut_ai.analysis import video_scan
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
             "detector": {"type": "ocr", "rect": [0.2, 0.2, 0.6, 0.6], "keywords": ["YOU DIED"]}},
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


def test_auto_falls_back_only_before_first_frame_and_closes(monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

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

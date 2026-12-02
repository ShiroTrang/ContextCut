# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

from contextcut_ai.analysis import video_scan

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import preset_scan  # noqa: E402


@pytest.mark.parametrize(("options", "expected_fps", "expected_width"), [
    ([], 0.2, 1280),
    (["--fps", "1.5", "--width", "640"], 1.5, 640),
])
def test_preset_scan_reads_each_frame_once(tmp_path, monkeypatch, options, expected_fps, expected_width):
    recording = tmp_path / "bản ghi.mkv"
    out = tmp_path / "kết quả"
    frames = [np.full((10, 14, 3), (255, 0, 0), dtype=np.uint8) for _ in range(2)]
    recognized = []

    def iter_frames(path, fps, width, *, start_s, end_s):
        assert (path, fps, width, start_s, end_s) == (recording, expected_fps, expected_width, 60, 70)
        yield 60, frames[0]
        yield 60 + 1 / fps, frames[1]

    def ocr_boxes(*, max_side):
        assert max_side == 960

        def ocr(frame):
            assert frame is frames[len(recognized)]
            recognized.append(frame)
            # Tâm ở (4, 3) thuộc ô thứ hai theo đúng biên cắt số nguyên của lưới.
            return [("Respawn!", 0.9, (2, 2, 6, 4)), ("Góc", 0.87654, (12, 9, 14, 10))]

        return ocr

    monkeypatch.setattr(video_scan, "iter_frames", iter_frames)
    monkeypatch.setattr(video_scan, "rapid_ocr_boxes", ocr_boxes)
    assert preset_scan.main(["--recording", str(recording), "--out", str(out), "--start", "60", "--end", "70",
                             *options]) == 0
    assert len(recognized) == 2
    with (out / "text.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.reader(file))
    assert rows[0] == ["t_s", "cell", "text", "conf", "x0", "y0", "x1", "y1"]
    assert len(rows) == 5
    for i, stamp in enumerate(("60.000", f"{60 + 1 / expected_fps:.3f}")):
        assert rows[2 * i + 1] == [stamp, "r2c2", "Respawn!", "0.9000", "0.1429", "0.2000", "0.4286", "0.4000"]
        assert rows[2 * i + 2] == [stamp, "r3c3", "Góc", "0.8765", "0.8571", "0.9000", "1.0000", "1.0000"]
    with (out / "color.csv").open(encoding="utf-8", newline="") as file:
        color_rows = list(csv.reader(file))
    assert len(color_rows) == 21
    assert color_rows[1] == ["60.000", "full", "1.000000", "0.212600", "1.000000"]
    last = preset_scan.minute_stamp(60 + 1 / expected_fps)
    assert (out / "text_summary.txt").read_text(encoding="utf-8").splitlines() == [
        "số lần\tđầu\tcuối\tô\tchữ chuẩn hoá", f"2\t01:00\t{last}\tr3c3\tGÓC", f"2\t01:00\t{last}\tr2c2\tRESPAWN",
    ]

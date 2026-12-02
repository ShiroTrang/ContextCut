# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Quét chữ và màu theo lưới để chọn vùng dò cho preset game."""

from __future__ import annotations

import argparse
import csv
import math
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TextSeen:
    first: float
    last: float
    count: int = 0
    cells: set[str] = field(default_factory=set)


def minute_stamp(seconds: float) -> str:
    minutes, remainder = divmod(int(seconds), 60)
    return f"{minutes:02d}:{remainder:02d}"


def cells(height: int, width: int, grid: int) -> Iterator[tuple[str, slice, slice]]:
    for row in range(grid):
        for col in range(grid):
            yield (f"r{row + 1}c{col + 1}", slice(row * height // grid, (row + 1) * height // grid),
                   slice(col * width // grid, (col + 1) * width // grid))


def scan(recording: Path, start: float, end: float | None, fps: float, out: Path, grid: int, width: int = 1280) -> int:
    from contextcut_ai.analysis import video_scan

    ocr = video_scan.rapid_ocr_boxes(max_side=960)
    seen: dict[str, TextSeen] = {}
    out.mkdir(parents=True, exist_ok=True)
    last_report = time.monotonic()
    count = 0

    with ((out / "text.csv").open("w", newline="", encoding="utf-8") as text_file,
          (out / "color.csv").open("w", newline="", encoding="utf-8") as color_file,
          closing(video_scan.iter_frames(recording, fps, width, start_s=start, end_s=end)) as frames):
        text_rows, color_rows = csv.writer(text_file), csv.writer(color_file)
        text_rows.writerow(("t_s", "cell", "text", "conf", "x0", "y0", "x1", "y1"))
        color_rows.writerow(("t_s", "cell", "mean_saturation", "mean_luma", "red_fraction"))
        for stamp, frame in frames:
            count += 1
            height, frame_width = frame.shape[:2]
            if grid > min(height, frame_width):
                raise ValueError(f"Lưới {grid}×{grid} quá lớn với khung {frame_width}×{height}.")
            stamp_csv = f"{stamp:.3f}"
            hue, saturation, _ = video_scan._hsv(frame)
            red_mask = ((hue >= 340) | (hue <= 20)) & (saturation > 0.4)
            grid_cells = list(cells(height, frame_width, grid))
            for cell, ys, xs in [("full", slice(None), slice(None)), *grid_cells]:
                r, g, b = frame[ys, xs].mean(axis=(0, 1)) / 255
                luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
                color_rows.writerow((stamp_csv, cell, f"{saturation[ys, xs].mean():.6f}",
                                     f"{luma:.6f}", f"{red_mask[ys, xs].mean():.6f}"))
            for value, confidence, (x0, y0, x1, y1) in ocr(frame):
                center_x = min(frame_width - 1, max(0, math.floor((x0 + x1) / 2)))
                center_y = min(height - 1, max(0, math.floor((y0 + y1) / 2)))
                cell = next(cell for cell, ys, xs in grid_cells
                            if ys.start <= center_y < ys.stop and xs.start <= center_x < xs.stop)
                box = (x0 / frame_width, y0 / height, x1 / frame_width, y1 / height)
                text_rows.writerow((stamp_csv, cell, value, f"{confidence:.4f}",
                                    *(f"{min(1, max(0, coord)):.4f}" for coord in box)))
                normalized = video_scan._normalize(value)
                if normalized:
                    entry = seen.setdefault(normalized, TextSeen(stamp, stamp))
                    entry.last = stamp
                    entry.count += 1
                    entry.cells.add(cell)
            now = time.monotonic()
            if now - last_report >= 10:
                print(f"Đã quét {count} khung, tới {minute_stamp(stamp)}.", flush=True)
                last_report = now

    with (out / "text_summary.txt").open("w", encoding="utf-8") as summary:
        summary.write("số lần\tđầu\tcuối\tô\tchữ chuẩn hoá\n")
        for normalized, entry in sorted(seen.items(), key=lambda item: (-item[1].count, item[0])):
            if entry.count >= 2:
                regions = ",".join(sorted(entry.cells))
                summary.write(f"{entry.count}\t{minute_stamp(entry.first)}\t{minute_stamp(entry.last)}\t"
                              f"{regions}\t{normalized}\n")
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recording", required=True, type=Path, help="đường dẫn bản ghi")
    parser.add_argument("--start", type=float, default=0.0, help="mốc bắt đầu theo giây")
    parser.add_argument("--end", type=float, help="mốc kết thúc theo giây, mặc định đến hết bản ghi")
    parser.add_argument("--fps", type=float, default=0.2, help="số khung quét mỗi giây")
    parser.add_argument("--width", type=int, default=1280, help="chiều rộng khung quét theo pixel")
    parser.add_argument("--out", required=True, type=Path, help="thư mục ghi kết quả")
    parser.add_argument("--grid", type=int, default=3, help="số hàng và số cột của lưới OCR")
    args = parser.parse_args(argv)
    if not math.isfinite(args.fps) or args.fps <= 0 or args.grid < 1 or args.width < 1:
        parser.error("--fps, --grid và --width phải lớn hơn 0")
    if not math.isfinite(args.start) or args.start < 0 or (
        args.end is not None and (not math.isfinite(args.end) or args.end <= args.start)
    ):
        parser.error("--start phải từ 0 trở lên và --end phải lớn hơn --start")
    try:
        count = scan(args.recording, args.start, args.end, args.fps, args.out, args.grid, args.width)
    except ImportError:
        parser.error("Chưa cài thư viện dò khoảnh khắc. Chạy uv sync --directory contextcut-ai --extra moments "
                     "và giữ các --extra đã cài trước đó.")
    print(f"Đã quét {count} khung. Kết quả ở {args.out}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

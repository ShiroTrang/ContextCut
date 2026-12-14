# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Refine a rough audio match with repeated, simultaneous fades to black."""
from __future__ import annotations

import math
import re
import subprocess
from fractions import Fraction
from pathlib import Path
from statistics import median

from .. import media, paths
from .pov_sync import NoMatch

BLACK = 17.0  # limited-range 8-bit luma, black = 16
SEARCH_S = 0.5
MAX_WINDOWS = 24


def _luma(path: Path, report, *, start: float | None = None, fps: Fraction | None = None) -> list[tuple[float, float]]:
    # Cheap pass on keyframes only. Decode full frames just around likely black transitions.
    keys = start is None
    options = ["-skip_frame", "nokey"] if keys else ["-ss", f"{start:.9f}", "-t", "5"]
    filters = ("scale=160:90" if keys else f"fps={fps}:start_time=0,scale=320:180")
    filters += ",format=yuv420p,signalstats,metadata=mode=print:key=lavfi.signalstats.YAVG:file=-"
    cmd = [paths.find_tool("ffmpeg"), "-v", "error", "-nostdin", "-threads", "4", *options,
           "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-vf", filters, "-f", "null", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=media.NO_WINDOW) as proc:
        try:
            while True:
                report()
                try:
                    data, _ = proc.communicate(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        if proc.returncode:
            raise NoMatch("Không đọc được hình để kiểm tra mốc đồng bộ.")
    return [(float(t), float(y)) for t, y in re.findall(rb"pts_time:(\S+)\s+lavfi.signalstats.YAVG=(\S+)", data)]


def _windows(samples: list[tuple[float, float]]) -> list[float]:
    # Skip long dark runs, never count the same transition twice.
    times = [t for (prev, y0), (t, y) in zip(samples, samples[1:])
             if y0 > BLACK + 2 and y <= BLACK and 0 < t - prev <= 3]
    if len(times) <= MAX_WINDOWS:
        return times
    return [times[round(i * (len(times) - 1) / (MAX_WINDOWS - 1))] for i in range(MAX_WINDOWS)]


def _edges(samples, fps, first):
    # Require visible content before the fade and at least 1/4 s of black.
    run = max(2, math.ceil(fps / 4))
    values = [y for _, y in samples]
    return [first + i for i in range(run, len(values) - run + 1)
            if values[i - 1] > BLACK >= values[i] and max(values[i:i + run]) <= BLACK
            and max(values[max(0, i - round(fps)):i]) > BLACK + 2]


def _agree(pairs: list[tuple[int, int]], fps: Fraction) -> dict:
    if len(pairs) < 4:
        raise NoMatch("Không đủ bốn lần chuyển cảnh chung để kiểm tra độ trễ tiếng.")
    center = round(median(b - a for a, b in pairs))
    good = [(a, b) for a, b in pairs if abs(b - a - center) <= 1]
    # Players can trigger a solo fade. Allow just one interior outlier with strong
    # support on both sides, never discard an endpoint to hide clock drift.
    if (len(good) < 4 or good[-1][0] - good[0][0] < 60 * fps
            or (len(good) != len(pairs) and
                (len(good) < 6 or len(good) != len(pairs) - 1 or good[:2] != pairs[:2] or good[-2:] != pairs[-2:]))):
        raise NoMatch("Các lần chuyển cảnh không thống nhất trong một frame.")
    return {"offset_s": float(center / fps), "visual_anchors": [{"main_f": a, "friend_f": b} for a, b in good],
            "visual_rejected": [{"main_f": a, "friend_f": b} for a, b in pairs if (a, b) not in good]}


def refine(main: Path, friend: Path, rough: float, fps: Fraction, report) -> dict:
    def scan():
        report("tìm các lần chuyển sang màn đen", progress=0.0)

    times = _windows(_luma(main, scan))
    if len(times) < 4:
        raise NoMatch("Không đủ mốc chuyển cảnh để kiểm tra độ trễ tiếng.")
    pairs = []
    for i, t in enumerate(times):
        def tick():
            report(f"kiểm tra hình hai góc {i + 1}/{len(times)}", progress=(i + 1) / (len(times) + 1))

        left = max(0, round((t - 4) * fps))
        edges = _edges(_luma(main, tick, start=float(left / fps), fps=fps), fps, left)
        if len(edges) != 1 or (pairs and edges[0] - pairs[-1][0] < 5 * fps):
            continue
        a = edges[0]
        expected = a + rough * float(fps)
        if expected < 0:
            continue
        right = max(0, round(expected - 2 * fps))
        other = _edges(_luma(friend, tick, start=float(right / fps), fps=fps), fps, right)
        hits = [b for b in other if abs(b - expected) <= SEARCH_S * fps]
        if len(hits) == 1:
            pairs.append((a, hits[0]))
    return _agree(pairs, fps)

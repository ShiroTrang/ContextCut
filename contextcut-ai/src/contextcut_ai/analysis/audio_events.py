# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Tìm đỉnh âm lượng và đoạn im chung của các track lời."""

from __future__ import annotations

import math
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np

from .. import paths
from ..media import NO_WINDOW
from .events import Event, make_event, merge_close


def read_audio(path: str | Path, stream_index: int | None, sr: int = 16000,
               *, heartbeat: Callable[[], None] | None = None) -> np.ndarray:
    """Đọc stream theo chỉ số tuyệt đối của ffprobe (None: stream tiếng đầu tiên), trả mẫu mono float32."""
    stream = "0:a:0" if stream_index is None else f"0:{stream_index}"
    cmd = [paths.find_tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path),
           "-map", stream, "-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW) as process:
        try:
            while True:
                try:
                    output, errors = process.communicate(timeout=1 if heartbeat is not None else None)
                    break
                except subprocess.TimeoutExpired:
                    heartbeat()
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, cmd, output, errors)
    return np.frombuffer(output, dtype="<f4")


def loudness_db(samples: np.ndarray, sr: int, hop_s: float = 0.05, win_s: float = 0.1) -> np.ndarray:
    """RMS theo dBFS, khung j căn giữa tại j·hop_s."""
    if not len(samples):
        return np.empty(0, dtype=np.float32)
    hop, win = round(sr * hop_s), round(sr * win_s)
    if hop < 1 or win < 1:
        raise ValueError("Bước và cửa sổ âm lượng phải dài ít nhất một mẫu")
    padded = np.pad(samples, (win // 2, (win - 1) // 2))
    windows = np.lib.stride_tricks.sliding_window_view(padded, win)[::hop]
    power = np.einsum("ij,ij->i", windows, windows, dtype=np.float64) / win
    return (10 * np.log10(np.maximum(power, 1e-12))).astype(np.float32)


def _runs(mask: np.ndarray) -> Iterator[tuple[int, int]]:
    """Các khoảng nửa mở có điều kiện đúng liên tiếp."""
    edges = np.flatnonzero(np.diff(mask, prepend=False, append=False))
    return zip(edges[::2], edges[1::2], strict=True)


def reactions(db: np.ndarray, hop_s: float, role: str, jump_db: float = 9.0, floor_db: float = -35.0,
              baseline_s: float = 60.0, percentile: float = 70.0, min_dur_s: float = 0.15,
              min_gap_s: float = 1.5) -> list[Event]:
    voiced = db >= floor_db
    levels = db[voiced]
    if len(levels) * hop_s < 2 - 1e-9:
        return []

    times = np.arange(len(db)) * hop_s
    speech_times = times[voiced]
    # Tính nền trên lưới một giây rồi nội suy về các khung âm lượng.
    grid = np.arange(math.ceil(times[-1]) + 1)
    starts = np.searchsorted(speech_times, grid - baseline_s / 2 - 1e-9)
    ends = np.searchsorted(speech_times, grid + baseline_s / 2 + 1e-9, side="right")
    track_level = np.percentile(levels, percentile)
    grid_levels = [np.percentile(levels[start:end], percentile) if (end - start) * hop_s >= 2 - 1e-9 else track_level
                   for start, end in zip(starts, ends, strict=True)]
    baseline = np.interp(times, grid, grid_levels)
    over = db - baseline
    events = []
    for start, end in _runs((over >= jump_db) & voiced):
        if (end - start) * hop_s < min_dur_s - 1e-9:
            continue
        peak = start + int(np.argmax(db[start:end]))
        over_db = float(over[peak])
        events.append(make_event("reaction", start * hop_s, end * hop_s, peak * hop_s,
                                 min(1.0, over_db / 18), role, db=float(db[peak]), over_db=over_db))
    return merge_close(events, min_gap_s)


def silences(dbs: list[np.ndarray], hop_s: float, thresh_db: float = -45.0, min_s: float = 4.0) -> list[Event]:
    length = min(map(len, dbs), default=0)
    if not length:
        return []
    quiet = np.ones(length, dtype=bool)
    for db in dbs:
        quiet &= db[:length] < thresh_db
    return [make_event("silence", start * hop_s, end * hop_s)
            for start, end in _runs(quiet) if (end - start) * hop_s >= min_s - 1e-9]

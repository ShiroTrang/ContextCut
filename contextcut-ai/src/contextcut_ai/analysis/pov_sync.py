# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Đo độ lệch nguồn giữa hai bản ghi có âm thanh chung."""

from __future__ import annotations

import math
import subprocess
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING

from .. import media, paths

if TYPE_CHECKING:
    import numpy as np

Anchor = tuple[int, "np.ndarray", float]
RATE = 4000
WINDOW = 2 * RATE
BLOCK = 4 * WINDOW
REGIONS = 24
EDGE_WINDOWS = 6
MIN_POWER = WINDOW * 1e-10
PEAK_GAP = round(0.08 * RATE)
MIN_SCORE = 0.23
UNIQUE_RATIO = 0.83
MAX_SPREAD = 0.007


class NoMatch(ValueError):
    """Âm thanh không đủ bằng chứng cho một độ lệch cố định."""


class AudioJitter(NoMatch):
    """Strong common audio with variable latency. Never save this estimate on its own."""

    def __init__(self, rough_s: float, anchors: int, confidence: float):
        super().__init__("Các vùng âm thanh cho độ lệch khác nhau. Cần kiểm tra hình hoặc chọn mốc tay.")
        self.rough_s = rough_s
        self.anchors = anchors
        self.confidence = confidence


def _blocks(path: Path, stream: int, heartbeat: Callable[[], None]) -> Iterator[np.ndarray]:
    import numpy as np

    # Giữ PTS theo gốc container, kể cả khi stream tiếng xuất hiện sau hình.
    cmd = [paths.find_tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", "1",
           "-copyts", "-start_at_zero", "-i", str(path), "-map", f"0:{stream}", "-vn",
           "-af", f"aresample={RATE}:async=1:first_pts=0,highpass=f=105", "-ac", "1", "-f", "f32le", "-"]
    # Đọc pipe ở luồng riêng để chủ động hủy ngay cả khi ffmpeg chưa xuất âm thanh.
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=media.NO_WINDOW) as process, ThreadPoolExecutor(max_workers=1) as reader:
        assert process.stdout is not None
        try:
            while True:
                heartbeat()
                read = reader.submit(process.stdout.read, 4 * BLOCK)
                while True:
                    try:
                        data = read.result(timeout=1)
                        break
                    except TimeoutError:
                        heartbeat()
                if not data:
                    break
                yield np.frombuffer(data, dtype="<f4")
            if process.wait():
                raise NoMatch(f"Không giải mã được luồng âm thanh {stream} của {path.name}.")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def _templates(blocks: Iterator[np.ndarray], duration: float) -> list[Anchor]:
    import numpy as np

    # Giữ vùng mạnh nhất trong mỗi nhóm và giữ riêng hai mép để dò phần giao ngắn.
    width = max(1, math.ceil(duration * RATE / (WINDOW * REGIONS))) if 0 < duration < math.inf else 1
    regions: dict[int, Anchor] = {}
    edges: dict[int, Anchor] = {}
    last: deque[Anchor | None] = deque(maxlen=EDGE_WINDOWS)
    position = 0
    for block in blocks:
        for start in range(0, len(block) - WINDOW + 1, WINDOW):
            index = position // WINDOW + start // WINDOW
            audio = block[start:start + WINDOW]
            pattern = audio - audio.mean()
            power = float(np.dot(pattern, pattern))
            if power <= MIN_POWER or not math.isfinite(power):
                last.append(None)
                continue
            candidate = (index * WINDOW, pattern, power)
            if index < EDGE_WINDOWS:
                edges[index] = candidate
            last.append(candidate)
            while index // width >= REGIONS:
                width *= 2
                retained = sorted(regions.values(), key=lambda value: value[2])
                regions = {value[0] // WINDOW // width: value for value in retained}
            region = index // width
            if region not in regions or power > regions[region][2]:
                regions[region] = candidate
        position += len(block)
    anchors = {value[0]: value for value in (*regions.values(), *edges.values(), *last) if value is not None}
    return sorted(anchors.values(), key=lambda value: value[0])


def _matches(anchors: list[Anchor], blocks: Iterator[np.ndarray]) -> list[tuple[float, float]]:
    import numpy as np
    from scipy.fft import irfft, next_fast_len, rfft

    size = next_fast_len(BLOCK + WINDOW - 1, real=True)
    templates = np.stack([samples / math.sqrt(power) for _, samples, power in anchors])
    spectra = rfft(templates, n=size).conj()
    peaks: list[list[tuple[float, float]]] = [[] for _ in anchors]
    tail = np.empty(0, dtype=np.float32)
    position = 0
    for block in blocks:
        signal = np.concatenate((tail, block))
        count = len(signal) - WINDOW + 1
        if count <= 0:
            tail = signal
            continue
        start = position
        position += count
        tail = signal[-(WINDOW - 1):].copy()
        energy = np.r_[0.0, np.cumsum(signal * signal, dtype=np.float64)]
        sums = np.r_[0.0, np.cumsum(signal, dtype=np.float64)]
        power = energy[WINDOW:] - energy[:-WINDOW] - (sums[WINDOW:] - sums[:-WINDOW]) ** 2 / WINDOW
        valid = power > MIN_POWER
        if not valid.any():
            continue
        norm = np.sqrt(np.maximum(power, MIN_POWER))
        # Các điểm đầu ra ứng với cửa sổ nằm trọn trong khối, kể cả phần nối hai khối.
        correlations = irfft(rfft(signal, n=size) * spectra, n=size)[:, :count]
        scores = np.abs(correlations) / norm
        scores[:, ~valid] = 0
        for row, best in zip(scores, peaks, strict=True):
            for _ in range(2):
                index = int(row.argmax())
                score = float(row[index])
                if score < MIN_SCORE * UNIQUE_RATIO:
                    break
                # Nội suy quanh đỉnh để tránh buộc kết quả vào lưới mẫu.
                delta = 0.0
                if 0 < index < count - 1:
                    left, right = row[index - 1], row[index + 1]
                    curvature = 2 * score - left - right
                    if curvature > 0:
                        delta = float(np.clip(0.5 * (right - left) / curvature, -0.5, 0.5))
                best.append((score, start + index + delta))
                best.sort(reverse=True)
                best[:] = [best[0]] + [entry for entry in best[1:] if abs(entry[1] - best[0][1]) >= PEAK_GAP][:1]
                row[max(0, index - PEAK_GAP + 1):index + PEAK_GAP] = 0
    matches = []
    for (start, _, _), best in zip(anchors, peaks, strict=True):
        if best and best[0][0] >= MIN_SCORE and (len(best) == 1 or best[1][0] < UNIQUE_RATIO * best[0][0]):
            score, at = best[0]
            matches.append(((at - start) / RATE, score))
    return matches


def _consensus(matches: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Loại tối đa một tiếng game lặp ở xa khi ít nhất chín vùng khác khớp rõ."""
    if len(matches) < 3:
        raise NoMatch("Không tìm thấy đủ vùng âm thanh chung, rõ và duy nhất để đồng bộ POV.")
    if len(matches) >= 10:
        center = median(at for at, _ in matches)
        strength = median(score for _, score in matches)
        # Giữ các đỉnh gần nhau để phát hiện trôi đồng hồ hoặc nhảy PTS, dù điểm yếu.
        kept = [(at, score) for at, score in matches if abs(at - center) < 1.0 or score >= 0.8 * strength]
        if len(kept) == len(matches) - 1:
            matches = kept
    offsets = [at for at, _ in matches]
    if max(offsets) - min(offsets) > MAX_SPREAD:
        raise NoMatch("Các vùng âm thanh cho độ lệch khác nhau. Hãy chọn mốc chung bằng tay.")
    return matches


def measure(main: Path, main_stream: int, friend: Path, friend_stream: int,
            report: Callable[..., None]) -> dict[str, float | int]:
    """Trả độ lệch theo quy ước giây nguồn bạn = giây nguồn Nhan + offset_s."""
    try:
        import numpy  # noqa: F401
        import scipy.fft  # noqa: F401
    except ImportError as error:
        raise RuntimeError("Đồng bộ POV cần NumPy và SciPy. Cài extra moments của contextcut-ai.") from error

    report("đọc thông tin âm thanh POV", progress=0.0)
    try:
        main_duration = media.probe(main).duration_s
        friend_duration = media.probe(friend).duration_s
    except (subprocess.CalledProcessError, ValueError) as error:
        raise NoMatch("Không đọc được thông tin bản ghi để đồng bộ POV.") from error
    reverse = 0 < friend_duration < main_duration
    if reverse:
        main, friend = friend, main
        main_stream, friend_stream = friend_stream, main_stream
        main_duration, friend_duration = friend_duration, main_duration

    def scan(path: Path, stream: int, duration: float, stage: str, start: float, span: float) -> Iterator[np.ndarray]:
        elapsed = 0.0

        def heartbeat() -> None:
            fraction = min(elapsed / duration, 1.0) if duration > 0 else 0.0
            report(stage, progress=start + span * fraction)

        for block in _blocks(path, stream, heartbeat):
            yield block
            elapsed += len(block) / RATE

    anchors = _templates(scan(main, main_stream, main_duration, "chọn vùng âm thanh", 0.04, 0.18), main_duration)
    if len(anchors) < 3:
        raise NoMatch("Bản ghi có quá ít vùng có tiếng để đồng bộ POV.")
    matches = _matches(anchors, scan(friend, friend_stream, friend_duration, "đối chiếu âm thanh", 0.22, 0.75))
    try:
        matches = _consensus(matches)
    except NoMatch:
        # A narrow cluster can locate the same event, but voice chat can trail the picture.
        if len(matches) >= 4:
            offsets, scores = zip(*matches, strict=True)
            if max(offsets) - min(offsets) <= 0.1 and median(scores) >= 0.5:
                rough = median(offsets)
                raise AudioJitter(-rough if reverse else rough, len(matches), min(1.0, median(scores))) from None
        raise
    offsets, scores = zip(*matches, strict=True)
    report("đã đối chiếu các vùng âm thanh POV", progress=1.0)
    offset = median(offsets)
    return {"offset_s": -offset if reverse else offset,
            "confidence": min(1.0, median(scores)), "anchors": len(matches)}

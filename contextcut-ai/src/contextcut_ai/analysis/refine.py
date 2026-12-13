# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Tinh chỉnh ranh giới lời nói bằng năng lượng trên track sạch (Mic/Discord riêng của OBS).

Đưa đầu và cuối câu về biên của chuỗi khung có tiếng dài ít nhất 80 ms trong cửa sổ tìm kiếm ±0,3 s. Ngưỡng dựa
trên cả nền ồn (p10) và mức lời nói lớn (p97) quanh câu để bỏ qua tiếng thở hoặc tiếng lách cách ngắn trên mic có cổng ồn.
"""

from __future__ import annotations

from math import ceil

import numpy as np

HOP_S = 0.01
WIN_S = 0.02
STRETCHED_WORD_MIN_S = 2.0
WORD_SILENCE_MIN_S = 1.0
WORD_VOICE_MAX_S = 1.2
WORD_EDGE_S = 0.4
VAD_PAD_S = 0.2


def envelope(audio: np.ndarray, sr: int = 16000, hop_s: float = HOP_S, win_s: float = WIN_S) -> np.ndarray:
    """Mức RMS (dBFS) mỗi `hop_s`; khung j căn giữa tại j·hop_s."""
    hop, win = int(sr * hop_s), int(sr * win_s)
    padded = np.pad(audio.astype(np.float32), (win // 2, win // 2))
    n = len(audio) // hop
    squares = np.concatenate(([0.0], np.cumsum(padded.astype(np.float64) ** 2)))
    idx = np.arange(n) * hop
    rms = np.sqrt((squares[idx + win] - squares[idx]) / win)
    return (20 * np.log10(rms + 1e-9)).astype(np.float32)


def refine_stretched_word(env: np.ndarray, start: float, end: float,
                          regions: list[tuple[float, float]], prev_end: float | None = None) -> tuple[float, float]:
    """Co một đầu từ Parakeet khi cả năng lượng lẫn VAD xác nhận khoảng lặng dài."""
    if end - start < STRETCHED_WORD_MIN_S or not regions:
        return start, end

    first = max(0, round(start / HOP_S))
    last = min(len(env), round(end / HOP_S))
    samples = env[first:last]
    if len(samples) < round(STRETCHED_WORD_MIN_S / HOP_S):
        return start, end
    floor = float(np.percentile(samples, 10))
    peak = float(np.max(samples))
    if peak - floor < 12.0:
        return start, end

    threshold = max(floor + 12.0, peak - 25.0)
    voiced = samples >= threshold
    edges = np.flatnonzero(np.diff(voiced, prepend=False, append=False))
    runs = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= round(0.08 / HOP_S)]
    if not runs:
        return start, end

    # Đuôi từ trước đôi khi lấn qua mốc chung. Chỉ bỏ phần lấn ngắn, liền tiếng với từ trước.
    # Khi khoảng lặng được mở ra, refine_track sẽ tinh chỉnh lại cuối từ trước.
    tail = round(0.1 / HOP_S)
    if (prev_end == start and len(runs) > 1 and runs[0][0] == 0 and runs[0][1] <= tail
            and first >= tail and np.all(env[first - tail:first] >= threshold)):
        runs = runs[1:]

    onset = max(start, round((first + runs[0][0]) * HOP_S, 3))
    offset = min(end, round((first + runs[-1][1]) * HOP_S, 3))
    if offset - onset > WORD_VOICE_MAX_S or not any(a < offset and onset < b for a, b in regions):
        return start, end

    # VAD có thể phủ thêm đệm quanh tiếng, hoặc chạm đuôi từ liền trước/ngay sau mốc cũ.
    if onset - start >= WORD_SILENCE_MIN_S and end - offset <= WORD_EDGE_S:
        silence_start, silence_end = start + WORD_EDGE_S, onset - VAD_PAD_S
        new_start, new_end = onset, end
    elif onset - start <= WORD_EDGE_S and end - offset >= WORD_SILENCE_MIN_S:
        silence_start, silence_end = offset + VAD_PAD_S, end - WORD_EDGE_S
        new_start, new_end = start, offset
    else:
        return start, end
    if any(a < silence_end and silence_start < b for a, b in regions):
        return start, end
    return new_start, new_end


def refine_edges(env: np.ndarray, start: float, end: float, window_s: float = 0.3, hop_s: float = HOP_S,
                 margin_db: float = 12.0, floor_s: float = 5.0, min_run_s: float = 0.08) -> tuple[float, float]:
    """Đưa `start` về chỗ bắt đầu có tiếng và `end` về chỗ hết tiếng gần nhất trong ±`window_s`; không thấy ranh giới
    rõ (tiếng liên tục, nền ồn quá to) thì giữ nguyên."""
    n = len(env)
    if n == 0:
        return start, end
    w = int(round(window_s / hop_s))
    mid = min(n - 1, max(0, int(round((start + end) / 2 / hop_s))))
    lo, hi = max(0, mid - int(floor_s / hop_s)), min(n, mid + int(floor_s / hop_s))
    local = env[lo:hi]
    floor = float(np.percentile(local, 10))
    if float(np.percentile(local, 95)) - floor < margin_db:
        return start, end
    threshold = max(floor + margin_db, float(np.percentile(local, 97)) - 25.0)

    i0 = min(n - 1, max(0, int(round(start / hop_s))))
    k0 = min(n - 1, max(0, int(round(end / hop_s)) - 1))
    min_run = ceil(min_run_s / hop_s)
    # Thêm đủ khung ngoài cửa sổ tìm kiếm để kiểm độ dài chuỗi chạm mép cửa sổ.
    first = max(0, min(i0, k0) - w - min_run)
    last = min(n, max(i0, k0) + w + min_run + 1)
    voiced = env[first:last] >= threshold
    edges = np.flatnonzero(np.diff(voiced, prepend=False, append=False))
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a < min_run:
            voiced[a:b] = False

    i0, k0, n = i0 - first, k0 - first, len(voiced)
    onset = None
    if voiced[i0]:
        j = i0
        while j > max(0, i0 - w) and voiced[j - 1]:
            j -= 1
        if j > max(0, i0 - w) or j == 0:
            onset = j
    else:
        for j in range(i0, min(n, i0 + w + 1)):
            if voiced[j]:
                onset = j
                break

    offset = None
    if voiced[k0]:
        k = k0
        while k < min(n - 1, k0 + w) and voiced[k + 1]:
            k += 1
        if k < min(n - 1, k0 + w) or k == n - 1:
            offset = k
    else:
        for k in range(k0, max(-1, k0 - w - 1), -1):
            if voiced[k]:
                offset = k
                break

    new_start = round((first + onset) * hop_s, 3) if onset is not None else start
    new_end = round((first + offset) * hop_s, 3) if offset is not None else end
    if new_end <= new_start:
        return start, end
    return new_start, new_end

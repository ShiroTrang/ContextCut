# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Dò mẫu âm thanh game bằng tương quan chuẩn hoá trên log-mel."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .events import Event, make_event


def load_template(path: str | Path, sr: int) -> np.ndarray:
    """Đọc mẫu mono và đổi về cùng tần số lấy mẫu với track."""
    import librosa

    samples, _ = librosa.load(path, sr=sr, mono=True)
    return samples


def template_events(samples: np.ndarray, sr: int, template: np.ndarray, threshold: float, role: str, kind: str,
                    event_id: str | None = None, min_gap_s: float = 1.0) -> list[Event]:
    if not len(template) or len(samples) < len(template):
        return []
    import librosa
    from scipy.signal import correlate, find_peaks

    hop = max(1, round(0.01 * sr))
    n_fft = 1 << (max(1, round(0.025 * sr)) - 1).bit_length()

    def mel(audio: np.ndarray) -> np.ndarray:
        if len(audio) < n_fft:
            audio = np.pad(audio, (0, n_fft - len(audio)))
        return librosa.feature.melspectrogram(y=audio, sr=sr, n_fft=n_fft, hop_length=hop, n_mels=64, center=False)

    reference = mel(template)
    # Nén dải động nhưng giảm trọng số của các dải gần mức nhiễu.
    floor = float(reference.max()) * 0.01
    if not floor or reference.shape[1] < 2:
        return []
    np.log1p(reference / floor, out=reference)
    reference -= reference.mean(axis=1, keepdims=True)
    reference_energy = float(np.sum(reference ** 2))
    if reference_energy == 0:
        return []
    track = mel(samples)
    track /= floor
    np.log1p(track, out=track)
    length = reference.shape[1]
    count = (len(samples) - len(template)) // hop + 1
    numerator = np.zeros(count)
    local_energy = np.zeros(count)
    for band, pattern in zip(track, reference, strict=True):
        numerator += correlate(band, pattern, mode="valid", method="fft")[:count]
        sums = np.r_[0, np.cumsum(band, dtype=np.float64)]
        squared = np.r_[0, np.cumsum(band ** 2, dtype=np.float64)]
        local_energy += squared[length:length + count] - squared[:count]
        local_energy -= (sums[length:length + count] - sums[:count]) ** 2 / length

    norm = np.sqrt(reference_energy * np.maximum(local_energy, 0))
    scores = np.divide(numerator, norm, out=np.zeros_like(numerator), where=norm > 0)
    # Hai biên cũng có thể là vị trí khớp, kể cả khi track chỉ dài bằng mẫu.
    peaks, _ = find_peaks(np.r_[-np.inf, scores, -np.inf], height=threshold,
                          distance=max(1, math.ceil(min_gap_s * sr / hop)))
    duration = len(template) / sr
    detail = {"event": event_id} if event_id is not None else {}
    events = []
    for index in peaks - 1:
        start = index * hop / sr
        events.append(make_event(kind, start, start + duration, start + duration / 2,
                                 min(1.0, scores[index]), role, **detail))
    return events

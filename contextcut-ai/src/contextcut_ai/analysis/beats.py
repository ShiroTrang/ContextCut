# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Dò phách theo thời gian nguồn và lưu kết quả theo hash của file nhạc."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from .. import media, paths

VERSION = 1
SAMPLE_RATE = 22050


def cache_path(path: str | Path) -> Path:
    return paths.data_dir() / "beats" / f"{media.fast_hash(path)}.json"


def load(path: str | Path) -> dict | None:
    try:
        result = json.loads(cache_path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    if isinstance(result, dict) and result.get("version") == VERSION:
        return result
    return None


def _write_cache(target: Path, result: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, encoding="utf-8", delete=False) as output:
            temp = Path(output.name)
            json.dump(result, output, ensure_ascii=False, allow_nan=False)
        os.replace(temp, target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _meter(strengths: list[float]) -> tuple[int, int]:
    def score(meter: int, phase: int) -> float:
        strong = strengths[phase::meter]
        rest = [s for i, s in enumerate(strengths) if i % meter != phase]
        if not strong or not rest:
            return float("-inf")
        return round(sum(strong) / len(strong) - sum(rest) / len(rest), 12)

    _, meter, neg_phase = max((score(m, p), m, -p) for m in (4, 3, 2) for p in range(m))
    return meter, -neg_phase


def _track(samples) -> tuple[list[dict], int | None, float | None]:
    import librosa
    import numpy as np

    coarse_hop, fine_hop = 256, 64
    onset = librosa.onset.onset_strength(y=samples, sr=SAMPLE_RATE, hop_length=coarse_hop)
    _, tracked = librosa.beat.beat_track(onset_envelope=onset, sr=SAMPLE_RATE, hop_length=coarse_hop, units="time")
    if len(tracked) < 2:
        return [], None, None

    # Dùng phổ biên độ tuyến tính để giữ chênh lệch giữa phách mạnh và phách nhẹ.
    spectrum = np.abs(librosa.stft(samples, n_fft=256, hop_length=fine_hop))
    flux = np.diff(spectrum, axis=1, prepend=np.zeros_like(spectrum[:, :1]))
    np.maximum(flux, 0, out=flux)
    fine = flux.mean(axis=0)
    fine_step = fine_hop / SAMPLE_RATE
    refined = []
    for t in tracked:
        start = max(0, int(np.ceil((t - 0.035) / fine_step)))
        end = min(len(fine), int(np.floor((t + 0.035) / fine_step)) + 1)
        if end > start:
            frame = int(np.argmax(fine[start:end])) + start
            if not refined or frame > refined[-1]:
                refined.append(frame)
    if len(refined) < 2:
        return [], None, None

    peaks = fine[refined]
    norm = float(np.percentile(fine, 95))
    # Với tiếng gõ thưa, phân vị của cả bài có thể nằm trong đoạn im và bão hoà mọi phách.
    if norm <= float(peaks.min()):
        norm = float(np.percentile(peaks, 95))
    strengths = np.clip(peaks / norm, 0, 1).tolist() if norm > 0 else [0.0] * len(peaks)
    meter, phase = _meter(strengths)
    beats = [{"t": round(frame * fine_step, 3), "strength": strength, "downbeat": i % meter == phase}
             for i, (frame, strength) in enumerate(zip(refined, strengths))]
    tempo = 60 / (float(np.median(np.diff(refined))) * fine_step)
    return beats, meter, tempo


def analyze(path: str | Path, report: Callable[..., None] | None = None) -> dict:
    import numpy as np

    from .audio_events import read_audio

    path = Path(path).resolve()
    target = cache_path(path)
    if report:
        report("giải mã nhạc", progress=0.05)
    samples = read_audio(path, None, SAMPLE_RATE, heartbeat=(lambda: report("giải mã nhạc")) if report else None)
    if report:
        report("dò phách và ô nhịp", progress=0.35)
    beats, meter, tempo = _track(samples) if len(samples) >= SAMPLE_RATE // 2 and np.any(samples) else ([], None, None)
    result = {"version": VERSION, "path": path.as_posix(), "hash": target.stem,
              "duration_s": round(len(samples) / SAMPLE_RATE, 3), "tempo_bpm": tempo,
              "beats_per_bar": meter, "beats": beats}
    if report:
        report("lưu phách", progress=0.95)
    _write_cache(target, result)
    return result


def summary(result: dict) -> dict:
    return {key: result[key] for key in ("tempo_bpm", "beats_per_bar", "duration_s")} | {
        "count": len(result["beats"]), "beats": result["beats"][:16],
        "cache": (paths.data_dir() / "beats" / f"{result['hash']}.json").as_posix(),
    }


def run(params: dict, report: Callable[..., None]) -> dict:
    return summary(analyze(params["path"], report))

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Tạo WAV phách đều để kiểm timing và ô nhịp."""

from __future__ import annotations

import argparse
import math
import sys
import wave
from array import array
from pathlib import Path


def make_click_track(out: str | Path, bpm: float, beats_per_bar: int, seconds: float,
                     offset: float = 0) -> list[float]:
    if (not all(map(math.isfinite, (bpm, seconds, offset))) or bpm <= 0 or beats_per_bar < 1
            or seconds <= 0 or not 0 <= offset < seconds):
        raise ValueError("BPM, số phách mỗi ô và thời lượng phải dương, offset phải nằm trong bản nhạc.")
    sr = 44100
    samples = array("h", [0]) * round(seconds * sr)

    def click(pitch: int, amplitude: int) -> list[int]:
        return [round(amplitude * math.sin(2 * math.pi * pitch * i / sr) * (1 - i / (0.03 * sr)) ** 3)
                for i in range(round(sr * 0.03))]

    normal = click(880, 10000)
    accent = click(1320, 20000)
    beats = []
    for i in range(math.ceil((seconds - offset) * bpm / 60)):
        t = offset + i * 60 / bpm
        start = round(t * sr)
        if start >= len(samples):
            break
        beats.append(t)
        for j, value in enumerate((normal if i % beats_per_bar else accent)[:len(samples) - start]):
            samples[start + j] = max(-32768, min(32767, samples[start + j] + value))
    with wave.open(str(out), "wb") as wav:
        wav.setparams((1, 2, sr, 0, "NONE", ""))
        wav.writeframes(samples.tobytes())
    return beats


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bpm", type=float, required=True)
    parser.add_argument("--beats-per-bar", type=int, required=True)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--offset", type=float, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        times = make_click_track(args.out, args.bpm, args.beats_per_bar, args.seconds, args.offset)
    except ValueError as error:
        parser.error(str(error))
    print(f"{len(times)} phách (giây): " + ", ".join(f"{t:.3f}" for t in times))


if __name__ == "__main__":
    main()

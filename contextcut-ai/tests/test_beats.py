# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import sys
import wave
from pathlib import Path

import pytest

from contextcut_ai.analysis import beats

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from make_click_track import make_click_track  # noqa: E402


@pytest.fixture
def local_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("bpm,meter", [(150, 4), (120, 3)])
def test_detect_clicks(local_cache, bpm, meter):
    pytest.importorskip("librosa")
    path = local_cache / "tiếng gõ.wav"
    expected = make_click_track(path, bpm=bpm, beats_per_bar=meter, seconds=30, offset=0.5)
    found = beats.analyze(path)
    assert beats.load(path) == found and found["version"] == 1
    assert found["duration_s"] == 30
    assert found["tempo_bpm"] == pytest.approx(bpm, abs=1)
    assert found["beats_per_bar"] == meter
    actual = found["beats"]
    matches = [any(abs(t - b["t"]) <= 0.01 for b in actual) for t in expected]
    assert sum(matches) / len(matches) >= 0.95
    for beat in actual:
        i = min(range(len(expected)), key=lambda i: abs(expected[i] - beat["t"]))
        assert abs(expected[i] - beat["t"]) <= 0.01
        assert beat["downbeat"] is (i % meter == 0)
        assert 0 <= beat["strength"] <= 1
    assert beats.summary(found)["count"] == len(actual)
    assert len(beats.summary(found)["beats"]) == 16


@pytest.mark.parametrize("duration", [0.1, 2])
def test_silence_and_short_input(local_cache, duration):
    path = local_cache / "im.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 44100, 0, "NONE", ""))
        wav.writeframes(bytes(2 * round(duration * 44100)))
    assert beats.load(path) is None
    found = beats.analyze(path)
    assert found["beats"] == [] and found["tempo_bpm"] is None


def test_meter_prefers_four_when_strengths_tie():
    assert beats._meter([0.7] * 19) == (4, 0)

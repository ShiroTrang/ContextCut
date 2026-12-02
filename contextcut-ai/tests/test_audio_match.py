# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import numpy as np
import pytest
from scipy.io.wavfile import write
from scipy.signal import chirp

from contextcut_ai.analysis.audio_match import load_template, template_events


def test_chirp_in_noise_and_noise_only():
    pytest.importorskip("librosa", exc_type=ImportError)
    sr = 16000
    t = np.arange(round(0.4 * sr)) / sr
    template = (chirp(t, 450, 0.4, 3200) * np.hanning(t.size) * 0.7).astype(np.float32)
    sigma = np.sqrt(np.mean(template ** 2)) / 10 ** (6 / 20)
    noise = np.random.default_rng(12).normal(0, sigma, sr * 9).astype(np.float32)
    samples = noise.copy()
    times = [0.73, 3.29, 6.87]
    for time in times:
        start = round(time * sr)
        samples[start:start + t.size] += template
    events = template_events(samples, sr, template, 0.7, "game", "death", event_id="chirp")
    assert [event["start_s"] for event in events] == pytest.approx(times, abs=0.05)
    for event in events:
        assert event["end_s"] - event["start_s"] == pytest.approx(0.4)
        assert event["detail"] == {"event": "chirp"}
        assert event["kind"] == "death" and event["role"] == "game" and event["score"] >= 0.7
    assert template_events(noise, sr, template, 0.7, "game", "death") == []
    assert template_events(noise, sr, np.array([]), 0.7, "game", "death") == []


def test_load_template_mono_and_resample(tmp_path):
    pytest.importorskip("librosa", exc_type=ImportError)
    path = tmp_path / "mẫu game.wav"
    samples = np.tile([10000, -10000], (1600, 1)).astype(np.int16)
    write(path, 16000, samples)
    loaded = load_template(path, 8000)
    assert loaded.shape == (800,)
    assert np.allclose(loaded, 0)

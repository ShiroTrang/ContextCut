# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import subprocess

import numpy as np
import pytest

from contextcut_ai.analysis.audio_events import loudness_db, reactions, read_audio, silences
from contextcut_ai.analysis.events import make_event, merge_close
from contextcut_ai.media import probe
from contextcut_ai.paths import ToolMissing, find_tool


def test_reaction_peak_and_steady_voice():
    sr = 16000
    t = np.arange(12 * sr) / sr
    voice = 0.03 * np.sin(2 * np.pi * 300 * t) + np.random.default_rng(7).normal(0, 0.001, t.size)
    assert reactions(loudness_db(voice, sr), 0.05, "mic") == []
    envelope = np.maximum(1 - np.abs(t - 5) / 0.4, 0)
    db = loudness_db(voice * (1 + 9 * envelope), sr)
    event, = reactions(db, 0.05, "mic")
    assert event["kind"] == "reaction"
    assert event["role"] == "mic"
    assert event["peak_s"] == pytest.approx(5, abs=0.1)
    assert event["detail"]["over_db"] == pytest.approx(20, abs=1)
    assert event["score"] == min(1, event["detail"]["over_db"] / 18)


def test_reactions_against_typical_speech():
    db = np.tile(np.repeat([-20.0, -60.0], [60, 20]), 75)
    assert reactions(db, 0.05, "mic") == []

    db[2000:2010] = -8
    db[3000:3002] = -8
    event, = reactions(db, 0.05, "mic")
    assert (event["start_s"], event["end_s"], event["peak_s"]) == (100, 100.5, 100)
    assert event["score"] == pytest.approx(12 / 18, abs=0.001)
    assert event["detail"] == {"db": -8, "over_db": 12}


def test_reactions_adapt_to_speech_levels():
    quiet = np.tile(np.repeat([-30.0, -60.0], [60, 20]), 30)
    loud = np.tile(np.repeat([-15.0, -60.0], [60, 20]), 30)
    assert reactions(np.r_[quiet, loud], 0.05, "mic") == []


def test_reactions_fall_back_to_track_level_with_sparse_speech():
    db = np.full(2400, -60.0)
    assert reactions(db, 0.05, "mic") == []
    db[2000:2010] = -8
    assert reactions(db, 0.05, "mic") == []
    db[:80] = -20
    event, = reactions(db, 0.05, "mic")
    assert event["start_s"] == 100 and event["detail"]["over_db"] == 12


def test_digital_silence_and_shortest_track():
    sr = 16000
    common = np.r_[np.full(2 * sr, 0.1), np.zeros(6 * sr), np.full(sr, 0.1), np.zeros(sr)]
    other = np.r_[common, np.zeros(5 * sr)]
    first, second = loudness_db(common, sr), loudness_db(other, sr)
    assert first[100] == -120
    event, = silences([first, second], 0.05)
    assert event["start_s"] == pytest.approx(2, abs=0.11)
    assert event["end_s"] == pytest.approx(8, abs=0.11)
    assert silences([np.zeros(101) - 120, np.zeros(100) - 120], 0.05)[0]["end_s"] == 5
    second[80:120] = -20
    assert silences([first, second], 0.05) == []
    empty = np.array([])
    assert loudness_db(empty, sr).size == 0
    assert reactions(empty, 0.05, "mix") == silences([first, empty], 0.05) == silences([], 0.05) == []


def test_merge_same_event_and_role():
    first = make_event("reaction", 0.01234, 1, 0.5, 0.7, "mic", event="one")
    second = make_event("reaction", 1.2, 1.3, 1.25, 0.9, "mic", event="one", text="đỉnh")
    other_role = make_event("reaction", 0.8, 2, role="discord", event="one")
    other_id = make_event("reaction", 0.9, 2, role="mic", event="two")
    merged = merge_close([second, other_id, other_role, first], 0.2)
    assert merged == [dict(second, start_s=0.012), other_role, other_id]
    assert first["end_s"] == 1


def test_read_audio_absolute_stream_index(tmp_path):
    try:
        ffmpeg = find_tool("ffmpeg")
        find_tool("ffprobe")
    except ToolMissing as exc:
        pytest.skip(str(exc))
    path = tmp_path / "tiếng thử có dấu.mkv"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=16x16:d=1",
                    "-f", "lavfi", "-i", "sine=f=200:d=1", "-f", "lavfi", "-i", "sine=f=500:d=1",
                    "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "ffv1", "-c:a", "pcm_s16le", str(path)],
                   check=True, capture_output=True)
    stream = probe(path).streams[1]
    assert stream.index == 2
    samples = read_audio(path, stream.index, sr=8000)
    assert samples.dtype == np.float32
    assert samples.shape == (8000,)
    assert np.abs(np.fft.rfft(samples)).argmax() == 500

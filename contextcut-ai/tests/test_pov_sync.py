# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from __future__ import annotations

import subprocess
import wave

import pytest

from contextcut_ai import paths
from contextcut_ai.analysis import pov_sync

np = pytest.importorskip("numpy")
signal = pytest.importorskip("scipy.signal")
RATE = 16_000


@pytest.fixture
def ffmpeg():
    try:
        paths.find_tool("ffprobe")
        return paths.find_tool("ffmpeg")
    except paths.ToolMissing as error:
        pytest.skip(str(error))


def _audio(seconds, seed):
    rng = np.random.default_rng(seed)
    count = round(seconds * RATE)
    band = signal.butter(3, (160, 1700), fs=RATE, btype="bandpass", output="sos")
    voice = signal.sosfilt(band, rng.standard_normal(count))
    envelope = np.interp(np.arange(count), np.arange(0, count + 1600, 1600),
                         rng.uniform(0.12, 0.9, (count + 1599) // 1600 + 1))
    return voice * envelope * 0.3


def _wav(path, samples):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", ""))
        stream.writeframes(np.round(np.clip(samples, -1, 1) * 30_000).astype("<i2").tobytes())
    return path


def _video(ffmpeg, target, audio, decoy, delay):
    subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:r=30000/1001:d=1",
         "-i", str(decoy), "-itsoffset", str(delay), "-i", str(audio), "-map", "0:v", "-map", "1:a",
         "-map", "2:a", "-c:v", "ffv1", "-c:a", "pcm_s16le", str(target)],
        capture_output=True, check=True,
    )
    return target


@pytest.mark.parametrize("swap", [False, True])
def test_syncs_large_signed_offset_partial_overlap_with_pts(tmp_path, ffmpeg, swap):
    shared = _audio(73, 201)
    shift = round(52.341375 * RATE)
    # Phần chồng lấp 6,66 giây đủ cho ba vùng cách nhau hai giây.
    main_audio = 0.13 * shared[:59 * RATE] + 0.16 * _audio(59, 1)
    friend_audio = 0.21 * shared[shift:shift + 14 * RATE] + 0.18 * _audio(14, 2)
    a = _wav(tmp_path / "nhan.wav", main_audio)
    b = _wav(tmp_path / "ban.wav", friend_audio)
    decoy = _wav(tmp_path / "im.wav", np.zeros(RATE))
    main = _video(ffmpeg, tmp_path / "nhan.mkv", a, decoy, 1.106)
    friend = _video(ffmpeg, tmp_path / "ban.mkv", b, decoy, 0.403)
    stages = []

    def report(stage, *, progress):
        stages.append(progress)

    if swap:
        main, friend = friend, main
    result = pov_sync.measure(main, 2, friend, 2, report)
    expected = -shift / RATE + 0.403 - 1.106
    assert result["offset_s"] == pytest.approx(-expected if swap else expected, abs=0.003)
    assert result["anchors"] >= 3
    assert 0 < result["confidence"] <= 1
    assert stages == sorted(stages)
    assert stages[-1] == 1


def test_syncs_independently_encoded_aac_with_weak_shared_mix(tmp_path, ffmpeg):
    shared = _audio(24, 44)
    shift = round(3.218375 * RATE)
    sources = [shared + 1.4 * _audio(24, 71), 0.2 * shared[shift:shift + 16 * RATE] + 0.23 * _audio(16, 72)]
    clips = []
    for index, source in enumerate(sources):
        path = _wav(tmp_path / f"pcm{index}.wav", source)
        target = path.with_suffix(".m4a")
        subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-c:a", "aac", str(target)], check=True)
        clips.append(target)
    result = pov_sync.measure(clips[0], 0, clips[1], 0, lambda *args, **kwargs: None)
    assert result["offset_s"] == pytest.approx(-shift / RATE, abs=0.004)
    assert result["anchors"] >= 3


@pytest.mark.parametrize("case", ["silence", "unrelated", "repeat", "jump", "drift"])
def test_rejects_unsupported_offset(tmp_path, ffmpeg, case):
    main = _audio(18, 3201)
    if case == "silence":
        friend = main * 0
    elif case == "unrelated":
        friend = _audio(18, 3202)
    elif case == "repeat":
        friend = main = np.tile(main[:RATE], 18)
    elif case == "jump":
        # Khoảng trễ thay đổi giữa các vùng, dù từng vùng vẫn tương quan mạnh.
        friend = np.concatenate((main[:6 * RATE], np.zeros(round(0.045 * RATE)), main[6 * RATE:]))
    else:
        positions = np.arange(len(main))
        friend = np.interp(positions * 0.9991, positions, main)
    a = _wav(tmp_path / "main.wav", main)
    b = _wav(tmp_path / "friend.wav", friend)
    with pytest.raises(pov_sync.NoMatch, match="âm thanh|quá ít vùng"):
        pov_sync.measure(a, 0, b, 0, lambda *args, **kwargs: None)


def test_isolated_game_sound_vs_clock_drift():
    aligned = [(1882.289 + i / 100000, 0.91) for i in range(9)]
    echo = [(1648.365, 0.65)]
    assert pov_sync._consensus(aligned + echo) == aligned
    for candidates in (aligned[:-1] + echo, aligned + echo * 2, aligned + [(1648.365, 0.9)],
                       aligned + [(1882.31, 0.32)]):
        with pytest.raises(pov_sync.NoMatch):
            pov_sync._consensus(candidates)


def test_reports_during_decode_for_cancellation(tmp_path, ffmpeg):
    path = _wav(tmp_path / "source.wav", _audio(18, 201))
    calls = []

    def report(stage, *, progress):
        calls.append(stage)
        if calls.count("chọn vùng âm thanh") == 2:
            raise InterruptedError("hủy")

    with pytest.raises(InterruptedError, match="hủy"):
        pov_sync.measure(path, 0, path, 0, report)
    assert calls == ["đọc thông tin âm thanh POV", "chọn vùng âm thanh", "chọn vùng âm thanh"]

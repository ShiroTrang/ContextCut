# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json
from fractions import Fraction
from unittest.mock import Mock

import pytest

from contextcut_ai import media


LANDSCAPE = {"width": 1920, "height": 1080}


def _probe(monkeypatch, *streams, timeout=None, **video_fields):
    video = {"codec_type": "video", "index": 1, "width": 1920, "height": 1080, "avg_frame_rate": "60/1"}
    if video_fields:
        streams += ({**video, **video_fields},)
    run = Mock()
    run.return_value.stdout = json.dumps({"streams": list(streams), "format": {"duration": "3.0"}}).encode()
    monkeypatch.setattr(media, "find_tool", lambda _name: "ffprobe.exe")
    monkeypatch.setattr(media.subprocess, "run", run)
    result = media.probe("clip.mp4", timeout=timeout)
    run.assert_called_once()
    assert "-show_streams" in run.call_args.args[0]
    assert run.call_args.kwargs["timeout"] == timeout
    return result


@pytest.mark.parametrize("rotation", [90, -90, 270, -270, "-90.0"])
def test_display_matrix_rotation_takes_precedence(monkeypatch, rotation):
    video = _probe(monkeypatch, timeout=3, side_data_list=[{"rotation": rotation}], tags={"rotate": "0"}).video
    assert video is not None
    assert (video.width, video.height, video.fps) == (1920, 1080, 60)

    advice = media.portrait_advice(video, LANDSCAPE)
    assert advice is not None
    assert advice["code"] == "portrait_in_landscape_project"
    assert (advice["display_width"], advice["display_height"]) == (1080, 1920)
    assert advice["display_aspect_ratio"] == "9:16"
    assert (advice["project_width"], advice["project_height"]) == (1920, 1080)
    assert "viền đen hai bên" in advice["message"]
    assert "Project > Project Settings" in advice["message"]
    assert "trước khi chèn clip" in advice["message"]


@pytest.mark.parametrize("side_data", [[{}, None, {"rotation": "NaN"}], [], "invalid"])
def test_legacy_rotate_tag_is_used_when_matrix_is_absent_or_malformed(monkeypatch, side_data):
    video = _probe(monkeypatch, side_data_list=side_data, tags={"ROTATE": "90"}).video
    assert media.portrait_advice(video, LANDSCAPE) is not None


@pytest.mark.parametrize("rotation", [0, 180])
def test_valid_matrix_can_keep_landscape_despite_portrait_tag(monkeypatch, rotation):
    video = _probe(monkeypatch, side_data_list=[{"rotation": rotation}], tags={"rotate": "90"}).video
    assert media.portrait_advice(video, LANDSCAPE) is None


def test_sample_aspect_ratio_can_change_orientation(monkeypatch):
    video = _probe(monkeypatch, width=720, height=576, sample_aspect_ratio="3:5").video
    assert video is not None and video.sample_aspect_ratio == Fraction(3, 5)
    advice = media.portrait_advice(video, LANDSCAPE)
    assert advice is not None
    assert (advice["display_width"], advice["display_height"], advice["display_aspect_ratio"]) == (432, 576, "3:4")


def test_sample_aspect_ratio_is_applied_before_rotation(monkeypatch):
    video = _probe(monkeypatch, width=720, height=576, sample_aspect_ratio="16:15", tags={"rotate": "90"}).video
    advice = media.portrait_advice(video, LANDSCAPE)
    assert advice is not None
    assert (advice["display_width"], advice["display_height"], advice["display_aspect_ratio"]) == (576, 768, "3:4")


@pytest.mark.parametrize("value", ["0:1", "1:0", "-3:5", "N/A", {}, None])
def test_invalid_sample_aspect_ratio_uses_square_pixels(monkeypatch, value):
    video = _probe(monkeypatch, width=1080, height=1920, sample_aspect_ratio=value, tags=[]).video
    advice = media.portrait_advice(video, LANDSCAPE)
    assert advice is not None
    assert advice["display_aspect_ratio"] == "9:16"


def test_album_cover_is_ignored(monkeypatch):
    cover = {"codec_type": "video", "index": 0, "width": 120, "height": 240, "avg_frame_rate": "30/1",
             "disposition": {"attached_pic": 1}}
    audio = {"codec_type": "audio", "index": 2}
    probe = _probe(monkeypatch, cover, audio, disposition={"attached_pic": "0"})
    assert probe.has_video and probe.video is not None and probe.video.index == 1
    assert media.portrait_advice(probe.video, LANDSCAPE) is None

    probe = _probe(monkeypatch, cover, audio)
    assert not probe.has_video and probe.video is None
    assert media.portrait_advice(probe.video, LANDSCAPE) is None


@pytest.mark.parametrize("fields", [
    {"width": []}, {"height": None}, {"width": -1080}, {"index": {}}, {"avg_frame_rate": []},
    {"tags": {"rotate": 45}},
])
def test_unsupported_geometry_returns_no_advice(monkeypatch, fields):
    video = _probe(monkeypatch, **{"width": 1080, "height": 1920, **fields}).video
    assert media.portrait_advice(video, LANDSCAPE) is None


@pytest.mark.parametrize("clip_size, profile", [
    ((1920, 1080), LANDSCAPE), ((1080, 1080), LANDSCAPE), ((1080, 1920), {"width": 1080, "height": 1920}),
    ((1080, 1920), {"width": 1080, "height": 1080}), ((1080, 1920), {"width": 1920}),
    ((1080, 1920), {"width": {"bad": 1920}, "height": 1080}),
])
def test_advice_requires_portrait_clip_and_landscape_project(clip_size, profile):
    video = media.VideoInfo(0, Fraction(60), *clip_size)
    assert media.portrait_advice(video, profile) is None

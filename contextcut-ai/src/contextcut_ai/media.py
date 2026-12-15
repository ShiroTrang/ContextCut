# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Đọc file media bằng ffprobe/ffmpeg (chỉ đọc bản ghi, không bao giờ ghi cạnh nó)."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .paths import find_tool

HASH_BLOCK = 1 << 20
# Cửa sổ console của ffmpeg không được bật lên khi MCP server/worker chạy nền
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class AudioStream:
    index: int  # chỉ số stream tuyệt đối (ffprobe = MLT, đếm cả stream hình)
    title: str | None
    channels: int
    sample_rate: int
    codec: str


@dataclass(frozen=True)
class VideoInfo:
    index: int
    fps: Fraction
    width: int
    height: int
    sample_aspect_ratio: Fraction = Fraction(1)
    rotation: float = 0


@dataclass(frozen=True)
class Probe:
    duration_s: float
    has_video: bool
    streams: list[AudioStream]
    video: VideoInfo | None = None


def _rate(text: str | None) -> Fraction | None:
    try:
        rate = Fraction(text or "")
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    return rate if rate > 0 else None


def _integer(value: object) -> int | None:
    if type(value) is int or isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            pass
    return None


def _sample_aspect_ratio(value: object) -> Fraction:
    if isinstance(value, str):
        width, _, height = value.partition(":")
        num, den = _integer(width), _integer(height)
        if num and den and num > 0 and den > 0:
            return Fraction(num, den)
    return Fraction(1)


def _angle(value: object) -> float | None:
    if type(value) not in (int, float, str):
        return None
    try:
        angle = float(value)
    except (ValueError, OverflowError):
        return None
    return angle % 360 if math.isfinite(angle) else None


def _rotation(stream: dict) -> float:
    side_data = stream.get("side_data_list")
    if isinstance(side_data, list):
        for entry in side_data:
            if isinstance(entry, dict) and (rotation := _angle(entry.get("rotation"))) is not None:
                return rotation
    tags = stream.get("tags")
    if isinstance(tags, dict):
        for key, value in tags.items():
            if key.lower() == "rotate" and (rotation := _angle(value)) is not None:
                return rotation
    return 0


def _is_video_stream(stream: dict) -> bool:
    disposition = stream.get("disposition")
    attached = isinstance(disposition, dict) and disposition.get("attached_pic") in (1, "1")
    return stream.get("codec_type") == "video" and not attached


def probe(path: str | Path, *, timeout: float | None = None) -> Probe:
    out = subprocess.run([find_tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                          str(path)], capture_output=True, check=True, creationflags=NO_WINDOW, timeout=timeout).stdout
    info = json.loads(out.decode("utf-8"))
    raw_streams = info.get("streams")
    streams = [s for s in raw_streams if isinstance(s, dict)] if isinstance(raw_streams, list) else []
    audio = []
    for s in streams:
        if s.get("codec_type") != "audio":
            continue
        tags = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
        audio.append(AudioStream(index=int(s["index"]), title=tags.get("title") or tags.get("handler_name"),
                                 channels=int(s.get("channels") or 0), sample_rate=int(s.get("sample_rate") or 0),
                                 codec=s.get("codec_name") or ""))
    pictures = [s for s in streams if _is_video_stream(s)]
    video = None
    if pictures:
        v = pictures[0]
        # avg_frame_rate là fps thật của bản ghi CFR; r_frame_rate khi avg trống (một số MKV)
        fps = _rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate"))
        index = _integer(v.get("index"))
        if fps and index is not None and index >= 0:
            video = VideoInfo(index=index, fps=fps, width=_integer(v.get("width")) or 0,
                              height=_integer(v.get("height")) or 0,
                              sample_aspect_ratio=_sample_aspect_ratio(v.get("sample_aspect_ratio")), rotation=_rotation(v))
    return Probe(duration_s=float((info.get("format") or {}).get("duration") or 0), has_video=bool(pictures),
                 streams=audio, video=video)


def portrait_advice(video: VideoInfo | None, profile: dict) -> dict | None:
    """Gợi ý chọn khung dự án dọc nếu clip dọc được nhập vào dự án ngang."""
    if video is None or video.width <= 0 or video.height <= 0 or not isinstance(profile, dict):
        return None
    project_width = _integer(profile.get("width")) or 0
    project_height = _integer(profile.get("height")) or 0
    if not 0 < project_height < project_width:
        return None

    # Quy đổi về pixel vuông trước khi áp dụng ma trận xoay của clip.
    display_width = video.width * video.sample_aspect_ratio
    display_height = Fraction(video.height)
    if video.rotation in (90, 270):
        display_width, display_height = display_height, display_width
    elif video.rotation not in (0, 180):
        return None
    if not 0 < display_width < display_height:
        return None

    ratio = display_width / display_height
    aspect_ratio = f"{ratio.numerator}:{ratio.denominator}"
    width, height = max(1, round(display_width)), max(1, round(display_height))
    approximate = "khoảng " if (width, height) != (display_width, display_height) else ""
    return {
        "code": "portrait_in_landscape_project",
        "display_width": width,
        "display_height": height,
        "display_aspect_ratio": aspect_ratio,
        "project_width": project_width,
        "project_height": project_height,
        "message": (
            f"Clip hiển thị theo khung dọc {approximate}{width} × {height} ({aspect_ratio}). "
            f"Dự án đang dùng khung ngang {project_width} × {project_height}, nên clip sẽ có viền đen hai bên "
            "khi giữ nguyên khung hình. Nếu muốn xuất video dọc, mở Project > Project Settings rồi chọn hoặc tạo "
            f"profile dọc có tỉ lệ {aspect_ratio} trước khi chèn clip vào timeline."
        ),
    }


def fast_hash(path: str | Path) -> str:
    """sha1 của kích thước + 1 MiB đầu + 1 MiB cuối: đủ phân biệt bản ghi, đọc nhanh cả file 20 GB."""
    p = Path(path)
    size = p.stat().st_size
    h = hashlib.sha1(str(size).encode())
    with p.open("rb") as f:
        h.update(f.read(HASH_BLOCK))
        if size > HASH_BLOCK:
            f.seek(max(HASH_BLOCK, size - HASH_BLOCK))
            h.update(f.read(HASH_BLOCK))
    return h.hexdigest()[:16]


def extract_audio(path: str | Path, index: int, out_wav: str | Path, start_s: float | None = None,
                  end_s: float | None = None) -> Path:
    """Stream audio `index` → WAV mono 16 kHz s16 (đầu vào của ASR)."""
    cmd = [find_tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-nostdin"]
    if start_s is not None:
        cmd += ["-ss", f"{start_s:.3f}"]
    if end_s is not None:
        cmd += ["-to", f"{end_s:.3f}"]
    cmd += ["-i", str(path), "-map", f"0:{index}", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_wav)]
    subprocess.run(cmd, check=True, capture_output=True, creationflags=NO_WINDOW)
    return Path(out_wav)

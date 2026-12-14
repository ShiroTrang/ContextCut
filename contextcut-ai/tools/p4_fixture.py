# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Tạo hai POV mô phỏng từ các luồng âm thanh trong cùng bản ghi OBS."""

from __future__ import annotations

import argparse
import json
import subprocess
from decimal import Decimal, InvalidOperation
from pathlib import Path

from contextcut_ai.paths import ToolMissing, find_tool


def seconds(value: str) -> Decimal:
    try:
        result = Decimal(value)
        if result.is_finite():
            return result
    except InvalidOperation:
        pass
    raise argparse.ArgumentTypeError("nhập số giây hữu hạn")


def make_clip(
    ffmpeg: str, source: Path, output: Path, stream: int, start: Decimal,
    duration: Decimal, audio_options: tuple[str, ...], color: str,
) -> None:
    subprocess.run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
        "-f", "lavfi", "-i", f"color=c={color}:size=320x180:rate=30",
        # Seek chính xác khi giải mã, giữ mốc của container thay vì đặt lại PTS theo gói đầu.
        "-ss", format(start, "f"), "-i", str(source),
        "-map", "0:v:0", "-map", f"1:{stream}", "-map_metadata", "-1",
        "-map_chapters", "-1", "-t", format(duration, "f"),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-ac", "1", "-af", "aresample=48000:first_pts=0", *audio_options,
        # Matroska giữ độ trễ codec Opus riêng, hình vẫn bắt đầu ở PTS 0.
        "-avoid_negative_ts", "disabled", str(output),
    ], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="bản ghi OBS gốc")
    parser.add_argument("--main-stream", type=int, default=1, help="index tuyệt đối của Mix (mặc định 1)")
    parser.add_argument("--friend-stream", type=int, default=4, help="index tuyệt đối của Game (mặc định 4)")
    parser.add_argument("--out", type=Path, required=True, help="thư mục mới để chứa fixture")
    parser.add_argument("--start", type=seconds, required=True, help="mốc bắt đầu của main trong bản ghi, tính bằng giây")
    parser.add_argument("--offset", type=seconds, required=True, help="độ lệch theo friend_s = main_s + offset_s")
    parser.add_argument("--duration", type=seconds, required=True, help="thời lượng mỗi clip, tính bằng giây")
    args = parser.parse_args()

    source = args.input.resolve()
    out = args.out.resolve()
    friend_start = args.start - args.offset
    if not source.is_file():
        parser.error("--input phải là tệp có sẵn")
    if min(args.start, friend_start) < 0 or args.duration <= 0:
        parser.error("mốc bắt đầu của cả hai clip phải ≥ 0 và thời lượng phải > 0")
    if out.exists():
        parser.error("--out phải là thư mục chưa tồn tại")

    try:
        ffmpeg = find_tool("ffmpeg")
        probe = subprocess.run([
            find_tool("ffprobe"), "-v", "error", "-select_streams", "a",
            "-show_entries", "stream=index:format=duration", "-of", "json", str(source),
        ], check=True, stdout=subprocess.PIPE, encoding="utf-8")
        info = json.loads(probe.stdout)
        stream_indices = {stream["index"] for stream in info["streams"]}
        if not {args.main_stream, args.friend_stream} <= stream_indices:
            parser.error("--main-stream và --friend-stream phải là index tuyệt đối của các luồng âm thanh")
        source_duration = info["format"].get("duration")
        if source_duration is not None and max(args.start, friend_start) + args.duration > Decimal(source_duration):
            parser.error("khoảng cắt vượt thời lượng bản ghi gốc")

        out.mkdir(parents=True)
        (out / "friend").mkdir()
        main_file = out / "main.mkv"
        friend_file = out / "friend" / "friend.mkv"
        make_clip(ffmpeg, source, main_file, args.main_stream, args.start, args.duration,
                  ("-c:a", "flac"), "navy")
        make_clip(ffmpeg, source, friend_file, args.friend_stream, friend_start, args.duration,
                  ("-c:a", "libopus", "-application", "lowdelay", "-frame_duration", "2.5"), "teal")

        manifest = {
            "simulated": True,
            "input": str(source),
            "offset_s": float(args.offset),
            "offset_convention": "friend_s = main_s + offset_s",
            "duration_s": float(args.duration),
            "main": {
                "path": str(main_file), "source_start_s": float(args.start),
                "source_stream": args.main_stream, "audio_stream": 1, "audio_codec": "flac",
            },
            "friend": {
                "path": str(friend_file), "source_start_s": float(friend_start),
                "source_stream": args.friend_stream, "audio_stream": 1, "audio_codec": "opus",
            },
        }
        manifest_file = out / "manifest.json"
        with manifest_file.open("x", encoding="utf-8") as file:
            json.dump(manifest, file, ensure_ascii=False, indent=2)
            file.write("\n")
    except (OSError, ToolMissing, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
    print(manifest_file)


if __name__ == "__main__":
    main()

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Đọc, ghi và lọc khoảnh khắc theo giây trên bản ghi gốc."""

from __future__ import annotations

import json
import tempfile
import time
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import Any

from . import transcript
from .analysis.events import Event

STAGES = {
    "audio": "dò phản ứng và khoảng im lặng",
    "tags": "dò tiếng cười và tiếng la",
    "templates": "dò mẫu âm thanh game",
    "video": "quét hình",
}


def cache_path(companion: str | Path, file_hash: str) -> Path:
    return Path(companion) / "moments" / f"{file_hash}.json"


def load(companion: str | Path, file_hash: str) -> dict[str, Any] | None:
    try:
        return json.loads(cache_path(companion, file_hash).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def save(path: Path, data: dict[str, Any]) -> None:
    """Ghi cùng thư mục để lần đọc đồng thời luôn thấy một bản JSON trọn vẹn."""
    path.parent.mkdir(parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, suffix=".tmp", encoding="utf-8", delete=False)
    tmp = Path(file.name)
    try:
        with file:
            json.dump(data, file, ensure_ascii=False, indent=1)
        for attempt in range(10):
            try:
                tmp.replace(path)
                return
            except PermissionError:
                # Windows có thể từ chối đổi tên khi MCP đang đọc file đích.
                time.sleep(0.02 * (attempt + 1))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def query(data: dict[str, Any], kinds: Collection[str] | None, start_s: float | None, end_s: float | None,
          min_score: float, limit: int | None) -> list[Event]:
    """Lấy sự kiện giao khoảng nửa mở, ưu tiên điểm cao rồi đến đỉnh sớm."""
    if start_s is not None and end_s is not None and start_s >= end_s:
        return []
    wanted = set(kinds) if kinds else None
    events = [
        {key: value for key, value in event.items() if key != "stage"}
        for event in data["events"]
        if (wanted is None or event["kind"] in wanted)
        and event["score"] >= min_score
        and (start_s is None or event["end_s"] > start_s)
        and (end_s is None or event["start_s"] < end_s)
    ]
    events.sort(key=lambda event: (-event["score"], event["peak_s"]))
    return events[:limit]


def incomplete(data: dict[str, Any]) -> list[dict[str, str]]:
    reasons = list(data["skipped"])
    for stage, name in STAGES.items():
        state = data["stages"].get(stage)
        if not state or (not state["done"] and not any(reason["detector"] == stage for reason in reasons)):
            reasons.append({"detector": stage, "reason": f"Chưa xong giai đoạn {name}."})
    return reasons


def frame_ranges(event: Event, fps: float, places: list[transcript.Placement] | None
                 ) -> Iterator[tuple[int, int, int, transcript.Placement | None]]:
    """Đổi sang frame, giữ phần giao từng clip và đưa đỉnh về mép nếu clip đã cắt mất đỉnh."""
    start, end, peak = (round(event[key] * fps) for key in ("start_s", "end_s", "peak_s"))
    end = max(end, start + 1)
    if places is None:
        yield start, end, min(max(start, peak), end - 1), None
        return
    for place in places:
        lo, hi = max(start, place.src_in_f), min(end, place.src_out_f)
        if lo < hi:
            shift = place.start_f - place.src_in_f
            yield lo + shift, hi + shift, min(max(lo, peak), hi - 1) + shift, place


def nearby_speech(words: list[dict[str, Any]], event: Event, fps: float, place: transcript.Placement | None) -> str:
    start, end = event["start_s"], event["end_s"]
    if place is not None:
        start = max(start, place.src_in_f / fps)
        end = min(end, place.src_out_f / fps)
    lo, hi = start - 3, end + 3
    said = " ".join(word["w"] for word in words if word["start"] < hi and word["end"] > lo)
    return said[:159].rstrip() + "…" if len(said) > 160 else said

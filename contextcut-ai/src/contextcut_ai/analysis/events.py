# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Dạng chung của sự kiện theo giây trên bản ghi gốc."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

Event = dict[str, Any]


def make_event(kind: str, start_s: float, end_s: float, peak_s: float | None = None,
               score: float = 1.0, role: str | None = None, **detail: Any) -> Event:
    return {
        "kind": kind,
        "start_s": round(float(start_s), 3),
        "end_s": round(float(end_s), 3),
        "peak_s": round(float(start_s if peak_s is None else peak_s), 3),
        "score": round(float(score), 3),
        "role": role,
        "detail": {key: round(value, 3) if isinstance(value, float) else value for key, value in detail.items()},
    }


def is_confirmed(hit: Event, witnesses: Iterable[Event], within_s: float) -> bool:
    start, end = hit["start_s"] - within_s, hit["end_s"] + within_s
    return any(other["start_s"] <= end + 1e-9 and other["end_s"] >= start - 1e-9 for other in witnesses)


def merge_close(events: list[Event], gap_s: float) -> list[Event]:
    """Gộp theo loại, vai trò và mã preset, giữ đỉnh có điểm cao nhất."""
    latest: dict[tuple[str, str | None, str | None], Event] = {}
    merged = []
    for event in sorted(events, key=lambda item: item["start_s"]):
        key = event["kind"], event["role"], event["detail"].get("event")
        previous = latest.get(key)
        if previous is None or event["start_s"] - previous["end_s"] > gap_s + 1e-9:
            latest[key] = event.copy()
            merged.append(latest[key])
            continue
        previous["end_s"] = max(previous["end_s"], event["end_s"])
        if event["score"] > previous["score"]:
            previous.update(peak_s=event["peak_s"], score=event["score"], detail=event["detail"])
    return merged

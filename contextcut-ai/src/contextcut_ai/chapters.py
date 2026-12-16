# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Chương YouTube cho series (P7): hàm thuần, không gọi cầu nối, không ghi tệp.

Quy tắc YouTube (Help 9884579): dòng đầu 00:00, ít nhất 3 mốc tăng dần, mỗi chương >= 10 giây
(kể cả chương cuối). Mọi khung hình tính bằng số nguyên với fps {num, den} (vd. 30000/1001).
"""

from __future__ import annotations

import re

MIN_CHAPTER_S = 10
MIN_CHAPTERS = 3
TITLE_LIMIT = 100
EVENT_STATUSES = ("approved", "built")
# Ưu tiên khi hai chương quá gần nhau: guide > sự kiện > ngày > mở đầu.
PRIORITY = {"guide": 3, "event": 2, "day": 1, "intro": 0}
GUIDE_PREFIX = re.compile(r"^\s*(chapter|chương|chuong)\s*:\s*", re.IGNORECASE)


def _fps(value) -> tuple[int, int]:
    if isinstance(value, dict):
        num, den = value.get("num"), value.get("den", 1)
        if type(num) is int and type(den) is int and num > 0 and den > 0:
            return num, den
    raise ValueError("fps phải là {num, den} nguyên dương.")


def _timeline_fps(timeline: dict) -> tuple[int, int]:
    for value in (timeline.get("fps"), (timeline.get("profile") or {}).get("fps")):
        if isinstance(value, dict):
            return _fps(value)
    raise ValueError("Timeline thiếu fps {num, den}.")


def frames_for_seconds(seconds: int, fps: tuple[int, int]) -> int:
    """Số khung nhỏ nhất dài ít nhất `seconds` giây (làm tròn lên)."""
    num, den = fps
    return -(-seconds * num // den)


def timestamp(frame: int, fps: tuple[int, int]) -> str:
    """Mốc YouTube, làm tròn xuống giây: MM:SS dưới 1 giờ, H:MM:SS từ 1 giờ."""
    num, den = fps
    total = frame * den // num
    h, rest = divmod(total, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def clean_title(value) -> str:
    text = " ".join(str(value or "").split())  # bỏ xuống dòng, tab, khoảng trắng thừa
    return text[:TITLE_LIMIT].rstrip()


def _valid_spans(spans, warnings: list[str] | None = None) -> list[dict]:
    good = []
    for i, span in enumerate(spans or []):
        if isinstance(span, dict) and span.get("reason") in ("gap", "not_recording", "speed"):
            continue
        ok = (
            isinstance(span, dict)
            and all(type(span.get(k)) is int for k in ("start_f", "end_f", "src_in_f"))
            and span["start_f"] >= 0 and span["src_in_f"] >= 0 and span["end_f"] > span["start_f"]
            and isinstance(span.get("recording"), str) and span["recording"]
            and (span.get("day") is None or type(span.get("day")) is int)
        )
        if ok:
            good.append(span)
        elif warnings is not None:
            warnings.append(f"Bỏ qua khoảng timeline #{i} sai định dạng.")
    return sorted(good, key=lambda s: (s["start_f"], s["end_f"]))


def _event_candidates(outline, spans, fps, warnings) -> list[dict]:
    if not outline:
        return []
    min_overlap = frames_for_seconds(1, fps)
    found, skipped = [], 0
    for segment in outline.get("segments") or []:
        if not isinstance(segment, dict):
            continue
        status = segment.get("status")
        if status not in EVENT_STATUSES:
            skipped += status == "proposed"
            continue  # rejected/proposed không bao giờ thành chương
        hits = []
        for rng in segment.get("ranges") or []:
            if not isinstance(rng, dict):
                continue
            r_rec, r_start, r_end = rng.get("recording"), rng.get("start_f"), rng.get("end_f")
            if type(r_start) is not int or type(r_end) is not int or r_end <= r_start:
                continue
            need = min(min_overlap, r_end - r_start)
            for span in spans:
                if span["recording"] != r_rec:
                    continue
                src_start = span["src_in_f"]
                src_end = src_start + (span["end_f"] - span["start_f"])
                lo, hi = max(r_start, src_start), min(r_end, src_end)
                if hi - lo >= need and hi > lo:
                    hits.append((span["start_f"] + lo - src_start, hi - lo, r_rec))
        title = clean_title(segment.get("title"))
        seg_id = str(segment.get("id", ""))
        if not hits:
            warnings.append(f"Đoạn '{title or seg_id}' đã duyệt nhưng không còn trên timeline: không tạo chương.")
            continue
        if not title:
            warnings.append(f"Đoạn {seg_id} không có tiêu đề: không tạo chương sự kiện.")
            continue
        start = min(h[0] for h in hits)  # dùng lại / nhiều phiên ghi: chỉ một chương ở lần xuất hiện đầu
        found.append({
            "start_f": start, "title": title, "kind": "event", "segment_id": seg_id,
            "recordings": sorted({h[2] for h in hits}), "matched_f": sum(h[1] for h in hits),
        })
    if skipped:
        warnings.append(f"{skipped} đoạn dàn ý còn ở trạng thái đề xuất: chưa dùng làm chương.")
    # Cùng tiêu đề (một sự kiện kéo qua nhiều phiên tách thành nhiều đoạn): giữ lần đầu.
    found.sort(key=lambda c: c["start_f"])
    seen, unique = set(), []
    for c in found:
        key = c["title"].casefold()
        if key in seen:
            warnings.append(f"Gộp chương trùng tên '{c['title']}'.")
            continue
        seen.add(key)
        unique.append(c)
    return unique


def _day_candidates(spans) -> list[dict]:
    out, last = [], None
    for span in spans:
        day = span.get("day")
        if day is None or day == last:
            continue
        out.append({"start_f": span["start_f"], "title": f"Ngày {day}", "kind": "day", "day": day})
        last = day
    return out


def _guide_candidates(timeline) -> list[dict]:
    out = []
    for g in timeline.get("guides") or []:
        if not isinstance(g, dict) or type(g.get("f")) is not int or g["f"] < 0:
            continue
        comment = g.get("comment") or ""
        if isinstance(comment, str) and GUIDE_PREFIX.match(comment):
            title = clean_title(GUIDE_PREFIX.sub("", comment, count=1))
            if title:
                out.append({"start_f": g["f"], "title": title, "kind": "guide"})
    return out


def _day_at(spans, frame):
    return next((s.get("day") for s in spans if s["start_f"] <= frame < s["end_f"]), None)


def _combine(winner: dict, loser: dict) -> dict:
    """Ngày bị chương sự kiện/guide che: giữ thông tin ngày trong tiêu đề thay vì mất hẳn."""
    if loser["kind"] == "day" and winner["kind"] in ("event", "guide") and not winner.get("day_prefixed"):
        if winner["title"].casefold() == loser["title"].casefold():
            return {**winner, "day": loser["day"], "day_prefixed": True}
        winner = {**winner, "title": clean_title(f"{loser['title']} · {winner['title']}"),
                  "day": loser["day"], "day_prefixed": True}
    return winner


def export_chapters(timeline: dict, outline: dict | None, spans: list[dict]) -> dict:
    warnings: list[str] = []
    fps = _timeline_fps(timeline)
    min_f = frames_for_seconds(MIN_CHAPTER_S, fps)
    spans = _valid_spans(spans, warnings)

    total = (timeline.get("sequence") or {}).get("duration_f")
    if type(total) is not int or total <= 0:
        total = max((s["end_f"] for s in spans), default=0)
        if total:
            warnings.append("Không có sequence.duration_f: dùng điểm cuối khoảng timeline cuối.")

    cands = _guide_candidates(timeline) + _event_candidates(outline, spans, fps, warnings) + _day_candidates(spans)
    cands = [c for c in cands if c["start_f"] < total] if total else cands
    cands.sort(key=lambda c: (c["start_f"], -PRIORITY[c["kind"]]))

    # Chương đầu phải ở 00:00.
    if not cands or cands[0]["start_f"] >= min_f:
        day = _day_at(spans, 0)
        cands.insert(0, {"start_f": 0, "title": f"Ngày {day}" if day is not None else "Mở đầu",
                         "kind": "day" if day is not None else "intro", **({"day": day} if day is not None else {})})
    elif cands[0]["start_f"] > 0:
        warnings.append(f"Dời chương '{cands[0]['title']}' về 00:00.")
        cands[0] = {**cands[0], "start_f": 0}

    # Gộp các chương cách nhau < 10 giây.
    result: list[dict] = []
    for c in cands:
        if not result:
            result.append(c)
            continue
        prev = result[-1]
        if c["start_f"] - prev["start_f"] >= min_f:
            result.append(c)
            continue
        if PRIORITY[c["kind"]] > PRIORITY[prev["kind"]]:
            winner = _combine(c, prev)
            if prev["start_f"] == 0 or len(result) == 1:
                winner = {**winner, "start_f": prev["start_f"]}
            result[-1] = winner
            warnings.append(f"Chương '{prev['title']}' quá gần '{c['title']}' (< {MIN_CHAPTER_S} s): giữ '{winner['title']}'.")
        else:
            result[-1] = _combine(prev, c)
            warnings.append(f"Chương '{c['title']}' quá gần '{prev['title']}' (< {MIN_CHAPTER_S} s): giữ '{result[-1]['title']}'.")

    # Chương cuối cũng phải dài >= 10 giây.
    while total and len(result) > 1 and total - result[-1]["start_f"] < min_f:
        last = result.pop()
        level = "sự kiện" if last["kind"] == "event" else "chương"
        warnings.append(f"Bỏ {level} cuối '{last['title']}': còn dưới {MIN_CHAPTER_S} s tới hết video.")

    chapters = []
    for c in result:
        item = {"start_f": c["start_f"], "timestamp": timestamp(c["start_f"], fps), "title": c["title"], "kind": c["kind"]}
        for key in ("segment_id", "day", "recordings"):
            if key in c:
                item[key] = c[key]
        chapters.append(item)
    if chapters:
        chapters[0]["timestamp"] = "00:00"

    ready = bool(total) and len(chapters) >= MIN_CHAPTERS and chapters[0]["start_f"] == 0 and all(
        b["start_f"] - a["start_f"] >= min_f for a, b in zip(chapters, chapters[1:])
    ) and total - chapters[-1]["start_f"] >= min_f
    if not total:
        warnings.append("Không biết độ dài video: chưa thể kiểm chương.")
    if len(chapters) < MIN_CHAPTERS:
        warnings.append(f"Chỉ có {len(chapters)} chương: YouTube cần ít nhất {MIN_CHAPTERS}.")

    text = "\n".join(f"{c['timestamp']} {c['title']}" for c in chapters)
    return {"text": text, "chapters": chapters, "warnings": warnings, "ready": ready,
            "duration_f": total, "fps": {"num": fps[0], "den": fps[1]}}


def propose_outline(spans: list[dict], fps: dict, game: str = "minecraft-create") -> list[dict]:
    """Đề xuất mỗi ngày một đoạn (status proposed), theo thứ tự ngày. Bỏ khoảng không rõ ngày,
    không đoán nội dung. Khoảng nguồn ngắn hơn 1 giây bị bỏ. Kết quả hợp với outline.validate()."""
    rate = _fps(fps)
    min_len = frames_for_seconds(1, rate)
    by_day: dict[int, list[dict]] = {}
    for span in _valid_spans(spans):
        if span.get("day") is not None:
            by_day.setdefault(span["day"], []).append(span)

    segments = []
    for day in sorted(by_day):
        ranges: list[dict] = []
        for span in by_day[day]:  # đã theo thứ tự timeline
            start = span["src_in_f"]
            end = start + span["end_f"] - span["start_f"]
            last = ranges[-1] if ranges else None
            if last and last["recording"] == span["recording"] and last["start_f"] <= start <= last["end_f"]:
                last["end_f"] = max(last["end_f"], end)  # nối khoảng nguồn liền nhau
            else:
                ranges.append({"recording": span["recording"], "start_f": start, "end_f": end, "note": ""})
        ranges = [r for r in ranges if r["end_f"] - r["start_f"] >= min_len]
        if not ranges:
            continue
        parts = [ranges[i:i + 100] for i in range(0, len(ranges), 100)]
        for n, part in enumerate(parts, 1):
            suffix = f"-{n}" if len(parts) > 1 else ""
            segments.append({
                "id": f"day-{day}{suffix}", "title": f"Ngày {day}" + (f" ({n})" if len(parts) > 1 else ""),
                "role": "body", "style": "normal", "status": "proposed", "pov": "",
                "music": None, "built": None, "ranges": part, "user_note": "",
                "reason": f"Các khoảng của ngày {day} đã chọn ({game}).",
            })
    return segments

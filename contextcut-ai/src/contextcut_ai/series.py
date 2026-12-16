# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Ngày trong game theo bản ghi (design §8.8, P7).

Người dựng khai `day_start` của mỗi bản ghi và các lần đổi ngày bên trong (frame nguồn, theo fps project).
Không suy ngày từ thời gian chơi. Lưu trong `recordings.json` (khối `days`, ghi nguyên tử) kèm đường dẫn, hash
và fps lúc khai, để phát hiện file đổi hoặc fps project đổi.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

from .trackmap import RecordingStore

DAY_MIN, DAY_MAX = 1, 999_999
SCHEMA = 1


def _fps(fps: Any) -> Fraction:
    if not isinstance(fps, dict):
        raise ValueError("fps phải là {num, den}")
    num, den = fps.get("num"), fps.get("den")
    if type(num) is not int or type(den) is not int or num <= 0 or den <= 0:
        raise ValueError(f"fps không hợp lệ: {fps!r}")
    return Fraction(num, den)


def _day(value: Any, what: str) -> int:
    if type(value) is not int or not DAY_MIN <= value <= DAY_MAX:
        raise ValueError(f"{what} phải là số nguyên {DAY_MIN}..{DAY_MAX}, nhận {value!r}")
    return value


def _rec_identity(rec: Any) -> tuple[str, str, str | None]:
    if not isinstance(rec, dict):
        raise ValueError("recording phải là dict từ list_recordings")
    rec_id, path = rec.get("id"), rec.get("path")
    if not isinstance(rec_id, str) or not rec_id:
        raise ValueError("recording thiếu id")
    if not isinstance(path, str) or not path:
        raise ValueError(f"bản ghi {rec_id} không có đường dẫn file")
    h = rec.get("file_hash")
    return rec_id, Path(path).as_posix(), h if isinstance(h, str) and h else None


def _validate_changes(changes: Any, duration_f: Any) -> list[dict[str, int]]:
    if changes is None:
        return []
    if not isinstance(changes, list):
        raise ValueError("changes phải là danh sách {start_f, day}")
    out = []
    for c in changes:
        if not isinstance(c, dict) or set(c) - {"start_f", "day"}:
            raise ValueError(f"mục đổi ngày không hợp lệ: {c!r} (chỉ có start_f, day)")
        f = c.get("start_f")
        if type(f) is not int or f <= 0:
            raise ValueError(f"start_f phải là frame nguồn > 0 (frame 0 là day_start), nhận {f!r}")
        if type(duration_f) is int and duration_f > 0 and f >= duration_f:
            raise ValueError(f"start_f {f} vượt độ dài bản ghi ({duration_f} frame)")
        out.append({"start_f": f, "day": _day(c.get("day"), "day")})
    out.sort(key=lambda c: c["start_f"])
    for a, b in zip(out, out[1:]):
        if a["start_f"] == b["start_f"]:
            raise ValueError(f"hai lần đổi ngày cùng frame {a['start_f']}")
    return out


def _check_redundant(day_start: int, changes: list[dict[str, int]]) -> None:
    prev = day_start
    for c in changes:
        if c["day"] == prev:
            raise ValueError(f"đổi ngày ở frame {c['start_f']} trùng ngày đang có ({prev})")
        prev = c["day"]


def set_days(comp: Path, rec: dict, fps: dict, day_start: int | None,
             changes: list[dict] | None = None) -> dict[str, Any]:
    """Khai ngày cho một bản ghi; `day_start=None` (và không có changes) xoá khai báo."""
    rec_id, path, file_hash = _rec_identity(rec)
    rate = _fps(fps)
    store = RecordingStore(comp)
    existing = store.raw().get(rec_id) if store.file.exists() else None
    block_old = existing.get("days") if isinstance(existing, dict) else None

    if day_start is None:
        if changes:
            raise ValueError("có changes thì phải có day_start")
        store.set_days(rec_id, path, None)
        return {"recording": rec_id, "day_start": None, "changes": []}

    start = _day(day_start, "day_start")
    norm = _validate_changes(changes, rec.get("duration_f"))
    _check_redundant(start, norm)
    if isinstance(block_old, dict):
        stale = _stale_reason(block_old, path, file_hash)
        if stale:
            raise ValueError(f"ngày đã khai cho bản ghi {rec_id} thuộc file khác ({stale}); "
                             "xoá trước bằng day_start=None rồi khai lại")
    block = {"schema": SCHEMA, "day_start": start, "changes": norm,
             "fps": {"num": rate.numerator, "den": rate.denominator}, "path": path, "file_hash": file_hash}
    store.set_days(rec_id, path, block)
    return {"recording": rec_id, "day_start": start, "changes": [dict(c) for c in norm],
            "fps": dict(block["fps"])}


def _stale_reason(block: dict, path: str, file_hash: str | None) -> str | None:
    old_path, old_hash = block.get("path"), block.get("file_hash")
    if isinstance(old_path, str) and old_path and Path(old_path).as_posix() != path:
        return f"đường dẫn cũ {old_path}"
    if old_hash and file_hash and old_hash != file_hash:
        return "hash file đã đổi"
    return None


def _empty(warning: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"day_start": None, "changes": []}
    if warning:
        out["warning"] = warning
    return out


def _read_one(entry: Any, rec: dict, rate: Fraction) -> dict[str, Any]:
    rec_id, path, file_hash = _rec_identity(rec)
    if not isinstance(entry, dict):
        return _empty()
    block = entry.get("days")
    if block is None:
        old = entry.get("day_start")  # dạng cũ: chỉ có day_start ở gốc
        if old is None:
            return _empty()
        try:
            return {"day_start": _day(old, "day_start"), "changes": []}
        except ValueError as exc:
            return _empty(f"bỏ qua day_start cũ: {exc}")
    if not isinstance(block, dict):
        return _empty("khối days hỏng, bỏ qua")
    stale = _stale_reason(block, path, file_hash)
    if stale:
        return _empty(f"ngày khai cho file khác ({stale}); cần khai lại")
    try:
        start = _day(block.get("day_start"), "day_start")
        changes = _validate_changes(block.get("changes") or [], None)
        _check_redundant(start, changes)
    except ValueError as exc:
        return _empty(f"khối days hỏng ({exc}), bỏ qua")
    warning = None
    if changes and block.get("fps") is not None:
        try:
            old_rate = _fps(block.get("fps"))
        except ValueError:
            return _empty("fps lúc khai hỏng, không quy đổi được frame; cần khai lại")
        if old_rate != rate:
            scaled = [{"start_f": round(c["start_f"] * rate / old_rate), "day": c["day"]} for c in changes]
            fs = [c["start_f"] for c in scaled]
            if fs[0] <= 0 or any(a >= b for a, b in zip(fs, fs[1:])):
                return _empty(f"fps project đổi ({old_rate} → {rate}), quy đổi làm trùng frame; cần khai lại")
            changes = scaled
            warning = f"fps project đổi ({old_rate} → {rate}), đã quy đổi frame đổi ngày"
    elif changes and block.get("fps") is None:
        return _empty("khối days thiếu fps, không biết frame theo fps nào; cần khai lại")
    out: dict[str, Any] = {"day_start": start, "changes": changes}
    if warning:
        out["warning"] = warning
    return out


def read_days(comp: Path, recs: list[dict], fps: dict) -> dict[str, dict[str, Any]]:
    """Đọc ngày đã khai của các bản ghi (theo id). Không ghi gì."""
    rate = _fps(fps)
    if not isinstance(recs, list):
        raise ValueError("recs phải là danh sách bản ghi")
    store = RecordingStore(comp)
    stored: dict[str, Any] = {}
    load_warning = None
    if store.file.exists():
        try:
            stored = store.raw()
        except ValueError as exc:
            load_warning = str(exc)
    out: dict[str, dict[str, Any]] = {}
    for rec in recs:
        if isinstance(rec, dict) and rec.get("id") and not rec.get("path"):
            out[rec["id"]] = _empty("Thiếu đường dẫn bản ghi, kiểm tra media.")
            continue
        rec_id = _rec_identity(rec)[0]
        out[rec_id] = _empty(load_warning) if load_warning else _read_one(stored.get(rec_id), rec, rate)
    return out


def day_at(entry: dict, source_f: int) -> int | None:
    """Ngày tại frame nguồn `source_f` theo một mục của read_days; chưa khai → None."""
    if not isinstance(entry, dict):
        raise ValueError("entry phải là dict {day_start, changes}")
    if type(source_f) is not int or source_f < 0:
        raise ValueError(f"source_f phải là số nguyên ≥ 0, nhận {source_f!r}")
    start = entry.get("day_start")
    if start is None:
        return None
    day = _day(start, "day_start")
    for c in sorted(entry.get("changes") or [], key=lambda c: c["start_f"]):
        if c["start_f"] > source_f:
            break
        day = c["day"]
    return day


def _boundaries(entry: dict) -> list[int]:
    return sorted(c["start_f"] for c in entry.get("changes") or [])


def timeline_days(timeline: dict, days: dict, main_track: str = "V1",
                  start_f: int | None = None, end_f: int | None = None) -> list[dict[str, Any]]:
    """Chia [start_f, end_f) của track chính thành đoạn có cùng ngày.

    Mỗi đoạn: start_f, end_f, day, recording (bin id hoặc None), src_in_f (frame nguồn ở đầu đoạn hoặc None).
    Đoạn day=None có thêm `reason`: gap | not_recording | speed | unknown_day.
    """
    if not isinstance(timeline, dict) or not isinstance(days, dict):
        raise ValueError("timeline và days phải là dict")
    if timeline.get("next_cursor"):
        raise ValueError("timeline chưa đủ trang (next_cursor khác null); gộp hết các trang trước")
    tracks = [t for t in timeline.get("tracks") or [] if isinstance(t, dict) and t.get("tag") == main_track]
    if not tracks:
        raise ValueError(f"không có track {main_track}")
    if len(tracks) > 1:
        raise ValueError(f"nhiều track tên {main_track}")
    track = tracks[0]
    if track.get("kind") != "video":
        raise ValueError(f"track {main_track} không phải track hình")
    if track.get("hidden"):
        raise ValueError(f"track {main_track} đang ẩn")
    sources = timeline.get("sources") or {}

    clips = []
    for it in timeline.get("items") or []:
        if not isinstance(it, dict) or it.get("kind") != "clip" or it.get("track") != track.get("id"):
            continue
        if it.get("content", "video") != "video" or it.get("enabled", True) is False:
            continue
        s, e = it.get("start_f"), it.get("end_f")
        if type(s) is not int or type(e) is not int or s < 0 or e <= s:
            raise ValueError(f"clip {it.get('id')} có khoảng không hợp lệ")
        clips.append(it)
    clips.sort(key=lambda it: (it["start_f"], it["end_f"]))
    for a, b in zip(clips, clips[1:]):
        if b["start_f"] < a["end_f"]:
            raise ValueError(f"clip {a.get('id')} và {b.get('id')} chồng nhau trên {main_track}")

    lo = 0 if start_f is None else start_f
    if end_f is None:
        dur = (timeline.get("sequence") or {}).get("duration_f")
        hi = dur if type(dur) is int and dur > 0 else max((c["end_f"] for c in clips), default=lo)
    else:
        hi = end_f
    if type(lo) is not int or type(hi) is not int or lo < 0 or hi < lo:
        raise ValueError(f"khoảng không hợp lệ: {start_f!r}..{end_f!r}")

    spans: list[dict[str, Any]] = []

    def add(s: int, e: int, day: int | None, rec: str | None, src: int | None, reason: str | None) -> None:
        if e <= s:
            return
        span: dict[str, Any] = {"start_f": s, "end_f": e, "day": day, "recording": rec, "src_in_f": src}
        if day is None:
            span["reason"] = reason
        if spans:
            p = spans[-1]
            same = (p["end_f"] == s and p["day"] == day and p["recording"] == rec and p.get("reason") == reason)
            contiguous = (src is None and p["src_in_f"] is None) or (
                src is not None and p["src_in_f"] is not None and p["src_in_f"] + (p["end_f"] - p["start_f"]) == src)
            if same and contiguous:
                p["end_f"] = e
                return
        spans.append(span)

    cursor = lo
    for it in clips:
        s, e = max(it["start_f"], lo), min(it["end_f"], hi)
        if e <= s:
            continue
        add(cursor, s, None, None, None, "gap")
        src_id = str(it.get("source")) if it.get("source") is not None else None
        info = sources.get(src_id) if src_id is not None else None
        if not (isinstance(info, dict) and info.get("recording")):
            add(s, e, None, None, None, "not_recording")
            cursor = e
            continue
        src_in = it.get("src_in_f")
        if type(src_in) is not int or src_in < 0:
            raise ValueError(f"clip {it.get('id')} thiếu src_in_f")
        src0 = src_in + (s - it["start_f"])
        speed = it.get("speed", 1.0)
        if not isinstance(speed, (int, float)) or abs(float(speed) - 1.0) > 1e-9:
            add(s, e, None, src_id, src0, "speed")
            cursor = e
            continue
        entry = days.get(src_id)
        if not isinstance(entry, dict) or entry.get("day_start") is None:
            add(s, e, None, src_id, src0, "unknown_day")
            cursor = e
            continue
        t = s
        for b in _boundaries(entry):
            bt = s + (b - src0)
            if bt <= t:
                continue
            if bt >= e:
                break
            add(t, bt, day_at(entry, src0 + (t - s)), src_id, src0 + (t - s), None)
            t = bt
        add(t, e, day_at(entry, src0 + (t - s)), src_id, src0 + (t - s), None)
        cursor = e
    add(cursor, hi, None, None, None, "gap")
    return spans

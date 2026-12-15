# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Đọc, kiểm và ghi dàn ý dùng chung với tab Dàn ý của dock Hoạt động AI."""

from __future__ import annotations

import json
import os
import tempfile
import time
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Literal

ROLES = ("hook", "context", "body", "climax", "meanwhile", "ending")
STYLES = ("normal", "beat_montage", "irony_cut", "meanwhile", "title_card")
STATUSES = ("proposed", "approved", "rejected", "built")
AUTHORS = ("ai", "app")
CONTENT_KEYS = ("ranges", "style", "role", "pov", "music")  # đổi những trường này = đoạn khác, cần duyệt lại
PATCH_KEYS = {*CONTENT_KEYS, "id", "title", "reason", "status", "built"}


class OutlineError(ValueError):
    """Dàn ý sai định dạng hoặc không đọc/ghi được."""


class OutlineConflict(Exception):
    """Phiên bản đã đổi. current rỗng nếu tệp đã bị xóa."""

    def __init__(self, current: dict):
        super().__init__("Phiên bản dàn ý đã thay đổi.")
        self.current = current


def _integer(value, minimum: int = 0) -> bool:
    return type(value) is int and value >= minimum


def _has_offset(value) -> bool:
    if not isinstance(value, str) or "T" not in value:
        return False
    try:
        return datetime.fromisoformat(value).utcoffset() is not None
    except ValueError:
        return False


def validate(data) -> list[str]:
    """Kiểm nội dung dàn ý. Các trường phiên bản ghi được bổ sung khi lưu."""
    if not isinstance(data, dict):
        return ["Dàn ý phải là một đối tượng JSON."]
    errors = []

    def string(obj, key, prefix="", limit=None, required=False):
        value = obj.get(key)
        if not isinstance(value, str) or (required and not value.strip()):
            errors.append(f"{prefix}{key} phải là chuỗi" + (" không rỗng." if required else "."))
        elif limit is not None and len(value) > limit:
            errors.append(f"{prefix}{key} dài quá {limit} ký tự.")

    if not _integer(data.get("version"), 1) or data["version"] != 1:
        errors.append("version phải là 1.")
    if "rev" in data and not _integer(data["rev"], 1):
        errors.append("rev phải là số nguyên dương.")
    if "updated_by" in data and data["updated_by"] not in AUTHORS:
        errors.append("updated_by phải là ai hoặc app.")
    if "updated_at" in data and not _has_offset(data["updated_at"]):
        errors.append("updated_at phải là thời điểm ISO-8601 có múi giờ.")
    string(data, "title", limit=120)
    string(data, "game")

    segments = data.get("segments")
    if not isinstance(segments, list) or len(segments) > 200:
        return errors + ["segments phải là danh sách tối đa 200 đoạn."]

    seen = set()
    for i, segment in enumerate(segments):
        prefix = f"segments[{i}]: "
        if not isinstance(segment, dict):
            errors.append(prefix + "Đoạn phải là một đối tượng JSON.")
            continue
        string(segment, "id", prefix, required=True)
        segment_id = segment.get("id")
        if isinstance(segment_id, str):
            if segment_id in seen:
                errors.append(prefix + f"id trùng: {segment_id}.")
            seen.add(segment_id)
        for key, limit in (("title", 120), ("pov", None), ("reason", 500), ("user_note", 1000)):
            string(segment, key, prefix, limit)
        for key, choices in (("role", ROLES), ("style", STYLES), ("status", STATUSES)):
            if segment.get(key) not in choices:
                errors.append(prefix + f"{key} phải là một trong {', '.join(choices)}.")
        if "music" not in segment or (segment["music"] is not None and not isinstance(segment["music"], str)):
            errors.append(prefix + "music phải là mã nhạc hoặc null.")
        if "built" not in segment:
            errors.append(prefix + "Thiếu trường built.")
        elif (built := segment["built"]) is not None:
            if not isinstance(built, dict):
                errors.append(prefix + "built phải là đối tượng có label và batch_id hoặc null.")
            else:
                string(built, "label", prefix + "built.")
                string(built, "batch_id", prefix + "built.")

        ranges = segment.get("ranges")
        if not isinstance(ranges, list) or len(ranges) > 100:
            errors.append(prefix + "ranges phải là danh sách tối đa 100 khoảng.")
            continue
        for j, span in enumerate(ranges):
            range_prefix = f"{prefix}ranges[{j}]: "
            if not isinstance(span, dict):
                errors.append(range_prefix + "Khoảng phải là một đối tượng JSON.")
                continue
            string(span, "recording", range_prefix, required=True)
            string(span, "note", range_prefix)
            start, end = span.get("start_f"), span.get("end_f")
            if not (_integer(start) and _integer(end) and start < end):
                errors.append(range_prefix + "Cần 0 ≤ start_f < end_f, cả hai là số nguyên.")
    return errors


def _check(data: dict) -> None:
    errors = validate(data)
    if errors:
        raise OutlineError(" ".join(errors))


def _invalid_constant(value: str):
    raise OutlineError(f"Giá trị JSON không hợp lệ: {value}.")


def load(companion: Path) -> dict | None:
    """Trả None khi chưa có tệp. Tệp hỏng phải được sửa trước khi lưu."""
    path = companion / "outline.json"
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file, parse_constant=_invalid_constant)
        _check(data)
        for key in ("rev", "updated_by", "updated_at"):
            if key not in data:
                raise OutlineError(f"Thiếu trường {key}.")
    except FileNotFoundError as e:
        if path.is_symlink():
            raise OutlineError("outline.json là liên kết tới tệp đã mất.") from e
        return None
    except json.JSONDecodeError as e:
        raise OutlineError(f"outline.json có JSON không hợp lệ ở dòng {e.lineno}, cột {e.colno}.") from e
    except (OSError, ValueError, RecursionError) as e:
        raise OutlineError(f"Không đọc được outline.json: {e}") from e
    return data


@contextmanager
def _write_lock(companion: Path):
    # Cùng khóa với dock: byte đầu trên Windows, flock trên Unix.
    # Hệ điều hành tự nhả khóa khi đóng tệp hoặc khi tiến trình kết thúc.
    with (companion / "outline.lock").open("a+b") as file:
        if os.name == "nt":
            import msvcrt

            def try_lock():
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def try_lock():
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

        deadline = time.monotonic() + 2
        while True:
            try:
                try_lock()
                break
            except OSError as e:
                if time.monotonic() >= deadline:
                    raise OutlineError("Không lấy được khóa ghi dàn ý. Thử lại.") from e
                time.sleep(0.01)
        yield


def save(companion: Path, data: dict, base_rev: int | None, by: Literal["ai", "app"]) -> dict:
    """So phiên bản rồi lưu nguyên tử trong cùng một lần giữ khóa."""
    if by not in AUTHORS:
        raise OutlineError("updated_by phải là ai hoặc app.")
    if base_rev is not None and type(base_rev) is not int:
        raise OutlineError("base_rev phải là số nguyên hoặc null.")

    try:
        companion.mkdir(parents=True, exist_ok=True)
        with _write_lock(companion):
            current = load(companion)
            current_rev = current["rev"] if current is not None else None
            if base_rev != current_rev:
                raise OutlineConflict(current if current is not None else {})
            if not isinstance(data, dict):
                raise OutlineError("Dàn ý phải là một đối tượng JSON.")
            saved = data | {"rev": (current_rev or 0) + 1, "updated_by": by,
                            "updated_at": datetime.now().astimezone().isoformat(timespec="seconds")}
            _check(saved)
            encoded = json.dumps(saved, ensure_ascii=False, indent=2, allow_nan=False)
            file = tempfile.NamedTemporaryFile(mode="w", dir=companion, encoding="utf-8", delete=False,
                                               prefix=".outline-", suffix=".tmp")
            temp = Path(file.name)
            try:
                with file:
                    file.write(encoded + "\n")
                os.replace(temp, companion / "outline.json")
            finally:
                temp.unlink(missing_ok=True)
    except OutlineError:
        raise
    except (OSError, ValueError, TypeError, RecursionError) as e:
        raise OutlineError(f"Không ghi được outline.json: {e}") from e
    return saved


def patch_segments(current: dict | None, patch: list[dict]) -> dict:
    """Gộp các trường được gửi vào những đoạn có sẵn, giữ nguyên thứ tự."""
    proposed = deepcopy(current)
    segments = {segment["id"]: segment for segment in proposed["segments"]} if proposed is not None else {}
    for entry in patch:
        segment_id = entry.get("id")
        if not isinstance(segment_id, str) or segment_id not in segments:
            raise OutlineError(f"Không có đoạn id {segment_id!r} trong dàn ý. Dùng outline để thêm đoạn mới.")
        unknown = entry.keys() - PATCH_KEYS
        if unknown:
            raise OutlineError(f"Đoạn {segment_id!r} có trường không được cập nhật qua patch: {', '.join(sorted(unknown))}.")
        segments[segment_id].update(entry)
    if proposed is None:
        raise OutlineError("Chưa có dàn ý. Dùng outline để tạo dàn ý.")
    return proposed


def _without_timecodes(ranges: list[dict]) -> list[dict]:
    """Bỏ `tc` do get_outline thêm để hiển thị."""
    return [{key: value for key, value in span.items() if key != "tc"} for span in ranges]


def merge_ai_save(current: dict | None, proposed: dict) -> tuple[dict, list[str]]:
    """Giữ ghi chú và quyết định của Nhan khi AI cập nhật dàn ý."""
    merged = deepcopy(proposed)
    previous = {segment["id"]: segment for segment in current["segments"]} if current is not None else {}
    warnings = []
    for index, segment in enumerate(merged["segments"]):
        segment["ranges"] = _without_timecodes(segment["ranges"])
        old = previous.get(segment["id"])
        prefix = f"segments[{index}] ({segment['id']}): "
        old_status = old["status"] if old else "proposed"
        old_built = old["built"] if old else None
        wants_built = segment["status"] == "built" or segment["built"] is not None
        if old:
            if segment["user_note"] != old["user_note"]:
                warnings.append(prefix + "Đã giữ ghi chú của Nhan.")
            segment["user_note"] = old["user_note"]
            # Nhan duyệt nội dung cụ thể: AI đổi khoảng/kiểu/vai trò/POV/nhạc của đoạn đã duyệt thì phải duyệt lại.
            old = old | {"ranges": _without_timecodes(old["ranges"])}
            if old_status in ("approved", "built") and any(segment.get(k) != old.get(k) for k in CONTENT_KEYS):
                warnings.append(prefix + "Nội dung đoạn đã duyệt bị đổi: về Đề xuất, nhờ Nhan duyệt lại.")
                segment["status"], segment["built"] = "proposed", None
                continue
        if wants_built and old_status in ("approved", "built"):
            segment["status"] = "built"
            if segment["built"] is None:
                segment["built"] = old_built
            continue
        if wants_built:
            warnings.append(prefix + "Cần Nhan duyệt trước khi đánh dấu đã dựng.")
        if segment["status"] != old_status and segment["status"] != "built":
            warnings.append(prefix + ("Đã giữ trạng thái trong dàn ý." if old else "Đoạn mới ở trạng thái đề xuất."))
        segment["status"] = old_status
        segment["built"] = old_built
    return merged, warnings


def summary(data: dict) -> dict[str, int]:
    """Đếm đoạn theo từng trạng thái, kể cả khi số lượng bằng 0."""
    counts = dict.fromkeys(STATUSES, 0)
    for segment in data["segments"]:
        counts[segment["status"]] += 1
    return counts

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Danh sách POV và kết quả đồng bộ của một project."""

from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path


class PovError(ValueError):
    """Dữ liệu POV không hợp lệ, không truy cập được hoặc đã đổi phiên bản."""


def _name(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PovError("Tên POV phải là chuỗi không rỗng.")
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise PovError("Tên POV có ký tự điều khiển.")
    return unicodedata.normalize("NFC", value.strip())


def _key(name: str) -> str:
    return unicodedata.normalize("NFC", name.casefold())


def _check_color(color: str) -> None:
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise PovError("Màu POV phải có dạng #RRGGBB.")


def _check_sync(sync: dict) -> None:
    if not isinstance(sync, dict) or sync.get("method") not in ("audio", "manual"):
        raise PovError("sync.method phải là audio hoặc manual.")
    for key in ("recording", "main_path", "main_hash", "friend_path", "friend_hash"):
        value = sync.get(key)
        if not isinstance(value, str) or not value.strip():
            raise PovError(f"sync.{key} phải là chuỗi không rỗng.")
    offset = sync.get("offset_s")
    if type(offset) not in (int, float) or not -sys.float_info.max <= offset <= sys.float_info.max:
        raise PovError("sync.offset_s phải là số hữu hạn.")


def _check(data: dict) -> None:
    if not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1:
        raise PovError("schema phải là 1.")
    if not isinstance(data.get("povs"), list) or not isinstance(data.get("decisions"), list):
        raise PovError("povs và decisions phải là danh sách.")
    if not all(isinstance(decision, dict) for decision in data["decisions"]):
        raise PovError("Mỗi quyết định POV phải là một đối tượng.")

    seen = set()
    for entry in data["povs"]:
        if not isinstance(entry, dict) or not {"name", "color", "folder", "rev", "sync"} <= entry.keys():
            raise PovError("Mỗi POV cần có name, color, folder, rev và sync.")
        name = _name(entry["name"])
        if name != entry["name"] or _key(name) in seen:
            raise PovError(f"Tên POV bị trùng hoặc chưa chuẩn hóa: {entry['name']!r}.")
        seen.add(_key(name))
        _check_color(entry["color"])
        folder = entry["folder"]
        if folder is not None and (not isinstance(folder, str) or "\0" in folder or not Path(folder).is_absolute()):
            raise PovError("folder phải là đường dẫn tuyệt đối hoặc null.")
        if type(entry["rev"]) is not int or entry["rev"] < 1:
            raise PovError("rev phải là số nguyên dương.")
        if entry["sync"] is not None:
            _check_sync(entry["sync"])


def _json_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise PovError("Đối tượng JSON có khóa trùng.")
    return result


def _json_float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise PovError(f"Giá trị JSON không hữu hạn: {raw}.")
    return value


def load(companion: Path) -> dict:
    """Đọc POV, trả danh sách rỗng khi project chưa có pov.json."""
    path = companion / "pov.json"
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file, object_pairs_hook=_json_object, parse_float=_json_float, parse_constant=_json_float)
        _check(data)
    except FileNotFoundError as exc:
        if path.is_symlink():
            raise PovError("pov.json là liên kết tới tệp đã mất.") from exc
        return {"schema": 1, "povs": [], "decisions": []}
    except (OSError, ValueError, RecursionError) as exc:
        raise PovError(f"Không đọc được pov.json: {exc}") from exc
    return data


def _find(data: dict, name: str) -> dict | None:
    key = _key(name)
    return next((entry for entry in data["povs"] if _key(entry["name"]) == key), None)


def _require(data: dict, name: str) -> dict:
    entry = _find(data, name)
    if entry is None:
        raise PovError(f"Chưa đăng ký POV {name!r}.")
    return entry


def get(companion: Path, name: str) -> dict:
    """Tìm theo tên đã bỏ khoảng trắng đầu cuối và không phân biệt hoa thường."""
    return _require(load(companion), _name(name))


@contextmanager
def _write_lock(companion: Path):
    # Khóa tệp riêng để giữ nguyên qua lần thay pov.json. Hệ điều hành tự nhả khi đóng tệp.
    companion.mkdir(parents=True, exist_ok=True)
    with (companion / "pov.lock").open("a+b") as file:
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
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise PovError("Không lấy được khóa ghi POV. Thử lại.") from exc
                time.sleep(0.01)
        yield


def _write(companion: Path, data: dict) -> None:
    encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    file = tempfile.NamedTemporaryFile(
        mode="w", dir=companion, encoding="utf-8", delete=False, prefix=".pov-", suffix=".tmp",
    )
    temp = Path(file.name)
    try:
        with file:
            file.write(encoded + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, companion / "pov.json")
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _edit(companion: Path):
    try:
        with _write_lock(companion):
            yield load(companion)
    except PovError:
        raise
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        raise PovError(f"Không ghi được pov.json: {exc}") from exc


def register(companion: Path, name: str, color: str, folder: str | Path | None = None) -> dict:
    """Thêm POV hoặc cập nhật màu và thư mục, giữ sync nếu thư mục vẫn như cũ."""
    name = _name(name)
    _check_color(color)
    color = color.upper()
    if folder is not None:
        try:
            path = Path(folder).expanduser()
            if not path.is_absolute():
                raise PovError("Thư mục POV phải là đường dẫn tuyệt đối.")
            path = path.resolve()
            if path.exists() and not path.is_dir():
                raise PovError("Đường dẫn POV phải trỏ đến thư mục.")
            folder = str(path)
        except PovError:
            raise
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise PovError(f"Thư mục POV không hợp lệ: {exc}") from exc

    with _edit(companion) as data:
        entry = _find(data, name)
        if entry is None:
            entry = {"name": name, "color": color, "folder": folder, "rev": 1, "sync": None}
            data["povs"].append(entry)
        else:
            old_folder = entry["folder"]
            folder_changed = folder is not None and (
                old_folder is None or os.path.normcase(folder) != os.path.normcase(old_folder)
            )
            if not folder_changed and entry["color"].upper() == color:
                return entry
            if folder_changed:
                entry.update(folder=folder, sync=None)
            entry.update(color=color, rev=entry["rev"] + 1)
        _write(companion, data)
    return entry


def save_sync(companion: Path, name: str, base_rev: int, sync: dict) -> dict:
    """Lưu kết quả nếu phiên bản POV vẫn trùng với lúc bắt đầu đồng bộ."""
    name = _name(name)
    if type(base_rev) is not int or base_rev < 1:
        raise PovError("base_rev phải là số nguyên dương.")
    _check_sync(sync)
    with _edit(companion) as data:
        entry = _require(data, name)
        if entry["rev"] != base_rev:
            raise PovError(f"POV {entry['name']!r} đã đổi phiên bản trong lúc đồng bộ. Chạy lại đồng bộ.")
        entry.update(sync=sync | {"offset_s": float(sync["offset_s"])}, rev=base_rev + 1)
        _write(companion, data)
    return entry


def decisions(timeline: dict) -> list[dict]:
    """Đọc mốc thực của các title POV trên sequence, kể cả sau Ctrl+Z và mở lại."""
    sequence = timeline["sequence"]["uuid"]
    return [{"sequence": sequence, "pov": item["pov"], "start_f": item["start_f"], "end_f": item["end_f"],
             "type": "pov_placeholder" if item["pov_waiting"] else "pov_switch", "reason": item["pov_reason"]}
            for item in timeline["items"] if item.get("pov")]


def with_decisions(data: dict, timeline: dict) -> dict:
    other = [d for d in data["decisions"] if d.get("sequence") != timeline["sequence"]["uuid"]]
    return data | {"decisions": other + decisions(timeline)}


def save_decisions(companion: Path, timeline: dict) -> None:
    """Chỉ cập nhật sequence đang sửa, giữ các bản ghi và job đồng bộ khác."""
    with _edit(companion) as data:
        updated = with_decisions(data, timeline)
        if updated != data:
            _write(companion, updated)

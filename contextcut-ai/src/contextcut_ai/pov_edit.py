# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Ánh xạ op POV từ timeline đang mở sang file nguồn đã đồng bộ."""

from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

from . import media, pov

POV_TYPES = ("pov_placeholder", "pov_switch")
# Các op chèn vào chỗ trống hoặc sửa phụ đề không đổi ánh xạ của clip đang có.
CHANGES_PLACEMENTS = ("cut_range", "split", "trim", "move", "zoom")


class CutEdge(NamedTuple):
    field: str
    source: str | None
    frame: int
    main: bool
    source_end: int | None = None


def cut_edges(requested: list[dict], enriched: list[dict], timeline: dict) -> dict[int, list[CutEdge]]:
    """Đổi từng mép POV sang nguồn; placeholder vẫn có thể đặt khi chưa có file hoặc clip nền."""
    result = {}
    for index, (raw, op) in enumerate(zip(requested, enriched, strict=True)):
        if op.get("type") not in POV_TYPES:
            continue
        track = _video_track(timeline["tracks"], raw.get("main_track", "V1"))
        clips = [clip for clip in timeline["items"] if track is not None and clip["track"] == track["id"]
                 and clip["kind"] == "clip" and clip.get("enabled") and clip.get("content") == "video"
                 and clip.get("speed") == 1]
        edges = result[index] = []
        for field, inside in (("start_f", op["start_f"]), ("end_f", op["end_f"] - 1)):
            frame = op[field]
            matches = [clip for clip in clips if clip["start_f"] <= inside < clip["end_f"]]
            if len(matches) == 1:
                clip = matches[0]
                first, last = clip.get("src_in_f"), clip.get("src_out_f")
                if type(first) is int and type(last) is int and last - first == clip["end_f"] - clip["start_f"]:
                    edges.append(CutEdge(field, clip.get("source"), first + frame - clip["start_f"], True, last))
            if not edges or edges[-1].field != field:
                edges.append(CutEdge(field, None, frame, True))
            if op["type"] == "pov_switch":
                edges.append(CutEdge(field, op["source"], op["in_f"] + frame - op["start_f"], False))
    return result


def _video_track(tracks: list[dict], ref: str | int) -> dict | None:
    if isinstance(ref, str) and ref.strip():
        wanted = ref.strip().casefold()
        by_tag = [track for track in tracks if track["tag"].casefold() == wanted]
        matches = by_tag or [track for track in tracks if track["name"].casefold() == wanted]
    elif type(ref) in (int, float):
        matches = [track for track in tracks if track["id"] == ref]
    else:
        matches = []
    if len(matches) == 1 and matches[0]["kind"] == "video" and not matches[0].get("hidden"):
        return matches[0]
    return None


def _main_clip(timeline: dict, track_id: int, start: int, end: int) -> dict:
    clips = [item for item in timeline["items"] if item["track"] == track_id and item["kind"] == "clip"
             and item["start_f"] < end and item["end_f"] > start]
    if len(clips) > 1:
        raise pov.PovError("Khoảng POV đi qua nhiều clip của Nhan. Chia thành từng khoảng nằm trọn trong một clip.")
    if not clips or clips[0]["start_f"] > start or clips[0]["end_f"] < end:
        raise pov.PovError("Khoảng POV có khe trống trên track của Nhan.")
    clip = clips[0]
    if clip.get("enabled") is not True or clip.get("content") != "video":
        raise pov.PovError("Khoảng POV cần một clip hình đang bật của Nhan.")
    if type(clip.get("speed")) not in (int, float) or clip["speed"] != 1:
        raise pov.PovError("Chỉ chuyển POV trên clip của Nhan có tốc độ 1x.")
    return clip


def _absolute_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("cần đường dẫn tuyệt đối")
    return path.resolve()


def _verified_file(path: Path, expected: str, hashes: dict[Path, str]) -> None:
    try:
        if path not in hashes:
            before = path.stat()
            digest = media.fast_hash(path)
            after = path.stat()
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
                raise pov.PovError(f"File nguồn đổi trong lúc kiểm tra: {path}. Chạy lại sync_pov.")
            hashes[path] = digest
    except OSError as exc:
        raise pov.PovError(f"Không đọc được file nguồn đã đồng bộ: {path}.") from exc
    if hashes[path] != expected:
        raise pov.PovError(f"Nội dung file nguồn đã thay đổi: {path}. Chạy lại sync_pov.")


def _switch(op: dict, entry: dict, timeline: dict, sources: list[dict], hashes: dict[Path, str]) -> None:
    sync = entry["sync"]
    if sync is None:
        raise pov.PovError(f"Chưa đồng bộ POV {entry['name']}. Gọi sync_pov trước khi chuyển góc.")
    start, end = op["start_f"], op["end_f"]
    tracks = timeline["tracks"]  # Thứ tự hiển thị từ trên xuống (§8.3 của protocol).
    track = _video_track(tracks, op.pop("main_track", "V1"))
    if track is None:
        raise pov.PovError("main_track phải chỉ rõ một track hình đang hiển thị của Nhan.")
    target = _video_track(tracks, op["track"])
    if target is None or tracks.index(target) >= tracks.index(track):
        raise pov.PovError("track phải là track hình đang hiển thị phía trên main_track để thấy POV.")
    clip = _main_clip(timeline, track["id"], start, end)
    recording = sync["recording"]
    if clip.get("source") != recording:
        raise pov.PovError(f"Clip bên dưới không khớp bản ghi {recording} đã đồng bộ với {entry['name']}.")

    main = next((source for source in sources if source["id"] == recording), None)
    if not main or not main.get("path") or not main.get("recording") or not main.get("has_video"):
        raise pov.PovError(f"Bản ghi {recording} của Nhan phải là video trong bin.")
    try:
        main_path = _absolute_path(sync["main_path"])
        friend_path = _absolute_path(sync["friend_path"])
        if _absolute_path(main["path"]) != main_path:
            raise pov.PovError(f"Đường dẫn bản ghi {recording} đã đổi. Chạy lại sync_pov.")
        # Đường dẫn của clip tạo trong app có thể rỗng hoặc không trỏ tới file trên đĩa.
        friends = [source for source in sources if source.get("recording") and source.get("path")
                   and Path(source["path"]).is_absolute() and _absolute_path(source["path"]) == friend_path]
    except pov.PovError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise pov.PovError(f"Không đọc được đường dẫn nguồn đã đồng bộ với {entry['name']}.") from exc
    if not friends:
        raise pov.PovError(f"Chưa nhập file POV đã đồng bộ vào bin: {friend_path}.")
    if len(friends) != 1:
        raise pov.PovError(f"File POV {friend_path} có nhiều mục trong bin. Giữ một mục để xác định source.")
    friend = friends[0]
    if main_path == friend_path or sync["main_hash"] == sync["friend_hash"]:
        raise pov.PovError("Hai nguồn POV trùng file hoặc trùng nội dung.")
    if not main.get("ready") or not friend.get("ready") or not friend.get("has_video"):
        raise pov.PovError("Hai nguồn POV phải là video đã nạp xong trong bin.")
    _verified_file(main_path, sync["main_hash"], hashes)
    _verified_file(friend_path, sync["friend_hash"], hashes)

    fps = Fraction(timeline["fps"]["num"], timeline["fps"]["den"])
    first = clip.get("src_in_f")
    last = clip.get("src_out_f")
    main_duration = main.get("duration_f")
    if (type(first) is not int or type(last) is not int or type(main_duration) is not int
            or not 0 <= first < last or last - first != clip["end_f"] - clip["start_f"]):
        raise pov.PovError("Không xác định được khoảng nguồn của clip Nhan.")
    main_in = first + start - clip["start_f"]
    duration = end - start
    if main_in + duration > main_duration:
        raise pov.PovError("Khoảng POV vượt thời lượng nguồn của Nhan.")
    friend_in = main_in + round(Fraction(str(sync["offset_s"])) * fps)
    friend_duration = friend.get("duration_f")
    if type(friend_duration) is not int or not 0 <= friend_in <= friend_duration - duration:
        raise pov.PovError("Khoảng POV vượt giới hạn file nguồn của bạn.")
    op.update(source=friend["id"], in_f=friend_in)
    op.setdefault("label_track", "V3")


def enrich(companion: Path, ops: list[dict], timeline: dict, sources: list[dict]) -> list[dict]:
    """Điền trường POV nội bộ từ pov.json và một bản chụp timeline/bin cùng revision."""
    if not any(op.get("type") in POV_TYPES for op in ops):
        return [dict(op) for op in ops]

    data = pov.load(companion)
    hashes: dict[Path, str] = {}
    out = []
    placement_change = None
    for index, raw in enumerate(ops):
        op = dict(raw)
        kind = op.get("type")
        if kind in POV_TYPES:
            try:
                if placement_change is not None:
                    raise pov.PovError(f"Op {placement_change} đứng trước và có thể đổi ánh xạ timeline. Dùng đợt riêng.")
                for field in ("source", "in_f", "color"):
                    if field in op:
                        raise pov.PovError(f"ContextCut tự điền {field} từ POV đã đăng ký.")
                if not isinstance(op.get("reason"), str) or not op["reason"].strip():
                    raise pov.PovError("Mỗi op POV cần ghi reason.")
                if "allow_cut" in op and not isinstance(op["allow_cut"], str):
                    raise pov.PovError("allow_cut phải là chuỗi lý do.")
                start, end = op.get("start_f"), op.get("end_f")
                whole_frames = all(type(frame) is int or isinstance(frame, float) and frame.is_integer()
                                   for frame in (start, end))
                if not whole_frames or not 0 <= start < end:
                    raise pov.PovError("Khoảng POV cần hai frame nguyên, 0 ≤ start_f < end_f.")
                entry = pov._require(data, pov._name(op.get("pov")))
                op.update(pov=entry["name"], color=entry["color"], start_f=int(start), end_f=int(end))
                op.setdefault("track", "V2")
                if kind == "pov_switch":
                    _switch(op, entry, timeline, sources, hashes)
                else:
                    op.pop("main_track", None)
            except pov.PovError as exc:
                raise pov.PovError(f"Op {index} ({kind}): {exc}") from exc
        elif kind in CHANGES_PLACEMENTS:
            placement_change = index
        out.append(op)
    return out

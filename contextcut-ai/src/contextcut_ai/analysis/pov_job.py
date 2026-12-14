# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Đồng bộ hai file nguồn. Chưa áp dụng bất kỳ ánh xạ nào lên timeline đã dựng."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from .. import media, pov, trackmap

VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts", ".m2ts", ".flv"}


def friend_file(entry: dict, filename: str | None) -> Path:
    if not entry["folder"] or not (root := Path(entry["folder"])).is_dir():
        raise pov.PovError("Chưa có thư mục source của bạn. Gọi register_pov với folder khi có source.")
    root = root.resolve()
    if filename is None:
        choices = sorted(p.name for p in root.iterdir() if p.suffix.lower() in VIDEO and p.is_file())
        if not choices:
            raise pov.PovError(f"Chưa thấy video trong {root}.")
        if len(choices) > 1:
            raise pov.PovError(f"Có {len(choices)} video, chọn friend_file theo tên file, ví dụ {choices[:5]}.")
        filename = choices[0]
    if filename != Path(filename).name or ":" in filename or "\0" in filename:
        raise pov.PovError("friend_file chỉ nhận tên video, không kèm thư mục.")
    path = (root / filename).resolve()
    if path.parent != root or path.suffix.lower() not in VIDEO or not path.is_file():
        raise pov.PovError("friend_file phải là tên video có sẵn ngay trong thư mục POV đã đăng ký.")
    return path


def _stamp(path: Path) -> tuple[int, int]:
    st = path.stat()
    return st.st_size, st.st_mtime_ns


def prepare(comp: Path, entry: dict, recordings: list[dict], fps: dict, recording: str | None,
            filename: str | None, main_stream: int | None, friend_stream: int | None,
            main_f: int | None, friend_f: int | None) -> dict:
    if (main_f is None) != (friend_f is None):
        raise pov.PovError("Cần cả main_f và friend_f của cùng một sự kiện trên hai file nguồn.")
    if main_f is not None and (main_stream is not None or friend_stream is not None):
        raise pov.PovError("Khi dùng mốc tay, bỏ main_stream và friend_stream.")
    candidates = [r for r in recordings if recording is None or r["id"] == recording]
    if len(candidates) != 1:
        raise pov.PovError("Chọn rõ recording là id bản ghi của Nhan trong list_recordings.")
    rec = candidates[0]
    if rec.get("ready") is False or not rec.get("path"):
        raise pov.PovError("Bản ghi của Nhan chưa sẵn sàng trong project.")
    friend = friend_file(entry, filename)
    main = Path(rec["path"]).resolve(strict=True)
    if not main.is_file() or main.samefile(friend):
        raise pov.PovError("Cần hai file nguồn riêng biệt của Nhan và bạn.")
    return {"companion": str(comp), "name": entry["name"], "base_rev": entry["rev"], "recording": rec["id"],
            "main_path": str(main), "friend_path": str(friend), "fps": fps,
            "stamps": [_stamp(main), _stamp(friend)], "main_stream": main_stream, "friend_stream": friend_stream,
            "main_f": main_f, "friend_f": friend_f}


def _streams(probe: media.Probe, index: int | None, known: dict | None = None) -> list[int]:
    available = [s.index for s in probe.streams]
    if not available:
        raise pov.PovError("Video thiếu tiếng. Chọn mốc tay main_f và friend_f.")
    if index is not None:
        if index not in available:
            raise pov.PovError(f"Stream {index} không có trong các stream audio {available}.")
        return [index]
    mapping = known["track_map"] if known else trackmap.default_map(probe.streams)
    choices = [t["index"] for role in ("discord", "mix") for t in mapping
               if t["role"] == role and t["index"] in available]
    return choices or available[:1]


def _audio(params, main, friend, probes, report):
    from . import pov_sync

    info = trackmap.RecordingStore(params["companion"]).get(params["recording"])
    if info and (Path(info["path"]) != main or info["file_hash"] != params["main_hash"]):
        info = None
    left = _streams(probes[0], params["main_stream"], info)
    right = _streams(probes[1], params["friend_stream"])
    # Thử Discord ở cả hai đầu, sau đó Mix. Tránh quét mọi tổ hợp trên file dài.
    pairs = list(dict.fromkeys([(left[0], right[0]), (left[-1], right[-1])]))
    failures = []
    for i, (a, b) in enumerate(pairs):
        def progress(stage, progress=0.0):
            report(f"Stream {a} ↔ {b} · {stage}", progress=0.05 + 0.9 * (i + 0.65 * progress) / len(pairs))

        try:
            result = pov_sync.measure(main, a, friend, b, progress)
            return dict(result, method="audio", main_stream=a, friend_stream=b)
        except pov_sync.AudioJitter as e:
            from . import pov_visual

            def visual_progress(stage, progress):
                report(stage, progress=0.05 + 0.9 * (i + 0.65 + 0.35 * progress) / len(pairs))

            fps = Fraction(params["fps"]["num"], params["fps"]["den"])
            try:
                result = pov_visual.refine(main, friend, e.rough_s, fps, visual_progress)
            except pov_sync.NoMatch as visual_error:
                failures.append(f"{a} ↔ {b} ({e} {visual_error})")
                continue
            return dict(result, method="audio", refinement="shared_fades", main_stream=a, friend_stream=b,
                        audio_offset_s=e.rough_s, anchors=e.anchors, confidence=e.confidence)
        except pov_sync.NoMatch as e:
            failures.append(f"{a} ↔ {b} ({e})")
    raise pov.PovError("Không đủ bằng chứng đồng bộ " + ", ".join(failures)
                       + ". Chọn stream có tiếng chung hoặc hỏi Nhan mốc tay main_f và friend_f.")


def run(params: dict, report) -> dict:
    comp = Path(params["companion"])
    main, friend = Path(params["main_path"]), Path(params["friend_path"])
    fps = Fraction(params["fps"]["num"], params["fps"]["den"])

    def check_files():
        if [_stamp(main), _stamp(friend)] != [tuple(s) for s in params["stamps"]]:
            raise pov.PovError("File nguồn đã thay đổi, cần chạy lại sync_pov.")

    report("Kiểm tra hai bản ghi", progress=0.01)
    check_files()
    probes = [media.probe(path) for path in (main, friend)]
    if any(not p.has_video or p.duration_s <= 0 for p in probes):
        raise pov.PovError("Cần hai video đọc được thời lượng.")
    identity = {key: params[key] for key in ("recording", "main_path", "friend_path", "fps")}
    identity.update(main_hash=media.fast_hash(main), friend_hash=media.fast_hash(friend))
    if identity["main_hash"] == identity["friend_hash"]:
        raise pov.PovError("Hai bản ghi trùng nội dung. Kiểm tra lại nguồn POV.")
    if params["main_f"] is not None:
        a, b = params["main_f"], params["friend_f"]
        if any(f < 0 or f / fps >= p.duration_s for f, p in zip((a, b), probes, strict=True)):
            raise pov.PovError("Mốc tay nằm ngoài thời lượng nguồn.")
        measured = dict(method="manual", main_f=a, friend_f=b, offset_s=float((b - a) / fps))
    else:
        measured = _audio(params | identity, main, friend, probes, report)
    sync = identity | measured
    sync["offset_f"] = round(sync["offset_s"] * fps)
    report("Lưu kết quả đồng bộ", progress=0.98)
    check_files()
    return pov.save_sync(comp, params["name"], params["base_rev"], sync)

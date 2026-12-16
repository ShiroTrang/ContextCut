# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Đọc số ngày trên HUD game (vd. F3 Minecraft "Local Difficulty: … (Day 2)") ở vài frame nguồn được chọn.

Chạy theo yêu cầu, CPU (RapidOCR đã có sẵn), không quét liên tục: mỗi frame trích bằng `vision.extract_frames`,
cắt vùng `rect`, OCR rồi xoá ảnh ngay. Kết quả từng frame ghi vào cache JSON nhỏ để chạy lại/tiếp tục.
Chỉ báo cáo bằng chứng: không suy ra +1, không đoán frame chuyển ngày, không ghi `recordings.json`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import unicodedata
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

MAX_FRAMES = 120
DEFAULT_RECT = [0.0, 0.51, 0.5, 0.16]
MIN_CONFIDENCE = 0.75
EXTRACT_WIDTH_MAX = 1920
OCR_MAX_SIDE = 960
MIN_CROP_HEIGHT = 96  # cắt thấp hơn thì phóng lên trước khi OCR (chữ F3 nhỏ)
MAX_LINES = 4
MAX_LINE_CHARS = 120
BATCH = 4
CACHE_VERSION = 3

Ocr = Callable[[np.ndarray], list[tuple[str, float]]]
Extract = Callable[[str | Path, list[int], Fraction, int, Path], dict[int, Any]]

# "Day 2", "(Day 2)", "Day: 12", "Ngày 3", "Ngay 3"; chữ khoá phải đứng riêng, số phải toàn chữ số ASCII.
_DAY_RE = re.compile(r"(?<![A-Za-z])(day|ngay)\s*[:#]?\s*(\d{1,5})(?![\d.,]|[A-Za-z])", re.IGNORECASE)


class DayHudError(Exception):
    pass


def _fold(text: str) -> str:
    """NFC, bỏ dấu tiếng Việt (Ngày → Ngay, đ → d) để so chữ khoá; chữ số giữ nguyên."""
    text = unicodedata.normalize("NFD", text).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def parse_day(lines: list[tuple[str, float]], min_confidence: float = MIN_CONFIDENCE) -> dict[str, Any]:
    """Dòng OCR → {day, raw_day, confidence, status, matched}. Chặt: chỉ nhận Day/Ngày + số.

    status: ok | day_zero (day=0 giữ nguyên để review) | low_confidence | ambiguous | no_match.
    `day` chỉ khác None khi ok hoặc day_zero; `raw_day` luôn là số đọc được (nếu có) để người xem đối chiếu.
    """
    hits: list[tuple[int, float, str]] = []
    for text, confidence in lines:
        for m in _DAY_RE.finditer(_fold(text)):
            hits.append((int(m.group(2)), float(confidence), m.group(0)))
    if not hits:
        return dict(day=None, raw_day=None, confidence=0.0, status="no_match", matched=None)
    values = sorted({h[0] for h in hits})
    best = max(hits, key=lambda h: h[1])
    if len(values) > 1:
        return dict(day=None, raw_day=None, candidates=values, confidence=round(best[1], 3),
                    status="ambiguous", matched=best[2])
    day, confidence, matched = best
    base = dict(raw_day=day, confidence=round(confidence, 3), matched=matched)
    if confidence < min_confidence:
        return dict(base, day=None, status="low_confidence")
    if day == 0:
        return dict(base, day=0, status="day_zero")
    return dict(base, day=day, status="ok")


def _validate(params: dict) -> tuple[Fraction, list[int], list[float]]:
    try:
        fps = Fraction(int(params["fps"]["num"]), int(params["fps"]["den"]))
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
        raise DayHudError("fps cần dạng {num, den} hợp lệ") from e
    if fps <= 0:
        raise DayHudError("fps phải lớn hơn 0")
    frames = params.get("frames")
    if not isinstance(frames, list) or not frames:
        raise DayHudError("Cần danh sách frames (frame nguồn theo fps project)")
    if any(isinstance(f, bool) or not isinstance(f, int) or f < 0 for f in frames):
        raise DayHudError("frames phải là số nguyên không âm")
    frames = list(dict.fromkeys(frames))
    if len(frames) > MAX_FRAMES:
        raise DayHudError(f"Tối đa {MAX_FRAMES} frame mỗi lần quét, nhận {len(frames)}")
    rect = params.get("rect") or DEFAULT_RECT
    if (not isinstance(rect, list) or len(rect) != 4
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in rect)):
        raise DayHudError("rect phải là [x, y, w, h] chuẩn hoá 0..1")
    x, y, w, h = (float(v) for v in rect)
    if not (0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0 and x + w <= 1.0001 and y + h <= 1.0001):
        raise DayHudError("rect nằm ngoài khung hình")
    return fps, frames, [x, y, w, h]


def _settings(rect: list[float], width: int, min_confidence: float) -> dict[str, Any]:
    return dict(v=CACHE_VERSION, rect=[round(v, 4) for v in rect], width=width,
                min_confidence=min_confidence, ocr_max_side=OCR_MAX_SIDE, min_crop_h=MIN_CROP_HEIGHT)


def cache_path(root: Path, media_hash: str, fps: Fraction, settings: dict) -> Path:
    key = json.dumps(dict(hash=media_hash, fps=[fps.numerator, fps.denominator], **settings), sort_keys=True)
    return root / "day_hud" / f"{hashlib.sha1(key.encode()).hexdigest()[:16]}.json"


def _load(path: Path) -> dict[str, dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): v for k, v in data.get("frames", {}).items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path: Path, identity: dict, entries: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.tmp{os.getpid()}.json")
    tmp.write_text(json.dumps(dict(identity, frames=entries), ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _crop(frame: np.ndarray, rect: list[float]) -> tuple[np.ndarray, list[int]]:
    rows, cols = frame.shape[:2]
    x0, y0 = int(rect[0] * cols), int(rect[1] * rows)
    x1, y1 = min(cols, math.ceil((rect[0] + rect[2]) * cols)), min(rows, math.ceil((rect[1] + rect[3]) * rows))
    return frame[y0:y1, x0:x1], [x0, y0, x1 - x0, y1 - y0]


def _read_rgb(path: Path) -> np.ndarray:
    import cv2  # có sẵn qua rapidocr (opencv-python)

    # imdecode thay cho imread: imread không mở được đường dẫn có dấu trên Windows
    data = np.fromfile(str(path), dtype=np.uint8)
    bgr = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if bgr is None:
        raise DayHudError(f"không đọc được ảnh {path.name}")
    return bgr[..., ::-1]


def _upscale(crop: np.ndarray) -> np.ndarray:
    if crop.shape[0] >= MIN_CROP_HEIGHT or crop.size == 0:
        return crop
    import cv2

    scale = math.ceil(MIN_CROP_HEIGHT / crop.shape[0])
    return cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


# Minecraft F3 dùng chữ dạng lưới. So khớp cả "(Day ", từng chữ số và dấu đóng
# để không biến kết quả OCR mơ hồ như "0ay 37" thành một ngày hợp lệ.
def _bits(rows: list[int], width: int = 5) -> np.ndarray:
    return ((np.array(rows)[:, None] >> np.arange(width - 1, -1, -1)) & 1).astype(np.uint8)


_PREFIX = np.hstack((_bits([2, 4, 8, 8, 8, 4, 2, 0], 4), _bits([30, 17, 17, 17, 17, 17, 30, 0]),
                     np.zeros((8, 1), np.uint8), _bits([0, 0, 14, 1, 15, 17, 15, 0]),
                     np.zeros((8, 1), np.uint8), _bits([0, 0, 17, 17, 17, 15, 1, 30]), np.zeros((8, 5), np.uint8)))
_DIGITS = [_bits(rows) for rows in (
    [14, 17, 19, 21, 25, 17, 14], [4, 12, 4, 4, 4, 4, 31], [14, 17, 1, 6, 8, 17, 31],
    [14, 17, 1, 6, 1, 17, 14], [2, 6, 10, 18, 31, 2, 2], [31, 16, 30, 1, 1, 17, 14],
    [6, 8, 16, 30, 17, 17, 14], [31, 17, 1, 2, 4, 4, 4], [14, 17, 17, 14, 17, 17, 14],
    [14, 17, 17, 15, 1, 2, 12])]
_CLOSE = _bits([4, 2, 1, 1, 1, 2, 4], 3)


def _pixel_day(crop: np.ndarray) -> list[tuple[str, float]]:
    import cv2

    # Chroma subsampling làm màu nền tràn vào nét chữ mảnh. Dùng độ sáng thay vì từng kênh.
    mask = (cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) >= 175).astype(np.uint8)
    h, w = mask.shape
    found = []
    for scale in range(1, min(8, h // 8, w // 35) + 1):
        prefix = cv2.resize(_PREFIX, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
        scores = cv2.matchTemplate(mask, prefix, cv2.TM_CCOEFF_NORMED)
        for y, x in np.argwhere(scores >= .90)[:8]:
            digits = ""
            for i in range(6):
                left = x + (26 + 6 * i) * scale
                if left + 3 * scale > w:
                    break
                glyph = mask[y + scale // 2:y + 7 * scale:scale, left + scale // 2:left + 5 * scale:scale]
                if digits and np.array_equal(glyph[:, :3], _CLOSE):
                    found.append((f"(Day {digits})", float(scores[y, x])))
                    break
                digit = next((str(j) for j, pattern in enumerate(_DIGITS) if np.array_equal(glyph, pattern)), None)
                if digit is None:
                    break
                digits += digit
    return found


def _evidence_lines(lines: list[tuple[str, float]]) -> list[dict]:
    ranked = sorted(lines, key=lambda line: bool(_DAY_RE.search(_fold(line[0]))), reverse=True)
    return [dict(text=t[:MAX_LINE_CHARS], confidence=round(c, 3)) for t, c in ranked[:MAX_LINES]]


def scan(params: dict, report: Callable[..., None], *, ocr: Ocr, extract: Extract,
         source_fps: Fraction, source_size: tuple[int, int],
         min_confidence: float = MIN_CONFIDENCE) -> dict[str, Any]:
    """Lõi có thể tiêm phụ thuộc (test không cần model/ffmpeg). `run` nối với RapidOCR + ffmpeg thật."""
    from ..vision import FrameError, source_index

    fps, frames, rect = _validate(params)
    media_hash = str(params.get("hash") or "")
    if not media_hash:
        raise DayHudError("Thiếu hash của bản ghi")
    width = min(EXTRACT_WIDTH_MAX, int(source_size[0]) or EXTRACT_WIDTH_MAX)
    settings = _settings(rect, width, min_confidence)
    root = Path(params["companion"]) if params.get("companion") else Path(params["path"]).parent
    cfile = cache_path(root, media_hash, fps, settings)
    identity = dict(hash=media_hash, fps=dict(num=fps.numerator, den=fps.denominator),
                    recording=params.get("recording"), settings=settings)
    entries = _load(cfile)
    todo = [f for f in frames if str(f) not in entries]
    cached = len(frames) - len(todo)
    workdir = cfile.parent / f"frames-{cfile.stem}-{os.getpid()}"
    report(f"Đọc HUD ngày ở {len(todo)} frame ({cached} có sẵn trong cache)", progress=0.02)
    try:
        for start in range(0, len(todo), BATCH):
            batch = todo[start:start + BATCH]
            src = {f: source_index(f, fps, source_fps) for f in batch}
            images = extract(params["path"], list(src.values()), source_fps, width, workdir)
            for f in batch:
                s = src[f]
                entry: dict[str, Any] = dict(source_index=s, time_s=round(float(Fraction(f) / fps), 3))
                image = images.get(s)
                try:
                    if image is None or isinstance(image, (FrameError, Exception)):
                        raise DayHudError(str(image) if image is not None else f"không có ảnh frame nguồn {s}")
                    crop, box = _crop(_read_rgb(Path(image)), rect)
                    if crop.size == 0:
                        raise DayHudError("vùng cắt rỗng")
                    lines = _pixel_day(crop)
                    entry["method"] = "pixel_f3" if lines else "rapidocr"
                    if not lines:
                        lines = [(str(t), float(c)) for t, c in ocr(_upscale(crop))]
                    entry.update(parse_day(lines, min_confidence), crop_px=box, lines=_evidence_lines(lines))
                except DayHudError as e:
                    entry.update(day=None, raw_day=None, confidence=0.0, status="error", error=str(e)[:200])
                finally:
                    if isinstance(image, Path):
                        image.unlink(missing_ok=True)
                # Lỗi trích frame không cache để lần sau thử lại
                if entry["status"] != "error":
                    entries[str(f)] = entry
                else:
                    entries.pop(str(f), None)
                    entry["_transient"] = True
                    entries[f"!{f}"] = entry
            _save(cfile, identity, {k: v for k, v in entries.items() if not k.startswith("!")})
            done = min(len(todo), start + BATCH)
            report(f"Đã đọc {done}/{len(todo)} frame", progress=0.02 + 0.96 * done / max(1, len(todo)))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    samples = []
    for f in frames:
        entry = entries.get(str(f)) or entries.get(f"!{f}") or {}
        sample = {k: v for k, v in entry.items() if k != "_transient"}
        sample = dict(source_f=f, day=sample.pop("day", None), confidence=sample.pop("confidence", 0.0), **sample)
        sample["cached"] = f not in todo
        samples.append(sample)
    counts: dict[str, int] = {}
    for sample in samples:
        counts[sample["status"]] = counts.get(sample["status"], 0) + 1
    days = sorted({s["day"] for s in samples if s["status"] == "ok"})
    return dict(
        recording=params.get("recording"), hash=media_hash, rect=rect,
        fps=dict(num=fps.numerator, den=fps.denominator),
        source_fps=dict(num=Fraction(source_fps).numerator, den=Fraction(source_fps).denominator),
        samples=samples, counts=counts, days_seen=days, cache=str(cfile), cached=cached,
        min_confidence=min_confidence,
        note=("Chỉ là bằng chứng OCR từng frame. Không suy ra ngày kế tiếp hay frame chuyển ngày; "
              "status khác ok (day_zero, low_confidence, ambiguous, no_match, error) cần người xem lại. "
              "Không ghi recordings.json."),
    )


def run(params: dict, report: Callable[..., None]) -> dict[str, Any]:
    from .. import media, vision
    from .video_scan import rapid_ocr

    path = Path(params["path"])
    if not path.is_file():
        raise DayHudError(f"Không thấy bản ghi {path}")
    if params.get("hash") and media.fast_hash(path) != params["hash"]:
        raise DayHudError("Bản ghi đã thay đổi so với hash, cần chạy lại.")
    video = media.probe(path).video
    if video is None or not video.fps:
        raise DayHudError("Không đọc được video/fps của bản ghi")
    return scan(params, report, ocr=lambda image: rapid_ocr(OCR_MAX_SIDE)(image), extract=vision.extract_frames,
                source_fps=video.fps, source_size=(video.width, video.height))

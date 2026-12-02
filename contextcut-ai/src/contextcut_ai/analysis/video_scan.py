# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Quét khung hình nhỏ để dò cắt cảnh, màu và chữ theo preset."""

from __future__ import annotations

import math
import subprocess
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import closing
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import numpy as np

from .. import media, paths
from ..game_presets import ColorDetector, GamePreset, OcrDetector
from .events import Event, is_confirmed, make_event, merge_close

Ocr = Callable[[np.ndarray], list[tuple[str, float]]]
OcrBoxes = Callable[[np.ndarray], list[tuple[str, float, tuple[float, float, float, float]]]]


def iter_frames(path: str | Path, fps: float, width: int,
                hwaccel: str | None = "auto", *, start_s: float = 0.0,
                end_s: float | None = None) -> Iterator[tuple[float, np.ndarray]]:
    if not math.isfinite(fps) or fps <= 0 or width <= 0:
        raise ValueError("Tốc độ quét và chiều rộng phải lớn hơn 0")
    if not math.isfinite(start_s) or start_s < 0 or (
        end_s is not None and (not math.isfinite(end_s) or end_s <= start_s)
    ):
        raise ValueError("Khoảng quét phải bắt đầu từ 0 trở lên và có điểm cuối sau điểm đầu")
    video = media.probe(path).video
    if video is None or min(video.width, video.height) <= 0:
        raise ValueError(f"Không tìm thấy kích thước khung hình của {path}")
    # scale với -2 làm tròn chiều cao về số chẵn gần nhất.
    height = 2 * ((width * video.height + video.width) // (2 * video.width))
    if height < 2:
        raise ValueError("Khung hình quá nhỏ sau khi thu theo chiều rộng quét")
    frame_size = width * height * 3
    ffmpeg = paths.find_tool("ffmpeg")
    accelerators = ("cuda", None) if hwaccel == "auto" else (hwaccel,)
    for accelerator in accelerators:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
        if accelerator is not None:
            cmd += ["-hwaccel", accelerator]
        if start_s:
            cmd += ["-ss", f"{start_s:.6f}"]
        # Giữ kích thước mã hoá mà ffprobe trả về, kể cả khi file có thẻ xoay.
        cmd += ["-noautorotate", "-i", str(path)]
        if end_s is not None:
            cmd += ["-t", f"{end_s - start_s:.6f}"]
        cmd += ["-map", "0:v:0", "-vf", f"fps={fps},scale={width}:-2",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=media.NO_WINDOW) as process:
            index = 0
            try:
                data = process.stdout.read(frame_size)
                while len(data) == frame_size:
                    frame = np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
                    stamp = start_s + index / fps
                    if end_s is not None and stamp >= end_s:
                        return
                    yield stamp, frame
                    index += 1
                    data = process.stdout.read(frame_size)
                code = process.wait()
                if code and index == 0 and hwaccel == "auto" and accelerator == "cuda":
                    continue
                if code or data:
                    raise RuntimeError(f"ffmpeg đọc khung hình của {path} bị lỗi (mã thoát {code})")
                return
            finally:
                if process.poll() is None:
                    process.kill()


def _hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    red, green, blue = np.moveaxis(rgb.astype(np.float32) / 255, -1, 0)
    value = np.maximum(np.maximum(red, green), blue)
    spread = value - np.minimum(np.minimum(red, green), blue)
    saturation = np.divide(spread, value, out=np.zeros_like(value), where=value > 0)
    divisor = np.where(spread > 0, spread, 1)
    hue = np.select([value == red, value == green],
                    [(green - blue) / divisor, (blue - red) / divisor + 2],
                    default=(red - green) / divisor + 4) % 6
    return hue * 60, saturation, value


def _histogram(hue: np.ndarray, saturation: np.ndarray, value: np.ndarray) -> np.ndarray:
    hue_bin = np.minimum((hue * (16 / 360)).astype(int), 15)
    sat_bin = np.minimum((saturation * 4).astype(int), 3)
    val_bin = np.minimum((value * 4).astype(int), 3)
    bins = np.bincount((hue_bin * 16 + sat_bin * 4 + val_bin).ravel(), minlength=256)
    return np.sqrt(bins / hue.size)


def _crop(rect: list[float], frame: np.ndarray) -> np.ndarray:
    x, y, width, height = rect
    if not width or not height:
        return frame[:0, :0]
    rows, cols = frame.shape[:2]
    return frame[int(y * rows):math.ceil((y + height) * rows),
                 int(x * cols):math.ceil((x + width) * cols)]


def _color_matches(detector: ColorDetector, frame: np.ndarray,
                   hue: np.ndarray, saturation: np.ndarray) -> bool:
    sat = _crop(detector.rect, saturation)
    if not sat.size:
        return False
    if detector.saturation_min is not None or detector.saturation_max is not None:
        mean_sat = float(np.mean(sat))
        sat_min = 0 if detector.saturation_min is None else detector.saturation_min
        sat_max = 1 if detector.saturation_max is None else detector.saturation_max
        if not sat_min <= mean_sat <= sat_max:
            return False
    if detector.luma_min is not None or detector.luma_max is not None:
        red, green, blue = np.mean(_crop(detector.rect, frame), axis=(0, 1)) / 255
        luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        luma_min = 0 if detector.luma_min is None else detector.luma_min
        luma_max = 1 if detector.luma_max is None else detector.luma_max
        if not luma_min <= luma <= luma_max:
            return False
    if detector.hue is not None:
        lo, hi = detector.hue
        hues = _crop(detector.rect, hue)
        selected = (hues >= lo) & (hues <= hi) if lo <= hi else (hues >= lo) | (hues <= hi)
        fraction = float(np.mean(selected & (sat > 0)))
        return fraction > 0 if detector.hue_fraction_min is None else fraction >= detector.hue_fraction_min
    return True


def _normalize(text: str) -> str:
    return "".join(char for char in text.upper() if char.isalnum())


def _matches_keyword(keyword: str, line: str, fuzzy: float) -> bool:
    matcher = SequenceMatcher(None, keyword, line)
    if matcher.ratio() >= fuzzy:
        return True
    size = len(keyword)
    if size < 4:
        return False
    if keyword in line:
        return True
    # Cửa sổ DAD đạt 6/7 khi so với DEAD, dù nằm trong chữ QUANDADEN.
    threshold = max(fuzzy, 0.86) if size == 4 else fuzzy
    for width in range(size - 1, min(size + 1, len(line)) + 1):
        for start in range(len(line) - width + 1):
            matcher.set_seq2(line[start:start + width])
            if matcher.ratio() >= threshold:
                return True
    return False


def _ocr_match(lines: list[tuple[str, float]], keywords: list[str], fuzzy: float) -> tuple[str, float] | None:
    matches = []
    for text, confidence in lines:
        normalized = _normalize(text)
        if normalized and any(_matches_keyword(keyword, normalized, fuzzy) for keyword in keywords):
            matches.append((text, confidence))
    return max(matches, key=lambda match: match[1], default=None)


def _rapid_ocr_engine(max_side: int):
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(det_limit_type="max", det_limit_side_len=max_side)


@lru_cache(maxsize=4)
def rapid_ocr(max_side: int = 480) -> Ocr:
    engine = _rapid_ocr_engine(max_side)

    def recognize(crop: np.ndarray) -> list[tuple[str, float]]:
        # RapidOCR nhận ndarray theo thứ tự BGR.
        lines, _ = engine(np.ascontiguousarray(crop[..., ::-1]), use_cls=False)
        return [(text, float(confidence)) for _, text, confidence in lines or []]

    return recognize


@lru_cache(maxsize=4)
def rapid_ocr_boxes(max_side: int = 960) -> OcrBoxes:
    engine = _rapid_ocr_engine(max_side)

    def recognize(frame: np.ndarray) -> list[tuple[str, float, tuple[float, float, float, float]]]:
        lines, _ = engine(np.ascontiguousarray(frame[..., ::-1]), use_cls=False)
        boxes = []
        for points, text, confidence in lines or []:
            xs, ys = zip(*points, strict=True)
            box = (float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))
            boxes.append((text, float(confidence), box))
        return boxes

    return recognize


def scan(path: str | Path, preset: GamePreset, report: Callable[[float], None] | None = None,
         ocr: Ocr | None = None, fps: float | None = None, width: int | None = None,
         *, template_hits: list[Event] | None = None) -> list[Event]:
    fps = preset.scan.fps if fps is None else fps
    width = preset.scan.width if width is None else width
    duration = media.probe(path).duration_s
    color = [(i, spec.detector) for i, spec in enumerate(preset.events) if isinstance(spec.detector, ColorDetector)]
    text = [(i, spec.detector, [word for keyword in spec.detector.keywords if (word := _normalize(keyword))])
            for i, spec in enumerate(preset.events) if isinstance(spec.detector, OcrDetector)]
    hits: list[list[Event]] = [[] for _ in preset.events]
    color_starts: dict[int, float] = {}
    absent_starts: dict[int, float] = {}
    next_ocr = dict.fromkeys((i for i, _, _ in text), 0.0)
    previous_hist = None
    last_cut_stamp = -math.inf
    best_cut_distance = 0.0
    last_report = -math.inf
    events = []
    end = 0.0

    def clip_end(value: float) -> float:
        return min(value, duration) if duration > 0 else value

    def add_hit(index: int, start: float, stop: float, confidence: float = 1.0,
                *, peak_s: float | None = None, **detail) -> None:
        spec = preset.events[index]
        hits[index].append(make_event(spec.kind, start, clip_end(stop), peak_s=peak_s, score=spec.score * confidence,
                                      event=spec.id, label=spec.label, **detail))

    def finish_color(index: int, detector: ColorDetector, stop: float) -> None:
        start = color_starts.pop(index, None)
        if start is not None and clip_end(stop) - start >= detector.min_duration_s - 1e-9:
            add_hit(index, start, stop)

    def finish_absent(index: int, detector: OcrDetector, stop: float) -> None:
        start = absent_starts.pop(index, None)
        if start is not None and clip_end(stop) - start >= detector.min_duration_s - 1e-9:
            add_hit(index, start, stop, peak_s=start, absent=True)

    with closing(iter_frames(path, fps, width)) as frames:
        for stamp, frame in frames:
            end = stamp + 1 / fps
            if report is not None and duration > 0:
                now = time.monotonic()
                if now - last_report >= 1:
                    report(min(stamp / duration, 1.0))
                    last_report = now
            hue, saturation, value = _hsv(frame)
            hist = _histogram(hue, saturation, value)
            if previous_hist is not None:
                distance = math.sqrt(max(0.0, 1.0 - float(hist @ previous_hist)))
                if distance >= preset.scan.scene_cut_min:
                    if stamp - last_cut_stamp >= preset.scan.scene_cut_min_gap_s - 1e-9:
                        events.append(make_event("scene_cut", stamp, clip_end(end), score=distance))
                        best_cut_distance = distance
                    elif distance > best_cut_distance:
                        events[-1] = make_event("scene_cut", stamp, clip_end(end), score=distance)
                        best_cut_distance = distance
                    last_cut_stamp = stamp
            previous_hist = hist

            for index, detector in color:
                if _color_matches(detector, frame, hue, saturation):
                    color_starts.setdefault(index, stamp)
                else:
                    finish_color(index, detector, stamp)

            read_rects: dict[tuple[float, ...], list[tuple[str, float]]] = {}
            for index, detector, keywords in text:
                if stamp + 1e-9 < next_ocr[index]:
                    continue
                next_ocr[index] = stamp + detector.every_s
                crop = _crop(detector.rect, frame)
                match = None
                if crop.size and keywords:
                    if ocr is None:
                        ocr = rapid_ocr()
                    rect = tuple(detector.rect)
                    if rect not in read_rects:
                        read_rects[rect] = ocr(crop)
                    match = _ocr_match(read_rects[rect], keywords, detector.fuzzy)
                if detector.absent:
                    if match is None:
                        absent_starts.setdefault(index, stamp)
                    else:
                        finish_absent(index, detector, stamp)
                elif match is not None:
                    matched_text, confidence = match
                    add_hit(index, stamp, max(end, next_ocr[index]), confidence, text=matched_text)

    for index, detector in color:
        finish_color(index, detector, end)
    for index, detector, _ in text:
        if detector.absent:
            finish_absent(index, detector, end)

    witnesses: dict[str, list[Event]] = defaultdict(list)
    for hit in template_hits or []:
        witnesses[hit["detail"]["event"]].append(hit)
    for spec, detected in zip(preset.events, hits, strict=True):
        witnesses[spec.id].extend(detected)
    for spec, detected in zip(preset.events, hits, strict=True):
        if spec.confirm is not None:
            nearby = witnesses[spec.confirm.event]
            detected = [hit for hit in detected if is_confirmed(hit, nearby, spec.confirm.within_s)]
        events.extend(merge_close(detected, spec.min_gap_s))
    return sorted(events, key=lambda event: event["start_s"])

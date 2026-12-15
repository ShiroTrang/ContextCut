# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Phụ đề từ transcript: ghép từ thành dòng (design §8.3: 32–42 ký tự, ngắt theo khoảng nghỉ), xử lý hai người nói
chồng nhau, style câu đắt theo người nói, và bắt mép câu đắt về đúng đầu/cuối từ."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SENTENCE_END = re.compile(r"[.?!…]$")
PUNCT_END = re.compile(r"[,.?!;:…]$")
DEFAULT_COLORS = {"nhan": "#FFFFFF"}
FRIEND_COLOR = "#FFD400"
# Từ nối/hư từ gắn với từ SAU (đừng để cuối dòng) và tiểu từ cuối câu gắn với từ TRƯỚC (đừng để đầu dòng).
BIND_NEXT = frozenset("và với của cho để mà thì là nhưng vì nên hay hoặc nếu khi rằng những các mấy mỗi từng cái con chiếc "
                      "ở tại từ trong bị được đã đang sẽ vẫn cũng rất".split())
BIND_PREV = frozenset("ơi à ạ nhé nha nhỉ hả hử chứ nè kìa luôn hen ha á hông".split())
WORD_STRIP = ",.?!;:…\"'“”()"
LOW_CONF = 0.4  # như analysis.transcribe.LOW_CONF (cờ low_conf của transcript)
MAX_CPS = 20.0
MARKER = re.compile("(^|\n)[–—-] ")  # gạch đầu hàng của dòng gộp hai người nói


def _utterances(segments: list[dict[str, Any]], fps: float, pause_s: float, seg_gap_s: float) -> list[list[dict[str, Any]]]:
    """Chuỗi từ liền nhau của cùng một track; tách ở khoảng nghỉ ≥ pause_s, hoặc ở ranh giới câu ASR khi có nghỉ
    ≥ seg_gap_s hoặc câu trước kết thúc bằng dấu chấm/hỏi/than."""
    out: list[list[dict[str, Any]]] = []
    by_track: dict[tuple[str, int], list[tuple[int, int, dict[str, Any]]]] = {}
    for si, seg in enumerate(segments):
        for wi, w in enumerate(seg["words"]):
            item = w | {"speaker": seg.get("speaker"), "_seg": si, "_first": wi == 0}
            by_track.setdefault((seg["recording"], seg["track"]), []).append((w["start_f"], si, item))
    for words in by_track.values():
        words.sort(key=lambda x: (x[0], x[1]))
        current: list[dict[str, Any]] = []
        for _, _, w in words:
            if current:
                prev = current[-1]
                gap = (w["start_f"] - prev["end_f"]) / fps
                new_segment = w["_seg"] != prev["_seg"]
                if gap >= pause_s or (new_segment and (gap >= seg_gap_s or SENTENCE_END.search(prev["w"]))):
                    out.append(current)
                    current = []
            current.append(w)
        if current:
            out.append(current)
    return out


def _text(words: list[dict[str, Any]]) -> str:
    return " ".join(w["w"] for w in words)


def _key(word: dict[str, Any]) -> str:
    return word["w"].strip().strip(WORD_STRIP).lower()


def _phrase_penalty(words: list[dict[str, Any]], k: int) -> float:
    """Ngắt giữa một cụm tiếng Việt: dòng trên kết thúc bằng từ nối/số, dòng dưới mở bằng tiểu từ cuối câu, hoặc một
    dòng chỉ còn một từ. Có dấu câu ở chỗ ngắt thì không trừ."""
    if PUNCT_END.search(words[k - 1]["w"].strip()):
        return 0.0
    prev = _key(words[k - 1])
    return ((0.5 if prev in BIND_NEXT or prev.isdigit() else 0.0) + (0.5 if _key(words[k]) in BIND_PREV else 0.0)
            + (0.3 if k == 1 or k == len(words) - 1 else 0.0))


def _split(words: list[dict[str, Any]], fps: float, max_chars: int, min_chars: int) -> list[list[dict[str, Any]]]:
    """Chia đệ quy ở chỗ tốt nhất: khoảng nghỉ dài nhất, rồi hết câu / dấu phẩy / đầu câu ASR / chữ hoa, rồi cân độ
    dài; nửa ngắn hơn min_chars bị trừ điểm nhẹ (hết câu vẫn thắng), ngắt giữa cụm từ bị trừ (`_phrase_penalty`)."""
    prefix = [0]
    for w in words:
        prefix.append(prefix[-1] + len(w["w"]))
    n = len(words)
    total = prefix[n] + n - 1  # == len(_text(words))
    if total <= max_chars or n < 2:
        return [words]
    best_k, best_score = 1, float("-inf")
    for k in range(1, n):
        left, right = prefix[k] + k - 1, prefix[n] - prefix[k] + n - k - 1
        gap = max(0.0, (words[k]["start_f"] - words[k - 1]["end_f"]) / fps)
        prev = words[k - 1]["w"]
        score = (gap * 10 + (0.6 if SENTENCE_END.search(prev) else 0.3 if PUNCT_END.search(prev) else 0)
                 + (0.4 if words[k].get("_first") else 0)  # câu ASR mới (thường là một cụm ý)
                 + (0.2 if words[k]["w"][:1].isupper() else 0)
                 - abs(left - right) / total * 0.5
                 - 0.4 * max(0, min_chars - min(left, right)) / min_chars
                 - _phrase_penalty(words, k))
        if score > best_score:
            best_k, best_score = k, score
    k = best_k
    return _split(words[:k], fps, max_chars, min_chars) + _split(words[k:], fps, max_chars, min_chars)


def build_lines(segments: list[dict[str, Any]], fps: float, max_chars: int = 42, min_chars: int = 32, pause_s: float = 0.5,
                min_dur_s: float = 0.6, gap_f: int = 1, overlap_trim_s: float = 0.3,
                seg_gap_s: float = 0.25, *, keep_words: bool = False) -> list[dict[str, Any]]:
    """Dòng phụ đề `{start_f, end_f, text, speaker}` trên một layer, không chồng nhau, sắp theo thời gian."""
    lines = []
    for utt in _utterances(segments, fps, pause_s, seg_gap_s):
        for part in _split(utt, fps, max_chars, min_chars):
            lines.append({"start_f": part[0]["start_f"], "end_f": part[-1]["end_f"], "text": _text(part),
                          "speaker": part[0]["speaker"], "_words": part if keep_words else []})
    lines.sort(key=lambda line: (line["start_f"], line["end_f"]))

    # Hai người nói chồng nhau: chồng ít thì cắt dòng trước, chồng nhiều thì gộp thành một dòng hai hàng
    merged: list[dict[str, Any]] = []
    for line in lines:
        prev = merged[-1] if merged else None
        if prev is None or line["start_f"] >= prev["end_f"]:
            merged.append(line)
            continue
        overlap = prev["end_f"] - line["start_f"]
        two_lines = "\n" not in prev["text"] and "\n" not in line["text"]
        if overlap / fps <= overlap_trim_s or prev["speaker"] == line["speaker"] or not two_lines:
            prev["end_f"] = line["start_f"]
            if prev["end_f"] <= prev["start_f"]:
                merged.pop()
                line = line | {"start_f": prev["start_f"], "text": f"{prev['text']} {line['text']}",
                               "_words": prev["_words"] + line["_words"]}
            merged.append(line)
        else:
            speakers = ", ".join(dict.fromkeys(s for s in (prev["speaker"], line["speaker"]) if s))
            merged[-1] = {"start_f": prev["start_f"], "end_f": max(prev["end_f"], line["end_f"]),
                          "text": f"– {prev['text']}\n– {line['text']}", "speaker": speakers or None,
                          "_words": prev["_words"] + line["_words"]}

    # Dòng quá ngắn kéo dài vào khoảng lặng phía sau, không chạm dòng kế
    min_f = int(round(min_dur_s * fps))
    for i, line in enumerate(merged):
        if not keep_words:
            del line["_words"]
        if line["end_f"] - line["start_f"] < min_f:
            limit = merged[i + 1]["start_f"] - gap_f if i + 1 < len(merged) else line["start_f"] + min_f
            line["end_f"] = max(line["end_f"], min(line["start_f"] + min_f, limit))
    return merged


def review_lines(lines: list[dict[str, Any]], segments: list[dict[str, Any]], fps: float, max_cps: float = MAX_CPS,
                 low_p: float = LOW_CONF, max_words: int = 5) -> list[dict[str, Any]]:
    """Dòng cần agent xem lại (chỉ dòng có vấn đề), không sửa dòng hay transcript:
    `{index, cps, reasons, words?}`. `index` là vị trí (từ 0) trong `lines`; `cps` = ký tự hiển thị / thời lượng dòng
    (đã tính cắt chồng, kéo dài, kẹp mép); `reasons` gồm `fast_reading` (cps > max_cps) và/hoặc `low_conf` (từ có
    p < low_p, hoặc câu mang cờ `low_conf` mà không có p); `words` (≤ max_words, p thấp nhất, theo thời gian) chỉ là
    từ đoán chưa chắc `{w, start_f, end_f, p}`. Cần dữ liệu từ `build_lines(keep_words=True)` để theo đúng
    từng từ qua chỗ gộp hai người nói và cả khi đã sửa chữ hiển thị."""
    flag_only = [("low_conf" in (s.get("flags") or []) and all(w.get("p") is None for w in s["words"])) for s in segments]
    out = []
    for i, line in enumerate(lines):
        chars = len(MARKER.sub(r"\1", line["text"]).replace("\n", " "))
        cps = chars * fps / max(1, line["end_f"] - line["start_f"])
        reasons = ["fast_reading"] if cps > max_cps else []
        low = [w for w in line["_words"] if w.get("p") is not None and w["p"] < low_p]
        if low or any(flag_only[w["_seg"]] for w in line["_words"]):
            reasons.append("low_conf")
        if not reasons:
            continue
        item: dict[str, Any] = {"index": i, "cps": round(cps, 1), "reasons": reasons}
        if low:
            low = sorted(sorted(low, key=lambda w: w["p"])[:max_words], key=lambda w: w["start_f"])
            item["words"] = [{"w": w["w"].strip(), "start_f": w["start_f"], "end_f": w["end_f"], "p": round(w["p"], 2)}
                             for w in low]
        out.append(item)
    return out


def speaker_style(companion: str | Path | None, speaker: str | None) -> dict[str, Any]:
    """Style câu đắt theo người nói: Nhan chữ trắng, người khác vàng, in hoa, không ghi tên (màu đã nói là ai);
    `<project>.contextcut/speakers.json` ghi đè theo tên (không phân biệt hoa thường)."""
    if not speaker:
        return {}
    style = {"color": DEFAULT_COLORS.get(speaker.lower(), FRIEND_COLOR), "uppercase": True, "label": False}
    file = Path(companion) / "speakers.json" if companion else None
    if file and file.exists():
        table = {k.lower(): v for k, v in json.loads(file.read_text(encoding="utf-8")).items()}
        style |= {k: v for k, v in table.get(speaker.lower(), {}).items() if k in style}
    return style


def snap_caption(op: dict[str, Any], words: list[dict[str, Any]], fps: float,
                 window_s: float = 0.4) -> tuple[dict[str, Any], dict[str, list[int]] | None]:
    """Đưa `start_f` về đầu từ gần nhất và `end_f` về cuối từ gần nhất (của cùng người nói nếu có) trong ±window_s."""
    speaker = (op.get("speaker") or "").lower()
    pool = [w for w in words if speaker and (w.get("speaker") or "").lower() == speaker] or words
    if not pool:
        return op, None
    window = int(round(window_s * fps))
    out, info = dict(op), {}
    for key, edge in (("start_f", "start_f"), ("end_f", "end_f")):
        if key not in op:
            continue
        best = min(pool, key=lambda w: abs(w[edge] - op[key]))
        if best[edge] != op[key] and abs(best[edge] - op[key]) <= window:
            out[key] = best[edge]
            info[key] = [op[key], best[edge]]
    if out.get("end_f", 1) <= out.get("start_f", 0):
        return op, None
    return out, info or None

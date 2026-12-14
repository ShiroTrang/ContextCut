# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Kiểm mép cắt nguồn trước khi gửi op sang app."""

from pathlib import Path
from typing import Any

from . import moments, trackmap, transcript

TOLERANCE_F = 2
MIN_SHOT_S = 1.5
REACTION_NAMES = {"laugh": "tiếng cười", "scream": "tiếng la"}


def check(ops: list[dict[str, Any]], recordings: dict[str, str], companion: Path | None, fps: float,
          *, montage: bool = False) -> dict[str, list[dict[str, Any]]]:
    """Kiểm các op chèn bản ghi, đọc dữ liệu của mỗi bản ghi một lần trong đợt."""
    errors, warnings = [], []
    store = trackmap.RecordingStore(companion) if companion is not None else None
    loaded = {}
    min_shot_f = round(MIN_SHOT_S * fps)

    for index, op in enumerate(ops):
        if op.get("type") == "pov_switch":
            # POV là lớp hình. Âm thanh của Nhan vẫn liền mạch.
            op = op | {"type": "insert_clip", "audio": False,
                       "out_f": op["in_f"] + op["end_f"] - op["start_f"]}
        if op.get("type") != "insert_clip":
            continue
        source, start, end = op.get("source"), op.get("in_f"), op.get("out_f")
        # App vẫn kiểm schema và khoảng nguồn hợp lệ.
        if (not isinstance(source, str) or not recordings.get(source)
                or not _is_frame(start) or not _is_frame(end) or not 0 <= start < end):
            continue

        if source not in loaded:
            info = store.get(source) if store is not None else None
            tr, data = None, None
            if info and Path(info["path"]) == Path(recordings[source]):
                tr = transcript.load(companion, info["file_hash"])
                data = moments.load(companion, info["file_hash"])
            words, reactions = [], []
            if tr is None:
                warnings.append(_issue(index, "in_f", "missing_transcript", f"Bản ghi {source} chưa phiên âm."))
            else:
                # Mọi track đã phiên âm đều là lời nói (Content Warning: bạn bè nói qua voice trong game, track game).
                words = [(word["start_f"], word["end_f"], word["w"])
                         for seg in transcript.on_source(tr, fps, source) for word in seg["words"]]
            if data is None:
                warnings.append(_issue(index, "in_f", "missing_moments", f"Bản ghi {source} chưa dò khoảnh khắc."))
            else:
                reactions = [(round(event["start_s"] * fps), round(event["end_s"] * fps), REACTION_NAMES[event["kind"]])
                             for event in data["events"] if event["kind"] in REACTION_NAMES]
            loaded[source] = words, reactions

        words, reactions = loaded[source]
        issues = []
        # Clip không tiếng (montage mặc định audio=false): cắt giữa từ hay tràng cười không ai nghe thấy.
        audible = op.get("audio", True) is not False
        for field, edge in (("in_f", start), ("out_f", end)) if audible else ():
            if word := _covering(words, edge):
                issues.append(_issue(index, field, "cut_mid_word", f"Cắt giữa từ «{word[2]}».", word[1]))
            if reaction := _covering(reactions, edge):
                issues.append(_issue(index, field, "cut_mid_reaction", f"Cắt giữa {reaction[2]}.", reaction[1]))
        if not montage and end - start < min_shot_f:
            issues.append(_issue(index, "out_f", "shot_too_short", f"Shot ngắn hơn 1,5 giây ({min_shot_f} frame)."))

        reason = op.get("allow_cut")
        if isinstance(reason, str) and reason.strip():
            warnings.extend(issue | {"message": f"{issue['message']} Cho phép vì «{reason.strip()}»."} for issue in issues)
        else:
            errors.extend(issues)

    return {"errors": errors, "warnings": warnings}


def _is_frame(value: Any) -> bool:
    # App chấp nhận cả số JSON có phần thập phân bằng 0.
    return type(value) is int or (isinstance(value, float) and value.is_integer())


def _covering(spans: list[tuple[int, int, str]], edge: int | float) -> tuple[int, int, str] | None:
    return min((span for span in spans if span[0] + TOLERANCE_F < edge < span[1] - TOLERANCE_F),
               key=lambda span: span[1], default=None)


def _issue(index: int, field: str, code: str, message: str, suggest: int | None = None) -> dict[str, Any]:
    issue = {"op_index": index, "field": field, "code": code, "message": message}
    if suggest is not None:
        issue["suggest_f"] = suggest
    return issue

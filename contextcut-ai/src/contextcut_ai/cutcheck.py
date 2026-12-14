# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Kiểm mép cắt nguồn trước khi gửi op sang app."""

from pathlib import Path
from typing import Any

from . import moments, trackmap, transcript
from .pov_edit import CutEdge, POV_TYPES

TOLERANCE_F = 2
MIN_SHOT_S = 1.5
REACTION_NAMES = {"laugh": "tiếng cười", "scream": "tiếng la"}
GAME_EVENTS = {"death", "scare", "win", "spectate", "custom"}


def check(ops: list[dict[str, Any]], recordings: dict[str, str], companion: Path | None, fps: float,
          *, montage: bool = False, pov_edges: dict[int, list[CutEdge]] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Kiểm mép nguồn và mép POV, đọc dữ liệu của mỗi bản ghi một lần trong đợt."""
    errors, warnings = [], []
    store = trackmap.RecordingStore(companion) if companion is not None else None
    loaded = {}
    missing = set()
    min_shot_f = round(MIN_SHOT_S * fps)

    def analysis(source: str, index: int, field: str, speech: bool):
        if source not in loaded:
            info = store.get(source) if store is not None else None
            tr, data = None, None
            if info and Path(info["path"]) == Path(recordings[source]):
                tr = transcript.load(companion, info["file_hash"])
                data = moments.load(companion, info["file_hash"])
            segments = transcript.on_source(tr, fps, source) if tr is not None else []
            words = [(word["start_f"], word["end_f"], word["w"]) for seg in segments for word in seg["words"]]
            dialogue = [(seg["start_f"], seg["end_f"], seg["text"]) for seg in segments if len(seg["words"]) > 1]
            reactions, actions = [], []
            for event in data["events"] if data is not None else ():
                kind = event["kind"]
                start_f, end_f = (round(event[key] * fps) for key in ("start_s", "end_s"))
                if kind in REACTION_NAMES or kind == "reaction":
                    reactions.append((start_f, end_f, REACTION_NAMES.get(kind, "phản ứng"), kind))
                if kind in GAME_EVENTS:
                    actions.append((start_f, end_f, event.get("detail", {}).get("label", kind)))
            loaded[source] = tr is None, data is None, words, dialogue, reactions, actions
        no_transcript, no_moments, words, dialogue, reactions, actions = loaded[source]
        for absent, code, message in ((speech and no_transcript, "missing_transcript", "chưa phiên âm"),
                                      (no_moments, "missing_moments", "chưa dò khoảnh khắc")):
            if absent and (source, code) not in missing:
                missing.add((source, code))
                warnings.append(_issue(index, field, code, f"Bản ghi {source} {message}."))
        return words, dialogue, reactions, actions

    for index, op in enumerate(ops):
        is_pov = op.get("type") in POV_TYPES
        if is_pov:
            start_field, end_field = "start_f", "end_f"
            edges = (pov_edges or {}).get(index, [])
        elif op.get("type") == "insert_clip":
            start_field, end_field = "in_f", "out_f"
            source = op.get("source")
            if not isinstance(source, str) or not recordings.get(source):
                continue
            # Giữ cảnh báo dữ liệu thiếu cả khi chèn clip không tiếng.
            edges = [CutEdge(field, source, op.get(field), True) for field in (start_field, end_field)]
        else:
            continue
        start, end = op.get(start_field), op.get(end_field)
        if not _is_frame(start) or not _is_frame(end) or not 0 <= start < end:
            continue  # App kiểm schema và khoảng hợp lệ.

        issues = []
        for edge in edges:
            if not edge.source or not recordings.get(edge.source):
                if is_pov and edge.main:
                    warnings.append(_issue(index, edge.field, "missing_pov_source",
                                           "Chưa xác định được mốc nguồn Nhan. Kiểm tra mép trên timeline."))
                continue
            words, dialogue, reactions, actions = analysis(edge.source, index, edge.field, edge.main)
            strong_reactions = [span[:3] for span in reactions if span[3] in REACTION_NAMES]
            if is_pov:
                side = "góc Nhan" if edge.main else f"góc {op['pov']}"
                cues = [span[:3] for span in reactions if not edge.main or span[3] == "reaction"]
                for spans in (actions, cues):
                    if event := _covering(spans, edge.frame):
                        warnings.append(_issue(index, edge.field, "review_pov_event",
                                               f"Mép nằm giữa «{event[2]}» ở {side}. Xem hình và nghe quanh mốc này."))
            if not edge.main or (not is_pov and op.get("audio", True) is False):
                continue
            word = _covering(words, edge.frame)
            reaction = _covering(strong_reactions, edge.frame)
            for span, code, message in (
                (word, "cut_mid_word", f"Cắt giữa từ «{word[2]}»." if word else ""),
                (reaction, "cut_mid_reaction", f"Cắt giữa {reaction[2]}." if reaction else ""),
            ):
                if span:
                    suggest = span[1]
                    if is_pov:
                        suggest = op[edge.field] + span[1] - edge.frame
                        if (edge.source_end is not None and span[1] > edge.source_end
                                or edge.field == start_field and suggest >= end):
                            suggest = None
                    issues.append(_issue(index, edge.field, code, message, suggest))
            if is_pov and word is None and (line := _covering(dialogue, edge.frame)):
                warnings.append(_issue(index, edge.field, "review_pov_dialogue",
                                       f"Mép nằm trong đoạn thoại «{line[2]}». Nghe để giữ trọn câu."))
        if (is_pov or not montage) and end - start < min_shot_f:
            issues.append(_issue(index, end_field, "shot_too_short", f"Shot ngắn hơn 1,5 giây ({min_shot_f} frame)."))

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

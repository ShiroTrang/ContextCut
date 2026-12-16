# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""P7. Chiếu ngày lên timeline, kiểm HUD trước khi tạo title."""

from __future__ import annotations

import shutil
from pathlib import Path

from . import game_presets, series

TYPES = ("day_counter", "callout")
# TitleClip::dayCounterXml, gồm lề 3% x 3,5% và sai số làm tròn.
CORNERS = {"top_left": (0, 0, .275, .18), "top_right": (.725, 0, .275, .18),
           "bottom_left": (0, .82, .275, .18), "bottom_right": (.725, .82, .275, .18)}


def rect(r):
    if (not isinstance(r, list) or len(r) != 4 or any(type(v) not in (float, int) or not 0 <= v <= 1 for v in r)
            or not r[2] or not r[3] or r[0] + r[2] > 1 or r[1] + r[3] > 1):
        raise ValueError("rect cần [x,y,w,h] trong 0..1 và nằm trọn trong hình.")
    return r


def overlaps(a, b):
    return all(a[i] < b[i] + b[i + 2] and b[i] < a[i] + a[i + 2] for i in (0, 1))


def source_spans(recs, days):
    for rec in recs:
        rid, duration = rec["id"], rec.get("duration_f")
        entry = days[rid]
        if not entry["day_start"] or not duration:
            continue
        starts = [{"start_f": 0, "day": entry["day_start"]}, *entry["changes"], {"start_f": duration}]
        for a, b in zip(starts, starts[1:]):
            yield dict(a, recording=rid, src_in_f=a["start_f"], end_f=b["start_f"])


def storage(comp: Path, recs: list[dict], hours: float) -> dict:
    paths = {Path(rec["path"]) for rec in recs if rec.get("path")}
    size = missing = 0
    for path in paths:
        try:
            size += path.stat().st_size
        except OSError:
            missing += 1
    free = shutil.disk_usage(comp if comp.exists() else comp.parent).free
    return dict(recording_bytes=size, inaccessible_files=missing, project_volume_free_bytes=free,
                additional_hours=hours, estimated_gb=[15 * hours, 25 * hours],
                fits_high_estimate=free >= hours * 25_000_000_000)


def expand(ops: list[dict], timeline: dict, days: dict, games: dict) -> list[dict]:
    if any(op.get("type") not in TYPES for op in ops):
        raise ValueError("Tách day_counter và callout thành đợt riêng sau khi chốt các điểm cắt.")
    result = []
    duration = timeline["sequence"]["duration_f"]
    for raw in ops:
        op = raw.copy()
        main = op.pop("main_track", "V1")
        game = op.pop("game", None)
        lo, hi = op.get("start_f", 0), op.get("end_f", duration)
        if type(lo) is not int or type(hi) is not int or not 0 <= lo < hi <= duration:
            raise ValueError("Khoảng lớp chữ nằm ngoài timeline hoặc rỗng.")
        spans = series.timeline_days(timeline, days, main, lo, hi)
        presets = {games.get(s["recording"]) for s in spans} - {None}
        if game is not None:
            if not isinstance(game, str) or not game:
                raise ValueError("game phải là tên preset.")
            presets.add(game)
        zones = [z for p in sorted(presets or {"minecraft-create"}) for z in game_presets.load_preset(p).hud_zones]
        if op["type"] == "callout":
            box = rect(op.get("rect"))
            for zone in zones:
                if overlaps(box, zone.rect):
                    raise ValueError(f"callout che HUD ({zone.name}). Chọn rect khác.")
            result.append(op)
            continue
        if "day" in op:
            raise ValueError("day_counter lấy ngày từ bản ghi. Dùng set_recording_day trước.")
        free = [k for k, box in CORNERS.items() if not any(overlaps(box, z.rect) for z in zones)]
        style = op.get("style", free[0] if free else None)
        if style not in free:
            raise ValueError(f"Góc không hợp lệ hoặc che HUD. Góc trống {free}.")
        titles = []
        for span in spans:
            if span.get("reason") in ("gap", "not_recording"):
                continue
            if span["day"] is None:
                raise ValueError(f"Chưa xác định ngày ở frame {span['start_f']} ({span['reason']}). Xem get_days.")
            if titles and titles[-1]["day"] == span["day"] and titles[-1]["end_f"] == span["start_f"]:
                titles[-1]["end_f"] = span["end_f"]
            else:
                titles.append(dict(op, style=style, day=span["day"], start_f=span["start_f"], end_f=span["end_f"]))
        if not titles:
            raise ValueError(f"Không có bản ghi trên {main} trong khoảng này.")
        result.extend(titles)
    if len(result) > 200:
        raise ValueError("Quá 200 op sau khi chia ngày. Giới hạn start_f và end_f để chia nhỏ.")
    return result

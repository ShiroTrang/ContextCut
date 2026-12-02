# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Xếp các khoảnh khắc trên lưới phách, với khoảng nguồn và timeline nửa mở."""

from __future__ import annotations

from fractions import Fraction
from typing import Literal, TypedDict

from pydantic import AliasChoices, BaseModel, Field

Unit = Literal["beat", "downbeat"] | int


class Moment(BaseModel):
    source: str = Field(min_length=1, validation_alias=AliasChoices("source", "recording"))
    key_f: int = Field(ge=0)
    src_start_f: int = Field(default=0, ge=0)
    src_end_f: int | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=500)


class Shot(TypedDict):
    moment_index: int
    source: str
    in_f: int
    out_f: int
    at_f: int
    end_f: int
    key_at_f: int
    lead_units: int
    tail_units: int


class Music(TypedDict):
    at_f: int
    in_f: int
    out_f: int


class Plan(TypedDict):
    ops: list[dict]
    cuts_f: list[int]
    shots: list[Shot]
    music: Music | None
    warnings: list[str]


def _grid(beats: list[dict], fps: Fraction, at_f: int, music_in: Fraction, unit: Unit) -> list[int]:
    times = sorted(Fraction(str(b["t"])) for b in beats if unit != "downbeat" or b["downbeat"])
    kept = [t for t in times if t >= music_in - Fraction(1, 1_000_000)]
    if isinstance(unit, int):
        kept = kept[::unit]
    return list(dict.fromkeys(at_f + round((t - music_in) * fps) for t in kept))


def _fit(moment: Moment, grid: list[int], cell: int, cells: int, lead: int, source_end: int) -> tuple[int, int, int] | None:
    start, end = grid[cell], grid[cell + cells]
    direction = 0
    while 0 <= lead < cells:
        key_at = grid[cell + lead]
        in_f = moment.key_f - (key_at - start)
        out_f = moment.key_f + (end - key_at)
        before, after = in_f < moment.src_start_f, out_f > source_end
        if not before and not after:
            return lead, in_f, out_f
        if before and after:
            break
        needed = -1 if before else 1
        if direction and needed != direction:
            break
        direction = needed
        lead += direction
    return None


def plan(moments: list[Moment], beats: list[dict], fps: Fraction, at_f: int, music_in_s: float | Fraction,
         unit: Unit = "beat", lead_units: int = 1, tail_units: int = 1, min_shot_s: float = 0.5,
         source_durations: dict[str, int] | None = None, *, track: str = "V1", music_source: str | None = None,
         audio: bool = False, audio_streams: dict[str, int] | None = None, clip_gain_db: float = -12,
         music_gain_db: float = 0, music_extra_f: int = 0) -> Plan:
    if unit not in ("beat", "downbeat") and (type(unit) is not int or unit < 1):
        raise ValueError("unit phải là beat, downbeat hoặc số nguyên dương.")
    if lead_units < 0 or tail_units < 1 or fps <= 0 or at_f < 0 or music_in_s < 0 or min_shot_s < 0 or music_extra_f < 0:
        raise ValueError("Giá trị fps, frame, thời lượng hoặc số ô phách của montage ngoài khoảng.")

    durations = source_durations or {}
    music_in = Fraction(str(music_in_s))
    grid = _grid(beats, fps, at_f, music_in, unit)
    min_frames = Fraction(str(min_shot_s)) * fps
    ops: list[dict] = []
    shots: list[Shot] = []
    warnings: list[str] = []

    cell = 0
    for index, moment in enumerate(moments):
        source_end = durations[moment.source]
        if moment.src_end_f is not None:
            source_end = min(source_end, moment.src_end_f)
        cells = lead_units + tail_units
        while cell + cells < len(grid) and grid[cell + cells] - grid[cell] < min_frames:
            cells += 1
        if cell + cells >= len(grid):
            warnings.append(f"Hết lưới phách: bỏ {len(moments) - index} khoảnh khắc còn lại.")
            break
        fitted = _fit(moment, grid, cell, cells, lead_units, source_end)
        if fitted is None:
            warnings.append(f"Bỏ khoảnh khắc {index + 1}: không đủ frame nguồn quanh mốc chính.")
            continue
        lead, in_f, out_f = fitted
        if lead != lead_units:
            warnings.append(f"Khoảnh khắc {index + 1}: giảm số ô {'trước' if lead < lead_units else 'sau'} mốc chính để vừa nguồn.")
        start, end = grid[cell], grid[cell + cells]
        shots.append({"moment_index": index, "source": moment.source, "in_f": in_f, "out_f": out_f,
                      "at_f": start, "end_f": end, "key_at_f": grid[cell + lead], "lead_units": lead,
                      "tail_units": cells - lead})
        op = {"type": "insert_clip", "source": moment.source, "in_f": in_f, "out_f": out_f,
              "track": track, "at_f": start, "audio": audio, "reason": moment.note or f"montage: khoảnh khắc {index + 1}"}
        if audio:
            op["gain_db"] = clip_gain_db
            if audio_streams and moment.source in audio_streams:
                op["audio_stream"] = audio_streams[moment.source]
        ops.append(op)
        cell += cells

    music: Music | None = None
    cuts = []
    if shots:
        cuts = [shot["at_f"] for shot in shots] + [shots[-1]["end_f"]]
        # Lưới tính với nhạc vào ở at_f. Shot đầu bắt đầu ở phách đầu (cuts[0] ≥ at_f), nên điểm vào nhạc dời theo
        # cùng số frame: tại cuts[0] nhạc đang ở đúng phách đó, mọi phách sau trùng mép cắt (lệch ≤ 1 frame do làm tròn).
        in_f = round(music_in * fps) + cuts[0] - at_f
        music ={"at_f": cuts[0], "in_f": in_f, "out_f": in_f + cuts[-1] - cuts[0] + music_extra_f}
        ops.append({"type": "add_music", "source": music_source, **music, "gain_db": music_gain_db})
    return {"ops": ops, "cuts_f": cuts, "shots": shots, "music": music, "warnings": warnings}

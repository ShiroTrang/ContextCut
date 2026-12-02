# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Nạp preset game đi kèm và preset của người dùng."""

from __future__ import annotations

import os
from pathlib import Path, PureWindowsPath
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, field_validator

from . import paths


class PresetError(ValueError):
    pass


class _PresetModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Unit = Annotated[float, Field(ge=0, le=1)]
Hue = Annotated[float, Field(ge=0, le=360)]


def _check_rect(rect: list[float]) -> list[float]:
    x, y, width, height = rect
    if x + width > 1 or y + height > 1:
        raise ValueError("vùng vượt ra ngoài khung hình")
    return rect


Rect = Annotated[list[Unit], Field(min_length=4, max_length=4), AfterValidator(_check_rect)]


class Zone(_PresetModel):
    name: str
    rect: Rect


class OcrDetector(_PresetModel):
    type: Literal["ocr"]
    rect: Rect
    keywords: list[str]
    fuzzy: Unit = 0.8
    every_s: float = Field(default=1.0, gt=0)
    absent: bool = False
    min_duration_s: float = Field(default=0.0, ge=0)


class ColorDetector(_PresetModel):
    type: Literal["color"]
    rect: Rect
    saturation_max: Unit | None = None
    saturation_min: Unit | None = None
    luma_min: Unit | None = None
    luma_max: Unit | None = None
    hue: list[Hue] | None = Field(default=None, min_length=2, max_length=2)
    hue_fraction_min: Unit | None = None
    min_duration_s: float = Field(default=0.5, ge=0)


class AudioTemplateDetector(_PresetModel):
    type: Literal["audio_template"]
    role: Literal["game"]
    template: str
    threshold: Unit = 0.7

    @field_validator("template")
    @classmethod
    def _check_template(cls, value: str) -> str:
        if not value or Path(value).is_absolute() or PureWindowsPath(value).anchor:
            raise ValueError("cần đường dẫn tương đối thư mục preset")
        return value


class Confirm(_PresetModel):
    event: str
    within_s: float = Field(default=3.0, ge=0)


class EventSpec(_PresetModel):
    id: str
    kind: Literal["death", "spectate", "scare", "win", "custom"]
    label: str
    score: Unit = 0.8
    min_gap_s: float = Field(default=5.0, ge=0)
    detector: Annotated[OcrDetector | ColorDetector | AudioTemplateDetector, Field(discriminator="type")]
    confirm: Confirm | None = None


class ScanSettings(_PresetModel):
    fps: float = Field(default=2.0, gt=0)
    width: int = Field(default=640, gt=0)
    scene_cut_min: Unit = 0.5
    scene_cut_min_gap_s: float = Field(default=2.0, ge=0)


class GamePreset(_PresetModel):
    id: str
    name: str
    version: int = 1
    aliases: list[str] = Field(default_factory=list)
    notes: str = ""
    hud_zones: list[Zone] = Field(default_factory=list)
    scan: ScanSettings = Field(default_factory=ScanSettings)
    events: list[EventSpec] = Field(default_factory=list)
    _directory: Path | None = PrivateAttr(default=None)

    @field_validator("events")
    @classmethod
    def _check_confirmations(cls, events: list[EventSpec]) -> list[EventSpec]:
        ids = {spec.id for spec in events}
        for spec in events:
            if spec.confirm is not None and (spec.confirm.event == spec.id or spec.confirm.event not in ids):
                raise ValueError(f"{spec.id!r} phải tham chiếu một sự kiện xác nhận khác trong cùng preset")
        return events


def _read_preset(path: Path) -> GamePreset:
    try:
        preset = GamePreset.model_validate_json(path.read_bytes())
    except ValidationError as exc:
        fields = ", ".join(".".join(map(str, error["loc"])) or "JSON" for error in exc.errors())
        raise PresetError(f"Trường không hợp lệ trong preset {path} ({fields})") from exc
    except OSError as exc:
        raise PresetError(f"Không đọc được preset {path} ({exc})") from exc
    preset._directory = path.parent.resolve()
    return preset


def list_presets() -> list[GamePreset]:
    """Nạp theo thứ tự ưu tiên, trả danh sách theo id."""
    bundled = paths.REPO / "contextcut-ai" / "presets" / "games"
    override = os.environ.get("CONTEXTCUT_PRESETS_DIR")
    user = Path(override) if override else paths.data_dir() / "presets" / "games"
    presets = {}
    for folder in (bundled, user):
        for path in sorted(folder.glob("*.json")):
            preset = _read_preset(path)
            presets[preset.id.casefold()] = preset
    return sorted(presets.values(), key=lambda preset: preset.id)


def load_preset(preset_id: str) -> GamePreset:
    presets = list_presets()
    key = preset_id.casefold()
    for preset in presets:
        if preset.id.casefold() == key:
            return preset
    for preset in presets:
        if any(alias.casefold() == key for alias in preset.aliases):
            return preset
    available = ", ".join(preset.id for preset in presets) or "(trống)"
    raise PresetError(f"Không có preset {preset_id!r}. Id hiện có ({available}).")


def preset_dir(preset: GamePreset) -> Path:
    if preset._directory is None:
        raise PresetError(f"Preset {preset.id!r} chưa được nạp từ file")
    return preset._directory

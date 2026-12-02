# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Thư viện nhạc, SFX và meme của người dùng."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import paths

AssetKind = Literal["music", "sfx", "meme"]


class AssetError(ValueError):
    """Manifest lỗi hoặc không tìm thấy asset."""


class Asset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    kind: AssetKind
    path: str = Field(min_length=1)
    title: str
    performer: str | None = None
    source_url: str | None = None
    license: str | None = None
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None


class _Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assets: list[Asset]


def library_dir() -> Path:
    root = os.environ.get("CONTEXTCUT_ASSETS")
    return Path(root).expanduser() if root else paths.data_dir() / "assets"


def abs_path(asset: Asset) -> Path:
    return (library_dir() / asset.path).resolve()


def path_key(path: str | Path) -> str:
    """Khoá so đường dẫn tuyệt đối với list_sources, không phân biệt hoa thường."""
    return Path(path).resolve().as_posix().casefold()


def load() -> list[Asset]:
    manifest = library_dir() / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        entries = _Manifest.model_validate(data).assets
    except FileNotFoundError:
        return []
    except ValidationError as error:
        fields = ", ".join(".".join(map(str, item["loc"])) or "manifest" for item in error.errors())
        raise AssetError(f"Trường sai trong {manifest}: {fields}.") from error
    except (OSError, ValueError) as error:
        raise AssetError(f"Không đọc được manifest {manifest}: {error}") from error

    ids: set[str] = set()
    for index, asset in enumerate(entries):
        if asset.id in ids:
            raise AssetError(f"Trường assets.{index}.id trong {manifest} bị trùng: {asset.id!r}.")
        ids.add(asset.id)
    return entries


def find(id_or_path: str | Path) -> Asset:
    entries = load()
    for asset in entries:
        if asset.id == id_or_path:
            return asset
    for asset in entries:
        if asset.path == str(id_or_path) or path_key(abs_path(asset)) == path_key(id_or_path):
            return asset
    raise AssetError(f"Không tìm thấy asset {str(id_or_path)!r} (xem list_assets).")

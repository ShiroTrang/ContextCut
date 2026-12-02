# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json

import pytest

from contextcut_ai import paths
from contextcut_ai.game_presets import OcrDetector, PresetError, list_presets, load_preset, preset_dir


def test_bundled_presets(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_PRESETS_DIR", str(tmp_path))
    assert [preset.id for preset in list_presets()] == ["content-warning", "minecraft-create", "too-deep-too-quit"]
    preset = load_preset("CW")
    assert preset.name == "Content Warning"
    assert (preset.scan.fps, preset.scan.width) == (2, 640)
    assert isinstance(preset.events[0].detector, OcrDetector)
    assert preset.events[0].detector.keywords == ["YOU DIED", "DEAD"]
    assert preset_dir(preset) == paths.REPO / "contextcut-ai" / "presets" / "games"
    assert load_preset("Minecraft").id == "minecraft-create"
    with pytest.raises(PresetError, match="content-warning, minecraft-create, too-deep-too-quit"):
        load_preset("không có")


def test_user_override(tmp_path, monkeypatch):
    monkeypatch.delenv("CONTEXTCUT_PRESETS_DIR", raising=False)
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path))
    user = tmp_path / "presets" / "games"
    user.mkdir(parents=True)
    data = {"id": "content-warning", "name": "Bản riêng", "aliases": ["Cảnh Báo"]}
    (user / "my-preset.json").write_text(json.dumps(data), encoding="utf-8")
    preset = load_preset("CẢNH BÁO")
    assert preset.name == "Bản riêng"
    assert preset_dir(preset) == user
    assert [preset.id for preset in list_presets()] == ["content-warning", "minecraft-create", "too-deep-too-quit"]


@pytest.mark.parametrize(("field", "value", "loc"), [
    ("rect", [0, -0.1, 0.5, 0.5], "events.0.detector.ocr.rect.1"),
    ("rect", [0.8, 0, 0.5, 0.5], "events.0.detector.ocr.rect"),
    ("kind", "other", "events.0.kind"),
    ("keywords", None, "events.0.detector.ocr.keywords"),
    ("unknown", 42, "events.0.detector.ocr.unknown"),
])
def test_invalid_preset(tmp_path, monkeypatch, field, value, loc):
    monkeypatch.setenv("CONTEXTCUT_PRESETS_DIR", str(tmp_path))
    detector = {"type": "ocr", "rect": [0, 0, 1, 1], "keywords": ["X"]}
    event = {"id": "x", "kind": "custom", "label": "X", "detector": detector}
    if field == "kind":
        event[field] = value
    elif value is None:
        del detector[field]
    else:
        detector[field] = value
    path = tmp_path / "broken.json"
    path.write_text(json.dumps({"id": "broken", "name": "Broken", "events": [event]}), encoding="utf-8")
    with pytest.raises(PresetError) as caught:
        load_preset("broken")
    assert path.name in str(caught.value)
    assert loc in str(caught.value)

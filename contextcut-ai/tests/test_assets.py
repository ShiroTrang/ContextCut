# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json

import pytest
from mcp import Client

from contextcut_ai import assets, guide
from contextcut_ai.bridge_client import BridgeClient
from contextcut_ai.mcp_server import build_server


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("CONTEXTCUT_ASSETS", raising=False)
    root = tmp_path / "assets"
    root.mkdir()
    return root


def test_manifest_and_find(library, monkeypatch):
    assert assets.library_dir() == library and assets.load() == []
    monkeypatch.setenv("CONTEXTCUT_ASSETS", str(library.parent))
    manifest = library.parent / "manifest.json"
    manifest.write_text(json.dumps({"assets": [
        {"id": "nhac", "kind": "music", "title": "Nhạc", "path": "assets/nhac.wav", "tags": ["nhanh"]}
    ]}), encoding="utf-8")
    asset = assets.find("nhac")
    assert asset.tags == ["nhanh"] and asset.license is None
    assert assets.abs_path(asset) == library / "nhac.wav"
    assert assets.find("assets/nhac.wav") == assets.find(library / "nhac.wav") == asset
    with pytest.raises(assets.AssetError, match="khong-co"):
        assets.find("khong-co")


@pytest.mark.parametrize("contents,field", [
    ("{", "manifest"),
    ('{"assets":[{"id":"a","kind":"video","title":"A","path":"a.wav"}]}', r"assets\.0\.kind"),
    ('{"assets":[{"id":"a","kind":"sfx","title":"A","path":"a.wav","typo":""}]}', r"assets\.0\.typo"),
    ('{"assets":[{"id":"a","kind":"sfx","title":"A"}]}', r"assets\.0\.path"),
])
def test_broken_manifest_names_field(library, contents, field):
    (library / "manifest.json").write_text(contents, encoding="utf-8")
    with pytest.raises(assets.AssetError, match=field):
        assets.load()


@pytest.mark.anyio
async def test_guide_manifest_can_reuse_unverified_myinstants_sound(library, bridge):
    section = guide.find_topic("software").body.split("## Thư viện nhạc, SFX và meme", 1)[1]
    example = section.split("```json", 1)[1].split("```", 1)[0]
    manifest = library / "manifest.json"
    manifest.write_text(example, encoding="utf-8")
    sound = library / "sfx" / "vine-boom.mp3"
    sound.parent.mkdir()
    sound.touch()
    bridge.responses["list_sources"] = {"sources": [{"id": "8", "path": sound.as_posix()}]}
    async with Client(build_server(BridgeClient(bridge.path))) as client:
        result = await client.call_tool("list_assets", {
            "kind": "sfx", "query": "vine", "tags": ["giat minh"], "issues_only": True,
        })
        assert not result.is_error
        [item] = json.loads(result.content[0].text)["assets"]
        assert item["id"] == "vine-boom" and item["source"] == "8" and item["in_bin"]
        assert item["source_url"].startswith("https://www.myinstants.com/") and item["unverified"]
        assert not item["missing"] and item["license"] is None
    assert manifest.read_text(encoding="utf-8") == example
    assert [method for method, _ in bridge.calls] == ["list_sources"]


@pytest.mark.anyio
async def test_list_assets_kind_tags_missing_and_bin(library, bridge):
    entries = [
        {"id": "a", "kind": "music", "title": "Nhạc có trong bin", "path": "nhac.wav",
         "tags": ["nhanh", "vui"], "license": "CC0", "source_url": "https://example.com/nhac"},
        {"id": "b", "kind": "music", "title": "Nhạc thiếu file", "path": "b.wav", "tags": ["nhanh"]},
        {"id": "c", "kind": "sfx", "title": "SFX", "path": "c.wav", "tags": ["nhanh"]},
    ]
    (library / "manifest.json").write_text(json.dumps({"assets": entries}), encoding="utf-8")
    audio = library / "nhac.wav"
    audio.touch()
    bridge.responses["list_sources"] = lambda p: {
        "sources": [{"id": "9", "path": audio.with_name("NHAC.WAV").as_posix()}] if p.get("cursor") else [],
        "next_cursor": None if p.get("cursor") else "trang-2",
    }
    async with Client(build_server(BridgeClient(bridge.path))) as client:
        result = await client.call_tool("list_assets", {"kind": "music", "tags": ["nhanh"]})
        assert not result.is_error
        a, b = json.loads(result.content[0].text)["assets"]
        assert a == entries[0] | {"performer": None, "notes": None, "abs_path": audio.as_posix(),
                                  "missing": False, "unverified": False, "in_bin": True, "source": "9"}
        assert b["id"] == "b" and b["missing"] and b["unverified"] and not b["in_bin"] and b["source"] is None
        result = await client.call_tool("list_assets", {"tags": ["nhanh", "vui"]})
        assert [a["id"] for a in json.loads(result.content[0].text)["assets"]] == ["a"]

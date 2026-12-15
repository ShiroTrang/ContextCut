# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json
import unicodedata

import pytest
from mcp import Client

from contextcut_ai import assets
from contextcut_ai.bridge_client import BridgeClient
from contextcut_ai.mcp_server import build_server

MANIFEST = [
    {"id": "vine-boom", "kind": "sfx", "title": "Vine Boom", "path": "vine.mp3", "tags": ["Bất ngờ", "meme"],
     "source_url": "https://www.myinstants.com/en/instant/vine-boom/", "license": "Không rõ"},
    {"id": "hu", "kind": "meme", "title": "Tiếng hét Đức", "path": "hu.wav", "tags": ["  bất   NGỜ ", "hét"],
     "performer": "Quân", "source_url": "tự thu", "license": "của nhóm"},
    {"id": "can-can", "kind": "music", "title": "Can Can", "path": "cancan.mp3", "tags": ["nhanh"],
     "notes": "Đoạn điệp khúc dồn dập", "source_url": "  ", "license": "Public domain"},
]


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("CONTEXTCUT_ASSETS", raising=False)
    root = tmp_path / "assets"
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({"assets": MANIFEST}, ensure_ascii=False), encoding="utf-8")
    for name in ("vine.mp3", "hu.wav"):
        (root / name).touch()
    return root


def ids(entries):
    return [asset.id for asset in entries]


def test_fold_vietnamese():
    assert assets.fold("  Đoạn   ĐIỆP khúc ") == "doan diep khuc"
    assert assets.fold("bất ngờ") == assets.fold("BAT NGO") == "bat ngo"
    assert assets.fold(unicodedata.normalize("NFD", "Đột ngột")) == "dot ngot"


def test_duplicate_id_still_reports_entry(library):
    data = {"assets": [MANIFEST[0], MANIFEST[1] | {"id": "vine-boom"}]}
    (library / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(assets.AssetError, match=r"assets\.1\.id.*vine-boom"):
        assets.load()


def test_tags_exact_and_all(library):
    entries = assets.load()
    assert ids(assets.search(entries, tags=["bat ngo"])) == ["vine-boom", "hu"]
    assert ids(assets.search(entries, tags=["Bat Ngo", "HET"])) == ["hu"]
    assert assets.search(entries, tags=["bat"]) == []  # khớp nguyên thẻ, không phải chuỗi con
    assert assets.search(entries, tags=["meme", "hét"]) == []
    assert assets.search(entries, tags=["bất ngờ"])[1].tags == ["  bất   NGỜ ", "hét"]  # giữ thẻ hiển thị


def test_query_fields_and_kind(library):
    entries = assets.load()
    assert ids(assets.search(entries, query="duc")) == ["hu"]  # title, đ
    assert ids(assets.search(entries, query="quan")) == ["hu"]  # performer
    assert ids(assets.search(entries, query="dieP  khuc")) == ["can-can"]  # notes
    assert ids(assets.search(entries, query="vine-b")) == ["vine-boom"]  # id
    assert ids(assets.search(entries, query="ngo")) == ["vine-boom", "hu"]  # thẻ
    assert ids(assets.search(entries, kind="meme", query="ngo")) == ["hu"]
    assert ids(assets.search(entries, query="   ")) == ids(entries)
    assert assets.search(entries, query="boom duc") == []  # không ghép nhiều trường


@pytest.mark.parametrize("license,source,expected", [
    ("CC0", "https://example.com", False),
    ("của nhóm", "tự thu", False),
    (None, "https://example.com", True),
    ("   ", "https://example.com", True),
    ("CC0", " \t", True),
    ("Không rõ", "https://www.myinstants.com/x", True),
    ("UNKNOWN", "https://example.com", True),
    ("CC0", "(chưa rõ)", True),
])
def test_unverified(license, source, expected):
    asset = assets.Asset(id="a", kind="sfx", path="a.wav", title="A", license=license, source_url=source)
    assert bool(assets.unverified_fields(asset)) is expected


@pytest.mark.anyio
async def test_list_assets_query_issues_and_bin(library, bridge):
    bridge.responses["list_sources"] = {"sources": [{"id": "7", "path": (library / "hu.wav").as_posix()}],
                                        "next_cursor": None}
    async with Client(build_server(BridgeClient(bridge.path))) as client:
        async def call(**args):
            result = await client.call_tool("list_assets", args)
            assert not result.is_error
            return json.loads(result.content[0].text)["assets"]

        rows = await call(issues_only=True)
        assert [(r["id"], r["missing"], r["unverified"]) for r in rows] == [
            ("vine-boom", False, True), ("can-can", True, True)]
        assert [(r["in_bin"], r["source"]) for r in rows] == [(False, None), (False, None)]
        assert [r["unverified_fields"] for r in rows] == [["license"], ["source_url"]]
        hu, = await call(kind="meme", query="HET")
        assert hu["tags"] == MANIFEST[1]["tags"] and not hu["missing"] and not hu["unverified"]
        assert hu["in_bin"] and hu["source"] == "7"

        bridge.calls.clear()
        assert await call(query="khong co") == []
        assert await call(query="hét", issues_only=True) == []  # có kết quả nhưng không có vấn đề
        assert not [c for c in bridge.calls if c[0] == "list_sources"]


@pytest.mark.anyio
async def test_missing_file_with_complete_metadata_is_listed(library, bridge):
    entry = MANIFEST[1] | {"path": "missing.mp4"}
    (library / "manifest.json").write_text(json.dumps({"assets": [entry]}), encoding="utf-8")
    async with Client(build_server(BridgeClient(bridge.path))) as client:
        result = await client.call_tool("list_assets", {"issues_only": True})
        assert not result.is_error
        [row] = json.loads(result.content[0].text)["assets"]
        assert row["missing"] and not row["unverified"] and row["unverified_fields"] == []

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Cổng montage cho project p1-gate có A2 tên Music (tools/p1_fixture.py)."""

import json
import sys
from pathlib import Path

import pytest
from mcp import Client
from test_live_ops import app, clean, free_from, revision, snapshot, timeline, undo  # noqa: F401

from contextcut_ai.analysis import beats
from contextcut_ai.mcp_server import build_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from make_click_track import make_click_track  # noqa: E402

pytestmark = [pytest.mark.anyio, pytest.mark.live]


async def test_montage_roundtrip(app, clean, tmp_path, monkeypatch):
    pytest.importorskip("librosa")
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path))
    tl = await timeline(app)
    assert any(track["name"] == "Music" for track in tl["tracks"]), "Đặt tên track A2 là Music hoặc tạo lại p1-gate."
    recs = (await app.call("list_recordings"))["recordings"]
    source = next(rec for rec in recs if len(rec["audio_streams"]) == 3 and rec["duration_f"] >= 100)
    path = tmp_path / "montage-click.wav"
    make_click_track(path, bpm=120, beats_per_bar=4, seconds=16, offset=0.5)
    imported = await app.call("import_media", {"path": path.as_posix()})
    app.batches.append(imported["batch_id"])
    assert imported["source"]["ready"]
    beats.analyze(path)

    before_montage = await snapshot(app)
    async with Client(build_server(app)) as client:
        result = await client.call_tool("beat_montage", {
            "moments": [{"source": source["id"], "key_f": key} for key in (30, 38, 46, 54)],
            "music": imported["source"]["id"], "at_f": free_from(tl), "preview": False,
            "base_revision": await revision(app),
        })
        assert not result.is_error, result.content
        montage = json.loads(result.content[0].text)
        app.batches.append(montage["batch_id"])
        assert len(montage["shots"]) == 4 and montage["max_cut_error_f"] <= 1
        await undo(app, montage)
        assert await snapshot(app) == before_montage
        await undo(app, imported)
        assert await snapshot(app) == clean

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import threading

import pytest
from test_mcp_server import obs_mkv, with_companion, write_transcript  # noqa: F401

from contextcut_ai import subtitle_session as ss
from contextcut_ai.errors import BridgeUnavailable

pytestmark = pytest.mark.anyio


async def test_no_download_without_project(bridge, monkeypatch):
    monkeypatch.setattr(ss.asr, "model_available", lambda name: False)
    bridge.responses["get_editor_state"]["project"]["companion_dir"] = None
    app = ss.DialogBridge(bridge.path, expected_pid=4242)
    try:
        status = await ss.status(app)
        assert not status["saved"] and not status["model"] and status["sources"][0]["id"] == "4"
        with pytest.raises(BridgeUnavailable, match="khác"):
            await ss.status(ss.DialogBridge(bridge.path, expected_pid=4222))
    finally:
        await app.close()


@pytest.mark.parametrize("mode", ["selected", "mapped", "stale", "cancel", "zone_change"])
async def test_cached_subtitles(bridge, obs_mkv, tmp_path, monkeypatch, mode):
    comp = tmp_path / "test.contextcut"
    with_companion(bridge, comp, obs_mkv)
    write_transcript(comp, obs_mkv)
    state = bridge.responses["get_editor_state"]
    state["selection"]["zone"] = {"start_f": 0, "end_f": 600}
    monkeypatch.setattr(ss.asr, "model_available", lambda name: True)
    app = ss.DialogBridge(bridge.path, expected_pid=4242)
    stopped = threading.Event()
    request = ss.Request(session=state["session"], revision=state["revision"], sequence=state["sequence"]["uuid"],
                         recording="4", track=-1 if mode == "mapped" else 2, model="large-v3", language="vi",
                         device="cpu", zone=True, replace=False, pause=True)

    def progress(**event):
        if event.get("percent") == 98:
            if mode == "zone_change":
                state["selection"]["zone"]["end_f"] = 800
            if mode == "cancel":
                stopped.set()
            if mode == "stale":
                state["revision"] += 1
    monkeypatch.setattr(ss, "emit", progress)
    try:
        if mode in ("selected", "mapped"):
            assert (await ss.run(app, request, stopped))["type"] == "done"
            [batch] = [args for method, args in bridge.calls if method == "apply_operations"]
            [add] = batch["ops"]
            assert add["type"] == "add_subtitles"
            assert len(add["items"]) == (2 if mode == "mapped" else 1)
            assert "Ủa alo?" in add["items"][0]["text"]
        else:
            with pytest.raises((ExceptionGroup, ValueError), match="thay đổi|huỷ|TaskGroup"):
                await ss.run(app, request, stopped)
            assert "apply_operations" not in [method for method, args in bridge.calls]
    finally:
        await app.close()


async def test_only_cancel_owned_job(monkeypatch):
    calls = []
    stopped = threading.Event()
    stopped.set()
    monkeypatch.setattr(ss.jobs, "cancel", calls.append)
    monkeypatch.setattr(ss.jobs, "get", lambda job_id: {"status": "running"})
    with pytest.raises(ValueError, match="đang được"):
        await ss.wait_for_job({"job_id": "external", "already_running": True}, stopped)
    with pytest.raises(ValueError, match="huỷ"):
        await ss.wait_for_job({"job_id": "mine"}, stopped)
    assert calls == ["mine"]

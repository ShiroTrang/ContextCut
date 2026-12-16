# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import copy
import json

import pytest

from contextcut_ai import exporter, jobs, media, outline, series_edit, trackmap
from fake_bridge import TIMELINE
from test_mcp_server import export_jobs, mcp, text_of, with_companion  # noqa: F401

pytestmark = pytest.mark.anyio


async def call(client, name, **args):
    result = await client.call_tool(name, args)
    assert not result.is_error, text_of(result)
    return json.loads(text_of(result))


async def test_series_bin_before_probe_to_edit(mcp, bridge, tmp_path):
    recording = tmp_path / "test.mkv"
    recording.write_bytes(b"sample")
    with_companion(bridge, tmp_path, recording)
    changes = [{"start_f": 240, "day": 3}]
    await call(mcp, "set_recording_day", recording="4", day_start=2, changes=changes)
    assert trackmap.RecordingStore(tmp_path).get("4") is None
    rec = (await call(mcp, "list_recordings"))["recordings"][0]
    assert rec["day_changes"] == changes and rec["track_map"] is None
    ctx = await call(mcp, "get_days", outline_from="timeline", planned_hours=30)
    assert ctx["storage"]["recording_bytes"] == 6 and ctx["storage"]["estimated_gb"] == [450, 750]
    assert outline.validate(ctx["draft"]) == []
    assert not (tmp_path / "outline.json").exists()
    assert [s["start_f"] for s in ctx["spans"]] == [0, 120, 300]
    source = await call(mcp, "get_days", outline_from="source")
    assert source["draft"]["segments"][0]["ranges"][0]["start_f"] == 0
    assert ctx["draft"]["segments"][0]["ranges"][0]["start_f"] == 120
    op = dict(type="day_counter", start_f=10, end_f=400)
    await call(mcp, "apply_operations", ops=[op], base_revision=ctx["revision"], label="AI: Ngày")
    method, args = bridge.calls[-1]
    assert method == "apply_operations"
    assert [(r["day"], r["start_f"], r["end_f"]) for r in args["ops"]] == [(2, 10, 120), (3, 120, 300)]
    await call(mcp, "set_recording_day", recording="4", day_start=None)
    assert not (await call(mcp, "validate_operations", ops=[op]))["ok"]


@pytest.mark.parametrize("op", [
    {"type": "day_counter", "day": 999},
    {"type": "day_counter", "style": "top_right"},
    {"type": "callout", "kind": "frame", "rect": [.4, .4, .2, .2]},
    {"type": "callout", "kind": "arrow", "rect": [.3, .8, .1, .1]},
    {"type": "callout", "kind": "arrow", "rect": [.9, .8, .2, .1]},
])
async def test_invalid_overlay_never_sent(mcp, bridge, tmp_path, op):
    with_companion(bridge, tmp_path)
    await call(mcp, "set_recording_day", recording="4", day_start=1)
    args = {"ops": [dict(op, start_f=1, end_f=60)]}
    assert not (await call(mcp, "validate_operations", **args))["ok"]
    result = await mcp.call_tool("apply_operations", dict(args, base_revision=1873402, label="AI: Test"))
    assert result.is_error and not any(m == "apply_operations" for m, _ in bridge.calls)


async def test_real_preset_and_gaps():
    days = {"4": {"day_start": 1}}
    tl = copy.deepcopy(TIMELINE)
    clip = tl["items"][0]
    tl["items"] += [dict(clip, start_f=300, end_f=450), dict(clip, start_f=600, end_f=720)]
    ops = series_edit.expand([{"type": "day_counter"}], tl, days, {"4": "content-warning"})
    assert [(o["start_f"], o["end_f"]) for o in ops] == [(0, 450), (600, 720)]
    assert all(o["style"] == "bottom_left" for o in ops)
    with pytest.raises(ValueError):
        series_edit.expand([{"type": "day_counter"}, {"type": "move"}], tl, days, {})


async def test_chapter_snapshot_matches_export_only(mcp, bridge, tmp_path, export_jobs):
    with_companion(bridge, tmp_path)
    tl = copy.deepcopy(TIMELINE)
    tl["items"][0].update(end_f=216000, src_out_f=216120)
    bridge.responses["get_timeline"] = tl
    bridge.responses["request_confirmation"] = {"confirm_id": "c-7"}
    await call(mcp, "set_recording_day", recording="4", day_start=1,
               changes=[{"start_f": 840, "day": 2}, {"start_f": 1560, "day": 3}])
    expected = await call(mcp, "export_chapters")
    assert expected["ready"] and expected["text"] == "00:00 Ngày 1\n00:12 Ngày 2\n00:24 Ngày 3"
    await call(mcp, "export", output=str(tmp_path / "series.mp4"))
    _, params = export_jobs[-1]
    assert params["chapters"] == expected
    scene = {"revision": tl["revision"], "duration_f": 216000}
    assert exporter._chapter_result(params, scene)["chapters"] == expected
    assert "chapters" not in exporter._chapter_result(params, dict(scene, revision=0))
    await call(mcp, "export", output=str(tmp_path / "partial.mp4"), start_f=10)
    assert "chapters" not in export_jobs[-1][1]


async def test_scan_enqueues_only(mcp, bridge, monkeypatch, tmp_path):
    file = tmp_path / "rec.mkv"
    file.write_bytes(b"test")
    with_companion(bridge, tmp_path, file)
    from types import SimpleNamespace
    from contextcut_ai import mcp_server
    monkeypatch.setattr(mcp_server.importlib.util, "find_spec", lambda name: True)
    monkeypatch.setattr(media, "probe", lambda path: SimpleNamespace(video=True))
    calls = []
    monkeypatch.setattr(jobs, "submit", lambda kind, params: calls.append((kind, params)) or dict(id="7", status="queued"))
    result = await call(mcp, "scan_day_hud", recording="4", frames=[600, 900])
    assert result["job_id"] == "7" and calls[0][0] == "scan_day_hud"
    assert calls[0][1]["frames"] == [600, 900] and not (tmp_path / "recordings.json").exists()

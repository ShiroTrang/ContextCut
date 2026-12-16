# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import base64
import copy
import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest
from fake_bridge import BATCH_STATUS, EDITOR_STATE, RECORDINGS, rpc_error
from mcp import Client

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from p2_fixture import make_frame_code_video, make_obs_mkv, read_frame_code  # noqa: E402

from contextcut_ai import guide, media, moments, outline, paths, trackmap, vision
from contextcut_ai.analysis import asr, beats
from contextcut_ai.analysis.events import make_event
from contextcut_ai.bridge_client import BridgeClient
from contextcut_ai.mcp_server import build_server

pytestmark = pytest.mark.anyio


@pytest.fixture
async def mcp(bridge):
    async with Client(build_server(BridgeClient(bridge.path))) as client:
        yield client


def text_of(result) -> str:
    assert len(result.content) == 1
    return result.content[0].text


READ_TOOLS = {"get_days", "export_chapters", "get_editor_state", "get_timeline", "list_recordings", "list_sources", "get_guide", "list_operations",
              "validate_operations", "get_job", "get_transcript", "get_source_frames", "get_contact_sheet",
              "render_frames", "get_viewer_frame", "get_outline", "find_moments", "list_assets", "list_povs",
              "get_batch_status"}
EDIT_TOOLS = {"scan_day_hud", "set_recording_day", "apply_operations", "undo_batch", "add_markers", "import_media", "set_track_map", "cancel_job", "transcribe",
              "add_subtitles", "export", "open_project", "save_outline", "analyze_moments", "detect_beats", "beat_montage",
              "register_pov", "sync_pov"}


async def test_lists_tools(mcp):
    tools = {t.name: t for t in (await mcp.list_tools()).tools}
    assert set(tools) == READ_TOOLS | EDIT_TOOLS
    for t in tools.values():
        assert t.annotations.read_only_hint is (t.name in READ_TOOLS), t.name
        assert t.output_schema is None, t.name
        assert t.description, t.name
    assert tools["apply_operations"].annotations.destructive_hint is True
    assert tools["undo_batch"].annotations.destructive_hint is True
    assert tools["add_markers"].annotations.destructive_hint is False
    assert tools["import_media"].annotations.destructive_hint is False
    assert set(tools["get_timeline"].input_schema["properties"]) == {"start_f", "end_f", "tracks", "limit", "cursor"}
    assert set(tools["list_recordings"].input_schema["properties"]) == {"limit", "cursor"}
    assert set(tools["get_batch_status"].input_schema["properties"]) == {"batch_id"}
    assert tools["get_batch_status"].input_schema["required"] == ["batch_id"]
    assert set(tools["apply_operations"].input_schema["properties"]) == {"ops", "base_revision", "label", "reason"}
    assert set(tools["apply_operations"].input_schema["required"]) == {"ops", "base_revision", "label"}
    for op in ["cut_range", "split", "trim", "move", "insert_clip", "add_music", "title_card", "caption"]:
        assert op in tools["apply_operations"].description, op
    assert "styles/gaming" in tools["get_guide"].description


async def test_pov_workflow(mcp, bridge, tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path / "data"))
    state = bridge.responses["get_editor_state"]
    state["project"]["companion_dir"] = None
    assert (await mcp.call_tool("list_povs", {})).is_error
    state["project"]["companion_dir"] = str(tmp_path / "test.contextcut")
    assert json.loads(text_of(await mcp.call_tool("list_povs", {})))["povs"] == []
    args = {"name": "Hải", "color": "#FA7811"}
    entry = json.loads(text_of(await mcp.call_tool("register_pov", args)))
    assert entry["folder"] is None and entry["sync"] is None
    missing = await mcp.call_tool("sync_pov", {"name": "Hải"})
    assert missing.is_error and "thư mục source" in text_of(missing)
    folder = tmp_path / "Hải"
    folder.mkdir()
    main = make_frame_code_video(tmp_path / "Nhan.mkv", seconds=1, size=(160, 90))
    make_frame_code_video(folder / "Hải.mkv", seconds=2, size=(160, 90))
    bridge.responses["list_recordings"]["recordings"][0]["path"] = str(main)
    assert not (await mcp.call_tool("register_pov", args | {"folder": str(folder)})).is_error
    result = await mcp.call_tool("sync_pov", {"name": "Hải", "main_f": 0, "friend_f": 30})
    job_id = json.loads(text_of(result))["job_id"]
    done = json.loads(text_of(await mcp.call_tool("get_job", {"job_id": job_id, "wait_s": 20})))
    assert done["status"] == "done", done
    assert done["result"]["sync"]["offset_s"] == 0.5
    assert json.loads(text_of(await mcp.call_tool("list_povs", {})))["povs"] == [done["result"]]
    assert {method for method, _ in bridge.calls} == {"get_editor_state", "list_recordings", "get_timeline"}


async def test_pov_audio_worker(mcp, bridge, tmp_path, monkeypatch):
    pytest.importorskip("scipy.fft")
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path / "data"))
    bridge.responses["get_editor_state"]["project"]["companion_dir"] = str(tmp_path / "test.contextcut")
    folder = tmp_path / "An"
    folder.mkdir()
    main = tmp_path / "main.mkv"
    bridge.responses["list_recordings"]["recordings"][0]["path"] = str(main)
    for path, start in [(main, 0), (folder / "an.mkv", 2.25)]:
        subprocess.run([paths.find_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:r=10:d=12",
                        "-f", "lavfi", "-i", "anoisesrc=r=16000:d=15:seed=42", "-af",
                        f"atrim=start={start},asetpts=PTS-STARTPTS", "-t", "12", "-c:v", "ffv1", "-c:a", "flac",
                        str(path)], check=True)
    args = {"name": "An", "color": "#147FAB", "folder": str(folder)}
    assert not (await mcp.call_tool("register_pov", args)).is_error
    result = await mcp.call_tool("sync_pov", {"name": "An"})
    job_id = json.loads(text_of(result))["job_id"]
    done = json.loads(text_of(await mcp.call_tool("get_job", {"job_id": job_id, "wait_s": 30})))
    assert done["status"] == "done", done
    sync = done["result"]["sync"]
    assert sync["method"] == "audio" and sync["offset_f"] == -135
    assert sync["offset_s"] == pytest.approx(-2.25, abs=0.001)
    assert json.loads(text_of(await mcp.call_tool("list_povs", {})))["povs"] == [done["result"]]


async def test_pov_operation_decisions(mcp, bridge, tmp_path):
    from contextcut_ai import pov

    state = bridge.responses["get_editor_state"]
    state["project"]["companion_dir"] = str(tmp_path)
    timeline = bridge.responses["get_timeline"]
    pov.register(tmp_path, "Quân", "#FFAB12")
    op = dict(type="pov_placeholder", pov="Quân", start_f=40, end_f=140, reason="Quân trúng đòn")
    item = dict(pov="Quân", start_f=40, end_f=140, pov_waiting=True, pov_reason=op["reason"])

    def apply(params):
        assert params["ops"] == [op | {"color": "#FFAB12", "track": "V2"}]
        timeline["items"].append(item)
        timeline["revision"] += 1
        return dict(batch_id="pov1", revision=timeline["revision"], warnings=[])

    def undo(params):
        timeline["items"].pop()
        timeline["revision"] += 1
        return dict(revision=timeline["revision"], undone="POV")

    bridge.responses.update(apply_operations=apply, undo_batch=undo)
    result = await mcp.call_tool("apply_operations", dict(ops=[op], base_revision=state["revision"], label="POV"))
    assert not result.is_error
    assert {warning["code"] for warning in json.loads(text_of(result))["warnings"]} == {
        "missing_transcript", "missing_moments",
    }
    assert pov.load(tmp_path)["decisions"] == [op | {"sequence": timeline["sequence"]["uuid"]}]
    item.update(start_f=42)
    assert json.loads(text_of(await mcp.call_tool("list_povs", {})))["decisions"][0]["start_f"] == 42
    assert not (await mcp.call_tool("undo_batch", {"batch_id": "pov1"})).is_error
    assert pov.load(tmp_path)["decisions"] == []
    timeline["items"].append(item)
    assert json.loads(text_of(await mcp.call_tool("list_povs", {})))["decisions"][0]["start_f"] == 42


@pytest.mark.parametrize("kind", ["pov_placeholder", "pov_switch"])
async def test_pov_cut_guard_and_schema(mcp, bridge, tmp_path, obs_mkv, monkeypatch, kind):
    from contextcut_ai import media, pov

    bridge.responses["get_editor_state"]["project"]["companion_dir"] = str(tmp_path)
    sources = bridge.responses["list_sources"]["sources"]
    main, friend = obs_mkv, tmp_path / "pov.mkv"
    friend.write_bytes(b"quan")
    sources[0]["path"] = str(main)
    sources.append(sources[0] | {"id": "11", "path": str(friend)})
    entry = pov.register(tmp_path, "Quân", "#FFAB12", tmp_path)
    pov.save_sync(tmp_path, "Quân", entry["rev"], dict(method="manual", recording="4", main_path=str(main),
                  friend_path=str(friend), main_hash=media.fast_hash(main), friend_hash=media.fast_hash(friend),
                  offset_s=10769 / 60))
    bridge.responses["list_operations"]["ops"].append(dict(type=kind, params=dict(source={}, color={}, in_f={})))
    catalog = json.loads(text_of(await mcp.call_tool("list_operations", {})))
    assert set(catalog["ops"][-1]["params"]) == {"main_track"}
    op = dict(type=kind, pov="Quân", start_f=40, end_f=95, reason="Trúng đòn", main_track="V1")
    no_reason = await mcp.call_tool("validate_operations", {"ops": [op | {"reason": "   "}]})
    assert no_reason.is_error and "reason" in text_of(no_reason)
    blocked = json.loads(text_of(await mcp.call_tool("validate_operations", {"ops": [op]})))
    assert [(error["field"], error["code"]) for error in blocked["errors"]] == [("end_f", "shot_too_short")]
    op["allow_cut"] = "Hai phách Can Can"
    result = json.loads(text_of(await mcp.call_tool("validate_operations", {"ops": [op]})))
    assert result["ok"]
    sent = bridge.calls[-1][1]["ops"][0]
    assert "main_track" not in sent and "allow_cut" not in sent and sent["color"] == "#FFAB12"
    if kind == "pov_switch":
        assert sent["in_f"] == 120 + 40 + 10769 and sent["source"] == "11" and sent["label_track"] == "V3"

    write_transcript(tmp_path, main)
    moments.save(moments.cache_path(tmp_path, media.fast_hash(main)), {"events": [
        make_event("laugh", 244 / 60, 264 / 60),
        make_event("reaction", 152 / 60, 170 / 60),
    ]})
    friend_hash = media.fast_hash(friend)
    get = trackmap.RecordingStore.get
    monkeypatch.setattr(trackmap.RecordingStore, "get", lambda store, source: (
        {"path": str(friend), "file_hash": friend_hash} if source == "11" else get(store, source)))
    moments.save(moments.cache_path(tmp_path, friend_hash), {"events": [
        make_event("scare", (10769 + 245) / 60, (10769 + 270) / 60, label="Quái áp sát"),
    ]})
    op = {key: value for key, value in op.items() if key != "allow_cut"} | {"start_f": 38, "end_f": 135}
    args = {"ops": [op]}
    result = json.loads(text_of(await mcp.call_tool("validate_operations", args)))
    assert not result["ok"]
    assert [(e["field"], e["code"], e["suggest_f"]) for e in result["errors"]] == [
        ("start_f", "cut_mid_word", 42), ("end_f", "cut_mid_word", 150), ("end_f", "cut_mid_reaction", 144),
    ]
    assert [(w["field"], w["code"]) for w in result["warnings"]] == [
        ("start_f", "review_pov_event"), *([("end_f", "review_pov_event")] if kind == "pov_switch" else []),
    ]
    assert "tiếng cười" in result["errors"][-1]["message"]
    if kind == "pov_switch":
        assert "Quái áp sát" in result["warnings"][-1]["message"]
    result = await mcp.call_tool("apply_operations", args | {"base_revision": 1873402, "label": "AI: POV"})
    assert result.is_error and "cut_mid_reaction" in text_of(result)
    assert all(method != "apply_operations" for method, _ in bridge.calls)
    allowed = json.loads(text_of(await mcp.call_tool("validate_operations", {
        "ops": [op | {"allow_cut": "Điểm nhấn đã nghe lại"}],
    })))
    assert allowed["ok"] and not allowed["errors"]
    assert sum("Điểm nhấn đã nghe lại" in w["message"] for w in allowed["warnings"]) == 3


async def test_save_hint_before_analysis(mcp, bridge):
    bridge.responses["get_editor_state"]["project"].update(path=None, companion_dir=None)
    state = json.loads(text_of(await mcp.call_tool("get_editor_state", {})))
    assert "Ctrl+S" in state["save_hint"]
    assert bridge.calls == [("get_editor_state", None)]
    result = await mcp.call_tool("transcribe", {"recording": "4"})
    assert result.is_error and "Ctrl+S" in text_of(result)
    assert all(method == "get_editor_state" for method, _ in bridge.calls)


@pytest.mark.parametrize("failed", [False, True])
async def test_import_profile_advice_keeps_success(mcp, bridge, monkeypatch, failed):
    path = "D:/OBS/Minh.mp4"
    bridge.responses["import_media"]["source"].update(path=path, type="av", has_video=True)
    def probe(filename, *, timeout):
        assert filename == path and 0 < timeout <= 5
        if failed:
            raise subprocess.TimeoutExpired("ffprobe", timeout)
        return media.Probe(70.0, True, [], media.VideoInfo(0, Fraction(30), 1920, 1080, rotation=270))

    monkeypatch.setattr(media, "probe", probe)
    out = json.loads(text_of(await mcp.call_tool("import_media", {"path": path})))
    assert out["batch_id"] == "b-3" and out["source"]["path"] == path
    assert bridge.calls == [("import_media", {"path": path}), ("get_editor_state", None)]
    if failed:
        assert out["profile_advice"]["code"] == "profile_unchecked"
    else:
        assert out["profile_advice"]["display_aspect_ratio"] == "9:16"


async def test_get_editor_state_passthrough(mcp, bridge):
    result = await mcp.call_tool("get_editor_state", {})
    assert not result.is_error
    assert json.loads(text_of(result)) == EDITOR_STATE
    assert result.structured_content is None
    assert bridge.calls == [("get_editor_state", None)]


async def test_get_batch_status_passthrough(mcp, bridge):
    params = {"batch_id": BATCH_STATUS["batch_id"]}
    bridge.drop_once.add("get_batch_status")
    result = await mcp.call_tool("get_batch_status", params)
    assert not result.is_error
    assert json.loads(text_of(result)) == BATCH_STATUS
    assert result.structured_content is None
    assert bridge.calls == [("get_batch_status", params), ("get_batch_status", params)]


@pytest.mark.parametrize("params", [{}, {"batch_id": ""}, {"batch_id": 123}])
async def test_get_batch_status_rejects_invalid_params_before_bridge(mcp, bridge, params):
    result = await mcp.call_tool("get_batch_status", params)
    assert result.is_error
    assert bridge.calls == []


async def test_get_batch_status_unknown_batch(mcp, bridge):
    params = {"batch_id": "khong-co"}
    bridge.responses["get_batch_status"] = rpc_error(-32008, "not_found", "unknown batch_id in the current project",
                                                     id=params["batch_id"])
    result = await mcp.call_tool("get_batch_status", params)
    assert result.is_error
    assert "Không tìm thấy đợt sửa 'khong-co'" in text_of(result)
    assert bridge.calls == [("get_batch_status", params)]


async def test_get_timeline_sends_only_given_params(mcp, bridge):
    await mcp.call_tool("get_timeline", {"start_f": 600, "tracks": ["V1", 7]})
    await mcp.call_tool("get_timeline", {"cursor": "5.100", "limit": 5})
    await mcp.call_tool("list_recordings", {})
    assert bridge.calls == [
        ("get_timeline", {"start_f": 600, "tracks": ["V1", 7], "limit": 100}),
        ("get_timeline", {"limit": 5, "cursor": "5.100"}),
        ("list_recordings", {}),
        ("get_editor_state", None),  # thư mục đi kèm project, để gắn track_map
    ]


async def test_invalid_params_rejected_before_bridge(mcp, bridge):
    result = await mcp.call_tool("get_timeline", {"limit": 5000})
    assert result.is_error
    assert bridge.calls == []


async def test_compact_utf8_output(mcp):
    out = text_of(await mcp.call_tool("get_timeline", {}))
    assert "\n" not in out and ", " not in out and '": ' not in out
    assert "Ông Sang câu con cá" in out and "\\u" not in out


async def test_no_project_message(mcp, bridge):
    bridge.responses["get_editor_state"] = rpc_error(-32002, "no_project", "no project")
    result = await mcp.call_tool("get_editor_state", {})
    assert result.is_error
    assert "Mở ContextCut trước (" in text_of(result)
    assert "màn hình chào" in text_of(result)


async def test_stale_cursor_message(mcp, bridge):
    bridge.responses["get_timeline"] = rpc_error(-32004, "stale_cursor", "stale", current_revision=99)
    result = await mcp.call_tool("get_timeline", {"cursor": "1.5"})
    assert result.is_error and "Đọc lại từ trang đầu" in text_of(result)


async def test_app_not_running_message(tmp_path):
    async with Client(build_server(BridgeClient(tmp_path / "bridge.json"))) as client:
        result = await client.call_tool("get_timeline", {})
    assert result.is_error
    assert "Mở ContextCut trước (" in text_of(result) and "bridge.json" in text_of(result)


async def test_get_guide_index_and_topic(mcp):
    index = text_of(await mcp.call_tool("get_guide", {}))
    assert index == guide.index_text()
    body = text_of(await mcp.call_tool("get_guide", {"topic": "gaming"}))
    assert body == guide.find_topic("styles/gaming").body


async def test_get_guide_unknown_topic(mcp):
    result = await mcp.call_tool("get_guide", {"topic": "khong-co"})
    assert result.is_error
    assert "patterns/irony-cut" in text_of(result)


@pytest.mark.parametrize("style", ["vlog", "montage"])
async def test_p6_style_discovery(mcp, style):
    topic = f"styles/{style}"
    [message] = (await mcp.get_prompt("mo-phien-dung", {"style": style})).messages
    assert f'get_guide("{topic}")' in message.content.text
    [resource] = (await mcp.read_resource("contextcut://guide/" + topic)).contents
    assert resource.text == text_of(await mcp.call_tool("get_guide", {"topic": style})) == guide.find_topic(topic).body


async def test_resources_cover_all_topics(mcp):
    resources = {str(r.uri): r for r in (await mcp.list_resources()).resources}
    expected = {f"contextcut://guide/{t.name}" for t in guide.load_topics()} | {"contextcut://guide/index"}
    assert set(resources) == expected
    assert resources["contextcut://guide/workflow"].mime_type == "text/markdown"
    [content] = (await mcp.read_resource("contextcut://guide/editing-rules")).contents
    assert content.text == guide.find_topic("editing-rules").body


async def test_prompt_open_session(mcp):
    prompts = {p.name: p for p in (await mcp.list_prompts()).prompts}
    assert set(prompts) == {"mo-phien-dung"}
    [message] = (await mcp.get_prompt("mo-phien-dung", {"goal": "funny moments 15 phút"})).messages
    for phrase in ["get_editor_state", 'get_guide("styles/gaming")', "funny moments 15 phút", "dàn ý"]:
        assert phrase in message.content.text, phrase


async def test_instructions_present(mcp):
    assert mcp.instructions == guide.instructions()


async def test_software_lists_registered_tools(mcp):
    body = guide.find_topic("software").body
    for tool in (await mcp.list_tools()).tools:
        assert f"`{tool.name}`" in body, tool.name


async def test_apply_passthrough(mcp, bridge):
    ops = [{"type": "cut_range", "start_f": 11400, "end_f": 14520, "reason": "im lặng"}]
    result = await mcp.call_tool("apply_operations", {"ops": ops, "base_revision": 1873402, "label": "AI: cắt đoạn chết"})
    assert not result.is_error
    assert json.loads(text_of(result))["created"] == {"0": [87, 88]}
    assert bridge.calls == [("apply_operations", {"ops": ops, "base_revision": 1873402, "label": "AI: cắt đoạn chết"})]


async def test_other_edit_tools_passthrough(mcp, bridge):
    await mcp.call_tool("validate_operations", {"ops": [{"type": "split", "clip_id": 42, "at_f": 100}]})
    await mcp.call_tool("add_markers", {"markers": [{"f": 3600, "comment": "Hook"}], "base_revision": 7})
    await mcp.call_tool("undo_batch", {"batch_id": "b-1"})
    await mcp.call_tool("import_media", {"path": "D:/Nhạc/Can Can.mp3"})
    await mcp.call_tool("list_operations", {})
    await mcp.call_tool("list_sources", {})
    assert bridge.calls == [
        ("validate_operations", {"ops": [{"type": "split", "clip_id": 42, "at_f": 100}]}),
        ("add_markers", {"markers": [{"f": 3600, "comment": "Hook"}], "base_revision": 7}),
        ("undo_batch", {"batch_id": "b-1"}),
        ("import_media", {"path": "D:/Nhạc/Can Can.mp3"}),
        ("list_operations", None),
        ("list_sources", {}),
    ]


async def test_apply_rejects_empty_batch_before_bridge(mcp, bridge):
    result = await mcp.call_tool("apply_operations", {"ops": [], "base_revision": 1, "label": "AI: x"})
    assert result.is_error and bridge.calls == []


async def test_conflict_message(mcp, bridge):
    bridge.responses["apply_operations"] = rpc_error(-32003, "conflict", "stale", current_revision=1873999)
    result = await mcp.call_tool("apply_operations", {"ops": [{"type": "cut_range", "start_f": 0, "end_f": 5}],
                                                      "base_revision": 1873402, "label": "AI: x"})
    assert result.is_error
    assert "1873999" in text_of(result) and "Không có gì bị đổi" in text_of(result)


async def test_validation_failed_message(mcp, bridge):
    bridge.responses["apply_operations"] = rpc_error(
        -32006, "validation_failed", "1 invalid", errors=[{"op_index": 0, "field": "end_f", "message": "must be > 5"}])
    result = await mcp.call_tool("apply_operations", {"ops": [{"type": "cut_range", "start_f": 5, "end_f": 5}],
                                                      "base_revision": 1, "label": "AI: x"})
    assert result.is_error and "op 0 (end_f): must be > 5" in text_of(result)


async def test_apply_failed_message(mcp, bridge):
    bridge.responses["apply_operations"] = rpc_error(-32007, "apply_failed", "op 1 failed", op_index=1, field="at_f",
                                                     reason="V1 already has item 12")
    result = await mcp.call_tool("apply_operations", {"ops": [{"type": "split", "clip_id": 1, "at_f": 2}] * 2,
                                                      "base_revision": 1, "label": "AI: x"})
    assert result.is_error
    assert "op 1" in text_of(result) and "V1 already has item 12" in text_of(result) and "hoàn tác" in text_of(result)


async def test_apply_not_resent_when_app_drops(mcp, bridge):
    await mcp.call_tool("get_editor_state", {})
    bridge.drop_once.add("apply_operations")
    result = await mcp.call_tool("apply_operations", {"ops": [{"type": "cut_range", "start_f": 0, "end_f": 5}],
                                                      "base_revision": 1, "label": "AI: x"})
    assert result.is_error and "có thể đã được áp dụng" in text_of(result)
    assert [m for m, _ in bridge.calls].count("apply_operations") == 1


def with_companion(bridge, companion: Path, rec_path: Path | None = None) -> None:
    state = copy.deepcopy(EDITOR_STATE)
    state["project"]["companion_dir"] = companion.as_posix()
    bridge.responses["get_editor_state"] = state
    if rec_path is not None:
        recs = copy.deepcopy(RECORDINGS)
        recs["recordings"][0]["path"] = rec_path.as_posix()
        bridge.responses["list_recordings"] = recs


@pytest.fixture
def montage_music(bridge, tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CONTEXTCUT_ASSETS", str(tmp_path))
    path = tmp_path / "nhac.wav"
    path.write_bytes(b"nhac")
    (tmp_path / "manifest.json").write_text(json.dumps({"assets": [
        {"id": "nhac", "kind": "music", "title": "Nhạc", "path": path.name}
    ]}), encoding="utf-8")
    source = bridge.responses["list_sources"]["sources"][1]
    source["path"] = path.as_posix()
    cache = beats.cache_path(path)
    cache.parent.mkdir()
    cache.write_text(json.dumps({"version": 1, "hash": cache.stem, "duration_s": 9, "tempo_bpm": 120, "beats_per_bar": 4,
                                 "beats": [{"t": (i + 1) / 2, "strength": 1, "downbeat": i % 4 == 0}
                                           for i in range(16)]}), encoding="utf-8")
    return path, source


async def test_detect_beats_cache_and_force(mcp, bridge, montage_music, monkeypatch):
    path, _ = montage_music
    jobs = []

    def submit(kind, params):
        jobs.append((kind, params))
        return {"id": "j-1", "status": "queued"}

    monkeypatch.setattr("contextcut_ai.mcp_server.jobs.submit", submit)
    for args in ({"asset": "nhac"}, {"path": str(path)}, {"source": "9"}):
        cached = json.loads(text_of(await mcp.call_tool("detect_beats", args)))
        assert cached["tempo_bpm"] == 120 and cached["count"] == len(cached["beats"]) == 16
        assert cached["beats_per_bar"] == 4 and cached["cache"] == beats.cache_path(path).as_posix()
    assert jobs == []
    result = await mcp.call_tool("detect_beats", {"path": str(path), "source": "9"})
    assert result.is_error and "đúng một" in text_of(result)
    monkeypatch.setattr("contextcut_ai.mcp_server.importlib.util.find_spec", lambda _: True)
    queued = json.loads(text_of(await mcp.call_tool("detect_beats", {"path": str(path), "force": True})))
    assert queued["job_id"] == "j-1" and "get_job" in queued["next"]
    assert jobs == [("detect_beats", {"path": path.as_posix()})]


MONTAGE_ARGS = {"moments": [{"recording": "4", "key_f": 90}, {"source": "4", "key_f": 110}],
                "music": "9", "at_f": 500}


async def test_beat_montage_preview_validates_exact_ops(mcp, bridge, montage_music):
    result = await mcp.call_tool("beat_montage", MONTAGE_ARGS | {"audio": "original"})
    assert not result.is_error
    preview = json.loads(text_of(result))
    plan, validation = preview["plan"], preview["validation"]
    assert validation["ok"] and validation["errors"] == []
    assert [warning["code"] for warning in validation["warnings"]] == ["missing_transcript", "missing_moments"]
    assert plan["cuts_f"] == [500, 560, 620]
    assert plan["ops"][-1] == {"type": "add_music", "source": "9", "at_f": 500, "in_f": 30, "out_f": 150, "gain_db": 0}
    assert all(op["audio"] and op["gain_db"] == -12 and "audio_stream" not in op for op in plan["ops"][:-1])
    assert bridge.calls == [("get_editor_state", None), ("list_sources", {"limit": 500}),
                            ("validate_operations", {"ops": plan["ops"]})]


async def test_beat_montage_game_audio_uses_track_map(mcp, bridge, montage_music, monkeypatch, tmp_path):
    with_companion(bridge, tmp_path)
    args = MONTAGE_ARGS | {"audio": "game", "clip_gain_db": -9}
    result = await mcp.call_tool("beat_montage", args)
    assert result.is_error and "role game" in text_of(result)

    monkeypatch.setattr(trackmap.RecordingStore, "get", lambda _, rec: {
        "path": bridge.responses["list_sources"]["sources"][0]["path"], "file_hash": "hash",
        "track_map": [{"index": 1, "role": "mix"}, {"index": 2, "role": "game"}]
    } if rec == "4" else None)
    plan = json.loads(text_of(await mcp.call_tool("beat_montage", args)))["plan"]
    assert all(op["audio"] and op["audio_stream"] == 2 and op["gain_db"] == -9 for op in plan["ops"][:-1])


def fake_montage_edges(bridge):
    bridge.responses["apply_operations"] = {"batch_id": "b-montage", "revision": 1873460,
                                            "created": {"0": [90], "1": [91], "2": [92]}, "warnings": []}
    bridge.responses["get_timeline"] = {"items": [
        {"id": 90, "kind": "clip", "start_f": 500, "end_f": 559},
        {"id": 91, "kind": "clip", "start_f": 561, "end_f": 617},
        {"id": 15, "kind": "clip", "start_f": 520, "end_f": 535},
    ]}


async def test_beat_montage_apply_one_batch_and_measure_cuts(mcp, bridge, montage_music):
    preview = json.loads(text_of(await mcp.call_tool("beat_montage", MONTAGE_ARGS)))
    fake_montage_edges(bridge)
    bridge.calls.clear()
    result = await mcp.call_tool("beat_montage", MONTAGE_ARGS | {"preview": False, "base_revision": preview["revision"]})
    assert not result.is_error
    applied = json.loads(text_of(result))
    assert applied["batch_id"] == "b-montage" and applied["revision"] == 1873460
    assert applied["label"] == "AI: montage theo phách (2 shot)"
    assert applied["max_cut_error_f"] == 3 and "3 frame" in applied["warnings"][-1]
    assert applied["shots"] == preview["plan"]["shots"] and "Ctrl+Z" in applied["hint"]
    assert bridge.calls == [
        ("get_editor_state", None), ("list_sources", {"limit": 500}),
        ("apply_operations", {"ops": preview["plan"]["ops"], "base_revision": preview["revision"],
                              "label": "AI: montage theo phách (2 shot)"}),
        ("get_timeline", {"start_f": 500, "end_f": 620, "tracks": ["V1"], "limit": 1000}),
    ]


async def test_beat_montage_imports_only_on_apply(mcp, bridge, montage_music):
    path, source = montage_music
    bridge.responses["list_sources"]["sources"].remove(source)
    args = MONTAGE_ARGS | {"music": "nhac"}
    preview = json.loads(text_of(await mcp.call_tool("beat_montage", args)))
    assert preview["will_import"] and preview["validation"]["unchecked_ops"] == [2]
    assert bridge.calls[-1] == ("validate_operations", {"ops": preview["plan"]["ops"][:-1]})
    assert not any(method == "import_media" for method, _ in bridge.calls)

    def import_media(_):
        state = bridge.responses["get_editor_state"]
        state["revision"] += 1
        state["undo"]["index"] += 1
        return {"batch_id": "b-import", "revision": state["revision"], "source": source}

    bridge.responses["get_editor_state"] = copy.deepcopy(EDITOR_STATE) | {"undo": {"index": 0}}
    bridge.responses["import_media"] = import_media
    fake_montage_edges(bridge)
    result = await mcp.call_tool("beat_montage", args | {"preview": False, "base_revision": preview["revision"]})
    assert not result.is_error, text_of(result)
    assert json.loads(text_of(result))["imported"]["batch_id"] == "b-import"
    assert bridge.calls[-4] == ("import_media", {"path": path.as_posix()})
    method, params = bridge.calls[-2]
    assert method == "apply_operations" and params["base_revision"] == preview["revision"] + 1
    assert params["ops"][-1]["source"] == source["id"]


async def test_beat_montage_missing_cache_does_not_edit(mcp, bridge, montage_music):
    path, _ = montage_music
    beats.cache_path(path).unlink()
    result = await mcp.call_tool("beat_montage", MONTAGE_ARGS | {"preview": False, "base_revision": EDITOR_STATE["revision"]})
    assert result.is_error and "detect_beats" in text_of(result)
    assert {method for method, _ in bridge.calls} == {"get_editor_state", "list_sources"}


@pytest.fixture
def outline_draft():
    return {"version": 1, "title": "Cảnh báo", "game": "content-warning", "segments": [
        {"id": "s1", "title": "Mở bài", "role": "hook", "style": "normal", "pov": "Nhan",
         "ranges": [{"recording": "4", "start_f": 60, "end_f": 179, "note": ""}],
         "reason": "Mở bằng tiếng la", "music": None, "status": "proposed", "user_note": "", "built": None}
    ]}


@pytest.fixture
def montage_draft(outline_draft):
    outline_draft["segments"][0]["style"] = "beat_montage"
    return outline_draft


async def test_outline_tools_round_trip(mcp, bridge, tmp_path, outline_draft):
    with_companion(bridge, tmp_path)
    bridge.responses["get_editor_state"]["profile"]["fps"] = {"num": 60000, "den": 1001}
    result = await mcp.call_tool("get_outline", {})
    assert json.loads(text_of(result)) == {"outline": None, "hint": "chưa có dàn ý: đề xuất rồi save_outline"}

    result = await mcp.call_tool("save_outline", {"outline": outline_draft})
    assert not result.is_error
    saved = json.loads(text_of(result))
    assert saved["rev"] == 1 and saved["warnings"] == []
    assert saved["summary"] == {"proposed": 1, "approved": 0, "rejected": 0, "built": 0}
    assert "chỉ dựng đoạn approved" in saved["reminder"]

    outline_draft["segments"][0].update(status="approved", user_note="Giữ khoảng này")
    outline.save(tmp_path, outline_draft, base_rev=1, by="app")
    result = await mcp.call_tool("get_outline", {})
    read = json.loads(text_of(result))
    assert read["outline"]["rev"] == 2 and read["summary"]["approved"] == 1
    row = read["outline"]["segments"][0]
    assert row["ranges"][0]["tc"] == "00:01–00:02"
    row.update(status="proposed", user_note="")
    result = await mcp.call_tool("save_outline", {"outline": read["outline"], "base_rev": 2})
    assert not result.is_error and json.loads(text_of(result))["warnings"]
    row = outline.load(tmp_path)["segments"][0]
    assert row["status"] == "approved" and row["user_note"] == "Giữ khoảng này"
    assert "tc" not in row["ranges"][0]


async def test_save_outline_fills_app_managed_fields(mcp, bridge, tmp_path, outline_draft):
    # Cổng P3: agent gửi user_note null và thiếu built ở mọi đoạn; lần nào cũng phải gửi lại.
    with_companion(bridge, tmp_path)
    segment = outline_draft["segments"][0]
    segment["user_note"] = None
    del segment["built"], segment["status"]
    result = await mcp.call_tool("save_outline", {"outline": outline_draft})
    assert not result.is_error
    row = outline.load(tmp_path)["segments"][0]
    assert (row["user_note"], row["status"], row["built"]) == ("", "proposed", None)


async def test_save_outline_reports_all_unseen_montage_ranges(mcp, bridge, tmp_path, montage_draft):
    with_companion(bridge, tmp_path)
    row = montage_draft["segments"][0]
    row["ranges"].append(row["ranges"][0] | {"start_f": 180, "end_f": 240})
    montage_draft["segments"].append(row | {"id": "s2", "ranges": [row["ranges"][0] | {"recording": "8"}]})
    result = await mcp.call_tool("save_outline", {"outline": montage_draft})
    assert result.is_error
    message = text_of(result)
    assert "Đoạn s1 (beat_montage) có khoảng chưa xem hình: bản ghi 4 00:01–00:02, 00:03–00:04" in message
    assert "Đoạn s2 (beat_montage) có khoảng chưa xem hình: bản ghi 8 00:01–00:02" in message
    assert "get_source_frames" in message
    assert outline.load(tmp_path) is None


async def test_outline_conflict_and_broken_file(mcp, bridge, tmp_path, outline_draft):
    with_companion(bridge, tmp_path)
    outline.save(tmp_path, outline_draft, base_rev=None, by="app")
    result = await mcp.call_tool("save_outline", {"outline": outline_draft})
    assert result.is_error
    message = text_of(result)
    error = json.loads(message[message.index("{"):])
    assert error["error"] == "conflict" and error["current_rev"] == 1
    assert "get_outline" in error["hint"]

    path = tmp_path / "outline.json"
    path.write_text("{", encoding="utf-8")
    for name, arguments in (("get_outline", {}), ("save_outline", {"outline": outline_draft, "base_rev": 1})):
        result = await mcp.call_tool(name, arguments)
        assert result.is_error and "JSON không hợp lệ" in text_of(result)
    assert path.read_text(encoding="utf-8") == "{"


@pytest.mark.parametrize("echo_ranges", [False, True])
async def test_outline_patch_marks_built_and_preserves_other_segments(mcp, bridge, tmp_path, montage_draft, echo_ranges):
    with_companion(bridge, tmp_path)
    row = montage_draft["segments"][0]
    row.update(status="approved", user_note="Giữ khoảng này")
    for status in ("approved", "rejected", "proposed"):
        montage_draft["segments"].append(row | {"id": status, "status": status, "reason": f"Lý do đoạn {status}",
                                               "ranges": [row["ranges"][0] | {"note": "Tiếng la ngoài khung"}],
                                               "user_note": f"Ghi chú đoạn {status}"})
    before = outline.save(tmp_path, montage_draft, base_rev=None, by="app")
    built = {"label": "AI: mở đầu", "batch_id": "batch-1"}
    patch = {"id": "s1", "status": "built", "built": built}
    if echo_ranges:
        read = json.loads(text_of(await mcp.call_tool("get_outline", {})))["outline"]
        patch["ranges"] = read["segments"][0]["ranges"]
        assert "tc" in patch["ranges"][0]
    result = await mcp.call_tool("save_outline", {"base_rev": 1, "patch": [patch]})
    assert not result.is_error and json.loads(text_of(result))["warnings"] == []
    after = outline.load(tmp_path)
    assert after["rev"] == 2
    assert after["segments"][0] == row | {"status": "built", "built": built}
    assert json.dumps(after["segments"][1:], ensure_ascii=False) == json.dumps(before["segments"][1:], ensure_ascii=False)


async def test_outline_patch_echoed_ranges_and_content_change(mcp, bridge, tmp_path, outline_draft):
    with_companion(bridge, tmp_path)
    outline_draft["segments"][0]["status"] = "approved"
    outline.save(tmp_path, outline_draft, base_rev=None, by="app")
    read = json.loads(text_of(await mcp.call_tool("get_outline", {})))["outline"]
    row = read["segments"][0]
    args = {"base_rev": read["rev"], "patch": [{"id": row["id"], "ranges": row["ranges"]}]}
    result = await mcp.call_tool("save_outline", args)
    assert not result.is_error and json.loads(text_of(result))["warnings"] == []
    assert outline.load(tmp_path)["segments"] == outline_draft["segments"]

    row["ranges"][0]["end_f"] += 10
    result = await mcp.call_tool("save_outline", args | {"base_rev": 2})
    assert not result.is_error
    assert any("duyệt lại" in warning for warning in json.loads(text_of(result))["warnings"])
    [saved] = outline.load(tmp_path)["segments"]
    assert saved["status"] == "proposed" and saved["ranges"][0]["end_f"] == 189
    assert "tc" not in saved["ranges"][0]


async def test_outline_patch_rejects_invalid_arguments(mcp, bridge, tmp_path, outline_draft):
    with_companion(bridge, tmp_path)
    before = outline.save(tmp_path, outline_draft, base_rev=None, by="app")
    for args, message in (({}, "đúng một"), ({"outline": outline_draft, "patch": []}, "đúng một"),
                          ({"patch": [{"id": "khong-co"}]}, "khong-co"),
                          ({"patch": [{"id": "s1", "user_note": "Ghi đè"}]}, "user_note")):
        result = await mcp.call_tool("save_outline", args | {"base_rev": 1})
        assert result.is_error and message in text_of(result)
    assert outline.load(tmp_path) == before


async def test_outline_requires_saved_project(mcp, bridge, outline_draft):
    state = copy.deepcopy(EDITOR_STATE)
    state["project"]["companion_dir"] = None
    bridge.responses["get_editor_state"] = state
    for name, arguments in (("get_outline", {}), ("save_outline", {"outline": outline_draft})):
        result = await mcp.call_tool(name, arguments)
        assert result.is_error and "Lưu project trước" in text_of(result)


@pytest.fixture(scope="module")
def obs_mkv(tmp_path_factory) -> Path:
    return make_obs_mkv(tmp_path_factory.mktemp("rec") / "Ông Sang câu con cá.mkv", seconds=3)


async def test_list_recordings_adds_known_track_map(mcp, bridge, tmp_path, obs_mkv):
    companion = tmp_path / "Bắt Nạt Hải Sản.contextcut"
    with_companion(bridge, companion, obs_mkv)
    out = json.loads(text_of(await mcp.call_tool("list_recordings", {})))
    assert out["recordings"][0]["track_map"] is None  # chưa probe: không tự chạy ffprobe khi liệt kê
    trackmap.RecordingStore(companion).ensure("4", obs_mkv)
    out = json.loads(text_of(await mcp.call_tool("list_recordings", {})))
    assert [e["role"] for e in out["recordings"][0]["track_map"]] == ["mix", "mic", "discord", "game", "desktop"]


async def test_set_track_map_tool(mcp, bridge, tmp_path, obs_mkv):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    result = await mcp.call_tool("set_track_map", {"recording": "4", "tracks": [
        {"index": 1, "role": "mix"}, {"index": 2, "role": "mic"}, {"index": 3, "role": "discord", "speaker": "Sang"}]})
    assert not result.is_error, text_of(result)
    out = json.loads(text_of(result))
    assert [(e["role"], e["speaker"]) for e in out["track_map"]] == [("mix", None), ("mic", "Nhan"), ("discord", "Sang")]
    assert trackmap.RecordingStore(companion).get("4")["track_map"] == out["track_map"]
    bad = await mcp.call_tool("set_track_map", {"recording": "4", "tracks": [{"index": 9, "role": "mic"}]})
    assert bad.is_error and "index 9" in text_of(bad)
    missing = await mcp.call_tool("set_track_map", {"recording": "77", "tracks": [{"index": 1, "role": "mix"}]})
    assert missing.is_error and "77" in text_of(missing)


async def test_set_track_map_unsaved_project(mcp, bridge):
    state = copy.deepcopy(EDITOR_STATE)
    state["project"].update(path=None, companion_dir=None)
    bridge.responses["get_editor_state"] = state
    result = await mcp.call_tool("set_track_map", {"recording": "4", "tracks": [{"index": 1, "role": "mix"}]})
    assert result.is_error and "Lưu project trước" in text_of(result)


async def test_get_job_and_cancel_job_tools(mcp, tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path / "data"))
    from contextcut_ai import jobs
    job = jobs.submit("sleep", {"seconds": 30})
    out = json.loads(text_of(await mcp.call_tool("get_job", {"job_id": job["id"]})))
    assert out["id"] == job["id"] and out["status"] in {"queued", "running"}
    listing = json.loads(text_of(await mcp.call_tool("get_job", {})))
    assert [j["id"] for j in listing["jobs"]] == [job["id"]]
    out = json.loads(text_of(await mcp.call_tool("cancel_job", {"job_id": job["id"]})))
    assert out["status"] in {"queued", "running", "cancelled"}
    missing = await mcp.call_tool("get_job", {"job_id": "khong-co"})
    assert missing.is_error and "khong-co" in text_of(missing)


@pytest.fixture
def submitted(monkeypatch):
    """jobs.submit giả: ghi lại tham số thay vì chạy worker ASR thật."""
    from contextcut_ai import jobs
    calls = []

    def fake_submit(kind, params):
        calls.append((kind, params))
        return {"id": "transcribe-1", "kind": kind, "status": "queued", "stage": "đang khởi động worker"}

    monkeypatch.setattr(jobs, "submit", fake_submit)
    monkeypatch.setattr(jobs, "recent", lambda limit=10: [])
    return calls


async def test_transcribe_unsaved_project(mcp, bridge, submitted):
    state = copy.deepcopy(EDITOR_STATE)
    state["project"].update(path=None, companion_dir=None)
    bridge.responses["get_editor_state"] = state
    result = await mcp.call_tool("transcribe", {"recording": "4"})
    assert result.is_error and "Lưu project trước" in text_of(result) and submitted == []


async def test_transcribe_submits_voice_tracks(mcp, bridge, tmp_path, obs_mkv, submitted):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    out = json.loads(text_of(await mcp.call_tool("transcribe", {"recording": "4", "prompt": "Minecraft, creeper"})))
    assert out["job_id"] == "transcribe-1" and out["status"] == "queued"
    [(kind, params)] = submitted
    assert kind == "transcribe"
    assert [(t["index"], t["speaker"]) for t in params["tracks"]] == [(2, "Nhan"), (3, "bạn bè")]
    assert params["recording"]["id"] == "4" and params["recording"]["path"] == obs_mkv.as_posix()
    assert params["companion"] == companion.as_posix() and params["language"] == "vi"
    assert params["model"] == asr.default_model() and params["prompt"] == "Minecraft, creeper"
    one = await mcp.call_tool("transcribe", {"recording": "4", "tracks": [3]})
    assert [t["index"] for t in submitted[-1][1]["tracks"]] == [3], text_of(one)
    bad = await mcp.call_tool("transcribe", {"recording": "4", "tracks": [9]})
    assert bad.is_error and "9" in text_of(bad)


async def test_transcribe_cached(mcp, bridge, tmp_path, obs_mkv, submitted):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    rec = trackmap.RecordingStore(companion).ensure("4", obs_mkv)
    folder = companion / "analysis" / rec["file_hash"]
    folder.mkdir(parents=True)
    model = asr.default_model()
    (folder / "transcript.json").write_text(json.dumps({
        "schema": "contextcut-transcript/1", "language": "vi", "model": model,
        "tracks": [{"index": 2, "model": model, "language": "vi"}, {"index": 3, "model": model, "language": "vi"}],
        "segments": [{"track": 2, "speaker": "Nhan", "start": 1.0, "end": 2.0, "text": "ủa", "words": []}]}),
        encoding="utf-8")
    out = json.loads(text_of(await mcp.call_tool("transcribe", {"recording": "4"})))
    assert out["cached"] is True and out["segments"] == 1 and submitted == []
    await mcp.call_tool("transcribe", {"recording": "4", "force": True})
    assert len(submitted) == 1


async def test_transcribe_missing_model_asks_first(mcp, bridge, tmp_path, obs_mkv, submitted, monkeypatch):
    pytest.importorskip("huggingface_hub")
    monkeypatch.setenv("CONTEXTCUT_MODELS", str(tmp_path / "trống"))
    with_companion(bridge, tmp_path / "P.contextcut", obs_mkv)
    result = await mcp.call_tool("transcribe", {"recording": "4", "model": "phowhisper-large"})
    assert result.is_error and "3,1 GB" in text_of(result) and "hỏi" in text_of(result).lower()
    assert submitted == []


def write_transcript(companion: Path, obs_mkv: Path) -> None:
    rec = trackmap.RecordingStore(companion).ensure("4", obs_mkv)
    folder = companion / "analysis" / rec["file_hash"]
    folder.mkdir(parents=True, exist_ok=True)
    w = lambda t, a, b, p=0.9: {"w": t, "start": a, "end": b, "p": p}  # noqa: E731
    (folder / "transcript.json").write_text(json.dumps({
        "schema": "contextcut-transcript/1", "language": "vi", "model": "large-v3",
        "tracks": [{"index": 2, "model": "large-v3", "language": "vi"}, {"index": 3, "model": "large-v3", "language": "vi"}],
        "segments": [
            {"track": 2, "speaker": "Nhan", "start": 2.5, "end": 3.0, "text": "Ủa alo?", "flags": [],
             "words": [w("Ủa", 2.5, 2.7), w("alo?", 2.7, 3.0, 0.3)]},
            {"track": 3, "speaker": "bạn bè", "start": 4.0, "end": 4.5, "text": "Nghe nè.", "flags": [],
             "words": [w("Nghe", 4.0, 4.2), w("nè.", 4.2, 4.5)]},
            {"track": 2, "speaker": "Nhan", "start": 8.0, "end": 8.5, "text": "Ngoài clip", "flags": [],
             "words": [w("Ngoài", 8.0, 8.2), w("clip", 8.2, 8.5)]}]}, ensure_ascii=False), encoding="utf-8")


async def test_get_transcript_tool(mcp, bridge, tmp_path, obs_mkv):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    missing = await mcp.call_tool("get_transcript", {})
    assert missing.is_error and "transcribe" in text_of(missing)
    write_transcript(companion, obs_mkv)
    out = json.loads(text_of(await mcp.call_tool("get_transcript", {})))
    # clip 42/43: timeline 0–300 ← nguồn 120–420 (60 fps); 2,5 s = frame nguồn 150 → timeline 30
    assert [(s["speaker"], s["start_f"], s["end_f"], s["text"]) for s in out["segments"]] == [
        ("Nhan", 30, 60, "Ủa alo?"), ("bạn bè", 120, 150, "Nghe nè.")]
    assert out["segments"][0]["tc"] == "00:00.30" and out["segments"][0]["low_conf"] == ["alo?"]
    assert "words" not in out["segments"][0] and out["next_cursor"] is None and out["on"] == "timeline"
    src = json.loads(text_of(await mcp.call_tool("get_transcript", {"on": "source", "words": True})))
    assert [s["start_f"] for s in src["segments"]] == [150, 240, 480]
    assert src["segments"][0]["words"][1] == {"w": "alo?", "start_f": 162, "end_f": 180, "p": 0.3}
    disc = json.loads(text_of(await mcp.call_tool("get_transcript", {"track": "discord"})))
    assert [s["text"] for s in disc["segments"]] == ["Nghe nè."]
    nhan = json.loads(text_of(await mcp.call_tool("get_transcript", {"track": "Nhan", "on": "source"})))
    assert len(nhan["segments"]) == 2
    ranged = json.loads(text_of(await mcp.call_tool("get_transcript", {"start_f": 100, "end_f": 200})))
    assert [s["text"] for s in ranged["segments"]] == ["Nghe nè."]
    page1 = json.loads(text_of(await mcp.call_tool("get_transcript", {"limit": 1})))
    assert len(page1["segments"]) == 1 and page1["next_cursor"]
    page2 = json.loads(text_of(await mcp.call_tool("get_transcript", {"limit": 1, "cursor": page1["next_cursor"]})))
    assert page2["segments"][0]["text"] == "Nghe nè." and page2["next_cursor"] is None


@pytest.fixture
def moment_recording(bridge, tmp_path, obs_mkv, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_PRESETS_DIR", str(tmp_path / "presets"))
    comp = tmp_path / "P.contextcut"
    with_companion(bridge, comp, obs_mkv)
    return comp, obs_mkv


async def test_analyze_moments_stores_game_and_submits(mcp, moment_recording, submitted, monkeypatch):
    from contextcut_ai import mcp_server

    monkeypatch.setattr(mcp_server.importlib.util, "find_spec", lambda module: object())
    comp, path = moment_recording
    store = trackmap.RecordingStore(comp)
    info = store.ensure("4", path)
    data = json.loads(store.file.read_text(encoding="utf-8"))
    del data["recordings"]["4"]["game"]
    store.file.write_text(json.dumps(data), encoding="utf-8")
    assert store.get("4")["game"] is None
    result = await mcp.call_tool("analyze_moments", {"recording": "4", "game": "CW", "force": True})
    assert not result.is_error, text_of(result)
    assert json.loads(text_of(result))["job_id"] == "transcribe-1"
    assert submitted == [("analyze_moments", {
        "path": info["path"], "hash": info["file_hash"], "companion": comp.as_posix(),
        "track_map": info["track_map"], "game": "content-warning", "allow_download": False, "force": True,
    })]
    assert store.get("4")["game"] == "content-warning"
    await mcp.call_tool("analyze_moments", {"recording": "4", "allow_download": True})
    assert submitted[-1][1]["game"] == "content-warning" and submitted[-1][1]["allow_download"] is True
    store.set_game("4", None)
    await mcp.call_tool("analyze_moments", {"recording": "4"})
    assert submitted[-1][1]["game"] is None


async def test_analyze_moments_unknown_game_and_missing_extra(mcp, moment_recording, submitted, monkeypatch):
    from contextcut_ai import mcp_server

    monkeypatch.setattr(mcp_server.importlib.util, "find_spec", lambda module: None)
    wrong = await mcp.call_tool("analyze_moments", {"recording": "4", "game": "lạ"})
    assert wrong.is_error and "content-warning (Content Warning)" in text_of(wrong)
    assert "too-deep-too-quit (Too Deep Too Quit (demo))" in text_of(wrong)
    missing = await mcp.call_tool("analyze_moments", {"recording": "4"})
    assert missing.is_error and "--extra moments" in text_of(missing) and "ImportError" not in text_of(missing)
    assert submitted == []


@pytest.fixture
def moment_data(moment_recording):
    comp, path = moment_recording
    write_transcript(comp, path)
    info = trackmap.RecordingStore(comp).get("4")
    moments.save(moments.cache_path(comp, info["file_hash"]), {
        "version": 1, "recording": {"path": info["path"], "hash": info["file_hash"], "duration_s": 10},
        "game": "content-warning",
        "stages": {stage: {"params_hash": "x", "done": True} for stage in ("audio", "templates", "video")},
        "skipped": [{"detector": "audio_template", "reason": "Thiếu track game."}],
        "events": [
            make_event("reaction", 1.5, 2.7, 1.7, 0.7, "mic") | {"stage": "audio"},
            make_event("death", 4.75, 6, 5, 0.9, label="Bị hạ", event="death") | {"stage": "video"},
            make_event("death", 7.5, 8, score=0.95) | {"stage": "video"},
            make_event("death", 5, 6, score=0.2) | {"stage": "video"},
        ],
    })
    return comp, info["file_hash"]


@pytest.fixture
def cut_op(bridge, moment_recording, moment_data):
    _, path = moment_recording
    bridge.responses["list_sources"]["sources"][0]["path"] = path.as_posix()
    return {"type": "insert_clip", "source": "4", "in_f": 155, "out_f": 270, "track": "V1", "at_f": 300}


async def test_validate_operations_merges_cut_and_app_issues(mcp, bridge, cut_op):
    app_error = {"op_index": 0, "field": "track", "message": "Track đang khoá."}
    app_warning = {"op_index": 0, "message": "Kiểm trên timeline hiện tại."}
    bridge.responses["validate_operations"] = {"ok": False, "errors": [app_error], "warnings": [app_warning]}
    result = await mcp.call_tool("validate_operations", {"ops": [cut_op]})
    assert not result.is_error
    validation = json.loads(text_of(result))
    assert validation == {"ok": False, "errors": [app_error, {
        "op_index": 0, "field": "in_f", "code": "cut_mid_word", "message": "Cắt giữa từ «Ủa».", "suggest_f": 162,
    }], "warnings": [app_warning]}


async def test_apply_operations_blocks_invalid_cut(mcp, bridge, cut_op):
    result = await mcp.call_tool("apply_operations", {"ops": [cut_op], "base_revision": 1873402, "label": "AI: chèn"})
    assert result.is_error and "cut_mid_word" in text_of(result) and '"suggest_f":162' in text_of(result)
    assert [method for method, _ in bridge.calls] == ["get_editor_state", "list_sources"]


@pytest.mark.parametrize("tool", ["validate_operations", "apply_operations"])
async def test_allow_cut_warns_and_is_stripped_before_bridge(mcp, bridge, cut_op, tool):
    args = {"ops": [cut_op | {"allow_cut": "điểm nhấn"}]}
    if tool == "apply_operations":
        args.update(base_revision=1873402, label="AI: chèn")
    result = await mcp.call_tool(tool, args)
    assert not result.is_error
    payload = json.loads(text_of(result))
    assert payload.get("ok", True)
    [warning] = payload["warnings"]
    assert warning["code"] == "cut_mid_word" and "«điểm nhấn»" in warning["message"]
    assert bridge.calls[-1] == (tool, args | {"ops": [cut_op]})


async def test_beat_montage_checks_cuts_before_import(mcp, bridge, montage_music, moment_data, cut_op):
    comp, file_hash = moment_data
    cache = moments.cache_path(comp, file_hash)
    data = moments.load(comp, file_hash)
    data["events"].append(make_event("laugh", 0.8, 1.2, score=0.9))
    moments.save(cache, data)
    bridge.responses["list_sources"]["sources"].pop()  # Nhạc thư viện chưa nhập vào bin.
    args = MONTAGE_ARGS | {"music": "nhac", "audio": "original"}  # clip có tiếng mới kiểm cắt giữa tràng la
    result = await mcp.call_tool("beat_montage", args)
    assert not result.is_error
    preview = json.loads(text_of(result))
    assert preview["will_import"] and not preview["validation"]["ok"]
    assert [error["code"] for error in preview["validation"]["errors"]] == ["cut_mid_reaction"]
    bridge.calls.clear()
    result = await mcp.call_tool("beat_montage", args | {"preview": False, "base_revision": preview["revision"]})
    assert result.is_error and "cut_mid_reaction" in text_of(result)
    assert [method for method, _ in bridge.calls] == ["get_editor_state", "list_sources"]


async def test_find_moments_filters_paging_and_speech(mcp, moment_data):
    filters = {"recording": "4", "kinds": ["death"], "start_f": 270, "end_f": 450, "min_score": 0.5}
    result = json.loads(text_of(await mcp.call_tool("find_moments", filters)))
    assert result["total"] == 1
    assert result["items"] == [
        {"kind": "death", "f": 300, "start_f": 285, "end_f": 360, "tc": "00:05.00", "score": 0.9,
         "role": None, "label": "Bị hạ", "event": "death", "said": "Ủa alo? Nghe nè. Ngoài clip"}
    ]
    assert [entry["detector"] for entry in result["incomplete"]] == ["audio_template", "tags"]
    assert "get_source_frames" in result["hint"]
    page1 = json.loads(text_of(await mcp.call_tool("find_moments", {"limit": 1})))
    assert page1["total"] == 3 and page1["items"][0]["f"] == 450 and page1["items"][0]["recording"] == "4"
    page2 = json.loads(text_of(await mcp.call_tool("find_moments", {"limit": 2, "cursor": page1["next_cursor"]})))
    assert [item["f"] for item in page2["items"]] == [300, 102] and page2["next_cursor"] is None


async def test_find_moments_timeline_clips_ranges_and_speech(mcp, moment_data):
    saved = await mcp.call_tool("set_recording_day", {"recording": "4", "day_start": 2,
                                                     "changes": [{"start_f": 300, "day": 3}]})
    assert not saved.is_error
    result = json.loads(text_of(await mcp.call_tool("find_moments", {"recording": "4", "on": "timeline"})))
    assert result["total"] == 2
    death, reaction = result["items"]
    assert (death["day"], reaction["day"]) == (3, 2)
    assert (death["f"], death["start_f"], death["end_f"], death["said"]) == (180, 165, 240, "Ủa alo? Nghe nè.")
    assert (reaction["f"], reaction["start_f"], reaction["end_f"]) == (0, 0, 42)
    ranged = json.loads(text_of(await mcp.call_tool("find_moments", {"on": "timeline", "start_f": 42, "end_f": 166})))
    assert [item["kind"] for item in ranged["items"]] == ["death"]
    stale = await mcp.call_tool("find_moments", {"on": "timeline", "cursor": "source:1"})
    assert stale.is_error and "bỏ cursor" in text_of(stale)


async def test_find_moments_unanalyzed(mcp, moment_recording):
    result = await mcp.call_tool("find_moments", {"recording": "4"})
    assert result.is_error and "analyze_moments" in text_of(result)


def applied_ops(bridge) -> list[dict]:
    [(_, params)] = [c for c in bridge.calls if c[0] == "apply_operations"]
    return params


async def test_add_subtitles_preview_and_apply(mcp, bridge, tmp_path, obs_mkv):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    write_transcript(companion, obs_mkv)
    preview = json.loads(text_of(await mcp.call_tool("add_subtitles", {"preview": True})))
    # 60 fps: câu 30 frame (0,5 s) kéo tới 0,6 s = 36 frame
    assert [(l["start_f"], l["end_f"], l["text"], l["speaker"]) for l in preview["lines"]] == [
        (30, 66, "Ủa alo?", "Nhan"), (120, 156, "Nghe nè.", "bạn bè")]
    assert preview["lines"][0]["tc"] == "00:00.30"
    assert preview["review"][0]["index"] == 0 and preview["review"][0]["reasons"] == ["low_conf"]
    assert preview["review"][0]["words"][0]["w"] == "alo?"
    assert not [c for c in bridge.calls if c[0] == "apply_operations"]
    out = json.loads(text_of(await mcp.call_tool("add_subtitles", {})))
    assert out["batch_id"] == "b-1" and out["lines"] == 2
    params = applied_ops(bridge)
    assert params["base_revision"] == 1873402 and params["label"].startswith("AI: phụ đề")
    clear, add = params["ops"]
    assert clear == {"type": "clear_subtitles", "start_f": 0, "end_f": 216000, "reason": "thay phụ đề cũ trong khoảng"}
    assert add["type"] == "add_subtitles"
    assert add["items"] == [{"start_f": 30, "end_f": 66, "text": "Ủa alo?", "speaker": "Nhan"},
                            {"start_f": 120, "end_f": 156, "text": "Nghe nè.", "speaker": "bạn bè"}]


async def test_subtitle_corrections_validate_against_preview_and_keep_timing(mcp, bridge, tmp_path, obs_mkv):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    write_transcript(companion, obs_mkv)
    edit = {"start_f": 30, "end_f": 66, "before": "Ủa alo?", "after": "Ủa a lô?"}
    for bad in ([edit, edit], [edit | {"end_f": 65}], [edit | {"before": "Sai"}],
                [edit | {"after": " "}], [edit | {"after": "a\nb"}], [edit | {"after": "X" * 43}]):
        result = await mcp.call_tool("add_subtitles", {"corrections": bad})
        assert result.is_error
    params = {"corrections": [edit]}
    preview = json.loads(text_of(await mcp.call_tool("add_subtitles", params | {"preview": True})))
    assert preview["lines"][0]["text"] == edit["after"]
    assert "_words" not in preview["lines"][0]
    assert preview["review"][0]["words"][0]["w"] == "alo?"
    assert not [c for c in bridge.calls if c[0] == "apply_operations"]
    result = await mcp.call_tool("add_subtitles", params)
    assert not result.is_error
    assert applied_ops(bridge)["ops"][1]["items"][0] == {
        "start_f": 30, "end_f": 66, "text": "Ủa a lô?", "speaker": "Nhan"}
    original = json.loads(text_of(await mcp.call_tool("add_subtitles", {"preview": True})))
    assert original["lines"][0]["text"] == edit["before"]


async def test_add_subtitles_range_speakers_and_append(mcp, bridge, tmp_path, obs_mkv):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    write_transcript(companion, obs_mkv)
    await mcp.call_tool("add_subtitles", {"start_f": 100, "end_f": 200, "replace": False, "label": "AI: phụ đề đoạn 2"})
    params = applied_ops(bridge)
    assert params["label"] == "AI: phụ đề đoạn 2"
    [add] = params["ops"]
    assert [i["text"] for i in add["items"]] == ["Nghe nè."]
    bridge.calls.clear()
    await mcp.call_tool("add_subtitles", {"speakers": ["discord"]})
    assert [i["text"] for i in applied_ops(bridge)["ops"][1]["items"]] == ["Nghe nè."]
    empty = await mcp.call_tool("add_subtitles", {"start_f": 1000, "end_f": 2000})
    assert empty.is_error and "Không có lời thoại" in text_of(empty)


async def test_caption_enriched_with_speaker_style_and_snapped(mcp, bridge, tmp_path, obs_mkv):
    companion = tmp_path / "P.contextcut"
    with_companion(bridge, companion, obs_mkv)
    write_transcript(companion, obs_mkv)
    op = {"type": "caption", "text": "ủa alo", "speaker": "Nhan", "start_f": 27, "end_f": 63}
    result = await mcp.call_tool("apply_operations", {"ops": [op], "base_revision": 1873402, "label": "AI: câu đắt"})
    out = json.loads(text_of(result))
    [sent] = applied_ops(bridge)["ops"]
    assert sent == {"type": "caption", "text": "ủa alo", "speaker": "Nhan", "start_f": 30, "end_f": 60,
                    "color": "#FFFFFF", "uppercase": True, "label": False}
    assert out["snapped"] == [{"op_index": 0, "start_f": [27, 30], "end_f": [63, 60]}]
    bridge.calls.clear()
    keep = {"type": "caption", "text": "x", "speaker": "Sang", "start_f": 27, "end_f": 63, "snap": False, "color": "#00FF00"}
    await mcp.call_tool("validate_operations", {"ops": [keep]})
    [(_, params)] = [c for c in bridge.calls if c[0] == "validate_operations"]
    assert params["ops"] == [{"type": "caption", "text": "x", "speaker": "Sang", "start_f": 27, "end_f": 63,
                              "color": "#00FF00", "uppercase": True, "label": False}]


async def test_caption_without_transcript_still_styled(mcp, bridge, tmp_path):
    with_companion(bridge, tmp_path / "P.contextcut")
    op = {"type": "caption", "text": "ừ", "speaker": "bạn bè", "start_f": 5, "end_f": 50}
    result = await mcp.call_tool("apply_operations", {"ops": [op], "base_revision": 1, "label": "AI: x"})
    assert not result.is_error
    [sent] = applied_ops(bridge)["ops"]
    assert sent["color"] == "#FFD400" and (sent["start_f"], sent["end_f"]) == (5, 50)


async def test_get_job_wait_returns_when_done(mcp, tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path / "data"))
    import time
    from contextcut_ai import jobs
    job = jobs.submit("sleep", {"seconds": 1.0})
    quick = json.loads(text_of(await mcp.call_tool("get_job", {"job_id": job["id"]})))
    assert quick["status"] in {"queued", "running"}
    start = time.monotonic()
    done = json.loads(text_of(await mcp.call_tool("get_job", {"job_id": job["id"], "wait_s": 30})))
    assert done["status"] == "done" and time.monotonic() - start < 25
    bad = await mcp.call_tool("get_job", {"job_id": job["id"], "wait_s": 120})
    assert bad.is_error


# --- P2b: xem hình (Task 14) ---------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def code60(tmp_path_factory) -> Path:
    """Video mã số frame 60 fps, 240 frame (p2_fixture.read_frame_code đọc lại số frame từ ảnh)."""
    return make_frame_code_video(tmp_path_factory.mktemp("code") / "Mã frame 60.mp4", fps=60, seconds=4)


def vision_project(bridge, tmp_path, rec_path: Path, fps: int = 60, saved: bool = True) -> Path:
    state = copy.deepcopy(EDITOR_STATE)
    companion = tmp_path / "Bắt Nạt Hải Sản.contextcut"
    if saved:
        state["project"]["companion_dir"] = companion.as_posix()
    else:
        state["project"].update(path=None, companion_dir=None)
    state["profile"]["fps"] = {"num": fps, "den": 1}
    bridge.responses["get_editor_state"] = state
    recs = copy.deepcopy(RECORDINGS)
    recs["recordings"][0]["path"] = rec_path.as_posix()
    bridge.responses["list_recordings"] = recs
    return companion


def split_content(result) -> tuple[dict, list]:
    """Kết quả tool xem hình: một khối chữ JSON rồi các ảnh."""
    assert not result.is_error, result.content[0].text
    text, *images = result.content
    return json.loads(text.text), images


@pytest.mark.parametrize("on, outside, inside", [("source", 179, 60), ("timeline", 59, 10)])
async def test_save_montage_requires_source_frame_inside_range(mcp, bridge, tmp_path, code60, montage_draft,
                                                               on, outside, inside):
    companion = vision_project(bridge, tmp_path, code60)
    args = {"outline": montage_draft}
    frames = {"recording": "4", "on": on}
    _, images = split_content(await mcp.call_tool("get_source_frames", frames | {"frames": [outside]}))
    assert len(images) == 1
    result = await mcp.call_tool("save_outline", args)
    assert result.is_error and outline.load(companion) is None

    _, images = split_content(await mcp.call_tool("get_source_frames", frames | {"frames": [inside]}))
    assert len(images) == 1
    result = await mcp.call_tool("save_outline", args)
    assert not result.is_error
    assert outline.load(companion)["segments"] == montage_draft["segments"]


async def test_save_montage_does_not_count_contact_sheet(mcp, bridge, tmp_path, code60, montage_draft):
    companion = vision_project(bridge, tmp_path, code60)
    out, images = split_content(await mcp.call_tool("get_contact_sheet", {"recording": "4", "start_f": 60, "end_f": 179}))
    assert images and all(60 <= cell["src_f"] < 179 and "error" not in cell for cell in out["cells"])
    result = await mcp.call_tool("save_outline", {"outline": montage_draft})
    assert result.is_error and outline.load(companion) is None


async def test_patch_montage_requires_viewing_added_range(mcp, bridge, tmp_path, code60, montage_draft):
    companion = vision_project(bridge, tmp_path, code60)
    row = montage_draft["segments"][0]
    row["status"] = "approved"
    before = outline.save(companion, montage_draft, base_rev=None, by="app")
    span = row["ranges"][0]
    ranges = [span | {"note": "Sửa ghi chú"}, span | {"start_f": 180, "end_f": 240}]
    args = {"base_rev": before["rev"], "patch": [{"id": row["id"], "ranges": ranges}]}
    result = await mcp.call_tool("save_outline", args)
    assert result.is_error and "00:03–00:04" in text_of(result)
    assert "00:01–00:02" not in text_of(result)
    assert outline.load(companion) == before

    _, images = split_content(await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [180]}))
    assert len(images) == 1
    result = await mcp.call_tool("save_outline", args)
    assert not result.is_error
    assert outline.load(companion)["segments"][0]["ranges"] == ranges


def image_frame_code(image, tmp_path: Path) -> int:
    assert image.type == "image" and image.mime_type == "image/jpeg"
    path = tmp_path / f"img-{len(list(tmp_path.glob('img-*')))}.jpg"
    path.write_bytes(base64.b64decode(image.data))
    return read_frame_code(path)


async def test_source_frames_returns_images_and_paths(mcp, bridge, tmp_path, code60):
    companion = vision_project(bridge, tmp_path, code60)
    out, images = split_content(await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [200, 3, 61]}))
    assert out["on"] == "source" and out["source_fps"] == "60"
    assert [(f["f"], f["src_f"]) for f in out["frames"]] == [(200, 200), (3, 3), (61, 61)]
    assert [image_frame_code(img, tmp_path) for img in images] == [200, 3, 61]
    for f in out["frames"]:
        path = Path(f["path"])
        assert path.exists() and companion in path.parents and path.parent.name == "frames"
    assert out["frames"][1]["tc"] == "00:00.03"


async def test_source_frames_project_fps_differs(mcp, bridge, tmp_path, code60):
    vision_project(bridge, tmp_path, code60, fps=25)
    out, images = split_content(await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [2, 50],
                                                                           "width": 256}))
    assert [image_frame_code(img, tmp_path) for img in images] == [5, 120]  # floor(f·60/25 + 0.5), như melt


async def test_source_frames_timeline_mapping(mcp, bridge, tmp_path, code60):
    vision_project(bridge, tmp_path, code60)  # clip 42: timeline 0…300 = nguồn 120…420
    out, images = split_content(await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [10, 100],
                                                                           "on": "timeline"}))
    assert [(f["f"], f["src_f"]) for f in out["frames"]] == [(10, 130), (100, 220)]
    assert [image_frame_code(img, tmp_path) for img in images] == [130, 220]


async def test_source_frames_off_timeline_error_per_frame(mcp, bridge, tmp_path, code60):
    vision_project(bridge, tmp_path, code60)
    out, images = split_content(await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [10, 400, 5000],
                                                                           "on": "timeline"}))
    assert len(images) == 1 and image_frame_code(images[0], tmp_path) == 130
    assert "không có trên timeline" in out["frames"][1]["error"]
    out, images = split_content(await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [5000]}))
    assert images == [] and "5000" in out["frames"][0]["error"]


async def test_source_frames_limits(mcp, bridge, tmp_path, code60):
    vision_project(bridge, tmp_path, code60)
    bridge.calls.clear()
    too_many = await mcp.call_tool("get_source_frames", {"recording": "4", "frames": list(range(13))})
    assert too_many.is_error and bridge.calls == []
    too_wide = await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [1], "width": 4000})
    assert too_wide.is_error


async def test_source_frames_rejects_loading_or_audio_only(mcp, bridge, tmp_path, code60):
    vision_project(bridge, tmp_path, code60)
    bridge.responses["list_recordings"]["recordings"][0]["ready"] = False
    loading = await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [1]})
    assert loading.is_error and "đang nạp" in loading.content[0].text
    audio = tmp_path / "chỉ tiếng.wav"
    subprocess.run([paths.find_tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=d=1", str(audio)], check=True)
    vision_project(bridge, tmp_path, audio)
    no_video = await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [1]})
    assert no_video.is_error and "không có hình" in no_video.content[0].text


async def test_contact_sheet_tool(mcp, bridge, tmp_path, code60):
    vision_project(bridge, tmp_path, code60)
    out, images = split_content(await mcp.call_tool("get_contact_sheet", {"recording": "4", "start_f": 0, "end_f": 240}))
    assert len(images) == 1 and out["size"] == [1024, 432]
    assert [(c["cell"], c["row"], c["col"]) for c in out["cells"][:5]] == [(1, 1, 1), (2, 1, 2), (3, 1, 3), (4, 1, 4),
                                                                           (5, 2, 1)]
    sheet = tmp_path / "sheet.jpg"
    sheet.write_bytes(base64.b64decode(images[0].data))
    assert read_frame_code(sheet, crop=(512, 144, 256, 144)) == out["cells"][6]["src_f"]
    assert Path(out["path"]).exists()
    small = await mcp.call_tool("get_contact_sheet", {"recording": "4", "start_f": 0, "end_f": 240, "cols": 2, "rows": 1})
    assert split_content(small)[0]["size"] == [512, 144]


async def test_vision_unsaved_project_uses_data_dir(mcp, bridge, tmp_path, code60, monkeypatch):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path / "data"))
    vision_project(bridge, tmp_path, code60, saved=False)
    out, images = split_content(await mcp.call_tool("get_source_frames", {"recording": "4", "frames": [7]}))
    assert len(images) == 1
    assert (tmp_path / "data" / "frames") in Path(out["frames"][0]["path"]).parents
    assert not (tmp_path / "Bắt Nạt Hải Sản.contextcut").exists()


# --- P2b: render_frames, get_viewer_frame (Task 16) ----------------------------------------------------------------

@pytest.fixture(scope="module")
def render_scene(tmp_path_factory, code60) -> Path:
    from test_render import melt_scene
    try:
        paths.find_tool("melt")
    except paths.ToolMissing:
        pytest.skip("cần melt")
    return melt_scene(code60, tmp_path_factory.mktemp("scene") / "scene.mlt")


def scene_project(bridge, tmp_path, scene: Path, monkeypatch) -> Path:
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path / "data"))
    companion = tmp_path / "Bắt Nạt Hải Sản.contextcut"
    with_companion(bridge, companion)
    bridge.responses["get_scene"] = {"revision": 1873402, "xml": scene.read_text(encoding="utf-8"), "root": None,
                                     "profile": {"fps": {"num": 25, "den": 1}, "width": 1280, "height": 720},
                                     "duration_f": 100, "proxies": False}
    return companion


async def test_render_frames_tool_cache_and_job(mcp, bridge, tmp_path, monkeypatch, render_scene):
    from contextcut_ai import jobs
    companion = scene_project(bridge, tmp_path, render_scene, monkeypatch)
    out, images = split_content(await mcp.call_tool("render_frames", {"frames": [40, 3], "width": 320}))
    assert [f["f"] for f in out["frames"]] == [40, 3] and out["frames"][1]["tc"] == "00:00.03"
    assert [image_frame_code(img, tmp_path) for img in images] == [96, 7]
    assert out["job_id"] and not out["cached"]
    for f in out["frames"]:
        assert (companion / "render") in Path(f["path"]).parents
    again, images = split_content(await mcp.call_tool("render_frames", {"frames": [3], "width": 320}))
    assert again["cached"] and again["job_id"] is None and len(images) == 1
    assert len(jobs.recent()) == 1
    shown = await mcp.call_tool("get_job", {"job_id": out["job_id"]})
    view, job_images = split_content(shown)
    assert view["status"] == "done" and [image_frame_code(i, tmp_path) for i in job_images] == [7, 96]
    beyond = await mcp.call_tool("render_frames", {"frames": [100]})
    assert beyond.is_error and "100" in beyond.content[0].text


async def test_viewer_frame_tool(mcp, bridge, tmp_path, code60):
    companion = vision_project(bridge, tmp_path, code60)
    frame = vision.extract_frames(code60, [77], Fraction(60), 320, tmp_path / "x")[77]
    bridge.responses["get_viewer_frame"] = {"monitor": "project", "position_f": 4321, "playing": False, "clip": None,
                                            "width": 320, "height": 180, "format": "jpeg",
                                            "data": base64.b64encode(frame.read_bytes()).decode()}
    out, images = split_content(await mcp.call_tool("get_viewer_frame", {"at_f": 4321, "width": 320}))
    assert out["position_f"] == 4321 and out["tc"] == "01:12.01" and out["monitor"] == "project"
    assert [image_frame_code(img, tmp_path) for img in images] == [77]
    assert (companion / "viewer") in Path(out["path"]).parents
    assert bridge.calls[-1] == ("get_viewer_frame", {"monitor": "active", "at_f": 4321, "width": 320})


# --- P2c: export, open_project (Task 23) ---------------------------------------------------------------------------

@pytest.fixture
def export_jobs(monkeypatch):
    """jobs.submit/get giả cho tool export: job đã qua bước xác nhận, đang xuất."""
    from contextcut_ai import jobs
    calls = []

    def fake_submit(kind, params):
        calls.append((kind, params))
        return {"id": "export-1", "kind": kind, "status": "running", "stage": "xuất bằng NVENC: 10/600 frame"}

    monkeypatch.setattr(jobs, "submit", fake_submit)
    monkeypatch.setattr(jobs, "recent", lambda limit=10: [])
    return calls


async def test_export_rejects_bad_outputs(mcp, bridge, tmp_path, export_jobs):
    rel = await mcp.call_tool("export", {"output": "Tập 1.mp4"})
    assert rel.is_error and "tuyệt đối" in text_of(rel)
    mkv = await mcp.call_tool("export", {"output": str(tmp_path / "Tập 1.mkv")})
    assert mkv.is_error and ".mp4" in text_of(mkv)
    sources = copy.deepcopy(bridge.responses["list_sources"])
    sources["sources"][0]["path"] = (tmp_path / "Ghi hình.mp4").as_posix()
    bridge.responses["list_sources"] = sources
    clash = await mcp.call_tool("export", {"output": str(tmp_path / "ghi HÌNH.mp4")})
    assert clash.is_error and "file nguồn" in text_of(clash)
    (tmp_path / "cũ.mp4").write_bytes(b"x")
    exists = await mcp.call_tool("export", {"output": str(tmp_path / "cũ.mp4")})
    assert exists.is_error and "overwrite" in text_of(exists)
    outside = await mcp.call_tool("export", {"output": str(tmp_path / "a.mp4"), "start_f": 10, "end_f": 216001})
    assert outside.is_error and "216000" in text_of(outside)
    assert export_jobs == [] and "request_confirmation" not in [m for m, _ in bridge.calls]


async def test_export_preset_mismatch(mcp, bridge, tmp_path, export_jobs):
    state = copy.deepcopy(EDITOR_STATE)
    state["profile"] = {"fps": {"num": 25, "den": 1}, "width": 1280, "height": 720}
    bridge.responses["get_editor_state"] = state
    bad = await mcp.call_tool("export", {"output": str(tmp_path / "a.mp4")})
    assert bad.is_error and "preset" in text_of(bad) and "project" in text_of(bad)
    bridge.responses["request_confirmation"] = {"confirm_id": "c-9", "state": "pending", "revision": 1}
    ok = await mcp.call_tool("export", {"output": str(tmp_path / "a.mp4"), "preset": "project"})
    assert not ok.is_error, text_of(ok)


async def test_export_asks_app_then_submits_job(mcp, bridge, tmp_path, export_jobs):
    bridge.responses["request_confirmation"] = {"confirm_id": "c-7", "state": "pending", "revision": 1873402}
    out = json.loads(text_of(await mcp.call_tool("export", {"output": str(tmp_path / "Tập 1.mp4"), "start_f": 600,
                                                            "end_f": 1800, "encoder": "x264"})))
    assert out["job_id"] == "export-1" and out["status"] == "running" and out["tc"] == ["00:10.00", "00:30.00"]
    asked = [p for m, p in bridge.calls if m == "request_confirmation"]
    assert asked == [{"kind": "export", "output": (tmp_path / "Tập 1.mp4").as_posix(), "start_f": 600, "end_f": 1800,
                      "preset": "youtube-1080p60", "encoder": "x264", "overwrite": False}]
    kind, params = export_jobs[0]
    assert kind == "export" and params["confirm_id"] == "c-7" and params["profile"] == EDITOR_STATE["profile"]
    assert params["sources"] == ["D:/OBS/Ông Sang câu con cá.mkv", "D:/Nhạc/Can Can.mp3"]
    assert params["project"] == EDITOR_STATE["project"]["path"] and params["sequence"] == EDITOR_STATE["sequence"]["uuid"]
    assert "đang xuất" in out["next"]


def open_status(*states, dialog=None):
    calls = []

    def answer(params):
        calls.append(params)
        state = states[min(len(calls) - 1, len(states) - 1)]
        return {"request_id": params["request_id"], "state": state, "path": "D:/Videos/Tập 2.kdenlive",
                "dialog": dialog if state == "pending" else None,
                "message": "the current project stayed open" if state == "cancelled" else None}
    return answer, calls


async def test_open_project_waits_for_user_then_opened(mcp, bridge):
    bridge.responses["open_project"] = {"request_id": "o-1", "state": "pending", "path": "D:/Videos/Tập 2.kdenlive",
                                        "modified": True}
    save = {"title": "Warning — ContextCut", "text": "The project has been changed. Do you want to save your changes?"}
    bridge.responses["get_open_status"], calls = open_status("pending", "pending", "opened", dialog=save)
    out = json.loads(text_of(await mcp.call_tool("open_project", {"path": "D:/Videos/Tập 2.kdenlive"})))
    assert out["state"] == "opened" and out["previous_project_modified"] is True
    assert out["project"] == EDITOR_STATE["project"] and out["revision"] == EDITOR_STATE["revision"]
    assert len(calls) == 3


async def test_open_project_pending_reports_dialog_and_resumes(mcp, bridge):
    bridge.responses["open_project"] = {"request_id": "o-2", "state": "pending", "path": "D:/Videos/Tập 2.kdenlive",
                                        "modified": True}
    save = {"title": "Warning — ContextCut", "text": "Do you want to save your changes?"}
    bridge.responses["get_open_status"], _ = open_status("pending", dialog=save)
    out = json.loads(text_of(await mcp.call_tool("open_project", {"path": "D:/Videos/Tập 2.kdenlive", "wait_s": 1})))
    assert out["state"] == "pending" and out["dialog"] == save and "không chọn thay" in out["next"]
    # gọi lại khi app vẫn đang mở: chờ tiếp đúng lần mở đó
    bridge.responses["open_project"] = rpc_error(-32005, "busy", "already opening D:/Videos/Tập 2.kdenlive (request o-2)")
    bridge.responses["get_open_status"], calls = open_status("opened")
    again = json.loads(text_of(await mcp.call_tool("open_project", {"path": "D:/Videos/Tập 2.kdenlive", "wait_s": 5})))
    assert again["state"] == "opened" and calls[0]["request_id"] == "o-2"


async def test_open_project_cancelled_and_already_open(mcp, bridge):
    bridge.responses["open_project"] = {"request_id": "o-3", "state": "pending", "path": "D:/Videos/Tập 2.kdenlive",
                                        "modified": True}
    bridge.responses["get_open_status"], _ = open_status("cancelled")
    out = json.loads(text_of(await mcp.call_tool("open_project", {"path": "D:/Videos/Tập 2.kdenlive"})))
    assert out["state"] == "cancelled" and "stayed open" in out["message"] and "project" not in out
    bridge.responses["open_project"] = {"request_id": None, "state": "opened", "already_open": True,
                                        "path": "D:/Videos/Bắt Nạt Hải Sản.kdenlive", "modified": False}
    calls_before = len(bridge.calls)
    same = json.loads(text_of(await mcp.call_tool("open_project", {"path": "D:/Videos/Bắt Nạt Hải Sản.kdenlive"})))
    assert same["state"] == "opened" and same["already_open"] is True
    assert "get_open_status" not in [m for m, _ in bridge.calls[calls_before:]]


async def test_open_project_busy_dialog_message(mcp, bridge):
    bridge.responses["open_project"] = rpc_error(-32005, "busy", 'a dialog is open in ContextCut ("Project Settings")')
    out = await mcp.call_tool("open_project", {"path": "D:/Videos/Tập 2.kdenlive"})
    assert out.is_error and "Project Settings" in text_of(out) and "hộp thoại" in text_of(out)

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""P6b (docs/plans/P6.md): op visual_preset = các effect gốc của Kdenlive trên đoạn clip cắt ra đúng [start_f, end_f).

Chạy trên `p1-gate` như test_live_zoom.py, cùng video mã số frame. Freeze đọc được trực tiếp: mọi frame trong khoảng
mang số của frame đầu khoảng (tint đỏ hoặc đen trắng có thể làm hỏng mã nên chỉ đo bằng render ở freeze_bw).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from test_live_ops import (  # noqa: F401 — fixture dùng lại
    app, apply, by_id, clean, expect_error, free_from, snapshot, timeline, track_id, undo)
from test_live_vision import CLIP_LEN, code_clip, code_video, expected_code, import_ready  # noqa: F401
from test_live_zoom import clips_on, keyframes, render_codes

pytestmark = [pytest.mark.anyio, pytest.mark.live]

PRESETS = ["freeze_red", "freeze_bw", "flash", "glitch", "shake"]
SERVICES = {"freeze_red": ["freeze", "frei0r.tint0r"], "freeze_bw": ["freeze", "frei0r.tint0r"],
            "flash": ["brightness"], "glitch": ["frei0r.glitch0r"], "shake": ["qtblend"]}


def scene_filters(xml: str) -> list[dict[str, str]]:
    """Thuộc tính của các filter effect clip (bỏ filter nội bộ của Kdenlive/MLT)."""
    out = []
    for f in ET.fromstring(xml).iter("filter"):
        props = {p.get("name"): p.text or "" for p in f.findall("property")}
        if props.get("kdenlive_id") or props.get("mlt_service") in {s for v in SERVICES.values() for s in v}:
            out.append(props)
    return out


def preset_filters(xml: str) -> list[dict[str, str]]:
    services = {s for v in SERVICES.values() for s in v}
    return [f for f in scene_filters(xml) if f.get("mlt_service") in services]


async def test_list_operations_has_visual_preset(app):
    ops = {op["type"]: op for op in (await app.call("list_operations"))["ops"]}
    params = ops["visual_preset"]["params"]
    assert set(params) == {"preset", "clip_id", "start_f", "end_f", "reason"}
    assert params["preset"]["values"] == PRESETS and params["preset"]["required"]
    assert params["clip_id"]["required"] and params["start_f"]["required"] and params["end_f"]["required"]
    assert "zoom" in ops


@pytest.mark.parametrize("preset", PRESETS)
async def test_preset_roundtrip(app, code_clip, preset):
    at = code_clip
    clip = clips_on(await timeline(app), "V2", at, at + 1)[0]
    before = await snapshot(app)
    batch = await apply(app, [{"type": "visual_preset", "preset": preset, "clip_id": clip["id"], "start_f": at + 10,
                               "end_f": at + 30, "reason": "thử preset"}], f"AI: {preset}")
    tl = await timeline(app)
    pieces = clips_on(tl, "V2", at, at + CLIP_LEN)
    assert [(p["start_f"], p["end_f"], p["src_in_f"]) for p in pieces] == [(at, at + 10, 0), (at + 10, at + 30, 10),
                                                                          (at + 30, at + CLIP_LEN, 30)]
    assert batch["created"]["0"] == [pieces[1]["id"]]
    assert pieces[0]["effects"] == [] and pieces[2]["effects"] == [] and len(pieces[1]["effects"]) == len(SERVICES[preset])
    filters = preset_filters((await app.call("get_scene", {}))["xml"])
    assert [f["mlt_service"] for f in filters] == SERVICES[preset]
    if preset.startswith("freeze"):
        # frame tuyệt đối theo frame producer: in của đoạn giữa = 10
        assert filters[0]["frame"] == "10" and filters[0]["freeze_after"] == "1" and filters[0]["freeze_before"] == "0"
        assert filters[1]["Map white to"].lower() == ("10=0xff3a2eff" if preset == "freeze_red" else "10=0xffffffff")
        assert filters[1]["Map black to"]
    elif preset == "glitch":
        assert all(filters[0][str(i)].startswith("10=") for i in range(4))
    elif preset == "flash":
        levels = keyframes(filters[0]["level"])
        assert levels[0][0] == 10 and levels[0][1][0] > 1 and levels[-1] == (29, [1.0])
    elif preset == "shake":
        rects = keyframes(filters[0]["rect"])
        assert rects[0][0] == 10 and rects[-1] == (29, [0, 0, 1280, 720, 1])
        for _, (x, y, w, h, _o) in rects[:-1]:  # luôn phủ kín khung: không lộ mép
            assert x <= 0 and y <= 0 and x + w >= 1280 and y + h >= 720
    await undo(app, batch)
    assert await snapshot(app) == before


async def test_freeze_holds_first_frame(app, code_clip, tmp_path):
    at = code_clip
    clip = clips_on(await timeline(app), "V2", at, at + 1)[0]
    await apply(app, [{"type": "visual_preset", "preset": "freeze_bw", "clip_id": clip["id"], "start_f": at + 10,
                       "end_f": at + 30}])
    got = await render_codes(app, [at + 9, at + 10, at + 20, at + 29, at + 30], tmp_path)
    assert got == [expected_code(9), expected_code(10), expected_code(10), expected_code(10), expected_code(30)]


async def test_edges_and_single_frame(app, code_clip):
    at = code_clip
    clip = clips_on(await timeline(app), "V2", at, at + 1)[0]
    # Bắt đầu đúng đầu clip, một frame: chỉ cắt ở end_f
    batch = await apply(app, [{"type": "visual_preset", "preset": "flash", "clip_id": clip["id"], "start_f": at,
                               "end_f": at + 1}])
    pieces = clips_on(await timeline(app), "V2", at, at + CLIP_LEN)
    assert [(p["start_f"], p["end_f"]) for p in pieces] == [(at, at + 1), (at + 1, at + CLIP_LEN)]
    assert batch["created"]["0"] == [pieces[0]["id"]]
    [flash] = preset_filters((await app.call("get_scene", {}))["xml"])
    assert len(keyframes(flash["level"])) == 1
    # Kết thúc đúng cuối clip: chỉ cắt ở start_f
    last = pieces[1]
    batch = await apply(app, [{"type": "visual_preset", "preset": "freeze_red", "clip_id": last["id"],
                               "start_f": at + CLIP_LEN - 5, "end_f": at + CLIP_LEN}])
    pieces = clips_on(await timeline(app), "V2", at, at + CLIP_LEN)
    assert [(p["start_f"], p["end_f"]) for p in pieces][-2:] == [(at + 1, at + CLIP_LEN - 5), (at + CLIP_LEN - 5, at + CLIP_LEN)]
    freeze = [f for f in preset_filters((await app.call("get_scene", {}))["xml"]) if f["mlt_service"] == "freeze"]
    assert [f["frame"] for f in freeze] == [str(CLIP_LEN - 5)]


async def test_rejects_conflicts_and_bad_ranges(app, code_clip):
    at = code_clip
    clip = clips_on(await timeline(app), "V2", at, at + 1)[0]
    cid = clip["id"]
    err = await expect_error(apply(app, [{"type": "visual_preset", "preset": "glitch", "clip_id": cid,
                                          "start_f": at + 40, "end_f": at + CLIP_LEN + 10}]), "apply_failed")
    assert err.data["field"] == "end_f"
    err = await expect_error(apply(app, [{"type": "visual_preset", "preset": "shake", "clip_id": cid,
                                          "start_f": at + 5, "end_f": at + 7}]), "apply_failed")
    assert "3 frames" in err.data["reason"]
    await apply(app, [{"type": "zoom", "start_f": at + 10, "end_f": at + 30, "track": "V2"}])
    zoomed = clips_on(await timeline(app), "V2", at + 10, at + 11)[0]
    err = await expect_error(apply(app, [{"type": "visual_preset", "preset": "shake", "clip_id": zoomed["id"],
                                          "start_f": at + 12, "end_f": at + 20}]), "apply_failed")
    assert "Transform" in err.data["reason"]
    freeze = await apply(app, [{"type": "visual_preset", "preset": "freeze_bw", "clip_id": zoomed["id"],
                                "start_f": at + 12, "end_f": at + 20}])
    frozen = freeze["created"]["0"][0]
    err = await expect_error(apply(app, [{"type": "visual_preset", "preset": "freeze_red", "clip_id": frozen,
                                          "start_f": at + 14, "end_f": at + 16}]), "apply_failed")
    assert "freeze" in err.data["reason"]
    bad = await app.call("validate_operations", {"ops": [{"type": "visual_preset", "preset": "sparkle", "clip_id": cid,
                                                          "start_f": 0}]})
    assert {e["field"] for e in bad["errors"]} >= {"preset", "end_f"}


async def test_linked_audio_kept(app, clean, code_video):
    source = await import_ready(app, code_video)
    at = free_from(await timeline(app))
    placed = await apply(app, [{"type": "insert_clip", "source": source["id"], "in_f": 0, "out_f": CLIP_LEN, "track": "V1",
                                "at_f": at}])
    video = placed["created"]["0"][0]
    before_audio = [i for i in (await timeline(app))["items"] if i["id"] in placed["created"]["0"][1:]]
    batch = await apply(app, [{"type": "visual_preset", "preset": "freeze_red", "clip_id": video, "start_f": at + 10,
                               "end_f": at + 20}])
    tl = await timeline(app)
    audio = [i for i in tl["items"] if i["kind"] == "clip" and before_audio and i["track"] == before_audio[0]["track"]
             and i["start_f"] < at + CLIP_LEN and i["end_f"] > at]
    if before_audio:
        # tiếng bị cắt theo nhóm nhưng liên tục, nguồn liền mạch, không effect
        spans = sorted((a["start_f"], a["end_f"], a["src_in_f"]) for a in audio)
        assert spans[0][0] == at and spans[-1][1] == at + CLIP_LEN
        assert all(s[0] - at == s[2] for s in spans) and all(a["effects"] == [] for a in audio)
        assert all(spans[k][1] == spans[k + 1][0] for k in range(len(spans) - 1))
    assert batch["created"]["0"]

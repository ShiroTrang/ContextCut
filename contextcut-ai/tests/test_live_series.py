# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""P7: op day_counter và callout (title Kdenlive chuẩn). Chỉ chạy trên project `p1-gate`; mỗi test tự hoàn tác."""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET

import pytest

from contextcut_ai.errors import RpcError
from test_live_ops import (app, apply, by_id, clean, expect_error, free_from, revision, timeline,  # noqa: F401
                           track_id, undo)

pytestmark = [pytest.mark.anyio, pytest.mark.live]


def titles(scene_xml: str, attr: str) -> list[ET.Element]:
    scene = ET.fromstring(scene_xml)
    docs = (ET.fromstring(p.text) for p in scene.findall(".//property[@name='xmldata']") if p.text)
    return [t for t in docs if t.get(attr) is not None]


def item_boxes(title: ET.Element) -> list[tuple[float, float, float, float]]:
    """Khung bao (x, y, w, h) theo pixel của từng item trong title."""
    boxes = []
    for item in title.findall("item"):
        pos, content = item.find("position"), item.find("content")
        x, y = float(pos.attrib["x"]), float(pos.attrib["y"])
        kind = item.attrib["type"]
        if kind == "QGraphicsRectItem":
            _, _, w, h = map(float, content.attrib["rect"].split(","))
        elif kind == "QGraphicsTextItem":
            w, h = float(content.attrib["box-width"]), float(content.attrib["box-height"])
        elif kind == "QGraphicsSvgItem":
            svg = ET.fromstring(base64.b64decode(content.attrib["base64"]))
            w, h = float(svg.attrib["width"]), float(svg.attrib["height"])
            for poly in svg.iter("{http://www.w3.org/2000/svg}polygon"):
                points = [tuple(map(float, p.split(","))) for p in poly.attrib["points"].split()]
                assert len(set(points)) == 7  # a collapsed polygon fits the bounds but renders nothing
                for px, py in points:
                    assert 0 <= px <= w and 0 <= py <= h
        else:
            raise AssertionError(f"item lạ {kind}")
        boxes.append((x, y, w, h))
    return boxes


def assert_inside(boxes, region, eps: float = 0.01):
    rx, ry, rw, rh = region
    for x, y, w, h in boxes:
        assert x >= rx - eps and y >= ry - eps and x + w <= rx + rw + eps and y + h <= ry + rh + eps, (x, y, w, h, region)


async def test_list_operations_has_series_ops(app):
    ops = {op["type"]: op for op in (await app.call("list_operations"))["ops"]}
    day, callout = ops["day_counter"]["params"], ops["callout"]["params"]
    assert day["day"]["required"] and day["day"]["min"] == 1 and day["day"]["max"] == 999999
    assert day["style"]["values"] == ["top_left", "top_right", "bottom_left", "bottom_right"]
    assert day["style"]["default"] == "top_left"
    assert callout["kind"]["required"] and callout["kind"]["values"] == ["frame", "arrow"]
    assert callout["rect"]["min_items"] == 4 and callout["rect"]["max_items"] == 4


@pytest.mark.parametrize("style", ["top_left", "top_right", "bottom_left", "bottom_right"])
async def test_day_counter_roundtrip_stays_in_corner(app, clean, style):
    tl = await timeline(app)
    at = free_from(tl)
    index = (await app.call("get_editor_state"))["undo"]["index"]
    batch = await apply(app, [{"type": "day_counter", "day": 123456, "style": style, "start_f": at, "end_f": at + 40,
                               "track": "V2", "reason": "Ngày của series"}])
    assert (await app.call("get_editor_state"))["undo"]["index"] == index + 1
    (cid,) = batch["created"]["0"]
    after = await timeline(app)
    clip = by_id(after)[cid]
    assert (clip["track"], clip["start_f"], clip["end_f"]) == (track_id(tl, "V2"), at, at + 40)
    assert after["sources"][clip["source"]]["type"] == "title" and clip["name"] == "DAY 123456"
    [title] = [t for t in titles((await app.call("get_scene", {}))["xml"], "contextcut-day")
               if t.get("contextcut-day") == "123456" and t.get("contextcut-corner") == style]
    w, h = int(title.attrib["width"]), int(title.attrib["height"])
    box = tuple(map(float, title.attrib["contextcut-box"].split(",")))
    bx, by, bw, bh = box
    assert bw <= w * 0.24 + 0.01 and bh <= h * 0.14 + 0.01
    assert (bx + bw / 2 < w / 2) == style.endswith("left") and (by + bh / 2 < h / 2) == style.startswith("top")
    assert bx >= 0 and by >= 0 and bx + bw <= w and by + bh <= h
    texts = [i.find("content").text for i in title.findall("item[@type='QGraphicsTextItem']")]
    assert texts == ["DAY", "123456"]
    assert_inside(item_boxes(title), box)
    await undo(app, batch)


async def test_day_counter_defaults_to_top_left(app, clean):
    at = free_from(await timeline(app))
    batch = await apply(app, [{"type": "day_counter", "day": 7, "start_f": at, "end_f": at + 10, "track": "V2"}])
    scene = (await app.call("get_scene", {}))["xml"]
    assert any(t.get("contextcut-day") == "7" and t.get("contextcut-corner") == "top_left"
               for t in titles(scene, "contextcut-day"))
    await undo(app, batch)


@pytest.mark.parametrize("op", [
    {"kind": "frame", "rect": [0.30, 0.25, 0.30, 0.35], "text": "Nhìn nè"},
    {"kind": "frame", "rect": [0.05, 0.05, 0.20, 0.20]},
    {"kind": "arrow", "rect": [0.40, 0.10, 0.12, 0.30], "point": "down", "text": "Đây"},
    {"kind": "arrow", "rect": [0.60, 0.50, 0.20, 0.20], "point": "up_left"},
    {"kind": "arrow", "rect": [0.53, 0.34, 0.20, 0.20], "point": "down_left", "text": "Sa mạc"},
    {"kind": "arrow", "rect": [0.10, 0.60, 0.30, 0.15], "point": "right"},
])
async def test_callout_roundtrip_keeps_artwork_inside_rect(app, clean, op):
    tl = await timeline(app)
    at = free_from(tl)
    batch = await apply(app, [{"type": "callout", "start_f": at, "end_f": at + 30, "track": "V2", **op}])
    (cid,) = batch["created"]["0"]
    after = await timeline(app)
    clip = by_id(after)[cid]
    assert after["sources"][clip["source"]]["type"] == "title"
    [title] = titles((await app.call("get_scene", {}))["xml"], "contextcut-callout")
    assert title.get("contextcut-callout") == op["kind"]
    w, h = int(title.attrib["width"]), int(title.attrib["height"])
    x, y, rw, rh = op["rect"]
    region = (x * w, y * h, rw * w, rh * h)
    box = tuple(map(float, title.attrib["contextcut-box"].split(",")))
    assert_inside([box], region)
    boxes = item_boxes(title)
    assert boxes
    assert_inside(boxes, region)
    kinds = {i.attrib["type"] for i in title.findall("item")}
    assert ("QGraphicsSvgItem" in kinds) == (op["kind"] == "arrow")
    label = [i.find("content").text for i in title.findall("item[@type='QGraphicsTextItem']")]
    assert label == ([op["text"]] if op.get("text") else [])
    for text in label:
        assert not re.search("[←-⇿➔-➿]", text)
    await undo(app, batch)


@pytest.mark.parametrize("op,field", [
    ({"type": "day_counter", "day": 0}, "day"),
    ({"type": "day_counter", "day": 1000000}, "day"),
    ({"type": "day_counter", "day": 1.5}, "day"),
    ({"type": "day_counter", "day": 3, "style": "center"}, "style"),
    ({"type": "callout", "kind": "circle", "rect": [0.1, 0.1, 0.2, 0.2]}, "kind"),
    ({"type": "callout", "kind": "frame", "rect": [100, 50, 200, 100]}, "rect"),
    ({"type": "callout", "kind": "frame", "rect": [0.1, 0.1, 0.2]}, "rect"),
    ({"type": "callout", "kind": "frame", "rect": [0.9, 0.1, 0.2, 0.2]}, "rect"),
    ({"type": "callout", "kind": "frame", "rect": [0.1, 0.1, 0, 0.2]}, "rect"),
    ({"type": "callout", "kind": "frame", "rect": [0.1, 0.1, "0.2", 0.2]}, "rect"),
    ({"type": "callout", "kind": "frame", "rect": [0.1, 0.1, 0.2, 0.2], "text": "a\nb"}, "text"),
    ({"type": "callout", "kind": "arrow", "rect": [0.1, 0.1, 0.2, 0.2], "point": "north"}, "point"),
])
async def test_series_ops_reject_bad_params(app, clean, op, field):
    at = free_from(await timeline(app))
    err = await expect_error(apply(app, [{"start_f": at, "end_f": at + 10, "track": "V2", **op}]), "validation_failed")
    assert (0, field) in {(e["op_index"], e["field"]) for e in err.data["errors"]}


@pytest.mark.parametrize("op,field", [
    ({"kind": "frame", "rect": [0.1, 0.1, 0.01, 0.3]}, "rect"),  # quá hẹp
    ({"kind": "arrow", "rect": [0.1, 0.1, 0.3, 0.02], "point": "right"}, "rect"),  # quá thấp
    ({"kind": "frame", "rect": [0.1, 0.1, 0.08, 0.3], "text": "Chữ dài quá không vừa khung đâu nha"}, "text"),
    ({"kind": "arrow", "rect": [0.1, 0.1, 0.3, 0.09], "point": "down", "text": "Ở đây"}, "rect"),
])
async def test_callout_rejects_small_rect_or_overflowing_text(app, clean, op, field):
    at = free_from(await timeline(app))
    rev = await revision(app)
    result = await app.call("validate_operations",
                            {"ops": [{"type": "callout", "start_f": at, "end_f": at + 10, "track": "V2", **op}]})
    assert not result["ok"] and [(e["op_index"], e["field"]) for e in result["errors"]] == [(0, field)]
    assert "px" in result["errors"][0]["message"]
    assert await revision(app) == rev


async def test_series_ops_reject_occupied_audio_and_locked_tracks(app, clean):
    tl = await timeline(app)
    v1 = next(i for i in tl["items"] if i["track"] == track_id(tl, "V1"))
    base = {"type": "day_counter", "day": 2}
    cases = [
        (base | {"start_f": v1["start_f"], "end_f": v1["start_f"] + 2, "track": "V1"}, "start_f"),
        (base | {"start_f": free_from(tl), "end_f": free_from(tl) + 5, "track": "A1"}, "track"),
        ({"type": "callout", "kind": "frame", "rect": [0.2, 0.2, 0.3, 0.3], "start_f": v1["start_f"],
          "end_f": v1["start_f"] + 2, "track": "V1"}, "start_f"),
    ]
    for op, field in cases:
        result = await app.call("validate_operations", {"ops": [op]})
        assert not result["ok"] and result["errors"][0]["field"] == field, (op, result)
    locked = [t for t in tl["tracks"] if t.get("locked") and t["tag"].startswith("V")]
    if locked:
        at = free_from(tl)
        result = await app.call("validate_operations", {"ops": [base | {"start_f": at, "end_f": at + 5,
                                                                         "track": locked[0]["tag"]}]})
        assert not result["ok"] and result["errors"][0]["field"] == "track"


async def test_series_batch_is_atomic_and_one_undo_step(app, clean):
    tl = await timeline(app)
    at = free_from(tl)
    index = (await app.call("get_editor_state"))["undo"]["index"]
    batch = await apply(app, [
        {"type": "day_counter", "day": 42, "style": "top_right", "start_f": at, "end_f": at + 30, "track": "V2"},
        {"type": "callout", "kind": "arrow", "rect": [0.4, 0.4, 0.15, 0.25], "point": "down_right", "text": "Boss",
         "start_f": at, "end_f": at + 30, "track": "V1"},
    ], label="ngày 42")
    st = await app.call("get_editor_state")
    assert st["undo"]["index"] == index + 1 and st["undo"]["next_undo"] == "AI: ngày 42"
    assert len(batch["created"]["0"]) == 1 and len(batch["created"]["1"]) == 1
    await undo(app, batch)
    assert by_id(await timeline(app)) == by_id(tl)
    # Op thứ hai đụng clip có sẵn: cả đợt bị từ chối, không để lại title nào
    v1 = next(i for i in tl["items"] if i["track"] == track_id(tl, "V1"))
    with pytest.raises(RpcError) as info:
        await apply(app, [
            {"type": "day_counter", "day": 43, "start_f": at, "end_f": at + 30, "track": "V2"},
            {"type": "callout", "kind": "frame", "rect": [0.2, 0.2, 0.3, 0.3], "start_f": v1["start_f"],
             "end_f": v1["start_f"] + 2, "track": "V1"},
        ])
    assert info.value.kind in {"validation_failed", "apply_failed"}
    assert info.value.data["op_index"] == 1 if "op_index" in info.value.data else True
    assert by_id(await timeline(app)) == by_id(tl)

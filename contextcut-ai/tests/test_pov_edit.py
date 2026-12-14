# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from copy import deepcopy
from pathlib import Path

import pytest

from contextcut_ai import media, pov, pov_edit

from fake_bridge import SOURCES, TIMELINE


@pytest.fixture
def project(tmp_path):
    companion = tmp_path / "Dựng.contextcut"
    main, friend = tmp_path / "Nhan.mkv", tmp_path / "Hằng.mkv"
    main.write_bytes(b"ban ghi cua Nhan")
    friend.write_bytes(b"ban ghi cua Hang")
    entry = pov.register(companion, "Hằng", "#ab01cd", tmp_path)
    pov.save_sync(companion, entry["name"], entry["rev"], {
        "method": "manual", "recording": "4", "main_path": str(main), "friend_path": str(friend),
        "main_hash": media.fast_hash(main), "friend_hash": media.fast_hash(friend),
        "offset_s": -0.195, "fps": {"num": 60, "den": 1}, "offset_f": -12,
    })
    timeline = deepcopy(TIMELINE)
    timeline["fps"] = {"num": 30000, "den": 1001}
    timeline["tracks"][1]["name"] = "Góc Nhan"
    timeline["items"][0].update(start_f=100, end_f=400)
    sources = deepcopy(SOURCES["sources"])
    sources[0].update(path=main.as_posix(), duration_f=750)
    sources.append(sources[0] | {"id": "13", "path": friend.as_posix(), "duration_f": 180})
    return companion, timeline, sources


def op(**overrides):
    return {"type": "pov_switch", "pov": "  HA\u0306\u0300NG ", "start_f": 130, "end_f": 160,
            "reason": "Thấy phản ứng của Hằng."} | overrides


def test_maps_trimmed_clip_at_current_fractional_fps(project):
    companion, timeline, sources = project
    ops = [op(main_track=" góc nhan ", allow_cut="Cắt đúng nhịp."),
           {"type": "cut_range", "start_f": 1, "end_f": 12}]
    before = deepcopy(ops)
    result = pov_edit.enrich(companion, ops, timeline, sources)
    assert result == [{"type": "pov_switch", "pov": "Hằng", "start_f": 130, "end_f": 160,
                       "reason": "Thấy phản ứng của Hằng.", "color": "#AB01CD", "track": "V2", "label_track": "V3",
                       "source": "13", "in_f": 144, "allow_cut": "Cắt đúng nhịp."}, before[1]]
    assert ops == before
    assert result[1] is not ops[1]


def test_placeholder_without_sources_timeline_or_sync(tmp_path):
    pov.register(tmp_path, "Hằng", "#ab01cd")
    original = op(type="pov_placeholder", track="Chữ")
    assert pov_edit.enrich(tmp_path, [original], {}, []) == [original | {"pov": "Hằng", "color": "#AB01CD"}]


def test_maps_each_placeholder_edge_to_its_own_clip(project):
    companion, timeline, sources = project
    left = timeline["items"][0]
    left.update(end_f=150, src_out_f=170)
    timeline["items"].append(left | {"start_f": 150, "end_f": 250, "source": "8", "src_in_f": 500, "src_out_f": 600})
    ops = [op(type="pov_placeholder", main_track=" góc nhan ")]
    enriched = pov_edit.enrich(companion, ops, timeline, sources)
    assert "main_track" not in enriched[0]
    assert pov_edit.cut_edges(ops, enriched, timeline) == {0: [
        pov_edit.CutEdge("start_f", "4", 150, True, 170), pov_edit.CutEdge("end_f", "8", 510, True, 600),
    ]}


def test_placeholder_and_switch_in_same_batch(project):
    companion, timeline, sources = project
    low = {"type": "add_subtitles", "items": []}
    placeholder = op(type="pov_placeholder", allow_cut="Chủ ý.")
    result = pov_edit.enrich(companion, [low, placeholder, op(main_track=5, track=3, label_track=6)], timeline, sources)
    assert result[0] == low
    assert result[1] == placeholder | {"pov": "Hằng", "color": "#AB01CD", "track": "V2"}
    assert (result[2]["track"], result[2]["label_track"], result[2]["in_f"]) == (3, 6, 144)


@pytest.mark.parametrize("kind", pov_edit.POV_TYPES)
@pytest.mark.parametrize("changes, message", [
    ({"source": "13"}, "tự điền source"), ({"in_f": 1}, "tự điền in_f"), ({"color": "#FF0000"}, "tự điền color"),
    ({"reason": "   "}, "reason"), ({"allow_cut": True}, "allow_cut"), ({"pov": "A"}, "Chưa đăng ký"),
    ({"start_f": True}, "frame nguyên"), ({"end_f": 130}, "frame nguyên"),
])
def test_rejects_invalid_or_injected_fields(project, kind, changes, message):
    companion, timeline, sources = project
    with pytest.raises(pov.PovError, match=message):
        pov_edit.enrich(companion, [op(type=kind, **changes)], timeline, sources)


@pytest.mark.parametrize("kind", ["cut_range", "split", "trim", "move", "zoom"])
def test_refuses_mapping_after_a_batch_mutation(project, kind):
    companion, timeline, sources = project
    with pytest.raises(pov.PovError, match="Op 0 đứng trước"):
        pov_edit.enrich(companion, [{"type": kind}, op()], timeline, sources)


@pytest.mark.parametrize("clip_change, message", [
    ({"start_f": 131}, "khe trống"), ({"end_f": 155}, "khe trống"), ({"speed": -1}, "tốc độ 1x"),
    ({"speed": 1.01}, "tốc độ 1x"), ({"source": "13"}, "không khớp bản ghi"),
    ({"enabled": False}, "clip hình đang bật"), ({"content": "audio"}, "clip hình đang bật"),
    ({"src_out_f": 419}, "khoảng nguồn của clip Nhan"),
])
def test_rejects_incompatible_clip(project, clip_change, message):
    companion, timeline, sources = project
    timeline["items"][0].update(clip_change)
    with pytest.raises(pov.PovError, match=message):
        pov_edit.enrich(companion, [op()], timeline, sources)


def test_requires_visible_pov_track_above_main_track(project):
    companion, timeline, sources = project
    timeline["items"][0]["track"] = 3
    with pytest.raises(pov.PovError, match="phía trên main_track"):
        pov_edit.enrich(companion, [op(main_track="V2", track="V1")], timeline, sources)
    with pytest.raises(pov.PovError, match="phía trên main_track"):
        pov_edit.enrich(companion, [op(main_track="V2", track=3)], timeline, sources)
    timeline["tracks"].insert(0, timeline["tracks"][0] | {"id": 10, "tag": "V3", "hidden": True})
    with pytest.raises(pov.PovError, match="đang hiển thị"):
        pov_edit.enrich(companion, [op(main_track="V2", track="V3")], timeline, sources)


def test_rejects_crossing_even_contiguous_clips_of_same_source(project):
    companion, timeline, sources = project
    first = timeline["items"][0]
    timeline["items"].append(first | {"id": 96, "start_f": 150, "src_in_f": 170})
    first.update(end_f=150, src_out_f=170)
    with pytest.raises(pov.PovError, match="nhiều clip"):
        pov_edit.enrich(companion, [op()], timeline, sources)
    assert pov_edit.enrich(companion, [op(end_f=150)], timeline, sources)[0]["in_f"] == 144


@pytest.mark.parametrize("source_idx, message", [(0, "nguồn của Nhan"), (2, "nguồn của bạn")])
def test_rejects_overflow_and_accepts_exact_boundary(project, source_idx, message):
    companion, timeline, sources = project
    sources[source_idx]["duration_f"] = 180 if source_idx == 0 else 174
    assert pov_edit.enrich(companion, [op()], timeline, sources)[0]["in_f"] == 144
    with pytest.raises(pov.PovError, match=message):
        pov_edit.enrich(companion, [op(end_f=161)], timeline, sources)


@pytest.mark.parametrize("source_idx", [0, 2])
def test_rejects_file_changed_since_sync(project, source_idx):
    companion, timeline, sources = project
    Path(sources[source_idx]["path"]).write_bytes(b"ban ghi moi")
    with pytest.raises(pov.PovError, match="Nội dung file nguồn đã thay đổi"):
        pov_edit.enrich(companion, [op()], timeline, sources)


def test_rejects_main_path_mismatch_and_requires_friend_import(project):
    companion, timeline, sources = project
    with pytest.raises(pov.PovError, match="Chưa nhập file POV"):
        pov_edit.enrich(companion, [op()], timeline, sources[:-1])
    sources[0]["path"] = sources[-1]["path"]
    with pytest.raises(pov.PovError, match="Đường dẫn bản ghi"):
        pov_edit.enrich(companion, [op()], timeline, sources)


def test_rejects_source_not_ready(project):
    companion, timeline, sources = project
    sources[-1]["ready"] = False
    with pytest.raises(pov.PovError, match="video đã nạp xong"):
        pov_edit.enrich(companion, [op()], timeline, sources)

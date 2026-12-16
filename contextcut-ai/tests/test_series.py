# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json
from types import SimpleNamespace

import pytest

from contextcut_ai import media, series, trackmap

FPS = {"num": 60, "den": 1}


def rec(rid="4", path="D:/OBS/a.mkv", h="h1", duration_f=432000):
    return {"id": rid, "path": path, "file_hash": h, "duration_f": duration_f}


def test_set_read_roundtrip_and_metadata_kept(tmp_path):
    store = trackmap.RecordingStore(tmp_path)
    store._save({"schema": 1, "recordings": {"4": {"path": "D:/OBS/a.mkv", "size": 1, "mtime": 2, "streams": [],
                                                   "track_map": [{"index": 1}], "game": "minecraft"}}})
    out = series.set_days(tmp_path, rec(), FPS, 12, [{"start_f": 9000, "day": 14}, {"start_f": 3000, "day": 13}])
    assert out["changes"] == [{"start_f": 3000, "day": 13}, {"start_f": 9000, "day": 14}]
    raw = json.loads((tmp_path / "recordings.json").read_text(encoding="utf-8"))["recordings"]["4"]
    assert raw["game"] == "minecraft" and raw["track_map"] == [{"index": 1}]
    assert not (tmp_path / "recordings.tmp").exists()
    got = series.read_days(tmp_path, [rec(), rec("7", "D:/OBS/b.mkv")], FPS)
    assert got["4"] == {"day_start": 12, "changes": out["changes"]}
    assert got["7"] == {"day_start": None, "changes": []}
    assert series.day_at(got["4"], 0) == 12
    assert series.day_at(got["4"], 2999) == 12
    assert series.day_at(got["4"], 3000) == 13
    assert series.day_at(got["4"], 10 ** 7) == 14
    series.set_days(tmp_path, rec(), FPS, None, [])
    assert series.read_days(tmp_path, [rec()], FPS)["4"] == {"day_start": None, "changes": []}
    assert json.loads((tmp_path / "recordings.json").read_text(encoding="utf-8"))["recordings"]["4"]["game"] == "minecraft"


@pytest.mark.parametrize("day_start,changes", [
    (0, []), (1_000_000, []), (True, []), (1.0, []), (None, [{"start_f": 5, "day": 2}]),
    (1, [{"start_f": 0, "day": 2}]), (1, [{"start_f": 5, "day": 2}, {"start_f": 5, "day": 3}]),
    (1, [{"start_f": 5, "day": 1}]), (1, [{"start_f": 500000, "day": 2}]), (1, [{"start_f": 5, "day": 2, "x": 1}]),
])
def test_set_days_rejects_bad_input(tmp_path, day_start, changes):
    with pytest.raises(ValueError):
        series.set_days(tmp_path, rec(), FPS, day_start, changes)
    assert not (tmp_path / "recordings.json").exists()


def test_bad_fps_and_rec(tmp_path):
    with pytest.raises(ValueError):
        series.set_days(tmp_path, rec(), {"num": 0, "den": 1}, 1, [])
    with pytest.raises(ValueError):
        series.set_days(tmp_path, {"id": "4"}, FPS, 1, [])


def test_stale_file_not_overwritten_and_read_warns(tmp_path):
    series.set_days(tmp_path, rec(), FPS, 3, [])
    moved = rec(path="D:/OBS/other.mkv")
    with pytest.raises(ValueError, match="file khác"):
        series.set_days(tmp_path, moved, FPS, 5, [])
    with pytest.raises(ValueError):
        series.set_days(tmp_path, rec(h="h2"), FPS, 5, [])
    got = series.read_days(tmp_path, [rec(h="h2")], FPS)["4"]
    assert got["day_start"] is None and "warning" in got
    series.set_days(tmp_path, moved, FPS, None)
    assert series.set_days(tmp_path, moved, FPS, 5)["day_start"] == 5


def test_fps_change_rescales_or_skips(tmp_path):
    series.set_days(tmp_path, rec(), FPS, 1, [{"start_f": 600, "day": 2}])
    got = series.read_days(tmp_path, [rec()], {"num": 30, "den": 1})["4"]
    assert got["changes"] == [{"start_f": 300, "day": 2}] and "warning" in got
    series.set_days(tmp_path, rec(), FPS, None)
    series.set_days(tmp_path, rec(), FPS, 1, [{"start_f": 1, "day": 2}, {"start_f": 2, "day": 3}])
    got = series.read_days(tmp_path, [rec()], {"num": 1, "den": 1})["4"]
    assert got["day_start"] is None and "warning" in got


def test_old_and_corrupt_data_no_writes(tmp_path):
    f = tmp_path / "recordings.json"
    f.write_text(json.dumps({"schema": 1, "recordings": {"4": {"path": "D:/OBS/a.mkv", "day_start": 8}}}), encoding="utf-8")
    before = f.read_bytes()
    assert series.read_days(tmp_path, [rec()], FPS)["4"] == {"day_start": 8, "changes": []}
    assert f.read_bytes() == before
    f.write_text("{oops", encoding="utf-8")
    got = series.read_days(tmp_path, [rec()], FPS)["4"]
    assert got["day_start"] is None and "warning" in got
    with pytest.raises(ValueError):
        series.set_days(tmp_path, rec(), FPS, 2, [])
    assert f.read_text(encoding="utf-8") == "{oops"


def test_ensure_reprobe_preserves_days(tmp_path, monkeypatch):
    video = tmp_path / "a.mkv"
    video.write_bytes(b"x" * 10)
    monkeypatch.setattr(media, "probe", lambda p: SimpleNamespace(duration_s=10.0, streams=[]))
    monkeypatch.setattr(media, "fast_hash", lambda p: "fh")
    r = rec(path=video.as_posix())
    series.set_days(tmp_path, r, FPS, 4, [{"start_f": 100, "day": 5}])
    store = trackmap.RecordingStore(tmp_path)
    info = store.ensure("4", video)  # mục tối thiểu chưa có streams → probe lại
    assert info["days"]["day_start"] == 4 and info["streams"] == []
    video.write_bytes(b"y" * 20)
    store.ensure("4", video)
    assert series.read_days(tmp_path, [r], FPS)["4"]["changes"] == [{"start_f": 100, "day": 5}]


def tl(items, sources=None, duration=None, tracks=None):
    return {"fps": FPS, "sequence": {"duration_f": duration} if duration else {},
            "tracks": tracks or [{"id": 5, "tag": "V1", "kind": "video", "hidden": False},
                                 {"id": 6, "tag": "V2", "kind": "video", "hidden": False}],
            "items": items, "sources": sources or {"4": {"recording": True}, "9": {"recording": False}},
            "next_cursor": None}


def clip(cid, s, e, src_in, source="4", track=5, **kw):
    return {"id": cid, "kind": "clip", "track": track, "start_f": s, "end_f": e, "source": source,
            "src_in_f": src_in, "src_out_f": src_in + e - s, "speed": 1.0, "enabled": True, "content": "video", **kw}


DAYS = {"4": {"day_start": 1, "changes": [{"start_f": 1000, "day": 2}, {"start_f": 2000, "day": 3}]}}


def test_timeline_split_trim_repeat_reorder():
    items = [clip(1, 0, 600, 700), clip(2, 600, 900, 1900), clip(3, 900, 1000, 100),
             clip(10, 0, 1000, 0, track=6), clip(11, 0, 1000, 0, content="audio")]
    spans = series.timeline_days(tl(items), DAYS, start_f=100, end_f=950)
    assert spans == [
        {"start_f": 100, "end_f": 300, "day": 1, "recording": "4", "src_in_f": 800},
        {"start_f": 300, "end_f": 600, "day": 2, "recording": "4", "src_in_f": 1000},
        {"start_f": 600, "end_f": 700, "day": 2, "recording": "4", "src_in_f": 1900},
        {"start_f": 700, "end_f": 900, "day": 3, "recording": "4", "src_in_f": 2000},
        {"start_f": 900, "end_f": 950, "day": 1, "recording": "4", "src_in_f": 100},
    ]


def test_timeline_gaps_titles_speed_unknown_disabled():
    items = [clip(1, 100, 200, 0), clip(2, 200, 300, 0, source="9"), clip(3, 300, 400, 0, speed=2.0),
             clip(4, 400, 500, 0, source="5"), clip(5, 500, 600, 0, enabled=False)]
    src = {"4": {"recording": True}, "5": {"recording": True}, "9": {"recording": False}}
    spans = series.timeline_days(tl(items, src, duration=700), DAYS)
    assert [(s["start_f"], s["end_f"], s["day"], s.get("reason")) for s in spans] == [
        (0, 100, None, "gap"), (100, 200, 1, None), (200, 300, None, "not_recording"),
        (300, 400, None, "speed"), (400, 500, None, "unknown_day"), (500, 700, None, "gap")]


def test_timeline_merges_razor_split_only_when_contiguous():
    spans = series.timeline_days(tl([clip(1, 0, 50, 10), clip(2, 50, 100, 60)]), DAYS)
    assert spans == [{"start_f": 0, "end_f": 100, "day": 1, "recording": "4", "src_in_f": 10}]


@pytest.mark.parametrize("kw", [
    {"main_track": "V9"}, {"main_track": "A1"}, {"start_f": 10, "end_f": 5}, {"start_f": -1},
])
def test_timeline_refuses(kw):
    tracks = [{"id": 5, "tag": "V1", "kind": "video"}, {"id": 7, "tag": "A1", "kind": "audio"}]
    with pytest.raises(ValueError):
        series.timeline_days(tl([clip(1, 0, 10, 0)], tracks=tracks), DAYS, **kw)


def test_timeline_refuses_overlap_hidden_duplicate_partial():
    with pytest.raises(ValueError):
        series.timeline_days(tl([clip(1, 0, 10, 0), clip(2, 5, 20, 0)]), DAYS)
    with pytest.raises(ValueError):
        series.timeline_days(tl([], tracks=[{"id": 5, "tag": "V1", "kind": "video", "hidden": True}]), DAYS)
    with pytest.raises(ValueError):
        series.timeline_days(tl([], tracks=[{"id": 5, "tag": "V1", "kind": "video"},
                                           {"id": 6, "tag": "V1", "kind": "video"}]), DAYS)
    partial = tl([])
    partial["next_cursor"] = "abc"
    with pytest.raises(ValueError):
        series.timeline_days(partial, DAYS)


def test_day_at_validation():
    with pytest.raises(ValueError):
        series.day_at({"day_start": 1, "changes": []}, -1)
    assert series.day_at({"day_start": None, "changes": []}, 5) is None

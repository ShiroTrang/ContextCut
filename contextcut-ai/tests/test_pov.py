# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import pytest

from contextcut_ai import pov


def sync(**changes):
    return {
        "method": "audio",
        "recording": "4",
        "main_path": "Nhân.mkv",
        "main_hash": "main-identity",
        "friend_path": "Hằng.mkv",
        "friend_hash": "friend-identity",
        "offset_s": -1.0125,
    } | changes


def test_register_and_reregister(tmp_path):
    companion = tmp_path / "Bản dựng.contextcut"
    assert pov.load(companion) == {"schema": 1, "povs": [], "decisions": []}
    assert not companion.exists()
    folder = tmp_path / "Video của Hằng"
    original = pov.register(companion, "  Ha\u0306\u0300ng ", "#ab01cd", folder)
    assert original == {"name": "Hằng", "color": "#AB01CD", "folder": str(folder.resolve()), "rev": 1, "sync": None}
    assert pov.get(companion, "  HẰNG") == original
    assert not folder.exists()
    assert "Hằng" in (companion / "pov.json").read_text(encoding="utf-8")

    result = sync(method="manual", friend_mark_s=4.5)
    saved = pov.save_sync(companion, "hằng", original["rev"], result)
    assert saved == original | {"rev": 2, "sync": result}
    recolored = pov.register(companion, "hằng", "#0080FF")
    assert recolored == saved | {"rev": 3, "color": "#0080FF"}
    assert pov.register(companion, "Hằng", "#0080ff", folder) == recolored

    replacement = tmp_path / "Thư mục khác"
    moved = pov.register(companion, "HẰNG", "#0080FF", replacement)
    assert moved == recolored | {"rev": 4, "folder": str(replacement.resolve()), "sync": None}
    assert pov.load(companion)["povs"] == [moved]


def test_stale_sync_is_refused_and_decisions_are_preserved(tmp_path):
    alice = pov.register(tmp_path, "An", "#112233")
    bob = pov.register(tmp_path, "Bình", "#aabb00")
    path = tmp_path / "pov.json"
    decisions = [{"start_f": 12, "end_f": 39, "name": "Bình", "reason": "Đổi góc"}]
    path.write_text(json.dumps(pov.load(tmp_path) | {"decisions": decisions}), encoding="utf-8")

    result = sync(offset_s=0.4375)
    bob = pov.save_sync(tmp_path, "Bình", bob["rev"], result)
    assert pov.get(tmp_path, "An") == alice
    pov.save_sync(tmp_path, "An", alice["rev"], result)
    with pytest.raises(pov.PovError, match="đổi phiên bản"):
        pov.save_sync(tmp_path, "An", alice["rev"], sync(offset_s=-1.0))
    assert pov.get(tmp_path, "An")["sync"] == result
    assert pov.get(tmp_path, "Bình") == bob
    assert pov.load(tmp_path)["decisions"] == decisions

    pov.register(tmp_path, "Bình", "#aabb00", tmp_path / "new-folder")
    with pytest.raises(pov.PovError, match="đổi phiên bản"):
        pov.save_sync(tmp_path, "Bình", bob["rev"], result)
    assert pov.get(tmp_path, "Bình")["sync"] is None


@pytest.mark.parametrize("raw", [
    b"{",
    b"\xff",
    b'{"schema":true,"povs":[],"decisions":[]}',
    b'{"schema":1,"schema":1,"povs":[],"decisions":[]}',
    b'{"schema":1,"povs":[{"name":"A","color":"#112233","rev":1,"folder":null}],"decisions":[]}',
    b'{"schema":1,"povs":[],"decisions":{}}',
    b'{"schema":1,"povs":[],"decisions":[1e1000]}',
])
def test_broken_store_is_preserved(tmp_path, raw):
    path = tmp_path / "pov.json"
    path.write_bytes(raw)
    with pytest.raises(pov.PovError):
        pov.load(tmp_path)
    with pytest.raises(pov.PovError):
        pov.register(tmp_path, "Bình", "#AABB00")
    with pytest.raises(pov.PovError):
        pov.save_sync(tmp_path, "Bình", 1, sync())
    assert path.read_bytes() == raw


@pytest.mark.parametrize("changes", [
    {"method": "other"}, {"friend_hash": ""}, {"main_path": 2}, {"offset_s": True}, {"offset_s": float("inf")},
    {"offset_s": 10**400},
])
def test_sync_validation(tmp_path, changes):
    original = pov.register(tmp_path, "An", "#123ABC")
    with pytest.raises(pov.PovError):
        pov.save_sync(tmp_path, "An", original["rev"], sync(**changes))
    assert pov.get(tmp_path, "An") == original


def test_invalid_registration_and_unknown_name(tmp_path):
    existing_file = tmp_path / "movie.mkv"
    existing_file.touch()
    with pytest.raises(pov.PovError, match="Tên POV"):
        pov.register(tmp_path, "  ", "#123ABC")
    with pytest.raises(pov.PovError, match="ký tự điều khiển"):
        pov.register(tmp_path, "A\x1fn", "#123ABC")
    with pytest.raises(pov.PovError, match="#RRGGBB"):
        pov.register(tmp_path, "An", "red")
    with pytest.raises(pov.PovError, match="tuyệt đối"):
        pov.register(tmp_path, "An", "#123ABC", "povs/An")
    with pytest.raises(pov.PovError, match="đến thư mục"):
        pov.register(tmp_path, "An", "#123ABC", existing_file)
    with pytest.raises(pov.PovError, match="Chưa đăng ký"):
        pov.get(tmp_path, "An")
    assert not (tmp_path / "pov.json").exists()


def test_failed_replace_keeps_previous_data(tmp_path, monkeypatch):
    original = pov.register(tmp_path, "An", "#123ABC")

    def fail_replace(*_):
        raise OSError("replace failed")

    monkeypatch.setattr(pov.os, "replace", fail_replace)
    with pytest.raises(pov.PovError, match="replace failed"):
        pov.save_sync(tmp_path, "An", original["rev"], sync())
    assert pov.get(tmp_path, "An") == original
    assert not list(tmp_path.glob(".pov-*.tmp"))


def _try_sync(companion, name, revision, offset):
    try:
        return pov.save_sync(companion, name, revision, sync(offset_s=offset))
    except pov.PovError as exc:
        if "đổi phiên bản" not in str(exc):
            raise
        return None


def test_two_processes_write_same_revision(tmp_path):
    original = pov.register(tmp_path, "An", "#123ABC")
    context = get_context("spawn")
    start = context.Barrier(2, timeout=10)
    with ProcessPoolExecutor(max_workers=2, mp_context=context, initializer=start.wait) as pool:
        first = pool.submit(_try_sync, tmp_path, "An", original["rev"], -0.125)
        second = pool.submit(_try_sync, tmp_path, "An", original["rev"], 0.25)
        written = [result for job in (first, second) if (result := job.result(timeout=10)) is not None]
    assert written == [pov.get(tmp_path, "An")]
    assert written[0]["rev"] == original["rev"] + 1

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import pytest

from contextcut_ai import jobs, media, pov
from contextcut_ai.analysis import pov_job, pov_sync


@pytest.fixture
def sources(tmp_path, monkeypatch):
    comp = tmp_path / "A.contextcut"
    main = tmp_path / "Nhan.mkv"
    main.write_bytes(b"Nhan")
    folder = tmp_path / "Ban"
    folder.mkdir()
    friend = folder / "ban.MKV"
    friend.write_bytes(b"Ban")
    entry = pov.register(comp, "An", "#abccba", folder)
    tracks = [media.AudioStream(i, title, 2, 48000, "aac") for i, title in [(1, "Mix"), (4, "Discord")]]
    monkeypatch.setattr(media, "probe", lambda _: media.Probe(10, True, tracks))
    records = [{"id": "12", "path": str(main)}]
    fps = {"num": 60000, "den": 1001}

    def prepare(**changes):
        options = dict(recording=None, filename=None, main_stream=None, friend_stream=None, main_f=None, friend_f=None)
        return pov_job.prepare(comp, entry, records, fps, **(options | changes))

    return comp, prepare, records, friend


def quiet(*args, **kwargs):
    pass


def test_select_files(sources):
    _, prepare, records, friend = sources
    assert prepare()["friend_path"] == str(friend)
    records.append({"id": "13", "path": str(friend)})
    with pytest.raises(pov.PovError, match="recording"):
        prepare()
    with pytest.raises(pov.PovError, match="riêng biệt"):
        prepare(recording="13")
    with pytest.raises(pov.PovError, match="friend_file"):
        prepare(recording="12", filename="../Nhan.mkv")
    (friend.parent / "alt.mov").touch()
    with pytest.raises(pov.PovError, match="2 video"):
        prepare(recording="12")
    assert prepare(recording="12", filename="ban.MKV")["friend_path"] == str(friend)


def test_manual(sources):
    comp, prepare, _, _ = sources
    with pytest.raises(pov.PovError, match="cả main_f"):
        prepare(main_f=0)
    with pytest.raises(pov.PovError, match="bỏ main_stream"):
        prepare(main_f=1, friend_f=0, main_stream=1)
    with pytest.raises(pov.PovError, match="ngoài"):
        pov_job.run(prepare(main_f=0, friend_f=600), quiet)
    assert pov.get(comp, "An")["sync"] is None
    job = prepare(main_f=60, friend_f=0)
    saved = pov_job.run(job, quiet)
    assert saved == pov.get(comp, "An")
    assert saved["sync"]["offset_f"] == -60
    assert saved["sync"]["offset_s"] == pytest.approx(-1.001)
    with pytest.raises(pov.PovError, match="phiên bản"):
        pov_job.run(job, quiet)


def test_auto_fallback(sources, monkeypatch):
    comp, prepare, _, _ = sources
    calls = []

    def measure(main, a, friend, b, report):
        calls.append((a, b))
        if a == 4:
            raise pov_sync.NoMatch("im")
        return {"offset_s": 1.005, "confidence": 0.74, "anchors": 5}

    monkeypatch.setattr(pov_sync, "measure", measure)
    with pytest.raises(pov.PovError, match="Stream 2"):
        pov_job.run(prepare(friend_stream=2), quiet)
    with pytest.raises(pov.PovError, match="mốc tay"):
        pov_job.run(prepare(main_stream=4, friend_stream=4), quiet)
    assert pov.get(comp, "An")["sync"] is None
    saved = pov_job.run(prepare(), quiet)
    assert calls == [(4, 4), (4, 4), (1, 1)]
    assert saved["sync"]["main_stream"] == 1
    assert saved["sync"]["offset_f"] == 60


def test_audio_jitter_never_commits_rough_offset(sources, monkeypatch):
    from contextcut_ai.analysis import pov_visual

    comp, prepare, _, _ = sources

    def jitter(*args):
        raise pov_sync.AudioJitter(-1.21, 5, 0.72)

    def inconclusive(*args):
        raise pov_sync.NoMatch("Không đủ mốc")

    monkeypatch.setattr(pov_sync, "measure", jitter)
    monkeypatch.setattr(pov_visual, "refine", inconclusive)
    with pytest.raises(pov.PovError, match="mốc tay"):
        pov_job.run(prepare(), quiet)
    assert pov.get(comp, "An")["sync"] is None
    monkeypatch.setattr(pov_visual, "refine", lambda *args: {"offset_s": -1.0})
    result = pov_job.run(prepare(), quiet)["sync"]
    assert result["audio_offset_s"] == -1.21 and result["offset_f"] == -60
    assert result["refinement"] == "shared_fades"


def test_cancel_or_replace_during_analysis(sources, monkeypatch):
    comp, prepare, _, friend = sources

    def abort(*args, **kwargs):
        raise jobs.Cancelled()

    monkeypatch.setattr(pov_sync, "measure", abort)
    with pytest.raises(jobs.Cancelled):
        pov_job.run(prepare(), quiet)

    def replace(*args):
        friend.write_bytes(b"another video")
        return {"offset_s": 1.0, "confidence": 0.8, "anchors": 4}

    monkeypatch.setattr(pov_sync, "measure", replace)
    with pytest.raises(pov.PovError, match="đã thay đổi"):
        pov_job.run(prepare(), quiet)
    assert pov.get(comp, "An")["sync"] is None

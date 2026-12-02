# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import sys
from types import SimpleNamespace
from weakref import ref

import pytest

from contextcut_ai import game_presets, jobs, moments
from contextcut_ai.analysis import audio_events, audio_match, audio_tags, moments_job, video_scan, worker
from contextcut_ai.analysis.events import make_event


@pytest.fixture
def detectors(tmp_path, monkeypatch):
    calls = []
    preset = game_presets.GamePreset(id="thu", name="Game thử")
    preset._directory = tmp_path
    params = {"path": str(tmp_path / "bản ghi.mkv"), "hash": "hash", "companion": str(tmp_path),
              "track_map": [{"index": 1, "role": "mix"}, {"index": 2, "role": "mic"},
                            {"index": 3, "role": "discord"}, {"index": 4, "role": "game"}],
              "game": preset.id, "allow_download": False, "force": False}
    monkeypatch.setattr(game_presets, "load_preset", lambda game: preset)
    monkeypatch.setattr(moments_job.media, "probe", lambda path: SimpleNamespace(duration_s=20.12345, video=True))

    def read(path, index, sr, *, heartbeat):
        assert sr == 16000
        calls.append(("read", index))
        heartbeat()
        return index

    def db(samples, sr, hop_s):
        return samples

    def reaction(db, hop_s, role):
        calls.append(("reaction", role))
        return [make_event("reaction", 1, 2, role=role)]

    def silence(dbs, hop_s):
        calls.append(("silence", tuple(dbs)))
        return [make_event("silence", 3, 8)]

    def tagger(allow_download):
        calls.append(("tagger", allow_download))
        return "tagger"

    def tags(samples, role, instance, *, batch, report):
        assert instance == "tagger"
        calls.append(("tags", role))
        report(0.5)
        report(1)
        return [make_event("laugh", 9, 10, role=role)]

    def match(samples, sr, template, threshold, role, kind, *, event_id, min_gap_s):
        assert (samples, template, role, min_gap_s, threshold) == (4, "mẫu", "game", 5, 0.7)
        calls.append(("template", event_id))
        return [make_event(kind, 11, 12, role=role, event=event_id)]

    def video(path, selected, *, report, template_hits=None):
        calls.append(("video", selected.id, selected.version))
        assert all(spec.detector.type != "audio_template" for spec in selected.events)
        report(0.5)
        return [make_event("scene_cut", 14, 14.5)]

    monkeypatch.setattr(audio_events, "read_audio", read)
    monkeypatch.setattr(audio_events, "loudness_db", db)
    monkeypatch.setattr(audio_events, "reactions", reaction)
    monkeypatch.setattr(audio_events, "silences", silence)
    monkeypatch.setattr(audio_tags, "model_available", lambda allow_download: True)
    monkeypatch.setattr(audio_tags, "Tagger", tagger)
    monkeypatch.setattr(audio_tags, "tag_events", tags)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)))
    monkeypatch.setattr(audio_match, "load_template", lambda path, sr: "mẫu")
    monkeypatch.setattr(audio_match, "template_events", match)
    monkeypatch.setattr(video_scan, "scan", video)
    return params, preset, calls


def add_template(preset):
    preset.events.append(game_presets.EventSpec.model_validate({
        "id": "hù", "kind": "scare", "label": "Tiếng hù",
        "detector": {"type": "audio_template", "role": "game", "template": "mẫu thử.wav"},
    }))
    (game_presets.preset_dir(preset) / "mẫu thử.wav").write_bytes(b"fake")


def run(params):
    return moments_job.run(params, lambda *args, **kwargs: None)


def test_full_run_cache_and_version(detectors):
    params, preset, calls = detectors
    assert worker.KINDS["analyze_moments"] == ("contextcut_ai.analysis.moments_job:run", True)
    result = run(params)
    assert result["moments"] == moments.cache_path(params["companion"], "hash").as_posix()
    assert result["counts"] == {"reaction": 3, "silence": 1, "laugh": 3, "scene_cut": 1}
    assert result["stages_run"] == list(moments.STAGES)
    assert result["timing_s"].keys() == moments.STAGES.keys()
    assert result["skipped"] == []
    data = moments.load(params["companion"], "hash")
    assert set(data) == {"version", "recording", "game", "stages", "skipped", "events"}
    assert data["recording"] == {"path": params["path"], "hash": "hash", "duration_s": 20.123}
    assert data["game"] == preset.id
    assert all(state["done"] and len(state["params_hash"]) == 40 for state in data["stages"].values())
    assert ("silence", (2, 3)) in calls
    assert calls.count(("tagger", False)) == 1
    assert {event["stage"] for event in data["events"]} == {"audio", "tags", "video"}

    calls.clear()
    cached = run(params)
    assert cached["stages_run"] == cached["skipped"] == calls == []
    assert cached["counts"] == result["counts"]
    assert moments.load(params["companion"], "hash") == data

    preset.version += 1
    assert run(params)["stages_run"] == ["video"]
    assert calls == [("video", "thu", 2)]
    updated = moments.load(params["companion"], "hash")
    assert updated["events"] == data["events"]
    for stage in ("audio", "tags", "templates"):
        assert updated["stages"][stage] == data["stages"][stage]
    assert updated["stages"]["video"]["params_hash"] != data["stages"]["video"]["params_hash"]
    assert run(params | {"force": True})["stages_run"] == list(moments.STAGES)


def test_template_specs_and_file_have_separate_cache(detectors):
    params, preset, calls = detectors
    run(params)
    add_template(preset)
    calls.clear()
    result = run(params)
    assert result["stages_run"] == ["templates"]
    assert result["counts"]["scare"] == 1
    assert calls == [("read", 4), ("template", "hù")]
    data = moments.load(params["companion"], "hash")
    hit, = moments.query(data, ["scare"], 11, 12, 0.8, 1)
    assert "stage" not in hit and hit["detail"] == {"event": "hù", "label": "Tiếng hù"}
    (game_presets.preset_dir(preset) / "mẫu thử.wav").write_bytes(b"edited")
    assert run(params)["stages_run"] == ["templates"]
    preset.version += 1
    assert run(params)["stages_run"] == ["templates", "video"]


def test_template_confirmation_and_video_cache_dependency(detectors, monkeypatch):
    params, preset, _ = detectors
    add_template(preset)
    primary, = preset.events
    primary.confirm = game_presets.Confirm(event="witness", within_s=1)
    witness = primary.model_copy(update={"id": "witness", "confirm": game_presets.Confirm(event="text")})
    text = game_presets.EventSpec.model_validate({
        "id": "text", "kind": "scare", "label": "Chữ", "confirm": {"event": "hù"},
        "detector": {"type": "ocr", "rect": [0, 0, 1, 1], "keywords": ["RUN"]},
    })
    preset.events.extend([witness, text])

    def match(*args, event_id, **kwargs):
        starts = (4, 10) if event_id == "hù" else (6,)
        return [make_event("scare", t, t + 1, event=event_id) for t in starts]

    def scan(path, preset, *, report, template_hits):
        assert [(event["detail"]["event"], event["start_s"]) for event in template_hits] == [("hù", 4), ("witness", 6)]
        return []

    monkeypatch.setattr(audio_match, "template_events", match)
    monkeypatch.setattr(video_scan, "scan", scan)
    result = run(params)
    assert result["counts"]["scare"] == 2
    skipped, = result["skipped"]
    assert skipped["detector"] == "audio_template" and "witness" in skipped["reason"] and "text" in skipped["reason"]
    assert run(params)["stages_run"] == []
    (game_presets.preset_dir(preset) / "mẫu thử.wav").write_bytes(b"edited")
    assert run(params)["stages_run"] == ["templates", "video"]


def test_cancel_in_video_preserves_completed_stages(detectors, monkeypatch):
    params, _, calls = detectors
    clock = [0.0]
    reports = []
    original = video_scan.scan
    monkeypatch.setattr(moments_job, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    def video(path, preset, *, report, template_hits=None):
        for t in (0.1, 0.9, 1.0, 1.2, 2.1):
            clock[0] = t
            report(t / 3)
        pytest.fail("Dò hình vẫn tiếp tục sau khi huỷ")

    def cancel(stage, *, progress, eta_s):
        reports.append((clock[0], stage, progress, eta_s))
        if clock[0] > 2:
            raise jobs.Cancelled()

    monkeypatch.setattr(video_scan, "scan", video)
    with pytest.raises(jobs.Cancelled):
        moments_job.run(params, cancel)
    assert [stamp for stamp, *_ in reports] == [0, 1.0, 2.1]
    assert [progress for _, _, progress, _ in reports] == pytest.approx([0, 2 / 3, 0.85])
    data = moments.load(params["companion"], "hash")
    assert list(data["stages"]) == ["audio", "tags", "templates"]
    assert moments.incomplete(data)[0]["detector"] == "video"
    assert all(stage["done"] for stage in data["stages"].values())

    calls.clear()
    monkeypatch.setattr(video_scan, "scan", original)
    assert run(params)["stages_run"] == ["video"]
    assert calls == [("video", "thu", 1)]


def test_single_mix_and_missing_model(detectors, monkeypatch):
    params, preset, calls = detectors
    add_template(preset)
    params["track_map"] = [{"index": 1, "role": "mix"}]
    monkeypatch.setattr(audio_tags, "model_available", lambda allow_download: False)
    result = run(params)
    assert result["stages_run"] == list(moments.STAGES)
    assert result["counts"] == {"reaction": 1, "silence": 1, "scene_cut": 1}
    assert calls == [("read", 1), ("reaction", "mix"), ("silence", (1,)), ("video", "thu", 1)]
    tags, template = result["skipped"]
    assert tags["detector"] == "tags" and audio_tags.MODEL_ID in tags["reason"] and "350 MB" in tags["reason"]
    assert template["detector"] == "audio_template" and "thiếu track" in template["reason"] and "game" in template["reason"]
    assert moments.incomplete(moments.load(params["companion"], "hash")) == result["skipped"]
    monkeypatch.setattr(audio_tags, "model_available", lambda allow_download: True)
    updated = run(params)
    assert updated["stages_run"] == ["tags"] and updated["skipped"] == [template]
    assert calls[-2:] == [("read", 1), ("tags", "mix")]


@pytest.mark.parametrize(("cuda_available", "fail"), [(True, False), (True, True), (False, False)])
def test_tags_releases_tagger_and_cuda_cache(detectors, monkeypatch, cuda_available, fail):
    params, _, _ = detectors
    calls = []
    tagger_ref = None
    expected = make_event("laugh", 9, 10, role="mic")

    class Tagger:
        def __init__(self, allow_download):
            nonlocal tagger_ref
            tagger_ref = ref(self)

    def tags(samples, role, tagger, **kwargs):
        assert tagger_ref() is tagger
        calls.append("tags")
        if fail:
            raise RuntimeError("Lỗi dò tiếng cười")
        return [expected]

    def collect():
        assert tagger_ref() is None
        calls.append("gc.collect")

    cuda = SimpleNamespace(is_available=lambda: cuda_available,
                           empty_cache=lambda: calls.append("cuda.empty_cache"))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    monkeypatch.setattr(moments_job, "gc", SimpleNamespace(collect=collect))
    monkeypatch.setattr(audio_tags, "Tagger", Tagger)
    monkeypatch.setattr(audio_tags, "tag_events", tags)

    args = (params["path"], [(2, "mic")], False, lambda fraction: None)
    if fail:
        with pytest.raises(RuntimeError, match="Lỗi dò tiếng cười"):
            moments_job._tags(*args)
    else:
        assert moments_job._tags(*args) == ([expected], [])

    assert calls == ["tags", "gc.collect"] + (["cuda.empty_cache"] if cuda_available else [])


def test_query_overlap_score_kind_and_limit():
    data = {"events": [make_event("laugh", 1, 2, score=0.9),
                       make_event("laugh", 2, 3, 2.4, score=0.9),
                       make_event("laugh", 2.2, 2.8, 2.3, score=0.9),
                       make_event("laugh", 2, 3, score=0.4),
                       make_event("reaction", 3, 4, score=1)]}
    assert [event["peak_s"] for event in moments.query(data, ["laugh"], 2, 3, 0.5, 2)] == [2.3, 2.4]
    assert moments.query(data, None, 3, 3, 0, None) == []


def test_nearby_speech_uses_word_overlap_and_caps_length():
    event = make_event("laugh", 5, 6)
    words = [{"start": 1.5, "end": 2, "w": "trước"},
             {"start": 1.99, "end": 2.001, "w": "Giao"},
             {"start": 3, "end": 4, "w": "ă" * 200},
             {"start": 9, "end": 9.5, "w": "sau"}]
    assert moments.nearby_speech(words, event, 60, None) == "Giao " + "ă" * 154 + "…"

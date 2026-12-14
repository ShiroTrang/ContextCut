# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import pytest

from contextcut_ai import cutcheck, moments, trackmap, transcript
from contextcut_ai.pov_edit import CutEdge

FPS = 30
RECORDINGS = {"4": "quay.mkv"}


def insert(in_f=0, out_f=200, **fields):
    return {"type": "insert_clip", "source": "4", "in_f": in_f, "out_f": out_f} | fields


def segment(track, word, start, end):
    return {"track": track, "text": word, "words": [{"w": word, "start": start / FPS, "end": end / FPS}]}


@pytest.fixture
def check(tmp_path, monkeypatch):
    info = {"path": "quay.mkv", "file_hash": "hash",
            "track_map": [{"index": index, "role": role}
                          for index, role in enumerate(["mic", "discord", "mix", "game"])]}
    segments = [segment(0, "khoan", 100, 130), segment(1, "nè", 110, 125),
                segment(2, "rồi", 150, 165), segment(3, "chạy", 300, 330)]
    monkeypatch.setattr(trackmap.RecordingStore, "get", lambda _, source: info if source == "4" else None)
    monkeypatch.setattr(transcript, "load", lambda *_: {"segments": segments})
    monkeypatch.setattr(moments, "load", lambda *_: {"events": []})

    def run(*ops, **kwargs):
        return cutcheck.check(list(ops), RECORDINGS, tmp_path, FPS, **kwargs)

    return run


@pytest.mark.parametrize("field", ["in_f", "out_f"])
def test_cut_mid_word(check, field):
    [error] = check(insert(**{field: 105}))["errors"]
    assert error == {"op_index": 0, "field": field, "code": "cut_mid_word",
                     "message": "Cắt giữa từ «khoan».", "suggest_f": 130}


@pytest.mark.parametrize("edge", [115, 115.0])
def test_word_end_suggestion(check, monkeypatch, edge):
    monkeypatch.setattr(transcript, "load", lambda *_: {"segments": [segment(0, "khoan", 100, 130)]})
    [error] = check(insert(in_f=edge))["errors"]
    assert error["code"] == "cut_mid_word" and error["suggest_f"] == 130


def test_checks_discord_and_mix(check):
    first, second = check(insert(in_f=115), insert(in_f=155, out_f=230))["errors"]
    assert first["suggest_f"] == 125 and "nè" in first["message"]
    assert second["suggest_f"] == 165 and "rồi" in second["message"]


def test_checks_every_transcribed_track(check):
    # Track game chỉ có trong transcript khi người dùng chọn phiên âm (voice trong game).
    [error] = check(insert(in_f=315, out_f=400))["errors"]
    assert error["suggest_f"] == 330 and "chạy" in error["message"]


@pytest.mark.parametrize("edge", [99, 101, 102, 128, 129, 130])
def test_word_edge_tolerance(check, edge):
    assert check(insert(in_f=edge))["errors"] == []


@pytest.mark.parametrize("kind", ["laugh", "scream"])
def test_cut_mid_reaction(check, monkeypatch, kind):
    monkeypatch.setattr(moments, "load", lambda *_: {"events": [{"kind": kind, "start_s": 7, "end_s": 8}]})
    assert check(insert(out_f=212), insert(out_f=238))["errors"] == []
    [error] = check(insert(out_f=225))["errors"]
    assert error["code"] == "cut_mid_reaction" and error["suggest_f"] == 240


def test_minimum_shot_length(check):
    shot = insert(out_f=30)
    [error] = check(shot)["errors"]
    assert error["code"] == "shot_too_short"
    assert check(insert(out_f=45)) == check(shot, montage=True) == {"errors": [], "warnings": []}
    assert check(insert(in_f=115), montage=True)["errors"][0]["code"] == "cut_mid_word"


def test_allow_cut(check):
    result = check(insert(in_f=105, out_f=135, allow_cut="che chuyển cảnh"))
    assert result["errors"] == []
    assert [w["code"] for w in result["warnings"]] == ["cut_mid_word", "shot_too_short"]
    assert all("«che chuyển cảnh»" in w["message"] for w in result["warnings"])


@pytest.mark.parametrize("reason", ["", "  ", True])
def test_allow_cut_requires_reason(check, reason):
    assert check(insert(out_f=30, allow_cut=reason))["errors"][0]["code"] == "shot_too_short"


@pytest.mark.parametrize(("module", "code"), [(transcript, "missing_transcript"), (moments, "missing_moments")])
def test_missing_analysis_warns_once_per_recording(check, monkeypatch, module, code):
    monkeypatch.setattr(module, "load", lambda *_: None)
    result = check(insert(), insert(), insert(out_f=30, source="ảnh"))
    assert result["errors"] == []
    [warning] = result["warnings"]
    assert warning["op_index"] == 0 and warning["code"] == code


def test_silent_clip_skips_word_and_reaction_checks(check, monkeypatch):
    monkeypatch.setattr(moments, "load", lambda *_: {"events": [{"kind": "scream", "start_s": 7, "end_s": 8}]})
    assert check(insert(in_f=115, out_f=225, audio=False), montage=True) == {"errors": [], "warnings": []}
    assert {e["code"] for e in check(insert(in_f=115, out_f=225), montage=True)["errors"]} == {"cut_mid_word",
                                                                                               "cut_mid_reaction"}


def test_pov_review_dialogue_between_words(check, monkeypatch):
    line = segment(0, "Từ từ", 100, 130)
    line["words"] = segment(0, "Từ", 100, 108)["words"] + segment(0, "từ", 125, 130)["words"]
    monkeypatch.setattr(transcript, "load", lambda *_: {"segments": [line]})
    placeholder = dict(type="pov_placeholder", pov="Hằng", start_f=16, end_f=80)
    result = check(placeholder, pov_edges={0: [CutEdge("start_f", "4", 116, True, 200)]})
    assert result["errors"] == []
    [warning] = result["warnings"]
    assert warning["code"] == "review_pov_dialogue" and warning["field"] == "start_f"

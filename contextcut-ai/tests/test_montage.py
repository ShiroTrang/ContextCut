# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from fractions import Fraction

import pytest

from contextcut_ai.montage import Moment, plan

BEATS = [{"t": i / 2, "strength": 1, "downbeat": i % 4 == 0} for i in range(32)]
DURATIONS = {"4": 1000}


@pytest.mark.parametrize("fps", [Fraction(60), Fraction(60000, 1001), Fraction(30)])
@pytest.mark.parametrize("music_in", [Fraction(0), Fraction(3, 2)])
def test_cuts_follow_beats_and_keys(fps, music_in):
    moments = [Moment(recording="4", key_f=120 + i, note="Cú ngã") for i in range(4)]
    result = plan(moments, BEATS, fps, 100, music_in, source_durations=DURATIONS, music_source="9",
                  music_extra_f=20, music_gain_db=-3)
    assert not result["warnings"]
    assert len(result["shots"]) == len(moments) == 4
    for i, cut in enumerate(result["cuts_f"]):
        ideal = 100 + i * fps
        assert abs(ideal - cut) <= (0 if fps == 60 else 1)
    for moment, shot, op in zip(moments, result["shots"], result["ops"]):
        assert shot["key_at_f"] == shot["at_f"] + moment.key_f - shot["in_f"]
        assert shot["key_at_f"] < shot["end_f"]
        assert shot["out_f"] - shot["in_f"] == shot["end_f"] - shot["at_f"]
        assert op["reason"] == "Cú ngã" and not op["audio"]
    assert result["music"] == {"at_f": 100, "in_f": round(music_in * fps),
                               "out_f": round(music_in * fps) + result["cuts_f"][-1] - 100 + 20}
    assert result["ops"][-1] == {"type": "add_music", "source": "9", "gain_db": -3, **result["music"]}


def test_mid_song_between_beats():
    result = plan([Moment(source="4", key_f=90)], BEATS, Fraction(60), 100, 1.25, source_durations=DURATIONS)
    assert result["cuts_f"] == [115, 175] and not result["warnings"]
    # Nhạc vào ở 1.25 s nhưng phách đầu ở 1.5 s: clip nhạc đặt tại 115 phải phát đúng 1.5 s (frame nguồn 90) ở đó.
    assert result["music"] == {"at_f": 115, "in_f": 90, "out_f": 150}


@pytest.mark.parametrize("moment,lead,tail,fitted", [
    (Moment(source="4", key_f=10), 2, 1, (0, 3)),
    (Moment(source="4", key_f=960, src_end_f=995), 1, 3, (3, 1)),
])
def test_reassign_cells_at_source_bounds(moment, lead, tail, fitted):
    result = plan([moment], BEATS, Fraction(60), 0, 0, lead_units=lead, tail_units=tail, source_durations=DURATIONS)
    shot, = result["shots"]
    assert (shot["lead_units"], shot["tail_units"]) == fitted
    assert result["cuts_f"] == [0, (lead + tail) * 30]
    assert result["warnings"]


def test_impossible_bounds_drop_only_that_moment():
    moments = [Moment(source="4", key_f=50, src_start_f=40, src_end_f=70), Moment(source="4", key_f=150)]
    result = plan(moments, BEATS, Fraction(60), 10, 0, source_durations=DURATIONS)
    assert len(result["warnings"]) == 1
    assert [shot["moment_index"] for shot in result["shots"]] == [1]
    assert result["cuts_f"] == [10, 70]


def test_short_shot_extends_tail_and_exhausted_grid_drops_remaining_moments():
    moments = [Moment(source="4", key_f=120)] * 3
    result = plan(moments, BEATS[:6], Fraction(60), 0, 0, min_shot_s=1.25, source_durations=DURATIONS)
    shot, = result["shots"]
    assert result["cuts_f"] == [0, 90]
    assert shot["tail_units"] == 2 and shot["lead_units"] == 1
    assert "bỏ 2" in result["warnings"][-1]


@pytest.mark.parametrize("unit,step", [("downbeat", 120), (2, 60)])
def test_subsampled_grid(unit, step):
    moments = [Moment(source="4", key_f=150), Moment(source="4", key_f=151)]
    result = plan(moments, BEATS, Fraction(60), 0, 0, unit, source_durations=DURATIONS)
    assert result["cuts_f"] == [0, step * 2, step * 4]
    assert result["shots"][0]["out_f"] > result["shots"][1]["in_f"]

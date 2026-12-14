# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from fractions import Fraction
from pathlib import Path

import pytest

from contextcut_ai.analysis import pov_visual as visual


def test_edge_requires_visible_lead_and_sustained_black():
    values = [16] * 20 + [40] * 30 + [16] * 14 + [30] * 22 + [17] * 15
    assert visual._edges(list(enumerate(values)), Fraction(60), 500) == [586]
    assert visual._windows([(0, 45), (2, 16), (4, 16), (6, 80), (12, 16)]) == [2]


@pytest.mark.parametrize("shift", [-301, 340])
def test_refine_uses_visual_edge_not_voice_latency(monkeypatch, shift):
    main, friend = Path("A"), Path("B")
    fps = Fraction(30000, 1001)
    starts = [1000, 2100, 4000, 7400, 10000]

    def sample(path, report, *, start=None, fps=fps):
        if start is None:
            return [(i / fps + dt, value) for i in starts for dt, value in [(-1, 50), (1, 16)]]
        positions = [i + (shift if path == friend else 0) for i in starts]
        return [(i / fps, 16 if any(0 <= i - s < 30 for s in positions) else 60)
                for i in range(round(start * fps), round((start + 5) * fps))]

    monkeypatch.setattr(visual, "_luma", sample)
    result = visual.refine(main, friend, float(shift / fps) + 0.18, fps, lambda *a, **kw: None)
    assert result["offset_s"] == pytest.approx(shift / fps)
    assert len(result["visual_anchors"]) == 5
    assert not result["visual_rejected"]


def test_one_isolated_solo_fade_with_stable_ends():
    offsets = [90, 89, 90, 86, 91, 90, 90]
    pairs = [(i * 1800, i * 1800 + offset) for i, offset in enumerate(offsets)]
    result = visual._agree(pairs, Fraction(60))
    assert result["offset_s"] == 1.5
    assert result["visual_rejected"] == [{"main_f": 5400, "friend_f": 5486}]


@pytest.mark.parametrize("offsets", [[4, 4, 4], [4, 4, 4, 7, 7, 7], [4, 4, 4, 4, 4, 4, 6],
                                     [1, 2, 3, 4, 5, 6, 7], [5, 5, 8, 8, 5, 5, 5, 5]])
def test_refuse_drift_weak_support_or_multiple_clusters(offsets):
    with pytest.raises(visual.NoMatch):
        visual._agree([(i * 1800, i * 1800 + d) for i, d in enumerate(offsets)], Fraction(60))
    with pytest.raises(visual.NoMatch):
        visual._agree([(i * 200, i * 200 + 5) for i in range(6)], Fraction(60))

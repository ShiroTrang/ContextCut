# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from contextcut_ai.analysis.audio_tags import MODEL_ID, MODEL_SIZE_MB, ModelMissing, Tagger, model_available, tag_events


class FakeTagger:
    labels = ["Chuckle, chortle", "Giggle", "Children shouting", "Music"]

    def __init__(self):
        self.calls = []

    def predict(self, batch):
        self.calls.append(batch)
        scores = np.array([[0.12, 0.1, 0.1, 0.9],
                           [0.3, 0.8, 0.1, 0.9],
                           [0.119, 0.1, 0.1, 0.9],
                           [0.1, 0.1, 0.13, 0.9]])
        indices = [int(window[0]) for window in batch]
        return scores[indices]


def test_tag_events_merge_across_batches_and_pad_end():
    sr = 16000
    tagger = FakeTagger()
    samples = np.repeat(np.arange(5, dtype=np.float32), sr)[:4 * sr + sr // 2]
    progress = []
    laugh, scream = tag_events(samples, "discord", tagger, batch=1, report=progress.append)
    assert progress == [0.25, 0.5, 0.75, 1.0]
    assert [(event["kind"], event["start_s"], event["end_s"], event["peak_s"], event["score"])
            for event in (laugh, scream)] == [("laugh", 0, 3, 2, 0.8), ("scream", 3, 4.5, 4, 0.13)]
    assert laugh["detail"] == {"label": "Giggle"}
    assert scream["detail"] == {"label": "Children shouting"}
    assert scream["role"] == "discord"
    last, = tagger.calls[-1]
    assert last.shape == (2 * sr,)
    assert last[-sr // 2:].sum() == 0
    assert tag_events(samples, "mic", FakeTagger(), thresholds={"scream": 0.7}) == []
    assert tag_events(np.array([]), "mix", tagger) == []


def test_model_available_uses_cache_only(monkeypatch):
    files = {"config.json", "preprocessor_config.json"}
    missing = object()

    def try_cache(repo_id, filename):
        assert repo_id == MODEL_ID
        return filename if filename in files else missing

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(try_to_load_from_cache=try_cache))
    assert not model_available(allow_download=True)
    files.add("pytorch_model.bin")
    assert model_available()


def test_missing_model_message(monkeypatch):
    def missing(*args, **kwargs):
        assert kwargs["local_files_only"] is True
        raise OSError("cache miss")

    loaded = SimpleNamespace(from_pretrained=missing)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(ASTFeatureExtractor=loaded,
                                                                   ASTForAudioClassification=loaded))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(device=lambda device: device))
    with pytest.raises(ModelMissing, match=f"{MODEL_ID}.*{MODEL_SIZE_MB}.*allow_download=true"):
        Tagger(device="cpu")


@pytest.mark.slow
def test_real_tagger():
    if not model_available():
        pytest.skip("Chưa có model AudioSet trong cache")
    pytest.importorskip("torch", exc_type=ImportError)
    pytest.importorskip("transformers", exc_type=ImportError)
    tagger = Tagger(device="cpu")
    scores = tagger.predict([np.zeros(32000, dtype=np.float32)])
    assert len(tagger.labels) == 527
    assert scores.shape == (1, 527)
    assert ((scores >= 0) & (scores <= 1)).all()

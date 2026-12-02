# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Tìm tiếng cười và tiếng la bằng model AudioSet."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .events import Event, make_event

MODEL_ID = "MIT/ast-finetuned-audioset-10-10-0.4593"
MODEL_SIZE_MB = 350
SAMPLE_RATE = 16000
LABELS = {
    "laugh": {"Laughter", "Giggle", "Snicker", "Belly laugh", "Chuckle, chortle", "Baby laughter"},
    "scream": {"Screaming", "Shout", "Yell", "Children shouting"},
}
DEFAULT_THRESHOLDS = {"laugh": 0.12, "scream": 0.12}


class ModelMissing(RuntimeError):
    def __init__(self) -> None:
        super().__init__(f"Chưa có model {MODEL_ID} (~{MODEL_SIZE_MB} MB) trong cache. "
                         "Gọi lại với allow_download=true khi người dùng đồng ý.")


def model_available(allow_download: bool = False) -> bool:
    """Chỉ kiểm cache Hugging Face, kể cả khi người dùng cho phép tải."""
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return False

    def cached(filename: str) -> bool:
        return isinstance(try_to_load_from_cache(MODEL_ID, filename), str)

    return (cached("config.json") and cached("preprocessor_config.json")
            and (cached("model.safetensors") or cached("pytorch_model.bin")))


class Tagger:
    labels: list[str]

    def __init__(self, device: str | None = None, allow_download: bool = False):
        import torch
        from transformers import ASTFeatureExtractor, ASTForAudioClassification

        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        try:
            self.extractor = ASTFeatureExtractor.from_pretrained(MODEL_ID, local_files_only=not allow_download)
            self.model = ASTForAudioClassification.from_pretrained(MODEL_ID, local_files_only=not allow_download)
        except OSError as exc:
            raise ModelMissing() from exc
        # Nạp trên CPU trước để tránh giữ hai bản trọng số trên GPU.
        self.model.to(self.device)
        if self.device.type == "cuda":
            self.model.half()
        self.model.eval()
        self.labels = [self.model.config.id2label[i] for i in range(self.model.config.num_labels)]

    def predict(self, batch: list[np.ndarray]) -> np.ndarray:
        import torch

        inputs = self.extractor(batch, sampling_rate=SAMPLE_RATE, return_tensors="pt")
        values = inputs.input_values.to(device=self.device, dtype=self.model.dtype)
        with torch.inference_mode():
            return self.model(input_values=values).logits.float().sigmoid().cpu().numpy()


def tag_events(samples16k: np.ndarray, role: str, tagger: Tagger, win_s: float = 2.0, hop_s: float = 1.0,
               batch: int = 32, thresholds: dict[str, float] | None = None,
               report: Callable[[float], None] | None = None) -> list[Event]:
    if not len(samples16k):
        return []
    win, hop = round(win_s * SAMPLE_RATE), round(hop_s * SAMPLE_RATE)
    if min(win, hop, batch) < 1:
        raise ValueError("Cửa sổ, bước và cỡ lô AudioSet phải lớn hơn 0")
    starts = range(0, len(samples16k), hop)
    # Dừng ở cửa sổ đầu tiên đã chạm cuối, chỉ đệm cửa sổ đó.
    count = min(len(starts), (max(0, len(samples16k) - win) + hop - 1) // hop + 1)
    starts = starts[:count]
    levels = DEFAULT_THRESHOLDS if thresholds is None else thresholds
    columns = {kind: [i for i, label in enumerate(tagger.labels) if label in labels]
               for kind, labels in LABELS.items() if kind in levels}
    columns = {kind: indices for kind, indices in columns.items() if indices}
    if not columns:
        return []

    events: list[Event] = []
    active: dict[str, tuple[float, Event]] = {}
    for offset in range(0, count, batch):
        batch_starts = starts[offset:offset + batch]
        windows = []
        for start in batch_starts:
            window = samples16k[start:start + win]
            if len(window) < win:
                window = np.pad(window, (0, win - len(window)))
            windows.append(window)

        probabilities = tagger.predict(windows)
        for start, row in zip(batch_starts, probabilities, strict=True):
            start_s = start / SAMPLE_RATE
            end_s = min(start + win, len(samples16k)) / SAMPLE_RATE
            for kind, indices in columns.items():
                index = indices[int(row[indices].argmax())]
                score = float(row[index])
                if score < levels[kind]:
                    if kind in active:
                        events.append(active.pop(kind)[1])
                    continue
                previous_score, previous = active.get(kind, (-1.0, None))
                if previous is None or score > previous_score:
                    event_start = start_s if previous is None else previous["start_s"]
                    peak_s = min((start + win / 2) / SAMPLE_RATE, end_s)
                    event = make_event(kind, event_start, end_s, peak_s, score, role, label=tagger.labels[index])
                    active[kind] = (score, event)
                else:
                    previous["end_s"] = round(end_s, 3)
        if report is not None:
            report((offset + len(batch_starts)) / count)

    events.extend(event for _, event in active.values())
    return sorted(events, key=lambda event: event["start_s"])

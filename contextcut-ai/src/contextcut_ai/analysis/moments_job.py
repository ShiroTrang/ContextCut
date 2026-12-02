# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Phân tích bản ghi và lưu kết quả độc lập theo giai đoạn."""

from __future__ import annotations

import gc
import hashlib
import json
import time
import traceback
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import game_presets, media, moments
from .events import Event, is_confirmed

STAGE_VERSION = {"audio": 2, "tags": 2, "templates": 1, "video": 2}
STAGE_WEIGHT = {"audio": 0.15, "tags": 0.25, "templates": 0.1, "video": 0.5}
SKIP_DETECTOR = {"tags": "tags", "templates": "audio_template", "video": "video"}
SPEECH_ROLES = {"mic", "discord", "mix"}
SAMPLE_RATE = 16000
HOP_S = 0.05
TAG_BATCH = 8

StageProgress = Callable[[float], None]
Track = tuple[int, str]
Skipped = dict[str, str]


def _params_hash(stage: str, **params: Any) -> str:
    payload = json.dumps({"stage_version": STAGE_VERSION[stage], **params}, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _audio(path: str, tracks: list[Track], progress: StageProgress) -> list[Event]:
    from . import audio_events

    events = []
    voice, mix = [], []
    for i, (index, role) in enumerate(tracks):
        fraction = i / len(tracks)
        progress(fraction)
        samples = audio_events.read_audio(path, index, SAMPLE_RATE, heartbeat=lambda: progress(fraction))
        db = audio_events.loudness_db(samples, SAMPLE_RATE, hop_s=HOP_S)
        del samples
        events.extend(audio_events.reactions(db, HOP_S, role=role))
        (mix if role == "mix" else voice).append(db)
    events.extend(audio_events.silences(voice or mix, HOP_S))
    return events


def _tags(path: str, tracks: list[Track], allow_download: bool, progress: StageProgress
          ) -> tuple[list[Event], list[Skipped]]:
    from . import audio_events, audio_tags

    if not tracks:
        return [], []
    if not allow_download and not audio_tags.model_available(False):
        return [], [{"detector": "tags", "reason": str(audio_tags.ModelMissing())}]

    import torch

    tagger = None
    try:
        try:
            tagger = audio_tags.Tagger(allow_download=allow_download)
        except audio_tags.ModelMissing as exc:
            if allow_download:
                raise
            return [], [{"detector": "tags", "reason": str(exc)}]

        events = []
        for i, (index, role) in enumerate(tracks):
            fraction = i / len(tracks)
            progress(fraction)
            samples = audio_events.read_audio(path, index, SAMPLE_RATE, heartbeat=lambda: progress(fraction))
            events.extend(audio_tags.tag_events(samples, role, tagger, batch=TAG_BATCH,
                                               report=lambda p: progress((i + p) / len(tracks))))
            del samples
        return events, []
    except BaseException as exc:
        # Biến cục bộ trong traceback có thể giữ tagger và tensor trên GPU.
        traceback.clear_frames(exc.__traceback__)
        raise
    finally:
        del tagger
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def _templates(path: str, tracks: list[Track], specs: list[tuple[game_presets.EventSpec, Path]],
               progress: StageProgress) -> tuple[list[Event], list[Skipped]]:
    from . import audio_events, audio_match

    events, skipped = [], []
    template_ids = {spec.id for spec, _ in specs}
    confirmations: dict[str, game_presets.Confirm] = {}
    witnesses: dict[str, list[Event]] = defaultdict(list)
    roles = {role for _, role in tracks}
    for spec, template_path in specs:
        detector = spec.detector
        if spec.confirm is not None:
            if spec.confirm.event in template_ids:
                confirmations[spec.id] = spec.confirm
            else:
                skipped.append({"detector": "audio_template",
                                "reason": f"Bỏ qua xác nhận cho mẫu {spec.id!r} vì {spec.confirm.event!r} "
                                          "không phải mẫu âm thanh."})
        if detector.role not in roles:
            skipped.append({"detector": "audio_template",
                            "reason": f"Bỏ qua mẫu {spec.id!r} vì bản ghi thiếu track vai trò {detector.role!r}."})
        elif not template_path.is_file():
            skipped.append({"detector": "audio_template", "reason": f"Không tìm thấy mẫu âm thanh {template_path}."})
    for i, (index, role) in enumerate(tracks):
        available = [(spec, template_path) for spec, template_path in specs
                     if spec.detector.role == role and template_path.is_file()]
        if not available:
            continue
        fraction = i / len(tracks)
        progress(fraction)
        samples = audio_events.read_audio(path, index, SAMPLE_RATE, heartbeat=lambda: progress(fraction))
        for j, (spec, template_path) in enumerate(available):
            progress((i + j / len(available)) / len(tracks))
            template = audio_match.load_template(template_path, SAMPLE_RATE)
            hits = audio_match.template_events(samples, SAMPLE_RATE, template, spec.detector.threshold, role,
                                               spec.kind, event_id=spec.id, min_gap_s=spec.min_gap_s)
            for hit in hits:
                hit["detail"]["label"] = spec.label
                hit["score"] = round(hit["score"] * spec.score, 3)
            witnesses[spec.id].extend(hits)
            events.extend(hits)
        del samples
    kept = []
    for hit in events:
        confirm = confirmations.get(hit["detail"]["event"])
        if confirm is None or is_confirmed(hit, witnesses[confirm.event], confirm.within_s):
            kept.append(hit)
    return kept, skipped


def run(params: dict[str, Any], report: Callable[..., None]) -> dict[str, Any]:
    from . import audio_tags, video_scan

    path, file_hash, companion = params["path"], params["hash"], params["companion"]
    allow_download = params.get("allow_download", False)
    preset = (game_presets.load_preset(params["game"]) if params.get("game")
              else game_presets.GamePreset(id="", name=""))
    probe = media.probe(path)
    out = moments.cache_path(companion, file_hash)
    previous = moments.load(companion, file_hash)
    data = {"version": 1, "recording": {"path": path, "hash": file_hash, "duration_s": round(probe.duration_s, 3)},
            "game": preset.id or None, "stages": {}, "skipped": [], "events": []}
    if previous is not None and previous.get("version") == data["version"]:
        for key in ("stages", "skipped", "events"):
            data[key] = previous[key]

    tracks = sorted({(entry["index"], entry["role"]) for entry in params["track_map"]})
    speech = [track for track in tracks if track[1] in SPEECH_ROLES]
    templates = [(spec, game_presets.preset_dir(preset) / spec.detector.template) for spec in preset.events
                 if isinstance(spec.detector, game_presets.AudioTemplateDetector)]
    template_roles = {spec.detector.role for spec, _ in templates}
    game_tracks = [track for track in tracks if track[1] in template_roles]
    video_preset = preset.model_copy(update={"events": [spec for spec in preset.events
                                                       if spec.detector.type != "audio_template"]})
    template_ids = {spec.id for spec, _ in templates}
    video_needs_templates = any(spec.confirm is not None and spec.confirm.event in template_ids
                                for spec in video_preset.events)
    hashes = {
        "audio": _params_hash("audio", tracks=speech, sample_rate=SAMPLE_RATE, hop_s=HOP_S),
        "tags": _params_hash("tags", tracks=speech, sample_rate=SAMPLE_RATE, model=audio_tags.MODEL_ID,
                             thresholds=audio_tags.DEFAULT_THRESHOLDS, batch=TAG_BATCH, allow_download=allow_download),
        "templates": _params_hash("templates", tracks=game_tracks, sample_rate=SAMPLE_RATE,
                                  preset=[preset.id, preset.version] if templates else None,
                                  specs=[{"spec": spec.model_dump(mode="json"), "path": str(p),
                                          "hash": media.fast_hash(p) if game_tracks and p.is_file() else None}
                                         for spec, p in templates]),
    }
    hashes["video"] = _params_hash("video", preset=[preset.id, preset.version], scan=preset.scan.model_dump(mode="json"),
                                  specs=[spec.model_dump(mode="json") for spec in video_preset.events],
                                  templates=hashes["templates"] if video_needs_templates else None)
    # Gỡ kết quả cũ khi tham số đổi, để truy vấn trong lúc chạy thấy đúng các giai đoạn còn dùng được.
    invalid = {stage for stage, state in data["stages"].items()
               if state["params_hash"] != hashes.get(stage)}
    if invalid:
        data["stages"] = {stage: state for stage, state in data["stages"].items() if stage not in invalid}
        data["events"] = [event for event in data["events"] if event["stage"] not in invalid]
        data["skipped"] = [item for item in data["skipped"]
                           if item["detector"] not in {SKIP_DETECTOR.get(stage) for stage in invalid}]
    if previous is not None and data != previous:
        moments.save(out, data)

    started = time.monotonic()
    last_report = float("-inf")
    offset = 0.0
    timing = {}
    for stage, weight in STAGE_WEIGHT.items():
        stage_offset = offset
        offset += weight
        state = data["stages"].get(stage)
        if state and state["done"] and not params.get("force", False):
            continue
        stage_started = time.monotonic()

        def progress(fraction: float) -> None:
            nonlocal last_report
            now = time.monotonic()
            if now - last_report < 1:
                return
            overall = min(1.0, stage_offset + weight * fraction)
            eta = (now - stage_started) * (1 - overall) / (weight * fraction) if fraction else None
            report(moments.STAGES[stage], progress=overall, eta_s=eta)
            last_report = now

        progress(0)
        skipped: list[Skipped] = []
        if stage == "audio":
            events = _audio(path, speech, progress)
        elif stage == "tags":
            events, skipped = _tags(path, speech, allow_download, progress)
        elif stage == "templates":
            events, skipped = _templates(path, game_tracks, templates, progress)
        elif probe.video is not None:
            template_hits = None
            if video_needs_templates:
                template_hits = [event for event in data["events"] if event["stage"] == "templates"]
            events = video_scan.scan(path, video_preset, report=progress, template_hits=template_hits)
        else:
            events = []
            skipped = [{"detector": "video", "reason": "Bản ghi không có hình để quét."}]
        progress(1)

        # Mẫu thiếu track không đổi cho tới khi người dùng sửa sơ đồ. Model có thể được thêm giữa hai lần chạy.
        data["stages"][stage] = {"params_hash": hashes[stage], "done": not (stage == "tags" and skipped)}
        data["skipped"] = [item for item in data["skipped"] if item["detector"] != SKIP_DETECTOR.get(stage)] + skipped
        data["events"] = [event for event in data["events"] if event["stage"] != stage]
        data["events"].extend(event | {"stage": stage} for event in events)
        moments.save(out, data)
        timing[stage] = round(time.monotonic() - stage_started, 3)

    return {"moments": out.as_posix(), "counts": dict(Counter(event["kind"] for event in data["events"])),
            "skipped": data["skipped"], "stages_run": list(timing), "timing_s": timing}

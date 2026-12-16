# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
from types import SimpleNamespace

import pytest

from contextcut_ai.analysis import asr

hub = pytest.importorskip("huggingface_hub")


def windows_error(code):
    error = OSError("mock Hugging Face cache error")
    error.winerror = code
    return error


def test_windows_snapshot_retries_symlink_error_and_reports_progress(monkeypatch):
    monkeypatch.setattr(asr, "os", SimpleNamespace(name="nt"))
    model = asr.MODELS["large-v3"]
    calls = []
    events = []

    def snapshot(repo, *, max_workers, tqdm_class):
        calls.append((repo, max_workers))
        if len(calls) == 1:
            raise windows_error(1314)
        assert list(tqdm_class(["config.json", "model.bin"], disable=True)) == ["config.json", "model.bin"]
        return "mock-cache"

    monkeypatch.setattr(hub, "snapshot_download", snapshot)
    assert model.locate(allow_download=True, report=events.append) == "mock-cache"
    assert calls == [(model.repo, 1), (model.repo, 1)]
    assert events == [
        "Đang tải large-v3 · 0/2 tệp",
        "Đang tải large-v3 · 1/2 tệp",
        "Đang tải large-v3 · 2/2 tệp",
        "Đang nạp large-v3",
    ]


@pytest.mark.parametrize(("code", "attempts"), [(1314, 2), (5, 1)])
def test_windows_snapshot_retry_is_bounded_and_specific(monkeypatch, code, attempts):
    monkeypatch.setattr(asr, "os", SimpleNamespace(name="nt"))
    model = asr.MODELS["large-v3"]
    errors = []

    def snapshot(repo, *, max_workers):
        assert (repo, max_workers) == (model.repo, 1)
        errors.append(windows_error(code))
        raise errors[-1]

    monkeypatch.setattr(hub, "snapshot_download", snapshot)
    with pytest.raises(OSError) as raised:
        model.locate(allow_download=True)
    assert len(errors) == attempts
    assert raised.value is errors[-1]


def test_windows_snapshot_offline_uses_existing_hub_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(asr, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(hub.constants, "HF_HUB_CACHE", str(tmp_path))
    repo_cache = tmp_path / "models--Systran--faster-whisper-large-v3"
    (repo_cache / "refs").mkdir(parents=True)
    revision = "a" * 40
    (repo_cache / "refs" / "main").write_text(revision, encoding="utf-8")
    snapshot = repo_cache / "snapshots" / revision
    snapshot.mkdir(parents=True)
    for filename in asr.CT2_FILES:
        (snapshot / filename).write_bytes(b"fixture")

    def repo_info(*args, **kwargs):
        pytest.fail("Offline model lookup tried to access the Hugging Face Hub")

    monkeypatch.setattr(hub.HfApi, "repo_info", repo_info)
    events = []
    model = asr.MODELS["large-v3"]
    assert model.locate(allow_download=False, report=events.append) == str(snapshot)
    assert not events

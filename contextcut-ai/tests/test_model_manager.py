# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json
from pathlib import Path

import pytest

from contextcut_ai import model_manager as mm
from contextcut_ai.analysis import asr

LIBS = dict(faster_whisper=True, nemo=False, torch=False, huggingface_hub=True, ctranslate2=True, transformers=False)


def machine(**over):
    m = dict(cpu="Test CPU · 8 luồng", gpu="", vram=None, cuda=False, ram=16.0, directory="D:/hf", free=100.0,
             libs=dict(LIBS))
    m.update(over)
    return m


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CONTEXTCUT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CONTEXTCUT_MODELS", str(tmp_path / "models"))
    installed: set[str] = set()
    monkeypatch.setattr(mm, "_installed", lambda i: i in installed)
    monkeypatch.setattr(mm, "_phowhisper_source_cached", lambda: False)
    monkeypatch.setattr(mm, "probe", lambda: machine())
    return installed


def by_id(data):
    return {m["id"]: m for m in data["models"]}


def test_status_contract_and_cpu_recommends_small():
    data = mm.status(machine())
    assert data["type"] == "status" and data["default"] == ""
    assert set(data["machine"]) == {"cpu", "gpu", "ram", "disk", "directory"}
    models = by_id(data)
    assert set(models) == {"large-v3", "small", "phowhisper-large", "parakeet-ctc-vi"}
    for m in models.values():
        assert m["level"] in {"ok", "warn", "bad", "info"}
        assert all(r["level"] in {"ok", "warn", "bad", "info"} for r in m["rows"])
    assert models["small"]["size"] == "486 MB" and models["small"]["can_download"]
    assert "CPU" in models["small"]["note"] and models["small"]["level"] == "ok"
    assert models["large-v3"]["level"] == "warn"
    # Thiếu thư viện chặn cả chọn và tải
    assert models["parakeet-ctc-vi"]["fit"] == "Thiếu thư viện"
    assert not models["parakeet-ctc-vi"]["can_download"] and not models["parakeet-ctc-vi"]["can_select"]
    # PhoWhisper: thiếu thư viện chuyển đổi được nói rõ
    assert not models["phowhisper-large"]["can_download"]
    assert "transformers" in models["phowhisper-large"]["note"]


def test_4gb_cuda_large_is_tight_and_cuda_separate_from_libs(isolated):
    isolated.add("large-v3")
    models = by_id(mm.status(machine(gpu="RTX Test", vram=4.0, cuda=True)))
    large = models["large-v3"]
    assert large["fit"] == "Sát giới hạn" and large["level"] == "warn" and large["can_select"]
    vram = next(r for r in large["rows"] if r["label"] == "VRAM")
    assert "3,6" in vram["need"]
    compute = next(r for r in large["rows"] if r["label"] == "Tính toán")
    assert compute["status"] == "Có CUDA"
    busy = mm.describe("large-v3", machine(gpu="RTX Test", vram=12, cuda=True, vram_free=2.0))
    assert busy["level"] == "warn"
    assert any("Trống 2,0 GB" in r["actual"] for r in busy["rows"])
    no_cuda = by_id(mm.status(machine(gpu="RTX Test", vram=4.0, cuda=False)))["large-v3"]
    assert "CUDA chưa dùng được" in next(r for r in no_cuda["rows"] if r["label"] == "Tính toán")["status"]


def test_select_persists_atomically_and_auto_resets(isolated, monkeypatch):
    with pytest.raises(mm.UserError):
        mm.select("small")  # chưa có trên máy
    isolated.add("small")
    assert mm.select("small")["default"] == "small"
    saved = json.loads(mm.prefs_path().read_text(encoding="utf8"))
    assert saved["default"] == "small"
    assert not list(mm.prefs_path().parent.glob("*.tmp"))
    monkeypatch.setattr(asr, "model_available", lambda name: name in {"small", "large-v3"})
    assert asr.default_model() == "small"
    assert mm.select("auto")["default"] == ""
    assert asr.default_model() == "large-v3"


def test_directory_keeps_previous_roots(tmp_path):
    with pytest.raises(mm.UserError):
        mm.set_directory("relative/dir")
    first, second = tmp_path / "a", tmp_path / "b"
    mm.set_directory(str(first))
    data = mm.set_directory(str(second))
    assert mm.download_root() == str(second)
    assert str(first) in mm.search_roots() and str(second) in mm.search_roots()
    assert data["machine"]["directory"]


def test_unavailable_default_is_hidden_but_preserved(isolated):
    isolated.add("large-v3")
    mm.select("large-v3")
    isolated.clear()
    assert mm.status()["default"] == ""
    isolated.add("large-v3")
    assert mm.status()["default"] == "large-v3"


def test_corrupt_prefs_fall_back_to_auto():
    mm.prefs_path().parent.mkdir(parents=True, exist_ok=True)
    mm.prefs_path().write_text("{not json", encoding="utf8")
    assert mm.load_prefs() == {"default": "", "download_dir": "", "roots": []}
    assert asr.preferred_model() == ""


def test_download_reports_progress_then_status(isolated, monkeypatch, tmp_path):
    folder = tmp_path / "snap"
    folder.mkdir()
    for name in asr.CT2_FILES:
        (folder / name).write_bytes(b"x")

    def locate(self, allow_download=False, report=None):
        assert allow_download
        report("Đang tải small · 1/4 tệp")
        isolated.add("small")
        return str(folder)

    monkeypatch.setattr(asr.ModelInfo, "locate", locate)
    events = []
    result = mm.download("small", events.append)
    assert events[0]["type"] == "progress"
    assert {"type": "progress", "message": "Đang tải small · 1/4 tệp", "percent": 25} in events
    assert result["type"] == "status" and by_id(result)["small"]["installed"]


def test_partial_download_is_not_ready(tmp_path):
    (tmp_path / "model.bin").write_bytes(b"x")
    assert not asr.files_ready(asr.MODELS["small"], str(tmp_path))


def test_cli_errors_are_jsonl(capsys):
    assert mm.main(["download", "khong-co"]) == 1
    line = capsys.readouterr().out.strip().splitlines()[-1]
    assert json.loads(line)["type"] == "error"
    assert mm.main(["bogus"]) == 2


def test_small_uses_timestamps_phowhisper_does_not():
    assert asr.MODELS["small"].timestamps and asr.MODELS["large-v3"].timestamps
    assert not asr.MODELS["phowhisper-large"].timestamps


def test_pho_and_disk_budget(monkeypatch):
    full = LIBS | {"transformers": True, "torch": True}
    m = machine(free=8, gpu="GPU", cuda=True, vram=6, libs=full)
    pho = mm.describe("phowhisper-large", m)
    assert not pho["can_download"] and pho["size"] == "6,2 GB"
    assert any("6,2 GB gốc + 3,1 GB" in row["need"] for row in pho["rows"])
    monkeypatch.setattr(mm, "_phowhisper_source_cached", lambda: True)
    pho = mm.describe("phowhisper-large", m)
    assert pho["can_download"] and pho["cached_source"]
    assert not mm.describe("small", machine(free=0.1))["can_download"]


def test_simulated_hub_download_keeps_old_cache_after_move(tmp_path, monkeypatch):
    hub = pytest.importorskip("huggingface_hub")
    first = tmp_path / "Ổ một"
    first.mkdir()
    existing = first / ".contextcut-write-test"
    existing.write_bytes(b"user")
    second = tmp_path / "Ổ hai"
    calls = []

    def snapshot(repo, *, cache_dir=None, local_files_only=False, **kwargs):
        folder = (tmp_path if cache_dir is None else Path(cache_dir)) / repo
        if not local_files_only:
            calls.append(repo)
            folder.mkdir(parents=True)
            for name in asr.CT2_FILES:
                (folder / name).write_bytes(b"fixture")
        if not folder.exists():
            raise FileNotFoundError
        return str(folder)

    monkeypatch.setattr(hub, "snapshot_download", snapshot)
    monkeypatch.setattr(mm, "_installed", lambda key: asr.model_available(key))
    monkeypatch.setattr(asr.importlib.util, "find_spec", lambda name: object())
    mm.set_directory(str(first))
    assert not calls and existing.read_bytes() == b"user"
    assert by_id(mm.download("small", lambda e: None))["small"]["can_select"]
    mm.select("small")
    mm.set_directory(str(second))
    assert asr.default_model() == "small"
    assert calls == ["Systran/faster-whisper-small"]
    assert asr.MODELS["small"].locate(False).startswith(str(first))

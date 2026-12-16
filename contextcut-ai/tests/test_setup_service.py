# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
import json
import subprocess
import tomllib

import pytest

from contextcut_ai import paths, register, setup_service as service


def isolated(home):
    return register.Context(home=home, env={"APPDATA": str(home)}, which=lambda _: None,
                            command=("D:/Ứng dụng/bin/uv.exe", ["--directory", "D:/Dự án/src", "run", "--no-sync", "python"]))


def test_no_clients_no_writes(tmp_path):
    ctx = isolated(tmp_path)
    assert service.previews(ctx) == []
    with pytest.raises(ValueError):
        service.apply_one(ctx, "all")
    assert not list(tmp_path.iterdir())


def test_per_target_consent_and_stale_preview(tmp_path):
    ctx = isolated(tmp_path)
    config = tmp_path / ".codex/config.toml"
    config.parent.mkdir()
    config.write_text('other = "sensitive"\n')
    desktop = tmp_path / "Claude/claude_desktop_config.json"
    desktop.parent.mkdir()
    old = b'{"mcpServers":{"other":{"key":"sensitive"}}}'
    desktop.write_bytes(old)
    choices = {c["client"]: c for c in service.previews(ctx)}
    assert set(choices) == {"Claude Desktop", "Codex"}
    assert "sensitive" not in json.dumps(choices)
    assert desktop.read_bytes() == old
    service.apply_one(ctx, choices["Codex"]["id"])
    data = tomllib.loads(config.read_text(encoding="utf8"))
    assert data["other"] == "sensitive"
    assert data["mcp_servers"]["contextcut"]["command"] == ctx.command[0]
    assert desktop.read_bytes() == old
    with pytest.raises(ValueError):
        service.apply_one(ctx, choices["Codex"]["id"])
    desktop.write_bytes(old + b"\n")
    with pytest.raises(ValueError):
        service.apply_one(ctx, choices["Claude Desktop"]["id"])
    assert desktop.read_bytes() == old + b"\n"
    fresh = next(x for x in service.previews(ctx) if x["client"] == "Claude Desktop")
    service.apply_one(ctx, fresh["id"])
    assert next(desktop.parent.glob("*.bak-*")).read_bytes() == old + b"\n"
    assert json.loads(desktop.read_text(encoding="utf8"))["mcpServers"]["other"]["key"] == "sensitive"


def test_malformed_client_does_not_block_others(tmp_path):
    ctx = isolated(tmp_path)
    (tmp_path / ".codex").mkdir()
    (tmp_path / "Claude").mkdir()
    desktop = tmp_path / "Claude/claude_desktop_config.json"
    desktop.write_text("[]")
    options = service.previews(ctx)
    assert [x["available"] for x in options] == [False, True]
    assert desktop.read_text() == "[]"


def test_portable_non_ascii_path(tmp_path, monkeypatch):
    root = tmp_path / "Thư mục có dấu"
    (root / "bin").mkdir(parents=True)
    for name in ("uv", "ffmpeg"):
        (root / "bin" / (name + ".exe")).touch()
    command, args = register.server_command(root / "contextcut-ai")
    assert command == str(root / "bin/uv.exe")
    assert args[:4] == ["--directory", str(root / "contextcut-ai/src"), "run", "--no-sync"]
    monkeypatch.setattr(paths, "REPO", root)
    monkeypatch.delenv("CONTEXTCUT_FFMPEG_DIR", raising=False)
    assert paths.find_tool("ffmpeg.exe") == str(root / "bin/ffmpeg.exe")


def test_encoder_requires_real_frame(monkeypatch):
    monkeypatch.setattr(service, "find_tool", lambda _: "ffmpeg")
    def probe(args):
        assert args[args.index("-frames:v") + 1] == "1"
        assert args[-2:] == ["null", "-"]
        if "h264_nvenc" in args:
            raise subprocess.TimeoutExpired("ffmpeg", 20)
        return subprocess.CompletedProcess(args, 0)
    monkeypatch.setattr(service, "_command", probe)
    assert not service.can_encode("h264_nvenc")
    assert service.can_encode("libx264")


def test_model_progress_only_after_opt_in(monkeypatch, tmp_path):
    hub = pytest.importorskip("huggingface_hub")
    from contextcut_ai.analysis.asr import CT2_FILES, MODELS
    for name in CT2_FILES:
        (tmp_path / name).write_bytes(b"fixture")
    events = []

    def local_snapshot(repo, local_files_only=False, tqdm_class=None, max_workers=None):
        if local_files_only:
            assert tqdm_class is None
        else:
            assert list(tqdm_class(["config", "model"], disable=True)) == ["config", "model"]
        return str(tmp_path)

    monkeypatch.setattr(hub, "snapshot_download", local_snapshot)
    model = MODELS["large-v3"]
    assert model.locate(False, events.append) == str(tmp_path)
    assert not events
    assert model.locate(True, events.append) == str(tmp_path)
    assert "0/2" in events[0] and "2/2" in events[-2] and "nạp" in events[-1]


def test_no_gpu_uses_cpu_without_initializing_models(tmp_path, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "faster_whisper", object())
    monkeypatch.setattr(service, "cuda_available", lambda: False)
    monkeypatch.setattr(service, "can_encode", lambda name: name == "libx264")
    report = service.report(isolated(tmp_path))
    assert report["gpu"] == "CPU · int8"
    assert report["encoder"] == "CPU · x264"
    assert not report["clients"]

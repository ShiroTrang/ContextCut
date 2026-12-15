# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""One-shot, UTF-8 JSON interface for the first-run dialog. Never load ASR models here."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import register
from .paths import find_tool, ToolMissing

_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _command(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=20, creationflags=_FLAGS)


def cuda_available() -> bool:
    try:
        from .analysis.gpu import add_cuda_dll_dirs
        add_cuda_dll_dirs()
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0 and "int8_float16" in ctranslate2.get_supported_compute_types("cuda")
    except (ImportError, RuntimeError, OSError, ValueError):
        return False


def can_encode(encoder: str) -> bool:
    try:
        # Listing encoders alone would also pass on machines without a suitable driver.
        return _command([find_tool("ffmpeg"), "-nostdin", "-v", "error", "-f", "lavfi",
                         "-i", "color=black:s=256x256:r=1", "-frames:v", "1", "-c:v", encoder,
                         "-f", "null", "-"]).returncode == 0
    except (ToolMissing, OSError, subprocess.SubprocessError):
        return False


def _changes(ctx: register.Context, only: str | None = None):
    for key, detector in register.DETECTORS.items():
        if only and key != only:
            continue
        try:
            changes = detector(ctx)
        except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
            changes = [register.Change(key, "", "Không đọc được cấu hình. Kiểm tra ứng dụng rồi thử lại.")]
        for change in changes:
            if key == "claude-code" and change.target != "claude mcp (scope user)":
                continue  # Skill installation is separate from MCP consent.
            # Bind approval to this specific destination and its current contents.
            # Never put an entire config diff (possibly including credentials) on stdout.
            digest = hashlib.sha256()
            for value in (change.target, change.summary, change.preview):
                digest.update(value.encode("utf8") + b"\0")
            if key != "claude-code" and change.target and Path(change.target).is_file():
                digest.update(Path(change.target).read_bytes())
            yield key + ":" + digest.hexdigest(), change


def previews(ctx: register.Context) -> list[dict]:
    result = []
    uv, args = ctx.command
    for token, change in _changes(ctx):
        name = change.client
        if name == "Claude Code":
            preview = change.preview
        elif name == "Codex":
            preview = (f"[mcp_servers.contextcut]\ncommand = {register._toml_str(uv)}\n"
                       f"args = [{', '.join(register._toml_str(a) for a in args)}]\n"
                       f"startup_timeout_sec = {register.CODEX_TIMEOUT}")
        else:
            preview = json.dumps({"mcpServers": {"contextcut": {"command": uv, "args": args}}},
                                 ensure_ascii=False, indent=2)
        result.append(dict(id=token, client=name, target=change.target, summary=change.summary,
                           preview=preview if change.apply else "", available=change.apply is not None))
    return result


def apply_one(ctx: register.Context, token: str) -> str:
    key, _, _ = token.partition(":")
    if key in register.DETECTORS:
        for current, change in _changes(ctx, key):
            if token == current and change.apply:
                change.apply()
                return "Đã kết nối. Hãy mở lại ứng dụng trợ lý."
    raise ValueError("Cấu hình đã thay đổi. Quay lại để kiểm tra và duyệt lại.")


def report(ctx: register.Context) -> dict:
    import faster_whisper  # noqa: F401 - verify local dependencies without constructing a model
    free = shutil.disk_usage(register.PROJECT_DIR).free // (1024 ** 3)
    encoder = "NVENC · H.264" if can_encode("h264_nvenc") else "CPU · x264" if can_encode("libx264") else ""
    if not encoder:
        return {"error": "Không mã hóa được H.264. Kiểm tra FFmpeg và giải nén lại bộ ứng dụng."}
    return dict(python=sys.version.split()[0], gpu="CUDA · int8 / float16" if cuda_available() else "CPU · int8",
                encoder=encoder, disk=f"Trống {free} GB", clients=previews(ctx))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf8")
    try:
        command, *args = sys.argv[1:]
        if command == "cuda":
            data = {"cuda": cuda_available()}
        elif command == "report":
            data = report(register.Context(run=_command))
        elif command == "apply" and len(args) == 1:
            data = {"message": apply_one(register.Context(run=_command), args[0])}
        else:
            return 2
        print(json.dumps(data, ensure_ascii=False))
        return 1 if "error" in data else 0
    except Exception as error:
        # CLI stderr or a malformed client file can contain private data.
        msg = ("Cấu hình có thể đã đổi. Hãy kiểm tra lại trước khi kết nối."
               if isinstance(error, ValueError) else "Không hoàn tất được. Kiểm tra thư viện và quyền truy cập rồi thử lại.")
        print(json.dumps({"error": msg}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())

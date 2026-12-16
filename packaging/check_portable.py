# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Check our own local build and unpack to a new folder for the independent runtime smoke test."""
import argparse
import hashlib
import re
import zipfile
from pathlib import Path, PurePosixPath


REQUIRED = (
    "README.txt", "bin/contextcut.exe", "bin/kdenlive_render.exe", "bin/ffmpeg.exe",
    "bin/ffprobe.exe", "bin/mediainfo.exe", "bin/libmediainfo-0.dll", "bin/melt.exe", "bin/uv.exe",
    "bin/qt.conf", "plugins/platforms/qwindows.dll", "plugins/imageformats/qwebp.dll",
    "share/mlt/profiles/atsc_1080p_60", "lib/mlt/libmltavformat.dll", "lib/mlt/libmltcore.dll",
    "contextcut-ai/src/contextcut_ai/mcp_server.py", "contextcut-ai/src/contextcut_ai/setup_service.py",
    "contextcut-ai/src/contextcut_ai/model_manager.py", "contextcut-ai/src/contextcut_ai/subtitle_session.py",
    "contextcut-ai/guide/styles/montage.md", "contextcut-ai/guide/styles/vlog.md",
    "contextcut-ai/uv.lock", "contextcut-ai/pyproject.toml", "licenses/PACKAGES.txt",
    "licenses/uv/LICENSE-MIT", "licenses/contextcut/BeVietnamPro-OFL.txt",
)
PRIVATE = {".venv", ".git", ".claude", ".codex", "__pycache__", ".pytest_cache", ".env", "bridge.json",
           "contextcutrc", "ai_log.jsonl", "config.toml", "jobs", "cache", "auth.json"}
FORBIDDEN = {".kdenlive", ".pt", ".ckpt", ".safetensors", ".mkv", ".mp4", ".pem", ".key", ".pyc"}


def check(archive: Path, dest: Path) -> None:
    with archive.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    expected = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()[0]
    if digest != expected.lower():
        raise ValueError("SHA-256 mismatch")
    with zipfile.ZipFile(archive) as bundle:
        seen = set()
        for member in bundle.infolist():
            path = PurePosixPath(member.filename)
            if (not path.parts or path.parts[0] != archive.stem or ".." in path.parts
                    or member.filename != path.as_posix() or re.search(r"[:\\]", member.filename)
                    or path.as_posix().casefold() in seen):
                raise ValueError(f"unexpected path {path}")
            parts = {s.casefold() for s in path.parts}
            if (PRIVATE.intersection(parts) or path.suffix.lower() in FORBIDDEN or
                    ("models" in parts and path.parts[1:4] != ("qml", "QtQml", "Models"))):
                raise ValueError(f"private or runtime file {path}")
            seen.add(path.as_posix().casefold())
        for rel in REQUIRED:
            if not bundle.getinfo(f"{archive.stem}/{rel}").file_size:
                raise ValueError(f"empty {rel}")
        if not any("/lib/frei0r-1/" in name for name in seen):
            raise ValueError("no frei0r modules")
        dest.mkdir(parents=True, exist_ok=False)
        # zipfile checks each CRC while reading through the end of the entry.
        bundle.extractall(dest)
        print(f"OK: SHA-256 {digest}, {len(seen)} files, CRC checked, {dest / archive.stem}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    check(args.archive, args.dest)

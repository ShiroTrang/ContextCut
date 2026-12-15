#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Assemble the portable Windows ZIP of ContextCut (P5d). Python 3.11, stdlib only.

  python packaging/portable.py --out DIR [--ucrt DIR] [--stage DIR] [--uv uv.exe] [--locales vi,en]
  python packaging/portable.py --zip-only DIR          # DIR -> DIR.zip, no reassembly

Layout of DIR:
  bin/        contextcut.exe, kdenlive_render.exe, ffmpeg/ffprobe/mediainfo/melt, uv.exe,
              every DLL reached through PE imports (UCRT64 bin), qt.conf
  bin/data/   stage data (wins) + KDE shared data from UCRT64 share (icons, kf6, locale, ...)
  lib/mlt, lib/frei0r-1, share/mlt   MLT looks for them at <exe>/../lib|share on Windows
  etc/fonts   fontconfig (libass subtitles)
  plugins/, qml/, translations/      Qt, located by bin/qt.conf
  contextcut-ai/   MCP service sources (allowlist)
  licenses/   available MSYS2 license files and package identifiers in PACKAGES.txt
  README.txt  packaging/portable-readme.txt

Exit code: 0 ok, 2 usage/input error, 3 assembled but some DLL imports were not found.
"""
from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

STAGE_EXES = ("contextcut.exe", "kdenlive_render.exe")
# MediaInfo loads its library dynamically, outside the PE import table.
TOOLS = ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe", "mediainfo.exe", "libmediainfo-0.dll", "melt.exe")
OPTIONAL_TOOLS = ("kioworker.exe",)

# Qt plugin subdirectories (whole) and single-file picks; relative to <qt>/plugins.
QT_PLUGIN_DIRS = (
    "platforms", "styles", "iconengines", "tls", "multimedia",
    "networkinformation", "generic", "kf6", "kiconthemes6",
)
QT_PLUGIN_FILES = {"sqldrivers": ("qsqlite.dll",),
                   "imageformats": ("qgif.dll", "qico.dll", "qjpeg.dll", "qsvg.dll", "qwebp.dll")}
# QML modules, relative to <qt>/qml.
QML_DIRS = ("QML", "QtCore", "QtQml", "QtQuick", "Qt", "Qt5Compat", "QtMultimedia", "QtNetwork", "org/kde")
# KDE shared data from <ucrt>/share, copied into bin/data (QStandardPaths <appdir>/data).
SHARE_DATA = (
    "icons/breeze", "icons/hicolor", "mime", "kf6", "knotifications6", "knsrcfiles",
)
# DLLs that must come from Windows/the GPU driver even if UCRT64 has one (mesa).
SYSTEM_ONLY = {"opengl32.dll", "glu32.dll"}

AI_FILES = ("pyproject.toml", "uv.lock", "README.md", ".python-version")
AI_REQUIRED = ("pyproject.toml", "uv.lock")
AI_DIRS = ("src", "guide", "presets", "skills")
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".venv", ".mypy_cache", ".ruff_cache", ".git", "node_modules"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".a", ".lib", ".pdb", ".prl", ".log", ".tmp", ".bak", ".orig"}
SECRET_HINTS = ("token", "secret", "credential", "bridge.json", ".env", "id_rsa", ".pem", ".key")
DEV_SKIP_SUFFIXES = {".a", ".lib", ".pdb", ".prl", ".cmake", ".debug"}


def utf8_manifest(exe: Path, ucrt: Path) -> None:
    """Use UTF-8 for narrow MLT paths on Windows 10 1903+. Only change unsigned distribution copies."""
    import ctypes as ct
    from ctypes import wintypes as wt
    import xml.etree.ElementTree as ET

    # Preserve the toolchain's requested execution level, compatibility and DPI settings.
    raw = subprocess.check_output([ucrt / "bin/wrestool.exe", "-x", "-R", "-t", "24", exe.name], cwd=exe.parent)
    ET.fromstring(raw)
    if b"activeCodePage" in raw:
        if b">UTF-8</" not in raw:
            die(f"unexpected code page in {exe.name}")
        return
    settings = (b'<application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>'
                b'<activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">'
                b'UTF-8</activeCodePage></windowsSettings></application>')
    data = raw.replace(b"</assembly>", settings + b"</assembly>")
    if data == raw:
        die(f"unexpected manifest in {exe.name}")
    api = ct.WinDLL("kernel32", use_last_error=True)
    begin, update, end = api.BeginUpdateResourceW, api.UpdateResourceW, api.EndUpdateResourceW
    begin.argtypes, begin.restype = [wt.LPCWSTR, wt.BOOL], wt.HANDLE
    update.argtypes = [wt.HANDLE, wt.LPVOID, wt.LPVOID, wt.WORD, ct.c_char_p, wt.DWORD]
    end.argtypes = [wt.HANDLE, wt.BOOL]
    handle = begin(str(exe), False)
    if not handle:
        raise ct.WinError(ct.get_last_error())
    if not update(handle, 24, 1, 0, data, len(data)):
        error = ct.get_last_error()
        end(handle, True)
        raise ct.WinError(error)
    if not end(handle, False):
        raise ct.WinError(ct.get_last_error())


def log(msg: str) -> None:
    print(msg, flush=True)


def die(msg: str) -> "NoReturn":  # noqa: F821
    print(f"portable.py: {msg}", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------- PE imports

def pe_imports(path: Path) -> list[str]:
    """DLL names from the import and delay-import tables of a PE file."""
    data = path.read_bytes()
    if data[:2] != b"MZ" or len(data) < 0x40:
        return []
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return []
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    if magic == 0x20B:
        dd, image_base = opt + 112, struct.unpack_from("<Q", data, opt + 24)[0]
    elif magic == 0x10B:
        dd, image_base = opt + 96, struct.unpack_from("<I", data, opt + 28)[0]
    else:
        return []
    ndd = struct.unpack_from("<I", data, dd - 4)[0]
    secs = []
    for i in range(nsec):
        vsize, va, rawsize, rawptr = struct.unpack_from("<IIII", data, opt + opt_size + 40 * i + 8)
        secs.append((va, max(vsize, rawsize), rawptr, rawsize))
    first_va = min((s[0] for s in secs), default=0)

    def off(rva: int) -> int | None:
        if 0 <= rva < first_va:
            return rva
        for va, size, ptr, raw in secs:
            if va <= rva < va + size:
                d = rva - va
                return ptr + d if d < raw else None
        return None

    def cstr(rva: int) -> str | None:
        o = off(rva)
        if o is None:
            return None
        end = data.find(b"\0", o)
        return data[o:end].decode("ascii", "replace") if end > o else None

    def entry(i: int) -> tuple[int, int]:
        return struct.unpack_from("<II", data, dd + 8 * i) if i < ndd else (0, 0)

    names: list[str] = []
    try:
        rva, _ = entry(1)
        o = off(rva) if rva else None
        while o is not None and o + 20 <= len(data):
            oft, _ts, _fc, name_rva, ft = struct.unpack_from("<IIIII", data, o)
            if not (oft or name_rva or ft):
                break
            if (n := cstr(name_rva)) is not None:
                names.append(n)
            o += 20
        rva, _ = entry(13)
        o = off(rva) if rva else None
        while o is not None and o + 32 <= len(data):
            fields = struct.unpack_from("<8I", data, o)
            if not any(fields):
                break
            attrs, name = fields[0], fields[1]
            nrva = name if attrs & 1 else name - (image_base & 0xFFFFFFFF)
            if name and nrva >= 0 and (n := cstr(nrva)) is not None:
                names.append(n)
            o += 32
    except struct.error:
        log(f"  warning: truncated PE tables in {path.name}")
    return names


# ---------------------------------------------------------------- assembler

class Assembler:
    def __init__(self, out: Path, ucrt: Path, stage: Path, uv: Path, locales: list[str]):
        self.out, self.ucrt, self.stage, self.uv, self.locales = out, ucrt, stage, uv, locales
        self.msys_root = ucrt.parent
        self.ucrt_bin = ucrt / "bin"
        self.bin = out / "bin"
        self.from_ucrt: set[Path] = set()  # source paths, for license ownership
        self.notes: list[str] = []
        self.missing: dict[str, set[str]] = {}
        self.skipped_secret: list[str] = []
        self._sys_cache: dict[str, bool] = {}
        self.sysdir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        qt = next((c for c in (ucrt / "share" / "qt6", ucrt / "lib" / "qt6") if (c / "plugins").is_dir()), None)
        self.qt = qt

    # -- copy helpers
    def copy_file(self, src: Path, dst: Path, overwrite: bool = False) -> bool:
        if dst.exists() and not overwrite:
            return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if src.is_relative_to(self.msys_root):
            self.from_ucrt.add(src)
        return True

    def copy_tree(self, src: Path, dst: Path, skip_suffixes=DEV_SKIP_SUFFIXES) -> int:
        n = 0
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            r = Path(root)
            for f in files:
                p = r / f
                # MSYS2 includes optional modules even if the corresponding optional
                # libraries (OpenCV, gavl or spell check engines) aren't installed.
                if src.name in {"frei0r-1", "kf6"} and p.suffix.lower() == ".dll":
                    missing = [d for d in pe_imports(p) if not self.is_system(d.lower())
                               and not (self.ucrt_bin / d).is_file() and not (p.parent / d).is_file()]
                    if missing and (src.name == "frei0r-1" or p.parent.name == "sonnet"):
                        self.notes.append(f"optional plugin omitted: {f} ({', '.join(missing)})")
                        continue
                if p.suffix.lower() in skip_suffixes or f.lower().endswith(".dll.a"):
                    continue
                n += self.copy_file(p, dst / p.relative_to(src))
        return n

    def optional_tree(self, src: Path, dst: Path, what: str) -> None:
        if src.is_dir():
            self.copy_tree(src, dst)
        else:
            self.notes.append(f"not found (skipped): {what} ({src})")

    # -- steps
    def stage_files(self) -> None:
        log("== Stage")
        sbin = self.stage / "bin"
        for exe in STAGE_EXES:
            if not (sbin / exe).is_file():
                die(f"missing {sbin / exe}; build first")
            self.copy_file(sbin / exe, self.bin / exe)
        if (sbin / "data").is_dir():
            self.copy_tree(sbin / "data", self.bin / "data")
        else:
            self.notes.append(f"stage has no bin/data ({sbin / 'data'})")

    def tools(self) -> None:
        log("== Tools")
        for t in TOOLS:
            src = self.ucrt_bin / t
            if not src.is_file():
                die(f"missing {src}; install it in UCRT64")
            self.copy_file(src, self.bin / t)
        for t in OPTIONAL_TOOLS:
            src = self.ucrt_bin / t
            if src.is_file():
                self.copy_file(src, self.bin / t)
            else:
                self.notes.append(f"optional tool not found: {t}")
        self.copy_file(self.uv, self.bin / "uv.exe")

    def mlt(self) -> None:
        log("== MLT, frei0r, fontconfig")
        lib = self.ucrt / "lib"
        mlt = next((lib / d for d in ("mlt", "mlt-7") if (lib / d).is_dir()), None)
        if mlt is None:
            die(f"no MLT modules in {lib} (mlt or mlt-7)")
        self.copy_tree(mlt, self.out / "lib" / "mlt")
        self.optional_tree(lib / "frei0r-1", self.out / "lib" / "frei0r-1", "frei0r plugins")
        share_mlt = next((self.ucrt / "share" / d for d in ("mlt", "mlt-7") if (self.ucrt / "share" / d).is_dir()), None)
        if share_mlt is None:
            die(f"no MLT data in {self.ucrt / 'share'}")
        self.copy_tree(share_mlt, self.out / "share" / "mlt")
        self.optional_tree(self.ucrt / "etc" / "fonts", self.out / "etc" / "fonts", "fontconfig config")

    def qt_runtime(self) -> None:
        log("== Qt plugins, QML, translations")
        if self.qt is None:
            die(f"no Qt6 plugins under {self.ucrt}/share/qt6 or lib/qt6")
        plugins = self.qt / "plugins"
        for d in QT_PLUGIN_DIRS:
            self.optional_tree(plugins / d, self.out / "plugins" / d, f"Qt plugins/{d}")
        for d, files in QT_PLUGIN_FILES.items():
            for f in files:
                if (plugins / d / f).is_file():
                    self.copy_file(plugins / d / f, self.out / "plugins" / d / f)
                else:
                    self.notes.append(f"Qt plugin not found: {d}/{f}")
        for d in QML_DIRS:
            self.optional_tree(self.qt / "qml" / d, self.out / "qml" / d, f"QML {d}")
        tr = self.qt / "translations"
        if tr.is_dir():
            for f in tr.glob("*.qm"):
                if any(f.stem.endswith("_" + loc) for loc in self.locales):
                    self.copy_file(f, self.out / "translations" / f.name)

    def kde_data(self) -> None:
        log("== KDE shared data")
        share = self.ucrt_bin / "data"
        for d in SHARE_DATA:
            self.optional_tree(share / d, self.bin / "data" / d, f"share/{d}")
        for f in (share / "icons").glob("*.rcc") if (share / "icons").is_dir() else ():
            self.copy_file(f, self.bin / "data" / "icons" / f.name)

    def is_system(self, name: str) -> bool:
        if name.startswith(("api-ms-", "ext-ms-")):
            return True
        if name not in self._sys_cache:
            self._sys_cache[name] = (self.sysdir / name).is_file()
        return self._sys_cache[name]

    def dependencies(self) -> None:
        log("== DLL dependencies")
        index = {p.name.lower(): p for p in self.ucrt_bin.iterdir() if p.suffix.lower() == ".dll"}
        present = {p.name.lower() for p in self.bin.glob("*.dll")}
        queue = [p for p in self.out.rglob("*") if p.suffix.lower() in (".exe", ".dll") and p.is_file()]
        seen: set[Path] = set()
        added = 0
        while queue:
            pe = queue.pop()
            if pe in seen:
                continue
            seen.add(pe)
            for name in pe_imports(pe):
                low = name.lower()
                if low in present or (pe.parent / name).is_file():
                    continue
                if low in SYSTEM_ONLY:
                    if not self.is_system(low):
                        self.missing.setdefault(low, set()).add(pe.relative_to(self.out).as_posix())
                    continue
                if low in index:
                    dst = self.bin / index[low].name
                    self.copy_file(index[low], dst)
                    present.add(low)
                    queue.append(dst)
                    added += 1
                elif not self.is_system(low):
                    self.missing.setdefault(low, set()).add(pe.relative_to(self.out).as_posix())
        log(f"   {added} DLLs from {self.ucrt_bin}, {len(seen)} PE files scanned")

    def qt_conf(self) -> None:
        (self.bin / "qt.conf").write_text(
            "[Paths]\nPrefix = ..\nPlugins = plugins\nQmlImports = qml\nQml2Imports = qml\n"
            "Translations = translations\n",
            encoding="utf-8",
        )

    def ai_service(self) -> None:
        log("== contextcut-ai")
        src, dst = REPO / "contextcut-ai", self.out / "contextcut-ai"
        tracked = set(subprocess.check_output(["git", "ls-files", "-z", "--", *AI_DIRS],
                                               cwd=src).decode("utf8").split("\0"))
        for f in AI_FILES:
            if (src / f).is_file():
                self.copy_file(src / f, dst / f)
            elif f in AI_REQUIRED:
                die(f"missing {src / f}")
        for d in AI_DIRS:
            base = src / d
            if not base.is_dir():
                self.notes.append(f"contextcut-ai/{d} not found")
                continue
            for root, dirs, files in os.walk(base):
                dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".")
                           and not x.endswith(".egg-info")]
                for f in files:
                    p = Path(root) / f
                    rel = p.relative_to(src).as_posix()
                    if rel not in tracked or p.is_symlink():
                        continue
                    if f.startswith(".") or p.suffix.lower() in SKIP_SUFFIXES:
                        continue
                    if any(h in f.lower() for h in SECRET_HINTS):
                        self.skipped_secret.append(rel)
                        continue
                    self.copy_file(p, dst / rel)

    def readme(self) -> None:
        r = REPO / "packaging" / "portable-readme.txt"
        if r.is_file():
            shutil.copy2(r, self.out / "README.txt")
        else:
            self.notes.append("packaging/portable-readme.txt not found: no README.txt")

    # -- licenses and locale (both need pacman ownership)
    def pacman_db(self) -> tuple[dict[str, Path], dict[Path, dict[str, list[str]]]]:
        local = self.msys_root / "var" / "lib" / "pacman" / "local"
        owner: dict[str, Path] = {}
        info: dict[Path, dict[str, list[str]]] = {}
        if not local.is_dir():
            self.notes.append(f"pacman db not found ({local}): no per-package licenses")
            return owner, info
        for pkg in local.iterdir():
            if not (pkg / "files").is_file():
                continue
            files = read_sections(pkg / "files").get("FILES", [])
            desc = read_sections(pkg / "desc") if (pkg / "desc").is_file() else {}
            desc["FILES"] = files
            info[pkg] = desc
            for f in files:
                if not f.endswith("/"):
                    owner[f.lower()] = pkg
        return owner, info

    def rel_msys(self, p: Path) -> str:
        return p.relative_to(self.msys_root).as_posix().lower()

    def locale_and_licenses(self) -> None:
        log("== Locale, licenses")
        owner, info = self.pacman_db()
        shipped = {owner[k] for k in (self.rel_msys(p) for p in self.from_ucrt) if k in owner}
        # .mo files only from packages already shipped
        loc_root = self.ucrt_bin / "data" / "locale"
        for loc in self.locales:
            d = loc_root / loc
            if not d.is_dir():
                self.notes.append(f"no UCRT64 locale for '{loc}'")
                continue
            for mo in d.rglob("*.mo"):
                if not owner or owner.get(self.rel_msys(mo)) in shipped:
                    self.copy_file(mo, self.bin / "data" / "locale" / mo.relative_to(loc_root))

        lic = self.out / "licenses"
        lic.mkdir(parents=True, exist_ok=True)
        prefix = f"{self.ucrt.name}/share/licenses/".lower()
        unowned = sorted({self.rel_msys(p) for p in self.from_ucrt} - owner.keys()) if owner else []
        lines = [
            "Third-party components shipped in this ZIP (MSYS2 UCRT64 packages).",
            "Sources: https://github.com/msys2/MINGW-packages (PKGBUILDs at the versions below)",
            "and https://packages.msys2.org. License texts are under licenses/<package>/.",
            "ContextCut is a fork of Kdenlive (https://kdenlive.org), GPL-3.0; see licenses/contextcut/.",
            "uv (https://github.com/astral-sh/uv): MIT OR Apache-2.0; see licenses/uv/ when present.",
            "",
        ]
        no_text = []
        for pkg in sorted(shipped, key=lambda p: p.name):
            d = info[pkg]
            name = (d.get("NAME") or [pkg.name])[0]
            ver = (d.get("VERSION") or ["?"])[0]
            lines.append(f"{name} {ver}\t{', '.join(d.get('LICENSE', ['?']))}\t{(d.get('URL') or [''])[0]}")
            texts = [f for f in d["FILES"] if f.lower().startswith(prefix) and not f.endswith("/")]
            for f in texts:
                sub = f[len(prefix):].split("/", 1)[-1]
                self.copy_file(self.msys_root / f, lic / name / sub)
            if not texts:
                no_text.append(name)
        if unowned:
            lines += ["", "Files without a pacman owner:"] + [f"  {u}" for u in unowned]
        (lic / "PACKAGES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if no_text:
            self.notes.append("packages without license files (listed in PACKAGES.txt only): " + ", ".join(no_text))
        if unowned:
            self.notes.append(f"{len(unowned)} UCRT64 files without pacman owner (see licenses/PACKAGES.txt)")

        # ContextCut / Kdenlive
        if (REPO / "LICENSES").is_dir():
            self.copy_tree(REPO / "LICENSES", lic / "contextcut" / "LICENSES")
        for f in REPO.iterdir():
            if f.is_file() and f.name.upper().startswith(("COPYING", "LICENSE")):
                self.copy_file(f, lic / "contextcut" / f.name)
        # uv
        self.copy_file(REPO / "packaging/licenses/uv/LICENSE-MIT", lic / "uv" / "LICENSE-MIT")
        for rel in ("icons/Lucide-LICENSE.txt", "fonts/BeVietnamPro-OFL.txt", "fonts/JetBrainsMono-OFL.txt"):
            self.copy_file(REPO / "src/contextcut" / rel, lic / "contextcut" / Path(rel).name)

    def run(self) -> int:
        self.bin.mkdir(parents=True, exist_ok=True)
        self.stage_files()
        self.tools()
        for exe in (*STAGE_EXES, "melt.exe"):
            utf8_manifest(self.bin / exe, self.ucrt)
        self.mlt()
        self.qt_runtime()
        self.kde_data()
        self.dependencies()
        self.qt_conf()
        self.ai_service()
        self.readme()
        self.locale_and_licenses()
        return self.summary()

    def summary(self) -> int:
        files = [p for p in self.out.rglob("*") if p.is_file()]
        size = sum(p.stat().st_size for p in files)
        log(f"== Done: {len(files)} files, {size / 2**20:.0f} MiB in {self.out}")
        for n in self.notes:
            log(f"note: {n}")
        if self.skipped_secret:
            log("skipped (secret-like names): " + ", ".join(self.skipped_secret))
        if self.missing:
            log("MISSING DLLs (not in UCRT64 bin nor System32):")
            for name, users in sorted(self.missing.items()):
                log(f"  {name}  <- {', '.join(sorted(users)[:5])}{' ...' if len(users) > 5 else ''}")
            return 3
        return 0


def read_sections(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    key = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if len(line) > 2 and line.startswith("%") and line.endswith("%"):
            key = line[1:-1]
            out[key] = []
        elif key and line:
            out[key].append(line)
    return out


# ---------------------------------------------------------------- zip

def zip_dir(src: Path) -> int:
    src = src.resolve()
    if not (src / "bin" / "contextcut.exe").is_file():
        die(f"{src} is not an assembled portable folder (no bin/contextcut.exe)")
    target = src.with_name(src.name + ".zip")
    if target.exists():
        die(f"{target} already exists")
    tmp = target.with_name(target.name + ".part")
    log(f"== Zip {src} -> {target}")
    with zipfile.ZipFile(tmp, "x", zipfile.ZIP_DEFLATED, compresslevel=5, allowZip64=True) as zf:
        for p in sorted(src.rglob("*")):
            if p.is_symlink() or p.name in SKIP_DIRS or p.name.startswith(".env") or p.name in {"bridge.json", "contextcutrc"}:
                die(f"refusing to archive runtime or external data: {p.name}")
            if p.is_file():
                zf.write(p, f"{src.name}/{p.relative_to(src).as_posix()}")
    tmp.replace(target)
    log(f"   {target.stat().st_size / 2**20:.0f} MiB")
    return 0


# ---------------------------------------------------------------- CLI

def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description="Build the ContextCut portable folder / ZIP.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="new (absent or empty) folder to assemble into")
    mode.add_argument("--zip-only", type=Path, metavar="PATH", help="zip assembled PATH to PATH.zip")
    ap.add_argument("--ucrt", type=Path, default=REPO.parent / "env" / "msys64" / "ucrt64")
    ap.add_argument("--stage", type=Path, default=REPO / "stage")
    ap.add_argument("--uv", type=Path, help="uv.exe to ship (default: uv on PATH)")
    ap.add_argument("--locales", default="vi", help="comma-separated locales to ship (default: vi)")
    a = ap.parse_args()

    if a.zip_only:
        return zip_dir(a.zip_only)

    out, ucrt, stage = a.out.resolve(), a.ucrt.resolve(), a.stage.resolve()
    if not (ucrt / "bin").is_dir():
        die(f"UCRT64 not found: {ucrt}")
    if not stage.is_dir():
        die(f"stage not found: {stage}")
    for forbidden in (ucrt.parent, stage, REPO / "contextcut-ai", REPO / "src"):
        if out == forbidden or out.is_relative_to(forbidden):
            die(f"--out must not be inside {forbidden}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        die(f"--out must be a fresh folder: {out}")
    uv = a.uv or (Path(w) if (w := shutil.which("uv")) else None)
    if uv is None or not uv.resolve().is_file():
        die("uv.exe not found; pass --uv PATH")
    locales = [x.strip() for x in a.locales.split(",") if x.strip()]
    log(f"== ContextCut portable\n   ucrt:  {ucrt}\n   stage: {stage}\n   uv:    {uv.resolve()}\n   out:   {out}")
    return Assembler(out, ucrt, stage, uv.resolve(), locales).run()


if __name__ == "__main__":
    sys.exit(main())

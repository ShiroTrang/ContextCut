# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Chọn và tải model phụ đề cho hộp thoại của app (JSONL UTF-8, mỗi dòng một object).

    python -X utf8 -m contextcut_ai.model_manager status | download MODEL | select MODEL|auto | directory ABS_PATH

`status`, `select`, `directory` không truy cập mạng và không nạp model. Chỉ `download` mới tải, và chỉ khi người dùng
bấm. Thư viện thiếu thì báo, không tự cài. Cấu hình lưu nguyên tử ở `data_dir()/asr_models.json`.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .paths import data_dir, models_dir

PREFS_FILE = "asr_models.json"
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PHOWHISPER_SOURCE = "vinai/PhoWhisper-large"
PHOWHISPER_SOURCE_GB = 6.2
LARGE_VRAM_GB = 3.6  # Minh đo khi chạy large-v3 int8_float16 (P5e)
PARAKEET_VRAM_GB = 2.4  # trọng số trên GPU, đo 22/10/2026 (asr.ParakeetBackend)

CATALOG = {
    "large-v3": dict(name="Whisper large-v3", language="Đa ngôn ngữ", source="Systran/faster-whisper-large-v3",
                     description="Nhận dạng nhiều ngôn ngữ, gồm tiếng Việt."),
    "small": dict(name="Whisper Small", language="Đa ngôn ngữ", source="Systran/faster-whisper-small",
                  description="Bản nhẹ cho máy chỉ có CPU hoặc ít bộ nhớ đồ họa."),
    "phowhisper-large": dict(name="PhoWhisper Large", language="Tiếng Việt",
                             description="Tinh chỉnh cho tiếng Việt, chuyển đổi ngay trên máy.",
                             source=f"{PHOWHISPER_SOURCE} (chuyển tại máy)"),
    "parakeet-ctc-vi": dict(name="Parakeet CTC Việt", language="Tiếng Việt",
                            description="Nhận dạng tiếng Việt với NVIDIA NeMo.",
                            source="nvidia/parakeet-ctc-0.6b-Vietnamese"),
}
ENGINE_LIBS = {"ctranslate2": ("faster_whisper", "faster-whisper", "analysis"),
               "nemo": ("nemo", "nemo_toolkit[asr] + torch", "parakeet")}
CONVERT_LIBS = ("ctranslate2", "transformers", "torch", "huggingface_hub")


class UserError(Exception):
    """Lỗi có lời nhắn cho người dùng."""


# ---------- cấu hình ----------

def prefs_path() -> Path:
    return data_dir() / PREFS_FILE


def load_prefs() -> dict[str, Any]:
    prefs: dict[str, Any] = {"default": "", "download_dir": "", "roots": []}
    try:
        raw = json.loads(prefs_path().read_text(encoding="utf8"))
    except (OSError, ValueError):
        return prefs
    if isinstance(raw, dict):
        if isinstance(raw.get("default"), str):
            prefs["default"] = raw["default"]
        if isinstance(raw.get("download_dir"), str):
            prefs["download_dir"] = raw["download_dir"]
        if isinstance(raw.get("roots"), list):
            prefs["roots"] = [r for r in raw["roots"] if isinstance(r, str) and r]
    return prefs


def save_prefs(prefs: dict[str, Any]) -> None:
    path = prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".asr_models.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as f:
            json.dump(prefs, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def download_root() -> str | None:
    """Thư mục cho lần tải mới; None = cache HuggingFace mặc định (tôn trọng HF_HOME/HF_HUB_CACHE)."""
    return load_prefs()["download_dir"] or None


def search_roots() -> list[str]:
    """Mọi thư mục tải từng chọn: model tải trước khi đổi thư mục vẫn dùng được."""
    prefs = load_prefs()
    out: list[str] = []
    for r in prefs["roots"] + ([prefs["download_dir"]] if prefs["download_dir"] else []):
        if os.path.normcase(r) not in {os.path.normcase(x) for x in out}:
            out.append(r)
    return out


def default_hf_cache() -> str:
    try:
        from huggingface_hub import constants
        return str(constants.HF_HUB_CACHE)
    except ImportError:
        if env := os.environ.get("HF_HUB_CACHE"):
            return env
        home = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")
        return str(Path(home) / "hub")


# ---------- máy ----------

def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _cpu() -> str:
    name = ""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    if not name:
        import platform
        name = platform.processor() or "CPU"
    return f"{name} · {os.cpu_count() or '?'} luồng"


def _ram_gb() -> float | None:
    if os.name != "nt":
        try:
            return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
        except (ValueError, OSError, AttributeError):
            return None
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    try:
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.ullTotalPhys / 1024 ** 3
    except (OSError, AttributeError):
        pass
    return None


def _nvidia() -> tuple[str, float | None, float | None]:
    """Name, total VRAM and currently free VRAM on the first NVIDIA device."""
    exe = shutil.which("nvidia-smi")
    if not exe and os.name == "nt":
        candidate = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        exe = str(candidate) if candidate.is_file() else None
    if not exe:
        return "", None, None
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, encoding="utf8", errors="replace",
                             stdin=subprocess.DEVNULL, timeout=8, creationflags=_FLAGS)
    except (OSError, subprocess.SubprocessError):
        return "", None, None
    if out.returncode != 0 or not out.stdout.strip():
        return "", None, None
    fields = out.stdout.strip().splitlines()[0].rsplit(",", 2)
    if len(fields) != 3:
        return fields[0], None, None
    name, mem, free = (item.strip() for item in fields)
    return name, int(mem) / 1024 if mem.isdigit() else None, int(free) / 1024 if free.isdigit() else None


def _cuda_ct2() -> bool | None:
    """CUDA dùng được cho CTranslate2; None = chưa kiểm được (thiếu ctranslate2). Không nạp model."""
    if not _has("ctranslate2"):
        return None
    from .setup_service import cuda_available
    return cuda_available()


def _free_gb(directory: str) -> float | None:
    p = Path(directory)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free / 1024 ** 3
    except OSError:
        return None


def gb_text(value: float) -> str:
    return f"{value:.1f}".replace(".", ",") + " GB"


def size_text(size_gb: float) -> str:
    return f"{round(size_gb * 1000)} MB" if size_gb < 1 else gb_text(size_gb)


def probe() -> dict[str, Any]:
    gpu, vram, vram_free = _nvidia()
    directory = download_root() or default_hf_cache()
    return dict(cpu=_cpu(), gpu=gpu, vram=vram, vram_free=vram_free, cuda=_cuda_ct2(), ram=_ram_gb(), directory=directory,
                free=_free_gb(directory), libs={m: _has(m) for m in
                                                 ("faster_whisper", "nemo", "torch", "huggingface_hub",
                                                  "ctranslate2", "transformers")})


# ---------- model ----------

def _row(label: str, need: str, actual: str, level: str, status: str) -> dict[str, str]:
    return dict(label=label, need=need, actual=actual, level=level, status=status)


def _installed(model_id: str) -> bool:
    from .analysis import asr
    info = asr.MODELS[model_id]
    try:
        return asr.files_ready(info, info.locate(False))
    except (asr.ModelMissing, ImportError):
        return False


def _phowhisper_source_cached() -> bool:
    try:
        from huggingface_hub import snapshot_download
        # The source weights are Transformers, not a converted CT2 snapshot.
        folder = Path(snapshot_download(PHOWHISPER_SOURCE, cache_dir=download_root(), local_files_only=True))
        return all((folder / name).is_file() for name in ("config.json", "tokenizer.json")) and any(
            (folder / name).is_file() for name in ("pytorch_model.bin", "model.safetensors"))
    except (OSError, ValueError, ImportError):
        return False


def describe(model_id: str, m: dict[str, Any]) -> dict[str, Any]:
    from .analysis import asr
    info = asr.MODELS[model_id]
    meta = CATALOG.get(model_id, dict(name=model_id, language="", source=info.repo or ""))
    rows: list[dict[str, str]] = []
    libs = m["libs"]
    module, lib_label, _extra = ENGINE_LIBS[info.engine]
    lib_ok = libs.get(module, False) and (info.engine != "nemo" or libs.get("torch", False))
    installed = _installed(model_id) if libs.get("huggingface_hub") or info.local else False
    big = model_id in ("large-v3", "phowhisper-large")
    gpu, vram, cuda = m["gpu"], m["vram"], m["cuda"]

    # Thư viện
    rows.append(_row("Thư viện", lib_label, "Đã cài" if lib_ok else "Chưa cài",
                     "ok" if lib_ok else "bad", "Sẵn sàng" if lib_ok else "Thiếu thư viện, chưa chọn được"))

    # Tính toán: tách GPU/CUDA khỏi thư viện
    need = "GPU CUDA hoặc CPU int8" if info.engine == "ctranslate2" else "GPU CUDA (torch) hoặc CPU"
    if gpu and cuda:
        rows.append(_row("Tính toán", need, gpu, "ok", "Có CUDA"))
    elif gpu and cuda is None:
        rows.append(_row("Tính toán", need, gpu, "info", "Chưa kiểm được CUDA vì thiếu thư viện"))
    elif gpu:
        rows.append(_row("Tính toán", need, gpu, "warn" if big else "info",
                         "GPU có nhưng CUDA chưa dùng được, sẽ chạy CPU"))
    else:
        cpu_level = "ok" if model_id == "small" else "warn"
        rows.append(_row("Tính toán", need, m["cpu"], cpu_level,
                         "Chỉ CPU, chạy được" if model_id == "small" else "Chỉ CPU, chạy chậm"))
    on_gpu = bool(gpu and cuda)

    # VRAM: chỉ nêu số đã đo, không đặt ra yêu cầu mới
    if on_gpu and vram is not None and big:
        level = "ok" if vram > 4.5 else "warn" if vram >= LARGE_VRAM_GB else "bad"
        available = m.get("vram_free")
        actual = gb_text(vram)
        if available is not None:
            actual = f"Trống {gb_text(available)} / {gb_text(vram)}"
            if available < LARGE_VRAM_GB and level == "ok":
                level = "warn"
        status = {"ok": "Đủ", "warn": "Sát giới hạn", "bad": "Dễ thiếu VRAM"}[level]
        rows.append(_row("VRAM", f"Tham khảo {gb_text(LARGE_VRAM_GB)} với large-v3", actual, level, status))
    elif on_gpu and vram is not None and model_id == "parakeet-ctc-vi":
        level = "ok" if vram >= PARAKEET_VRAM_GB + 1 else "warn"
        rows.append(_row("VRAM", f"Khoảng {gb_text(PARAKEET_VRAM_GB)} trọng số", gb_text(vram), level,
                         "Đủ" if level == "ok" else "Sát giới hạn"))
    elif on_gpu and vram is not None:
        rows.append(_row("VRAM", "Ít hơn large-v3", gb_text(vram), "info", "Chưa đo mức đỉnh"))

    # Dung lượng
    need_gb = info.size_gb
    convert = model_id == "phowhisper-large" and not installed
    cached_source = convert and _phowhisper_source_cached()
    if convert and not cached_source:
        need_gb += PHOWHISPER_SOURCE_GB
    free = m["free"]
    if installed:
        rows.append(_row("Dung lượng", size_text(info.size_gb), "Đã có trên máy", "info", "Không cần tải"))
        disk_ok = True
    else:
        disk_ok = free is None or free >= need_gb * 1.05
        requirement = "6,2 GB gốc + 3,1 GB chuyển đổi" if convert and not cached_source else size_text(need_gb)
        rows.append(_row("Dung lượng", requirement, "Trống " + (gb_text(free) if free is not None else "?"),
                         "info" if free is None else "ok" if disk_ok else "bad",
                         "Chưa rõ" if free is None else "Đủ chỗ" if disk_ok else "Không đủ chỗ trống"))

    # Điều kiện tải
    download_ok = libs.get("huggingface_hub", False)
    note = ""
    if model_id == "phowhisper-large":
        missing = [x for x in CONVERT_LIBS if not libs.get(x)]
        download_ok = not missing
        if missing and not installed:
            rows.append(_row("Chuyển đổi", ", ".join(CONVERT_LIBS), "Thiếu " + ", ".join(missing), "bad",
                             "Chưa chuyển được"))
            note = ("Cần tải bản gốc vinai/PhoWhisper-large rồi chuyển tại máy. Thiếu thư viện "
                    + ", ".join(missing) + "; cài thêm trước (ứng dụng không tự cài).")
    elif not download_ok and not installed:
        note = "Thiếu huggingface_hub nên chưa tải được."

    can_select = installed and lib_ok
    can_download = (not installed) and lib_ok and download_ok and disk_ok
    if not lib_ok and not note:
        note = (f"Thiếu thư viện {lib_label}. Cài thêm gói --extra {_extra} rồi mở lại (tải thư viện lớn, "
                "ứng dụng không tự cài).")

    levels = [r["level"] for r in rows]
    level = "bad" if "bad" in levels else "warn" if "warn" in levels else "ok" if installed or can_download else "info"
    if not lib_ok:
        fit = "Thiếu thư viện"
    elif convert and not download_ok:
        fit = "Thiếu thư viện"
    elif level == "bad":
        fit = "Không đủ chỗ" if not disk_ok else "Dễ thiếu VRAM" if on_gpu else "Chưa dùng được"
    elif level == "warn":
        fit = "Sát giới hạn" if on_gpu else "Chạy được, chậm"
    else:
        fit = "Phù hợp"
    if not note:
        if not disk_ok:
            note = "Ổ hiện tại không đủ chỗ. Hãy chọn ổ khác để lưu mô hình."
        elif model_id == "small" and not on_gpu:
            note = "Whisper Small nhẹ hơn large-v3, phù hợp với máy chỉ có CPU."
        elif big and on_gpu and level in ("warn", "bad"):
            note = "Một lần thử large-v3 trên RTX 2050 dùng tới 3,6 GB VRAM. Nếu GPU bận, chọn Whisper Small hoặc dùng CPU."
        elif convert:
            note = ("Đã có bản gốc. Cần thêm khoảng 3,1 GB để chuyển đổi." if cached_source
                    else "Cần chỗ cho cả bản gốc và bản chuyển đổi, tổng cộng khoảng 9,3 GB.")
        elif big and not on_gpu:
            note = "Không có CUDA: chạy bằng CPU rất chậm với video dài. Nên dùng small."
        elif installed:
            note = "Đã có trên máy."
        else:
            note = f"Tải {size_text(need_gb)} từ HuggingFace khi bạn bấm Tải."
    size = PHOWHISPER_SOURCE_GB if convert else info.size_gb
    return dict(id=model_id, name=meta["name"], language=meta["language"], size=size_text(size),
                description=meta.get("description", ""), cached_source=cached_source,
                source=meta["source"], installed=installed, can_download=can_download, can_select=can_select,
                fit=fit, level=level, note=note, rows=rows)


def status(m: dict[str, Any] | None = None) -> dict[str, Any]:
    from .analysis import asr
    m = m or probe()
    if m["gpu"]:
        cuda = {True: "CUDA", False: "chưa có CUDA", None: "chưa kiểm CUDA"}[m["cuda"]]
        vram = f" · {gb_text(m['vram'])} VRAM" if m["vram"] is not None else ""
        gpu = f"{m['gpu']}{vram} · {cuda}"
    else:
        gpu = "Không thấy GPU NVIDIA"
    machine = dict(cpu=m["cpu"], gpu=gpu, ram=gb_text(m["ram"]) if m["ram"] else "?",
                   disk="Trống " + (gb_text(m["free"]) if m["free"] is not None else "?"), directory=m["directory"])
    default = load_prefs()["default"]
    order = ["large-v3", "small", "phowhisper-large", "parakeet-ctc-vi"]
    if not m["cuda"]:
        order[0], order[1] = order[1], order[0]
    ids = [i for i in order if i in asr.MODELS] + [i for i in asr.MODELS if i not in order]
    models = [describe(i, m) for i in ids]
    # An unplugged drive must not be shown as the active model. Keep the saved preference for reconnection.
    active = next((model["id"] for model in models if model["id"] == default and model["can_select"]), "")
    return {"type": "status", "machine": machine, "default": active, "models": models}


def _require_model(model_id: str) -> None:
    from .analysis import asr
    if model_id not in asr.MODELS:
        raise UserError(f"Không có model {model_id}. Chọn một trong: {', '.join(asr.MODELS)}.")


def select(model_id: str) -> dict[str, Any]:
    prefs = load_prefs()
    if model_id == "auto":
        prefs["default"] = ""
    else:
        _require_model(model_id)
        entry = describe(model_id, probe())
        if not entry["can_select"]:
            reason = entry["note"] if entry["fit"] == "Thiếu thư viện" else "model chưa có trên máy, bấm Tải trước."
            raise UserError(f"Chưa chọn được {entry['name']}: {reason}")
        prefs["default"] = model_id
    save_prefs(prefs)
    return status()


def set_directory(path: str) -> dict[str, Any]:
    p = Path(path)
    if not path or not p.is_absolute():
        raise UserError("Cần đường dẫn thư mục đầy đủ, ví dụ D:\\Models.")
    if p.exists() and not p.is_dir():
        raise UserError("Đường dẫn này là tệp, hãy chọn một thư mục.")
    try:
        p.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=p, prefix="contextcut-write-test-"):
            pass
    except OSError as e:
        raise UserError("Không ghi được vào thư mục này. Chọn thư mục khác.") from e
    prefs = load_prefs()
    old = prefs["download_dir"]
    if old and os.path.normcase(old) not in {os.path.normcase(r) for r in prefs["roots"]}:
        prefs["roots"].append(old)  # model đã tải ở thư mục cũ vẫn dùng được
    prefs["download_dir"] = str(p)
    save_prefs(prefs)
    return status()


def _percent(message: str) -> int:
    match = re.search(r"(\d+)/(\d+)", message)
    if match and int(match.group(2)) > 0:
        return max(0, min(100, int(int(match.group(1)) * 100 / int(match.group(2)))))
    return -1


def _convert_phowhisper(emit: Callable[[dict], None]) -> None:
    from .analysis import asr
    target_root = Path(download_root()) if download_root() else models_dir()
    out = target_root / asr.MODELS["phowhisper-large"].local
    if out.exists():
        # Không ghi đè: thư mục có sẵn nhưng thiếu tệp có thể là của người dùng
        raise UserError(f"Thư mục {out} đã có nhưng chưa đủ tệp. Đổi tên hoặc xoá nó rồi thử lại.")
    source = asr.ModelInfo("PhoWhisper-large (nguồn)", "ctranslate2", PHOWHISPER_SOURCE_GB, repo=PHOWHISPER_SOURCE)
    if _phowhisper_source_cached():
        from huggingface_hub import snapshot_download
        src = snapshot_download(PHOWHISPER_SOURCE, cache_dir=download_root(), local_files_only=True)
    else:
        src = source.locate(True, lambda msg: emit({"type": "progress", "message": msg, "percent": _percent(msg)}))
    emit({"type": "progress", "message": "Đang chuyển PhoWhisper sang CTranslate2 (vài phút)", "percent": -1})
    from ctranslate2.converters import TransformersConverter
    target_root.mkdir(parents=True, exist_ok=True)
    converter = TransformersConverter(src, copy_files=["tokenizer.json", "preprocessor_config.json"],
                                      load_as_float16=True)
    # Only clean up this run's private temporary folder, never a pre-existing user path.
    with tempfile.TemporaryDirectory(prefix="contextcut-pho-", dir=target_root) as work:
        partial = Path(work) / "ct2"
        converter.convert(str(partial), quantization="float16")
        if not asr.files_ready(asr.MODELS["phowhisper-large"], str(partial)):
            raise UserError("Chuyển đổi chưa tạo đủ tệp. Thử lại.")
        partial.rename(out)


def download(model_id: str, emit: Callable[[dict], None]) -> dict[str, Any]:
    from .analysis import asr
    _require_model(model_id)
    entry = describe(model_id, probe())
    if entry["installed"]:
        raise UserError(f"{entry['name']} đã có trên máy.")
    if not entry["can_download"]:
        raise UserError(f"Chưa tải được {entry['name']}: {entry['note']}")
    emit({"type": "progress", "message": f"Chuẩn bị tải {entry['name']}", "percent": 0})
    info = asr.MODELS[model_id]
    if model_id == "phowhisper-large":
        _convert_phowhisper(emit)
    else:
        path = info.locate(True, lambda msg: emit({"type": "progress", "message": msg, "percent": _percent(msg)}))
        if not asr.files_ready(info, path):
            raise UserError("Tải chưa đủ tệp. Bấm Tải lại để tải tiếp phần còn thiếu.")
    if not _installed(model_id):
        raise UserError("Đã tải nhưng chưa tìm thấy đủ tệp model. Bấm Tải lại.")
    emit({"type": "progress", "message": f"Đã tải xong {entry['name']}", "percent": 100})
    return status()


# ---------- CLI ----------

def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf8")
    except (AttributeError, ValueError):
        pass
    args = sys.argv[1:] if argv is None else argv
    try:
        if args == ["status"]:
            _emit(status())
        elif len(args) == 2 and args[0] == "select":
            _emit(select(args[1]))
        elif len(args) == 2 and args[0] == "directory":
            _emit(set_directory(args[1]))
        elif len(args) == 2 and args[0] == "download":
            _emit(download(args[1], _emit))
        else:
            _emit({"type": "error", "message": "Lệnh không hợp lệ: status | download MODEL | select MODEL | "
                                               "directory ĐƯỜNG_DẪN"})
            return 2
        return 0
    except UserError as e:
        _emit({"type": "error", "message": str(e)})
        return 1
    except KeyboardInterrupt:
        _emit({"type": "error", "message": "Đã huỷ. Phần đã tải được giữ lại, bấm Tải lại để tải tiếp."})
        return 1
    except OSError:
        _emit({"type": "error", "message": "Không tải hoặc ghi được tệp. Kiểm tra mạng, chỗ trống và quyền thư mục "
                                           "rồi bấm Tải lại; phần đã tải được giữ lại."})
        return 1
    except Exception:  # noqa: BLE001 — không in chi tiết có thể chứa đường dẫn riêng/token
        _emit({"type": "error", "message": "Không hoàn tất được. Kiểm tra thư viện và mạng rồi thử lại."})
        return 1


if __name__ == "__main__":
    sys.exit(main())

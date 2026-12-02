# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Tiến trình con crash (melt khi NVENC hỏng) phải chết ngay, không bật hộp "Application Error" chờ người bấm OK.

Hộp OK/Cancel hiện khi máy có JIT debugger (`AeDebug`) và WER không báo được (vd. sandbox của worker Codex);
máy thường thì WER im lặng, nên test kiểm cơ chế: gói đặt `SEM_NOGPFAULTERRORBOX` và tiến trình con kế thừa.
"""

import ctypes
import subprocess
import sys

import pytest

import contextcut_ai  # noqa: F401 — import gói là đặt chế độ lỗi

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="chỉ Windows có hộp lỗi")

SEM_NOGPFAULTERRORBOX = 0x0002


def test_package_import_disables_fault_dialog():
    assert ctypes.windll.kernel32.GetErrorMode() & SEM_NOGPFAULTERRORBOX


def test_child_process_inherits_error_mode():
    code = "import ctypes; print(ctypes.windll.kernel32.GetErrorMode())"
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=30, check=True)
    assert int(out.stdout) & SEM_NOGPFAULTERRORBOX

# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""contextcut-ai: MCP server nối AI agent với app ContextCut đang mở (docs/protocol.md)."""

import sys

__version__ = "0.1.0"


def _no_crash_dialogs() -> None:
    """Windows: tiến trình con (melt, ffmpeg) crash thì chết luôn, không bật hộp "Application Error".

    Máy có JIT debugger (Visual Studio ghi `AeDebug`) hiện hộp OK/Cancel và tiến trình crash treo tới khi có người
    bấm: job xuất đứng ở bước NVENC hỏng thay vì rơi về x264. Chế độ lỗi được tiến trình con kế thừa, nên đặt một lần
    khi nạp gói là phủ MCP server, worker job, tools và test.
    """
    if sys.platform != "win32":
        return
    import ctypes

    sem_failcriticalerrors, sem_nogpfaulterrorbox, sem_noopenfileerrorbox = 0x0001, 0x0002, 0x8000
    kernel32 = ctypes.windll.kernel32
    kernel32.SetErrorMode(kernel32.GetErrorMode() | sem_failcriticalerrors | sem_nogpfaulterrorbox | sem_noopenfileerrorbox)


_no_crash_dialogs()

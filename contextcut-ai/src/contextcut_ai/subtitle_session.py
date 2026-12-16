# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""Entry point for the Qt subtitle dialog. Run the same jobs and undo batch as the MCP client."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import threading
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import jobs, model_manager
from .analysis import asr
from .bridge_client import BridgeClient


class Request(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    session: str = Field(min_length=1)
    sequence: str = Field(min_length=1)
    revision: int
    recording: str = Field(min_length=1)
    track: int = Field(ge=-1)
    language: Literal["vi", "en", "auto"]
    zone: bool
    device: Literal["auto", "cpu", "cuda"]
    model: str
    replace: bool
    pause: bool


def emit(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def watch_cancel(cancelled):
    # QProcess owns the pipe. EOF also means the window's process has exited.
    try:
        while data := os.read(0, 128):
            if b"\n" in data:
                break
    finally:
        cancelled.set()


def check_cancel(cancelled):
    if cancelled.is_set():
        raise ValueError("Đã huỷ tạo phụ đề.")


def check_editor(state, request):
    if (state["session"], state["sequence"]["uuid"], state["revision"]) != (
            request.session, request.sequence, request.revision):
        raise ValueError("Timeline đã thay đổi. Mở lại cửa sổ Tạo phụ đề để cập nhật.")
    if not state["project"].get("companion_dir"):
        raise ValueError("Lưu dự án bằng Ctrl+S trước khi tạo phụ đề.")
    zone = state["selection"].get("zone") if request.zone else None
    if request.zone and not zone:
        raise ValueError("Chưa chọn vùng trên timeline.")
    return zone


class DialogBridge(BridgeClient):
    """Recheck the target even if the editor changed while the transcript was being read."""

    guard = None

    async def call(self, method, params=None, *, resend=True):
        if method == "apply_operations":
            request, zone, cancelled = self.guard
            state = await super().call("get_editor_state")
            if check_editor(state, request) != zone or params["base_revision"] != request.revision:
                raise ValueError("Vùng dựng đã thay đổi. Hãy chọn lại vùng.")
            check_cancel(cancelled)
        return await super().call(method, params, resend=resend)


async def sources(bridge):
    result = []
    cursor = None
    while True:
        page = await bridge.call("list_recordings", {"cursor": cursor} if cursor else {})
        for rec in page["recordings"]:
            if rec.get("ready") and rec["on_timeline"] and rec["audio_streams"]:
                result.append(dict(id=rec["id"], name=rec["name"], tracks=rec["audio_streams"]))
        cursor = page.get("next_cursor")
        if not cursor:
            return result


async def status(bridge):
    state = await bridge.call("get_editor_state")
    model = asr.default_model()
    if not asr.model_available(model):
        model = ""
    return dict(type="status", revision=state["revision"], session=state["session"],
                sequence=state["sequence"]["uuid"], saved=bool(state["project"].get("companion_dir")),
                zone=bool(state["selection"].get("zone")), model=model,
                model_name=model_manager.CATALOG[model]["name"] if model else "",
                sources=await sources(bridge))


async def tool(client, name, **params):
    response = await client.call_tool(name, params)
    text = response.content[0].text
    if response.is_error:
        raise ValueError(text)
    return json.loads(text)


async def wait_for_job(result, cancelled):
    if result.get("already_running"):
        raise ValueError("Bản ghi này đang được phiên âm. Hãy thử lại sau khi tác vụ đó kết thúc.")
    if result.get("cached"):
        return
    job_id = result["job_id"]
    while True:
        job = jobs.get(job_id)
        if cancelled.is_set():
            jobs.cancel(job_id)
            check_cancel(cancelled)
        if job["status"] in jobs.FINISHED:
            if job["status"] != "done":
                raise ValueError(job.get("error") or "Đã huỷ phiên âm.")
            return
        emit(type="progress", message=job["stage"], percent=int(95 * (job.get("progress") or 0)))
        await asyncio.sleep(0.5)


async def run(bridge, request, cancelled):
    from mcp import Client
    from .mcp_server import build_server

    check_cancel(cancelled)
    state = await bridge.call("get_editor_state")
    zone = check_editor(state, request)
    bridge.guard = request, zone, cancelled
    if request.recording not in {s["id"] for s in await sources(bridge)}:
        raise ValueError("Bản ghi chưa sẵn sàng trên timeline.")
    if request.model not in asr.MODELS or not asr.model_available(request.model):
        raise ValueError("Mô hình chưa sẵn sàng. Hãy mở lại bảng chọn mô hình.")
    language = request.language
    if request.model in ("phowhisper-large", "parakeet-ctc-vi"):
        if language == "en":
            raise ValueError("Mô hình này chỉ hỗ trợ tiếng Việt. Hãy chọn Whisper cho tiếng Anh.")
        language = "vi"
    tracks = [request.track] if request.track >= 0 else None
    emit(type="progress", message="Đang kiểm tra bản ghi", percent=-1)
    async with Client(build_server(bridge)) as client:
        check_cancel(cancelled)
        check_editor(await bridge.call("get_editor_state"), request)
        result = await tool(client, "transcribe", recording=request.recording, tracks=tracks,
                            language=language, model=request.model, device=request.device, allow_download=False)
        await wait_for_job(result, cancelled)
        check_cancel(cancelled)
        if check_editor(await bridge.call("get_editor_state"), request) != zone:
            raise ValueError("Vùng đã chọn đã thay đổi. Hãy chọn lại vùng.")
        if tracks is None:
            tracks = [t["index"] for t in result["tracks"]]
        if not tracks:
            raise ValueError("Chưa chọn kênh âm thanh.")
        emit(type="progress", message="Đang thêm phụ đề", percent=98)
        added = await tool(client, "add_subtitles", recording=request.recording, speakers=tracks,
                           replace=request.replace, split_on_pause=request.pause, **(zone or {}))
    return dict(type="done", message=f"Đã thêm {added['lines']} dòng phụ đề. Nhấn Ctrl+Z để hoàn tác.")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["status", "run"])
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--request")
    args = parser.parse_args()
    bridge = DialogBridge(expected_pid=args.pid)
    try:
        if args.action == "status":
            emit(**await status(bridge))
        else:
            cancelled = threading.Event()
            threading.Thread(target=watch_cancel, args=(cancelled,), daemon=True).start()
            emit(**await run(bridge, Request.model_validate_json(args.request), cancelled))
    except Exception as error:
        while isinstance(error, BaseExceptionGroup) and error.exceptions:
            error = error.exceptions[0]
        emit(type="error", message=str(error))
        return 1
    finally:
        await bridge.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

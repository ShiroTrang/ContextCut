# SPDX-FileCopyrightText: 2026 ContextCut contributors
# SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
"""MCP server stdio `contextcut-ai`: tool đọc và sửa timeline qua cầu nối, guide qua instructions/prompt/resource/tool."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import importlib.util
import json
import os
import time
import shutil
import subprocess
from collections.abc import AsyncIterator, Callable
from fractions import Fraction
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resources import TextResource
from mcp.server.mcpserver.utilities.types import Image
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import __version__, assets, captions, cutcheck, exporter, game_presets, guide, jobs, media, moments, montage
from . import outline as outline_file
from . import chapters, paths, pov, pov_edit, series, series_edit, trackmap, transcript, vision
from .analysis import asr, beats, pov_job
from .bridge_client import BridgeClient
from .errors import BridgeError, RpcError, agent_message

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
# Sửa được hoàn tác (Ctrl+Z) nhưng có thể xoá clip khỏi timeline
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)
ADDITIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
# Ghi dữ liệu của ContextCut (thư mục .contextcut), không đụng timeline
PROJECT_DATA = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)

OPS_SUMMARY = (
    "Op (frame nguyên, khoảng nửa mở, mọi op nhận reason): "
    "cut_range{start_f,end_f} cắt bỏ khoảng trên mọi track không khoá và kéo phần sau lên; "
    "split{clip_id,at_f}; trim{clip_id,start_f?,end_f?} mép mới trên timeline; move{clip_id,at_f,track?}; "
    "insert_clip{source,in_f,out_f,track,at_f,audio_track?,audio_stream?,audio?,gain_db?,allow_cut?} vào chỗ trống "
    "(allow_cut là lý do chấp nhận lỗi điểm cắt); "
    "add_music{source,at_f,in_f?,out_f?,track?,gain_db?}; "
    "title_card{text,start_f,end_f,track?,style=black|dim} thẻ chữ toàn màn hình; "
    "caption{text,start_f,end_f,speaker?,track?,style=bottom|top|pop}; "
    "pov_placeholder{pov,start_f,end_f,reason,track=V2}; pov_switch{pov,start_f,end_f,reason,main_track=V1,"
    "track=V2,label_track=V3,allow_cut?} giữ tiếng gốc, cần sync_pov và nhập video bạn vào bin; "
    "zoom{start_f,end_f,scale=1.2,focus_x,focus_y (0…1, điểm đứng yên),ramp_in_f?,ramp_out_f=0,ease=out|in|linear|smooth,"
    "track?} zoom vào gameplay trong một clip. "
    "visual_preset{clip_id,start_f,end_f,preset=freeze_red|freeze_bw|flash|glitch|shake} nhấn hình trong một clip. "
    "day_counter{start_f?,end_f?,style?,main_track?,track?} tính DAY N theo bản ghi; "
    "callout{kind=arrow|frame,rect,text?,point?,start_f,end_f,track?} tránh HUD. Tách hai loại này thành đợt riêng. "
    "Clip có tiếng đi cặp (linked) được cắt/dời cùng. Schema đầy đủ: list_operations."
)

# Ở mức module: `from __future__ import annotations` khiến pydantic tra chú thích kiểu trong globals
OpList = Annotated[list[dict[str, Any]], Field(min_length=1, max_length=200,
                                               description='Các op chạy theo thứ tự, vd. [{"type": "split", '
                                                           '"clip_id": 42, "at_f": 300, "reason": "…"}]')]


MAX_IMAGES = 12  # ảnh mỗi lần gọi (design: 8–12)
TILE_W = 256  # ô contact sheet: lưới 4×3 = 1024×432
RENDER_WAIT_S = 45  # render_frames chờ job melt chừng này trước khi trả job_id
EXPORT_WAIT_S = 50  # export chờ người dùng bấm Xuất chừng này trước khi trả job_id (client MCP hết giờ ~60 s)
OPEN_WAIT_MAX_S = 55

FrameList = Annotated[list[Annotated[int, Field(ge=0)]], Field(min_length=1, max_length=MAX_IMAGES,
                                                               description="tối đa 12 frame, vd. [43380, 43440]")]
ImageWidth = Annotated[int, Field(ge=160, le=1280, description="chiều rộng ảnh (px), cao theo tỉ lệ; 512 ≈ 200 token")]
FramesOn = Annotated[Literal["source", "timeline"], Field(
    description="source: frame trên bản ghi gốc (theo fps project); timeline: frame timeline, đổi qua clip của bản ghi")]

JOB_FIELDS = ("id", "kind", "status", "stage", "progress", "eta_s", "created_at", "started_at", "finished_at", "result",
              "error")


class SubtitleCorrection(BaseModel):
    """Một dòng từ preview và chính tả đã kiểm chứng. Không sửa mốc hoặc transcript."""
    model_config = ConfigDict(extra="forbid", strict=True)
    start_f: int = Field(ge=0)
    end_f: int = Field(gt=0)
    before: str = Field(min_length=1)
    after: str = Field(min_length=1, max_length=161)


def correct_subtitles(lines: list[dict], corrections: list[SubtitleCorrection], max_chars: int) -> None:
    # Chỉ sửa bản dựng trong bộ nhớ. Một mục lệch preview thì bỏ cả đợt trước khi gửi sang app.
    remaining = {(line["start_f"], line["end_f"], line["text"]): line for line in lines}
    for edit in corrections:
        line = remaining.pop((edit.start_f, edit.end_f, edit.before), None)
        if line is None:
            raise ToolError(f"Dòng ở frame {edit.start_f} bị trùng hoặc không khớp. Gọi lại add_subtitles(preview=true).")
        rows = edit.after.split("\n")
        if (len(rows) != edit.before.count("\n") + 1
                or any(not row.strip() or len(row) > max_chars or not row.isprintable() for row in rows)):
            raise ToolError(f"Giữ số hàng, chỉ dùng chữ hiển thị được và tối đa {max_chars} ký tự mỗi hàng.")
        line["text"] = edit.after


def job_view(job: dict[str, Any]) -> dict[str, Any]:
    view = {k: job.get(k) for k in JOB_FIELDS}
    if job.get("status") == "failed":
        view["log"] = job.get("log")
    return view


def compact(value: Any) -> str:
    """JSON một dòng, giữ nguyên chữ tiếng Việt: kết quả tool đi thẳng vào context của agent."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def build_server(bridge: BridgeClient | None = None) -> MCPServer:
    bridge = bridge or BridgeClient()
    topics = guide.load_topics()
    seen: dict[str, set[int]] = {}

    @asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await bridge.close()

    server = MCPServer("contextcut", title="ContextCut", version=__version__, instructions=guide.instructions(),
                       log_level="WARNING", lifespan=lifespan)

    def tool(annotations: ToolAnnotations, extra: str = "") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def register(fn: Callable[..., Any]) -> Callable[..., Any]:
            # docstring gom về một dòng: mô tả tool nằm trong context của agent ở mọi lượt
            description = " ".join(((fn.__doc__ or "") + " " + extra).split())
            server.add_tool(fn, description=description, structured_output=False, annotations=annotations)
            return fn
        return register

    read_tool = tool(READ_ONLY)

    async def call(method: str, params: dict[str, Any] | None = None, *, resend: bool = True) -> str:
        try:
            return compact(await bridge.call(method, params, resend=resend))
        except (BridgeError, RpcError) as e:
            raise ToolError(agent_message(e)) from e

    def present(**params: Any) -> dict[str, Any]:
        return {k: v for k, v in params.items() if v is not None}

    async def bridge_call(method: str, params: dict[str, Any] | None = None, *, resend: bool = True) -> dict[str, Any]:
        try:
            return await bridge.call(method, params, resend=resend)
        except (BridgeError, RpcError) as e:
            raise ToolError(agent_message(e)) from e

    async def companion(state: dict[str, Any] | None = None) -> Path:
        try:
            return paths.companion_dir(state if state is not None else await bridge_call("get_editor_state"))
        except paths.ProjectNotSaved as e:
            raise ToolError(str(e)) from e

    async def all_recordings() -> list[dict[str, Any]]:
        out, cursor = [], None
        while True:
            page = await bridge_call("list_recordings", present(limit=500, cursor=cursor))
            out += page["recordings"]
            if not (cursor := page.get("next_cursor")):
                return out

    async def whole_timeline() -> dict[str, Any]:
        """Mọi item của sequence (gộp các trang) kèm revision của trang đầu."""
        first = await bridge_call("get_timeline", {"limit": 1000})
        items, cursor = list(first["items"]), first.get("next_cursor")
        sources = dict(first.get("sources", {}))
        while cursor:
            page = await bridge_call("get_timeline", {"limit": 1000, "cursor": cursor})
            if page["revision"] != first["revision"]:
                raise ToolError("Timeline đã đổi giữa hai trang, đọc lại từ đầu.")
            sources.update(page.get("sources", {}))
            items += page["items"]
            cursor = page.get("next_cursor")
        return first | {"items": items, "sources": sources, "next_cursor": None}

    async def timed_segments(recording: str | None, on: str) -> tuple[list[dict[str, Any]], dict[str, Any], Any]:
        """Câu của transcript đã đổi ra frame (timeline hoặc nguồn) + thông tin trang (revision, fps) + store."""
        comp = await companion()
        store = trackmap.RecordingStore(comp)
        recs = [await find_recording(recording)] if recording else await all_recordings()
        loaded = []
        for rec in recs:
            info = store.get(rec["id"])
            tr = transcript.load(comp, info["file_hash"]) if info and info["path"] == rec.get("path") else None
            if tr:
                loaded.append((rec["id"], tr))
        if not loaded:
            raise ToolError("Chưa có transcript cho " + (f"bản ghi {recording}" if recording else "bản ghi nào")
                            + ": gọi transcribe(recording) rồi đợi job xong (get_job).")
        if on == "timeline":
            tl = await whole_timeline()
            fps = tl["fps"]["num"] / tl["fps"]["den"]
            segs = []
            for rec_id, tr in loaded:
                segs += transcript.on_timeline(tr, transcript.placements(tl["items"], rec_id), fps, rec_id)
            meta = {"revision": tl["revision"], "fps": tl["fps"], "duration_f": tl["sequence"]["duration_f"]}
        else:
            state = await bridge_call("get_editor_state")
            fps = state["profile"]["fps"]["num"] / state["profile"]["fps"]["den"]
            segs = [s for rec_id, tr in loaded for s in transcript.on_source(tr, fps, rec_id)]
            meta = {"revision": "source", "fps": state["profile"]["fps"]}
        segs.sort(key=lambda s: (s["start_f"], s["track"]))
        return segs, meta | {"fps_value": fps}, store

    def segment_matcher(store: Any, wanted: int | str) -> Callable[[dict[str, Any]], bool]:
        """Lọc câu theo index stream (số), role của track_map (mic, discord…) hoặc tên người nói."""
        def match(seg: dict[str, Any]) -> bool:
            if isinstance(wanted, int):
                return seg["track"] == wanted
            name = str(wanted).strip().lower()
            info = store.get(seg["recording"]) or {}
            roles = {t["index"]: t["role"] for t in info.get("track_map", [])}
            return roles.get(seg["track"]) == name or (seg["speaker"] or "").lower() == name
        return match

    async def enrich_captions(ops: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Op `caption` có `speaker`: điền màu/in hoa/nhãn theo người nói (speakers.json) và bắt mép về đầu/cuối từ
        của transcript (`snap`, mặc định bật; trường này không gửi sang app)."""
        if not any(op.get("type") == "caption" for op in ops):
            return ops, []
        try:
            comp = paths.companion_dir(await bridge_call("get_editor_state"))
        except paths.ProjectNotSaved:
            comp = None
        words, fps = None, 0.0
        if comp and any(op.get("type") == "caption" and op.get("snap", True) for op in ops):
            try:
                segs, meta, _ = await timed_segments(None, "timeline")
                words = [w | {"speaker": s["speaker"]} for s in segs for w in s["words"]]
                fps = meta["fps_value"]
            except ToolError:
                words = None  # chưa có transcript: không bắt mép
        out, snapped = [], []
        for i, op in enumerate(ops):
            if op.get("type") != "caption":
                out.append(op)
                continue
            op = dict(op)
            snap = op.pop("snap", True)
            for key, value in captions.speaker_style(comp, op.get("speaker")).items():
                op.setdefault(key, value)
            if snap and words:
                op, info = captions.snap_caption(op, words, fps)
                if info:
                    snapped.append({"op_index": i} | info)
            out.append(op)
        return out, snapped

    async def all_sources() -> list[dict[str, Any]]:
        out, cursor = [], None
        while True:
            page = await bridge_call("list_sources", present(limit=500, cursor=cursor))
            out += page["sources"]
            if not (cursor := page.get("next_cursor")):
                return out

    async def check_cuts(ops: list[dict], state: dict, sources: list[dict], *, montage: bool = False,
                         pov_edges: dict[int, list[pov_edit.CutEdge]] | None = None) -> dict:
        recordings = {src["id"]: src["path"] for src in sources if src.get("recording") and src.get("path")}
        try:
            comp = paths.companion_dir(state)
        except paths.ProjectNotSaved:
            comp = None
        rate = state["profile"]["fps"]
        return await asyncio.to_thread(cutcheck.check, ops, recordings, comp, rate["num"] / rate["den"],
                                       montage=montage, pov_edges=pov_edges)

    async def enrich_ops(ops: list[dict[str, Any]]) -> tuple[list[dict], list[dict], dict]:
        if any(op.get("type") in series_edit.TYPES for op in ops):
            try:
                comp, _, timeline, days = await series_context()
                games = {rid: rec.get("game") for rid, rec in trackmap.RecordingStore(comp).raw().items()}
                ops = series_edit.expand(ops, timeline, days, games)
            except (ValueError, OSError) as e:
                raise SeriesError(str(e)) from e
        enriched, snapped = await enrich_captions(ops)
        cuts = {"errors": [], "warnings": []}
        pov_edges = None
        has_pov = any(op.get("type") in pov_edit.POV_TYPES for op in enriched)
        if has_pov or any(op.get("type") == "insert_clip" for op in enriched):
            state = await bridge_call("get_editor_state")
            sources = await all_sources()
            if has_pov:
                timeline = await whole_timeline()
                comp = await companion(state)
                if state["revision"] != timeline["revision"] or comp != await companion():
                    raise ToolError("Project hoặc timeline vừa thay đổi, đọc lại trước khi chuyển POV.")
                try:
                    resolved = await asyncio.to_thread(pov_edit.enrich, comp, enriched, timeline, sources)
                    pov_edges = await asyncio.to_thread(pov_edit.cut_edges, enriched, resolved, timeline)
                    enriched = resolved
                except (pov.PovError, OSError) as e:
                    raise ToolError(str(e)) from e
            cuts = await check_cuts(enriched, state, sources, pov_edges=pov_edges)
        sent = [{key: value for key, value in op.items() if key != "allow_cut"} for op in enriched]
        return sent, snapped, cuts

    def merge_validation(result: dict, cuts: dict) -> dict:
        return result | {"ok": result["ok"] and not cuts["errors"],
                         "errors": result["errors"] + cuts["errors"],
                         "warnings": result["warnings"] + cuts["warnings"]}

    def require_valid_cuts(cuts: dict) -> None:
        if cuts["errors"]:
            raise ToolError(compact({"error": "Điểm cắt không hợp lệ.", **cuts}))

    async def source_paths() -> list[str]:
        return [src["path"] for src in await all_sources() if src.get("path")]

    def bin_by_path(sources: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return {assets.path_key(src["path"]): src for src in sources if src.get("path")}

    def bin_duration(src: dict[str, Any]) -> int:
        if src.get("ready") is False or src.get("duration_f") is None:
            raise ToolError(f"Nguồn {src['id']} chưa có độ dài. Đợi app nạp xong rồi gọi lại.")
        return src["duration_f"]

    async def beat_cache(path: Path) -> dict | None:
        try:
            if not path.is_file():
                raise FileNotFoundError(path)
            return await asyncio.to_thread(beats.load, path)
        except OSError as exc:
            raise ToolError(f"Không đọc được file nhạc hoặc cache phách của {path}: {exc}") from exc

    async def find_recording(rec_id: str) -> dict[str, Any]:
        cursor = None
        while True:
            page = await bridge_call("list_recordings", present(limit=500, cursor=cursor))
            for rec in page["recordings"]:
                if rec["id"] == rec_id:
                    return rec
            if not (cursor := page.get("next_cursor")):
                raise ToolError(f"Không có bản ghi id {rec_id!r} trong project (xem list_recordings).")

    video_cache: dict[tuple[str, int, int], tuple[str, media.VideoInfo | None]] = {}

    async def recording_video(recording: str) -> tuple[Path, str, media.VideoInfo]:
        """File, hash nhanh, thông tin hình của một bản ghi (ffprobe + hash nhớ theo kích thước/giờ sửa file)."""
        rec = await find_recording(recording)
        if rec.get("ready") is False:
            raise ToolError(f"Bản ghi {recording} đang nạp trong app: đợi vài giây rồi gọi lại.")
        path = Path(rec.get("path") or "")
        try:
            st = path.stat()
            key = (str(path), st.st_size, st.st_mtime_ns)
            if key not in video_cache:
                probe, file_hash = await asyncio.to_thread(lambda: (media.probe(path), media.fast_hash(path)))
                video_cache[key] = (file_hash, probe.video)
        except (OSError, subprocess.CalledProcessError, paths.ToolMissing) as e:
            raise ToolError(f"Không đọc được file bản ghi {rec.get('path')}: {e}") from e
        file_hash, video = video_cache[key]
        if video is None:
            raise ToolError(f"Bản ghi {recording} không có hình (chỉ có tiếng): không có khung hình để xem.")
        return path, file_hash, video

    async def vision_context() -> tuple[Fraction, Path | None]:
        """fps project (phân số) và thư mục đi kèm project (None khi chưa lưu: ảnh vào %LOCALAPPDATA%)."""
        state = await bridge_call("get_editor_state")
        fps = Fraction(state["profile"]["fps"]["num"], state["profile"]["fps"]["den"])
        try:
            return fps, paths.companion_dir(state)
        except paths.ProjectNotSaved:
            return fps, None

    async def to_source(recording: str, frames: list[int], on: str) -> list[int | str]:
        """Frame nguồn (fps project) cho từng frame; frame timeline không có bản ghi → câu lỗi thay cho số."""
        if on == "source":
            return list(frames)
        places = transcript.placements((await whole_timeline())["items"], recording)
        out: list[int | str] = []
        for f in frames:
            hit = next((p for p in places if p.start_f <= f < p.start_f + p.src_out_f - p.src_in_f), None)
            out.append(hit.src_in_f + f - hit.start_f if hit else
                       f"frame {f} không có trên timeline (bản ghi {recording} không hiện ở đó)")
        return out

    async def source_images(recording: str, frames: list[int], on: str, width: int):
        """Ảnh nguồn cho các frame → (fps project, fps nguồn, thư mục đi kèm, [(f, src_f | lỗi, Path | lỗi)])."""
        fps, comp = await vision_context()
        path, file_hash, video = await recording_video(recording)
        sources = await to_source(recording, frames, on)
        index = {f: vision.source_index(src, fps, video.fps) for f, src in zip(frames, sources) if isinstance(src, int)}
        out_dir = vision.frames_root(comp) / "analysis" / file_hash / "frames"
        try:
            got = await asyncio.to_thread(vision.extract_frames, path, list(index.values()), video.fps, width, out_dir)
        except (OSError, paths.ToolMissing) as e:
            raise ToolError(f"Không trích được ảnh: {e}") from e
        rows = [(f, src, got[index[f]] if isinstance(src, int) else src) for f, src in zip(frames, sources)]
        return fps, video.fps, comp, rows

    @read_tool
    async def get_editor_state() -> str:
        """Trạng thái ContextCut: project, fps (phân số num/den), kích thước, sequence, playhead_f, vùng chọn,
        track (id, tag V1/A1, tên, loại, khoá/ẩn/tắt tiếng), số clip/marker/bản ghi, revision. Gọi đầu tiên.
        Chỉ có số lượng: tên và chi tiết bản ghi ở list_recordings, clip và marker ở get_timeline."""
        state = await bridge_call("get_editor_state")
        if not state["project"].get("companion_dir"):
            state["save_hint"] = ("Nếu cần phiên âm hoặc phân tích, nhắc người dựng nhấn Ctrl+S ngay để lưu "
                                  "dự án .kdenlive. Đọc lại get_editor_state sau khi lưu.")
        return compact(state)

    def range_timecode(span: dict, fps: dict) -> str:
        def elapsed(frame: int) -> str:
            minutes, seconds = divmod(frame * fps["den"] // fps["num"], 60)
            return f"{minutes:02d}:{seconds:02d}"

        return f"{elapsed(span['start_f'])}–{elapsed(span['end_f'])}"

    def check_montage_ranges(current: dict | None, proposed: dict, fps: dict) -> None:
        def range_key(span: dict) -> tuple[str, int, int]:
            return span["recording"], span["start_f"], span["end_f"]

        previous = {segment["id"]: segment["ranges"] for segment in current["segments"]} if current else {}
        errors = []
        for segment in proposed["segments"]:
            if segment["style"] != "beat_montage":
                continue
            segment_id = segment["id"]
            old_ranges = {range_key(span) for span in outline_file._without_timecodes(previous.get(segment_id, []))}
            unseen: dict[str, list[str]] = {}
            for span in outline_file._without_timecodes(segment["ranges"]):
                recording, start, end = range_key(span)
                if (recording, start, end) in old_ranges or any(start <= f < end for f in seen.get(recording, ())):
                    continue
                unseen.setdefault(recording, []).append(range_timecode(span, fps))
            if unseen:
                ranges = ", ".join(f"bản ghi {recording} {', '.join(timecodes)}"
                                   for recording, timecodes in unseen.items())
                errors.append(f"Đoạn {segment_id} (beat_montage) có khoảng chưa xem hình: {ranges}.")
        if errors:
            raise ToolError(" ".join(errors) + " Gọi get_source_frames 2–3 frame trong mỗi khoảng, "
                            "chỉ giữ khoảng thấy rõ cảnh chết/pha hù, rồi lưu lại.")

    @read_tool
    async def get_outline() -> str:
        """Đọc dàn ý của project, số đoạn theo trạng thái và mốc mm:ss của từng khoảng. Dùng rev khi lưu lại."""
        state = await bridge_call("get_editor_state")
        comp = await companion(state)
        try:
            draft = outline_file.load(comp)
        except outline_file.OutlineError as e:
            raise ToolError(str(e)) from e
        if draft is None:
            return compact({"outline": None, "hint": "chưa có dàn ý: đề xuất rồi save_outline"})

        fps = state["profile"]["fps"]
        for segment in draft["segments"]:
            for span in segment["ranges"]:
                span["tc"] = range_timecode(span, fps)
        return compact({"outline": draft, "summary": outline_file.summary(draft)})

    @tool(ADDITIVE)
    async def save_outline(
        outline: Annotated[dict[str, Any] | None, Field(description="Dàn ý version 1, gồm title, game và segments")] = None,
        base_rev: Annotated[int | None, Field(description="rev từ get_outline, null khi tạo dàn ý lần đầu")] = None,
        patch: Annotated[list[dict[str, Any]] | None, Field(description="Đoạn cần sửa, gồm id và các trường cần đổi")] = None,
    ) -> str:
        """Lưu đề xuất dàn ý hoặc cập nhật đoạn đã dựng. Giữ quyết định và ghi chú của Nhan trong tab Dàn ý của dock Hoạt động AI.
        Truyền đúng một trong outline hoặc patch. Patch chỉ sửa đoạn có sẵn và không nhận user_note.
        Đánh dấu đã dựng: `patch=[{id, status: "built", built: {label, batch_id}}]` — không gửi lại cả dàn ý.
        Dàn ý có version: 1, title, game và segments. Mỗi đoạn có id, title, role (hook/context/body/climax/meanwhile/ending),
        style (normal/beat_montage/irony_cut/meanwhile/title_card), pov, reason, ranges, music (mã nhạc hoặc null),
        status (proposed/approved/rejected/built), user_note và built (null hoặc {label, batch_id}).
        Mỗi khoảng có recording (id trong bin), start_f, end_f và note. Frame nguồn theo fps project, end_f không tính.
        Đoạn beat_montage: mỗi khoảng mới phải có ít nhất một frame đã xem bằng get_source_frames trong phiên này.
        Nếu dàn ý đã thay đổi, đọc lại bằng get_outline."""
        if (outline is None) == (patch is None):
            raise ToolError("Truyền đúng một trong outline hoặc patch.")
        state = await bridge_call("get_editor_state")
        comp = await companion(state)
        try:
            current = outline_file.load(comp)
            if base_rev != (current.get("rev") if current is not None else None):
                raise outline_file.OutlineConflict(current if current is not None else {})
            proposed = outline_file.patch_segments(current, patch) if patch is not None else outline
            for segment in proposed.get("segments") or []:
                # Trường do app/Nhan quản lý: AI bỏ trống hay gửi null thì dùng mặc định (merge giữ giá trị cũ).
                if isinstance(segment, dict):
                    for key, default in (("user_note", ""), ("status", "proposed"), ("built", None)):
                        if segment.get(key) is None:
                            segment[key] = default
            errors = outline_file.validate(proposed)
            if errors:
                raise ToolError(compact({"error": "Dàn ý không hợp lệ.", "details": errors}))
            check_montage_ranges(current, proposed, state["profile"]["fps"])
            merged, warnings = outline_file.merge_ai_save(current, proposed)
            saved = await asyncio.to_thread(outline_file.save, comp, merged, base_rev, by="ai")
        except outline_file.OutlineConflict as e:
            raise ToolError(compact({"error": "conflict", "current_rev": e.current.get("rev"),
                                     "hint": "Dàn ý đã thay đổi, có thể Nhan vừa sửa trong app. "
                                             "Đọc lại bằng get_outline trước khi lưu."})) from e
        except outline_file.OutlineError as e:
            raise ToolError(str(e)) from e
        return compact({"rev": saved["rev"], "summary": outline_file.summary(saved), "warnings": warnings,
                        "reminder": "Nhắc Nhan duyệt trong tab Dàn ý của dock Hoạt động AI; chỉ dựng đoạn approved."})

    @read_tool
    async def get_timeline(
        start_f: Annotated[int | None, Field(ge=0, description="Frame đầu, mặc định 0")] = None,
        end_f: Annotated[int | None, Field(ge=1, description="Frame cuối (không tính), mặc định hết timeline")] = None,
        tracks: Annotated[list[int | str] | None, Field(description="Chỉ lấy các track này: id số hoặc tag như \"V1\"")] = None,
        limit: Annotated[int, Field(ge=1, le=1000, description="Số item tối đa mỗi trang")] = 100,
        cursor: Annotated[str | None, Field(description="next_cursor của trang trước; giữ nguyên bộ lọc")] = None,
    ) -> str:
        """Clip, composition và marker (guides) của sequence đang mở, lấy các item giao với khoảng nửa mở
        [start_f, end_f), sắp theo start_f rồi thứ tự track. Thời gian là frame theo fps project.
        Còn trang thì next_cursor khác null."""
        return await call("get_timeline",
                          present(start_f=start_f, end_f=end_f, tracks=tracks, limit=limit, cursor=cursor))

    @read_tool
    async def list_recordings(
        limit: Annotated[int | None, Field(ge=1, le=500, description="Số bản ghi tối đa mỗi trang (mặc định 100)")] = None,
        cursor: Annotated[str | None, Field(description="next_cursor của trang trước")] = None,
    ) -> str:
        """Các bản ghi (video nguồn, thường là file OBS) của project: id ổn định, đường dẫn, hash, độ dài theo frame
        project, fps nguồn, kích thước, stream audio, đã lên timeline chưa, track_map (stream nào là Mic/Discord/Game;
        null tới khi transcribe hoặc set_track_map lần đầu)."""
        result = await bridge_call("list_recordings", present(limit=limit, cursor=cursor))
        if result.get("recordings"):
            try:
                state = await bridge_call("get_editor_state")
                comp = paths.companion_dir(state)
                days = series.read_days(comp, result["recordings"], state["profile"]["fps"])
                records = trackmap.RecordingStore(comp).raw()
            except paths.ProjectNotSaved:
                days, records = {}, {}
            except ValueError as exc:
                raise ToolError(str(exc)) from exc
            for rec in result["recordings"]:
                entry = days.get(rec["id"], {})
                if entry.get("day_start"):
                    rec.update(day_start=entry["day_start"], day_changes=entry["changes"])
                if entry.get("warning"):
                    rec["day_warning"] = entry["warning"]
                known = trackmap.RecordingStore.probed(records.get(rec["id"]))
                if known and known["path"] == rec.get("path"):
                    rec["track_map"] = known["track_map"]
        return compact(result)

    async def series_context():
        state = await bridge_call("get_editor_state")
        comp = await companion(state)
        recs = await all_recordings()
        timeline = await whole_timeline()
        if state["revision"] != timeline["revision"] or comp != await companion():
            raise ToolError("Project hoặc timeline đã đổi, đọc lại trước khi tính ngày.")
        days = series.read_days(comp, recs, timeline["fps"])
        return comp, recs, timeline, days

    @tool(PROJECT_DATA)
    async def set_recording_day(
        recording: str, day_start: Annotated[int, Field(strict=True, ge=1, le=999999)] | None,
        changes: list[dict] | None = None,
    ) -> str:
        """Thay toàn bộ lịch ngày của bản ghi sau khi đã xác nhận. day_start ở frame 0, changes là các
        {start_f,day} theo frame nguồn ở fps project. day_start=null xoá lịch. Không sửa video hay timeline."""
        state = await bridge_call("get_editor_state")
        comp = await companion(state)
        rec = await find_recording(recording)
        if rec.get("ready") is False or comp != await companion():
            raise ToolError("Bản ghi chưa sẵn sàng hoặc project vừa đổi. Đọc lại list_recordings.")
        try:
            return compact(series.set_days(comp, rec, state["profile"]["fps"], day_start, changes))
        except (ValueError, OSError) as e:
            raise ToolError(str(e)) from e

    @read_tool
    async def get_days(main_track: str = "V1", outline_from: Literal["none", "source", "timeline"] = "none",
                       planned_hours: Annotated[float, Field(ge=0, le=1000)] = 0) -> str:
        """Lịch ngày theo bản ghi và các khoảng trên track chính. Tuỳ chọn đề xuất dàn ý từ nguồn hoặc timeline
        (chưa lưu). Dung lượng trống ổ project và ước lượng 15–25 GB/giờ cho số giờ dự tính quay thêm."""
        try:
            comp, recs, timeline, days = await series_context()
            spans = series.timeline_days(timeline, days, main_track)
            out = dict(recordings=days, spans=spans, revision=timeline["revision"], fps=timeline["fps"],
                       storage=await asyncio.to_thread(series_edit.storage, comp, recs, planned_hours))
            if outline_from != "none":
                selected = list(series_edit.source_spans(recs, days)) if outline_from == "source" else spans
                segments = chapters.propose_outline(selected, timeline["fps"])
                if len(segments) > 200:
                    raise ValueError("Dàn ý vượt 200 đoạn. Chia thành các tập ngắn hơn.")
                out["draft"] = dict(version=1, title="100 ngày Minecraft", game="minecraft-create", segments=segments)
            return compact(out)
        except (ValueError, OSError) as e:
            raise ToolError(str(e)) from e

    async def chapter_snapshot(main_track: str) -> dict:
        comp, _, timeline, days = await series_context()
        spans = series.timeline_days(timeline, days, main_track)
        result = chapters.export_chapters(timeline, outline_file.load(comp), spans)
        return result | {"revision": timeline["revision"]}

    @read_tool
    async def export_chapters(main_track: str = "V1") -> str:
        """Tạo văn bản chương YouTube từ guide, sự kiện đã duyệt và ngày trên timeline. Kiểm ready và warnings.
        Không ghi file, không xuất video hay đăng lên mạng."""
        try:
            return compact(await chapter_snapshot(main_track))
        except (ValueError, OSError, outline_file.OutlineError) as e:
            raise ToolError(str(e)) from e

    @tool(ADDITIVE)
    async def scan_day_hud(recording: str,
                           frames: Annotated[list[Annotated[int, Field(ge=0, strict=True)]], Field(min_length=1, max_length=120)],
                           rect: list[float] | None = None) -> str:
        """OCR cục bộ vùng F3 ở các frame nguồn chỉ định (fps project), rect=[x,y,w,h] chuẩn hoá.
        Đọc samples qua get_job rồi kiểm lại bằng get_source_frames. Không tự ghi ngày hoặc suy mốc chuyển."""
        comp = await companion()
        if importlib.util.find_spec("rapidocr_onnxruntime") is None:
            raise ToolError("Thiếu RapidOCR. Cài extra moments hoặc xác nhận thủ công bằng get_source_frames.")
        path, file_hash, _ = await recording_video(recording)
        state = await bridge_call("get_editor_state")
        if comp != await companion(state):
            raise ToolError("Project vừa đổi, kiểm lại bản ghi.")
        try:
            params = present(recording=recording, path=path.as_posix(), hash=file_hash, companion=comp.as_posix(),
                             fps=state["profile"]["fps"], frames=frames,
                             rect=series_edit.rect(rect) if rect is not None else None)
        except ValueError as e:
            raise ToolError(str(e)) from e
        job = jobs.submit("scan_day_hud", params)
        return compact({"job_id": job["id"], "status": job["status"]})

    @read_tool
    async def list_povs() -> str:
        """Các góc quay đã đăng ký trong project và lần đồng bộ thành công gần nhất theo từng người."""
        try:
            comp = await companion()
            data = await asyncio.to_thread(pov.load, comp)
            if data["povs"]:
                data = pov.with_decisions(data, await whole_timeline())
            return compact(data)
        except (pov.PovError, OSError) as e:
            raise ToolError(str(e)) from e

    @tool(PROJECT_DATA)
    async def register_pov(
        name: Annotated[str, Field(min_length=1, description="Tên người chơi do Nhan cung cấp")],
        color: Annotated[str, Field(description="Màu viền #RRGGBB")],
        folder: Annotated[str | None, Field(min_length=1, description="Thư mục tuyệt đối chứa video của bạn")] = None,
    ) -> str:
        """Chỉ thêm POV khi Nhan yêu cầu. Có thể đăng ký trước khi có video. Đổi thư mục sẽ bỏ kết quả sync cũ."""
        try:
            return compact(await asyncio.to_thread(pov.register, await companion(), name, color, folder))
        except (pov.PovError, OSError) as e:
            raise ToolError(str(e)) from e

    @tool(ADDITIVE)
    async def sync_pov(
        name: Annotated[str, Field(min_length=1, description="Tên đã register_pov")],
        recording: Annotated[str | None, Field(min_length=1, description="Id bản ghi Nhan nếu có nhiều file")] = None,
        friend_file: Annotated[str | None, Field(min_length=1, description="Tên video trong folder nếu có nhiều file")] = None,
        main_stream: Annotated[int | None, Field(ge=0, strict=True, description="Index audio tuyệt đối nguồn Nhan")] = None,
        friend_stream: Annotated[int | None, Field(ge=0, strict=True, description="Index audio tuyệt đối nguồn bạn")] = None,
        main_f: Annotated[int | None, Field(ge=0, strict=True, description="Mốc tay nguồn Nhan theo fps project")] = None,
        friend_f: Annotated[int | None, Field(ge=0, strict=True, description="Cùng sự kiện ở nguồn bạn theo fps project")] = None,
    ) -> str:
        """Đo lệch tiếng hai nguồn, kiểm thêm chuyển cảnh chung khi tiếng có trễ, hoặc dùng cặp mốc tay. Trả job_id cho get_job.
        Thời gian nguồn bạn bằng thời gian nguồn Nhan cộng offset_s. Giữ nguyên timeline."""
        state = await bridge_call("get_editor_state")
        comp = await companion(state)
        try:
            entry = await asyncio.to_thread(pov.get, comp, name)
            recordings = await all_recordings()
            if await companion() != comp:
                raise ToolError("Project đã đổi, kiểm tra lại danh sách POV.")
            params = await asyncio.to_thread(pov_job.prepare, comp, entry, recordings, state["profile"]["fps"],
                                             recording, friend_file, main_stream, friend_stream, main_f, friend_f)
            job = jobs.submit("sync_pov", params)
            return compact({"job_id": job["id"], "status": job["status"]})
        except (pov.PovError, OSError) as e:
            raise ToolError(str(e)) from e

    @read_tool
    async def list_sources(
        limit: Annotated[int | None, Field(ge=1, le=500, description="Số clip tối đa mỗi trang (mặc định 100)")] = None,
        cursor: Annotated[str | None, Field(description="next_cursor của trang trước")] = None,
    ) -> str:
        """Mọi clip trong bin (bản ghi, nhạc, SFX, ảnh, title…): id dùng làm source cho insert_clip/add_music, tên,
        loại, đường dẫn, độ dài theo frame project (null nếu không giới hạn), có hình/tiếng, đã nạp xong chưa."""
        return await call("list_sources", present(limit=limit, cursor=cursor))

    @read_tool
    async def list_assets(
        kind: Annotated[assets.AssetKind | None, Field(description="Lọc loại music, sfx hoặc meme")] = None,
        tags: Annotated[list[str] | None, Field(description="Asset phải có đủ các thẻ này (không phân biệt hoa thường, dấu)")] = None,
        query: Annotated[str | None, Field(description="Chuỗi con trong tên, id, thẻ, ghi chú hoặc người thể hiện; không cần dấu")] = None,
        issues_only: Annotated[bool, Field(description="Chỉ asset thiếu file hoặc chưa rõ nguồn/giấy phép")] = False,
    ) -> str:
        """Tìm asset trong thư viện (nhạc, SFX, meme): tình trạng file, giấy phép và id nguồn nếu đã có trong bin.
        issues_only=true trả thêm unverified_fields để kiểm nguồn và giấy phép. Xem workflow trước khi dùng."""
        try:
            entries = assets.search(assets.load(), kind, tags, query)
        except assets.AssetError as exc:
            raise ToolError(str(exc)) from exc
        rows = []
        for asset in entries:
            path = assets.abs_path(asset)
            missing, fields = not path.is_file(), assets.unverified_fields(asset)
            if not issues_only or missing or fields:
                rows.append((asset, path, missing, fields))
        sources = bin_by_path(await all_sources()) if rows else {}
        result = []
        for asset, path, missing, fields in rows:
            # abs_path đã resolve, dùng cùng quy tắc so đường dẫn với bin_by_path.
            src = sources.get(path.as_posix().casefold())
            item = asset.model_dump() | {"abs_path": path.as_posix(), "missing": missing, "unverified": bool(fields),
                                         "in_bin": src is not None, "source": src["id"] if src else None}
            if issues_only:
                item["unverified_fields"] = fields
            result.append(item)
        return compact({"assets": result})

    @tool(PROJECT_DATA)
    async def detect_beats(
        asset: Annotated[str | None, Field(min_length=1, description="Id nhạc trong thư viện (list_assets)")] = None,
        path: Annotated[str | None, Field(min_length=1, description="Đường dẫn file nhạc")] = None,
        source: Annotated[str | None, Field(min_length=1, description="Id nguồn trong bin (list_sources)")] = None,
        force: Annotated[bool, Field(description="Dò lại kể cả khi đã có cache")] = False,
    ) -> str:
        """Dò phách và phách đầu ô nhịp. Chọn đúng một trong asset, path, source. Trả tóm tắt cache hoặc job_id."""
        if sum(value is not None for value in (asset, path, source)) != 1:
            raise ToolError("Chọn đúng một trong asset, path và source.")
        if asset is not None:
            try:
                audio_path = assets.abs_path(assets.find(asset))
            except assets.AssetError as exc:
                raise ToolError(str(exc)) from exc
        elif source is not None:
            src = next((item for item in await all_sources() if item["id"] == source), None)
            if src is None or not src.get("path"):
                raise ToolError(f"Không tìm thấy file của nguồn {source!r} trong bin.")
            audio_path = Path(src["path"]).resolve()
        else:
            audio_path = Path(path).expanduser().resolve()
        if force:
            if not audio_path.is_file():
                raise ToolError(f"Không tìm thấy file nhạc {audio_path}.")
        elif (cached := await beat_cache(audio_path)) is not None:
            return compact(beats.summary(cached))
        if importlib.util.find_spec("librosa") is None:
            raise ToolError("Chưa cài thư viện dò phách. Chạy uv sync --directory contextcut-ai --extra moments "
                            "và giữ các --extra đã cài trước đó.")
        job = jobs.submit("detect_beats", {"path": audio_path.as_posix()})
        return compact({"job_id": job["id"], "status": job["status"],
                        "next": "Gọi get_job(job_id, wait_s=50), rồi gọi lại detect_beats với force=false."})

    @tool(ADDITIVE)
    async def beat_montage(
        moments: Annotated[list[dict], Field(min_length=1, max_length=199,
                                            description="Các khoảnh khắc theo thứ tự, mỗi mục có source (hoặc recording), "
                                                        "key_f, và tùy chọn src_start_f, src_end_f, note")],
        music: Annotated[str, Field(min_length=1, description="Id nhạc trong thư viện hoặc id nguồn trong bin")],
        at_f: Annotated[int, Field(ge=0, description="Frame timeline ứng với điểm vào bản nhạc")],
        track: Annotated[str, Field(min_length=1, description="Track video đặt các shot")] = "V1",
        unit: Annotated[montage.Unit, Field(description="beat, downbeat hoặc số nguyên dương (lấy mỗi N phách)")] = "beat",
        lead_units: Annotated[int, Field(ge=0, description="Số ô phách trước khoảnh khắc chính")] = 1,
        tail_units: Annotated[int, Field(ge=1, description="Số ô phách sau khoảnh khắc chính")] = 1,
        audio: Annotated[Literal["none", "original", "game"], Field(
            description="Tắt tiếng nguồn, dùng stream mặc định hoặc chọn stream đóng vai trò game")] = "none",
        clip_gain_db: Annotated[float, Field(ge=-60, le=20, description="Mức thay đổi âm lượng clip tiếng nguồn (dB)")] = -12,
        music_gain_db: Annotated[float, Field(ge=-60, le=20, description="Mức thay đổi âm lượng nhạc (dB)")] = 0,
        music_in_f: Annotated[int | None, Field(ge=0, description="Frame nguồn bắt đầu nhạc; mặc định phách đầu ô nhịp thứ nhất")] = None,
        music_extra_f: Annotated[int, Field(ge=0, description="Số frame nhạc kéo dài sau shot cuối")] = 0,
        preview: Annotated[bool, Field(description="Xem trước kế hoạch và kết quả kiểm tra")] = True,
        base_revision: Annotated[int | None, Field(ge=0, description="Revision vừa đọc, bắt buộc khi áp dụng")] = None,
        label: Annotated[str | None, Field(min_length=1, max_length=200, description="Tên bước undo")] = None,
    ) -> str:
        """Xếp và cắt các shot theo phách đã dò bằng detect_beats. Áp dụng cả montage trong một bước undo.
        Nếu nhạc thư viện chưa có trong bin, lần áp dụng sẽ nhập nhạc bằng một bước undo riêng."""
        if not preview and base_revision is None:
            raise ToolError("Cần base_revision để áp dụng montage.")
        if isinstance(unit, int) and unit < 1:
            raise ToolError("unit phải là số nguyên dương.")
        try:
            selected = [montage.Moment.model_validate(moment) for moment in moments]
        except ValidationError as exc:
            raise ToolError(f"Khoảnh khắc không hợp lệ: {exc}") from exc

        state = await bridge_call("get_editor_state")
        if not preview and state["revision"] != base_revision:
            raise ToolError(f"Timeline đã đổi (revision {state['revision']}). Đọc lại và xem trước montage.")
        rate = state["profile"]["fps"]
        fps = Fraction(rate["num"], rate["den"])
        sources = await all_sources()
        by_id = {src["id"]: src for src in sources}
        music_src = by_id.get(music)
        if music_src:
            if not music_src.get("path"):
                raise ToolError(f"Nguồn nhạc {music!r} trong bin không có file.")
            music_path = Path(music_src["path"])
        else:
            try:
                music_path = assets.abs_path(assets.find(music))
            except assets.AssetError as exc:
                raise ToolError(str(exc)) from exc
            music_src = bin_by_path(sources).get(assets.path_key(music_path))

        cached = await beat_cache(music_path)
        if cached is None:
            raise ToolError("Chưa có cache phách. Gọi detect_beats cho bản nhạc trước.")
        times = cached["beats"]
        if not times:
            raise ToolError("Bản nhạc chưa có phách dùng được cho montage.")
        if music_in_f is None:
            first = next((beat for beat in times if beat["downbeat"]), None)
            if first is None:
                raise ToolError("Không tìm thấy phách đầu ô nhịp. Hãy chỉ định music_in_f.")
            music_in_s = Fraction(str(first["t"]))
        else:
            music_in_s = music_in_f / fps

        durations: dict[str, int] = {}
        streams: dict[str, int] = {}
        store = trackmap.RecordingStore(await companion(state)) if audio == "game" else None
        for rec_id in dict.fromkeys(moment.source for moment in selected):
            if rec_id not in by_id:
                raise ToolError(f"Không có nguồn {rec_id!r} trong bin (xem list_sources).")
            durations[rec_id] = bin_duration(by_id[rec_id])
            if store is not None:
                info = store.get(rec_id) or {}
                stream = next((entry["index"] for entry in info.get("track_map", []) if entry["role"] == "game"), None)
                if stream is None:
                    raise ToolError(f"Nguồn {rec_id!r} thiếu stream role game trong track_map (xem set_track_map).")
                streams[rec_id] = stream

        plan = montage.plan(selected, times, fps, at_f, music_in_s, unit, lead_units, tail_units,
                            source_durations=durations, track=track, music_source=music_src["id"] if music_src else music,
                            audio=audio != "none", audio_streams=streams, clip_gain_db=clip_gain_db,
                            music_gain_db=music_gain_db, music_extra_f=music_extra_f)
        ops = plan["ops"]
        music_span = plan["music"]
        will_import = music_src is None and music_span is not None
        music_duration = bin_duration(music_src) if music_src else round(Fraction(str(cached["duration_s"])) * fps)
        cut_validation = await check_cuts(ops, state, sources, montage=True)
        if preview:
            if music_span is None:
                validation = {"ok": False, "errors": [{"message": "Không xếp được shot nào."}], "warnings": []}
            else:
                validation = await bridge_call("validate_operations", {"ops": ops[:-1] if will_import else ops})
                if will_import:
                    validation["unchecked_ops"] = [len(ops) - 1]
                    plan["warnings"].append(f"Sẽ nhập {music_path.name} vào bin khi áp dụng. App sẽ kiểm op add_music sau khi nhập.")
                    if music_span["out_f"] > music_duration:
                        validation["ok"] = False
                        validation["errors"].append({"op_index": len(ops) - 1, "field": "out_f",
                                                      "message": "Khoảng nhạc vượt thời lượng của file."})
            return compact({"plan": plan, "validation": merge_validation(validation, cut_validation), "will_import": will_import,
                            "revision": state["revision"]})
        if music_span is None:
            raise ToolError("Không xếp được shot nào. " + " ".join(plan["warnings"]))
        if music_span["out_f"] > music_duration:
            raise ToolError("Khoảng nhạc vượt thời lượng nguồn. Giảm số shot, số ô phách hoặc music_extra_f.")
        require_valid_cuts(cut_validation)

        imported = None
        if will_import:
            current = await bridge_call("get_editor_state")
            if (current["revision"] != base_revision or current["session"] != state["session"]
                    or current["sequence"]["uuid"] != state["sequence"]["uuid"]):
                raise ToolError("Project hoặc timeline đã đổi. Đọc lại và xem trước montage.")
            imported = await bridge_call("import_media", {"path": music_path.as_posix()}, resend=False)
            base_revision = imported["revision"]
            ops[-1]["source"] = imported["source"]["id"]

        shot_count = len(plan["shots"])
        undo_label = label or f"AI: montage theo phách ({shot_count} shot)"
        try:
            if imported:
                current = await bridge_call("get_editor_state")
                if (current["session"] != state["session"] or current["sequence"]["uuid"] != state["sequence"]["uuid"]
                        or current["revision"] != base_revision
                        or current["undo"]["index"] != state["undo"]["index"] + 1):
                    raise ToolError("Project hoặc timeline đã đổi trong lúc nhập nhạc. Đọc lại và xem trước montage.")
                if music_span["out_f"] > bin_duration(imported["source"]):
                    raise ToolError("Khoảng nhạc vượt thời lượng nguồn vừa nhập.")
            batch = await bridge_call("apply_operations", {
                "ops": ops, "base_revision": base_revision,
                "label": undo_label,
            }, resend=False)
        except ToolError as exc:
            if imported:
                raise ToolError(f"{exc} Nhạc đã được nhập riêng (batch_id {imported['batch_id']}).") from exc
            raise

        warnings = plan["warnings"] + batch["warnings"] + cut_validation["warnings"]
        cut_error = None
        cuts = plan["cuts_f"]
        try:
            timeline = await bridge_call("get_timeline", {"start_f": cuts[0], "end_f": cuts[-1],
                                                           "tracks": [track], "limit": 1000})
            clip_ids = {cid for i in range(shot_count) for cid in batch["created"].get(str(i), ())}
            items = [item for item in timeline["items"] if item["kind"] == "clip" and item["id"] in clip_ids]
            if len(items) == shot_count:
                # So mép clip thật với thời điểm phách thật trong bản nhạc đã đặt (không so với lưới đã làm tròn).
                origin = music_span["at_f"] - music_span["in_f"]
                beat_frames = [origin + Fraction(str(beat["t"])) * fps for beat in times]
                cut_error = round(float(max(min(abs(item[edge] - frame) for frame in beat_frames)
                                            for item in items for edge in ("start_f", "end_f"))), 2)
                if cut_error > 1:
                    warnings.append(f"Mép clip lệch phách tối đa {cut_error:g} frame.")
            else:
                warnings.append("Không tìm thấy đủ các clip montage vừa tạo để đo sai số cú cắt.")
        except ToolError as exc:
            warnings.append(f"Đã áp dụng montage. Không đọc được timeline để đo sai số: {exc}")
        return compact({"batch_id": batch["batch_id"], "revision": batch["revision"], "label": batch.get("label", undo_label),
                        "max_cut_error_f": cut_error,
                        "shots": plan["shots"], "warnings": warnings, "imported": imported,
                        "hint": "Ctrl+Z một lần hoàn tác cả montage"})

    @read_tool
    async def list_operations() -> str:
        """Danh mục op sửa timeline và schema tham số (kiểu, bắt buộc, khoảng, mặc định). Đọc trước lần sửa đầu."""
        result = await bridge_call("list_operations")
        for spec in result.get("ops", []):
            if spec["type"] in series_edit.TYPES:
                params = spec["params"]
                params["main_track"] = {"type": "track", "default": "V1", "required": False}
                params["game"] = {"type": "string", "required": False, "description": "Preset bảo vệ HUD"}
                if spec["type"] == "day_counter":
                    params.pop("day", None)
                    for key in ("start_f", "end_f", "style"):
                        params[key]["required"] = False
                    params["style"].pop("default", None)
            if spec["type"] in ("pov_placeholder", "pov_switch"):
                for key in ("color", "source", "in_f"):
                    spec["params"].pop(key, None)
                spec["params"]["main_track"] = {"type": "track", "default": "V1", "required": False,
                                                "description": "Track hình của Nhan để kiểm hai mép trên thời gian nguồn"}
        return compact(result)

    pov_batches = {}

    async def mirror_pov(comp: Path, result: dict) -> None:
        # Batch đã chạy. Lỗi ghi dữ liệu phụ không được khiến agent gửi lại op.
        try:
            timeline = await whole_timeline()
            if timeline["revision"] != result["revision"] or await companion() != comp:
                raise pov.PovError("Project hoặc timeline đã thay đổi.")
            await asyncio.to_thread(pov.save_decisions, comp, timeline)
        except (pov.PovError, OSError, ToolError) as e:
            result.setdefault("warnings", []).append({"code": "pov_save_failed", "message": str(e)})

    class SeriesError(ToolError):
        pass

    @tool(READ_ONLY, OPS_SUMMARY)
    async def validate_operations(ops: OpList) -> str:
        """Kiểm một đợt op với timeline hiện tại, không đổi gì: ok, errors, warnings.
        Lỗi điểm cắt bản ghi có op_index, field, code, message và suggest_f nếu tìm được mép gợi ý.
        Op đứng sau một op làm đổi timeline chỉ được kiểm gần đúng (apply kiểm lại đúng lúc)."""
        try:
            ops, snapped, cuts = await enrich_ops(ops)
        except SeriesError as exc:
            return compact({"ok": False, "errors": [{"code": "series", "message": str(exc)}], "warnings": []})
        result = await bridge_call("validate_operations", {"ops": ops})
        return compact(merge_validation(result, cuts) | ({"snapped": snapped} if snapped else {}))

    @tool(DESTRUCTIVE, OPS_SUMMARY)
    async def apply_operations(
        ops: OpList,
        base_revision: Annotated[int, Field(ge=0, description="revision vừa đọc từ get_editor_state/get_timeline")],
        label: Annotated[str, Field(min_length=1, max_length=200,
                                    description='Tên bước undo người dùng thấy, vd. "AI: cắt đoạn chết 03:10–04:02"')],
        reason: Annotated[str | None, Field(max_length=500, description="Lý do một câu cho cả đợt")] = None,
    ) -> str:
        """Sửa timeline đang mở: cả đợt là MỘT bước undo nhãn "AI: …" (Ctrl+Z hoàn tác cả đợt). Người dùng sửa chen
        ngang (revision khác base_revision) thì bị từ chối, không đổi gì. Op nào lỗi thì cả đợt tự hoàn tác.
        Trả batch_id (cho get_batch_status và undo_batch), revision mới, created (id clip mới theo op), warnings. Op caption có speaker được
        tự điền style theo người nói và bắt mép về đầu/cuối từ trong transcript (snapped cho biết đã dời gì)."""
        ops, snapped, cuts = await enrich_ops(ops)
        require_valid_cuts(cuts)
        comp = await companion() if any(op.get("type") in ("pov_placeholder", "pov_switch") for op in ops) else None
        try:
            result = await bridge.call("apply_operations",
                                       present(ops=ops, base_revision=base_revision, label=label, reason=reason), resend=False)
        except (BridgeError, RpcError) as e:
            raise ToolError(agent_message(e)) from e
        if comp:
            pov_batches[result["batch_id"]] = comp
            await mirror_pov(comp, result)
        return compact(result | {"warnings": result["warnings"] + cuts["warnings"]}
                       | ({"snapped": snapped} if snapped else {}))

    @tool(ADDITIVE)
    async def add_markers(
        markers: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=500,
                                                       description='[{"f": 43380, "comment": "phản ứng", "category": 2}]; '
                                                                   "category bỏ trống = loại mặc định")],
        base_revision: Annotated[int, Field(ge=0, description="revision vừa đọc")],
        label: Annotated[str | None, Field(min_length=1, max_length=200,
                                           description='Tên bước undo, mặc định "AI: thêm marker"')] = None,
    ) -> str:
        """Thêm guide (marker) trên timeline để chỉ chỗ cho người dùng xem: một bước undo. Không đổi clip."""
        return await call("add_markers", present(markers=markers, base_revision=base_revision, label=label),
                          resend=False)

    @read_tool
    async def get_batch_status(
        batch_id: Annotated[str, Field(min_length=1, description="batch_id của đợt sửa AI trong project đang mở")],
    ) -> str:
        """Đọc nhãn, lý do, op và trạng thái đợt sửa trong dock Hoạt động AI: pending, kept, undone hoặc discarded.
        can_undo cho biết đợt còn hoàn tác được ngay. can_keep dành cho nút Giữ của người dùng trong app.
        Lịch sử từ lần mở trước (historical) chỉ để xem. Id lạ trả lỗi not_found."""
        return await call("get_batch_status", {"batch_id": batch_id})

    @tool(DESTRUCTIVE)
    async def undo_batch(
        batch_id: Annotated[str, Field(min_length=1, description="batch_id của đợt sửa AI trong project đang mở")],
    ) -> str:
        """Hoàn tác đợt sửa của chính mình, chỉ khi nó còn là bước undo trên cùng (như Ctrl+Z một lần).
        Xem can_undo qua get_batch_status. Nút Giữ của người dùng chỉ đánh dấu đã xem."""
        result = await bridge_call("undo_batch", {"batch_id": batch_id}, resend=False)
        if comp := pov_batches.pop(batch_id, None):
            await mirror_pov(comp, result)
        return compact(result)

    @tool(ADDITIVE)
    async def import_media(
        path: Annotated[str, Field(min_length=1, description="Đường dẫn tuyệt đối tới file video/âm thanh/ảnh, vd. D:/Nhạc/Can Can.mp3")],
    ) -> str:
        """Nhập một file media (video, nhạc, SFX, ảnh) vào bin để dùng làm source; một bước undo. Chỉ nhận đuôi media,
        không nhận file qua symlink. Trả source (id, độ dài, ready); chưa ready thì đợi rồi xem list_sources.
        Nếu có profile_advice, báo người dựng trước khi chèn clip và đọc lại get_editor_state sau khi đổi profile."""
        result = await bridge_call("import_media", {"path": path}, resend=False)
        source = result["source"]
        if source.get("type") in ("video", "av"):
            # Đã nhập thành công. Lỗi đọc thêm metadata không được khiến agent nhập lại lần hai.
            try:
                state = await bridge_call("get_editor_state")
                profile = state["profile"]
                if profile["width"] > profile["height"]:
                    probe = await asyncio.to_thread(media.probe, path, timeout=4)
                    if advice := media.portrait_advice(probe.video, profile):
                        result["profile_advice"] = advice
            except (ToolError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, paths.ToolMissing):
                result["profile_advice"] = {"code": "profile_unchecked", "message": (
                    "Clip đã nhập. Kiểm tra khung hình của clip và dự án trước khi dựng. "
                    "Nếu app hỏi đổi profile, để người dựng chọn rồi đọc lại get_editor_state.")}
        return compact(result)

    @tool(PROJECT_DATA)
    async def set_track_map(
        recording: Annotated[str, Field(min_length=1, description="id bản ghi (list_recordings)")],
        tracks: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=32, description=(
            '[{"index": 2, "role": "mic", "speaker": "Nhan", "transcribe": true}]; index = audio_streams[].index; '
            "role: mix | mic | discord | game | desktop | other; speaker mặc định mic → Nhan, discord → bạn bè"))],
    ) -> str:
        """Sửa sơ đồ track audio của một bản ghi (stream nào là Mic của Nhan, Discord của bạn bè, game…). Mặc định
        ContextCut đoán theo tên stream rồi theo thứ tự OBS (1 trộn chung, 2 Mic, 3 Discord, 4 game, 5 desktop).
        Chỉ track transcribe=true được phiên âm. Lưu vào <project>.contextcut/recordings.json."""
        store = trackmap.RecordingStore(await companion())
        rec = await find_recording(recording)
        try:
            store.ensure(recording, rec["path"])
            updated = store.set_track_map(recording, tracks)
        except (ValueError, OSError) as e:
            raise ToolError(str(e)) from e
        return compact({"recording": recording, "track_map": updated["track_map"]})

    @read_tool
    async def get_job(
        job_id: Annotated[str | None, Field(description="job_id do transcribe… trả; bỏ trống để xem các job gần đây")] = None,
        wait_s: Annotated[int, Field(ge=0, le=55, description="chờ tối đa bấy nhiêu giây cho tới khi job xong rồi mới trả")] = 0,
    ) -> Any:
        """Theo dõi job nền (phiên âm, dựng khung hình…): status queued | running | done | failed | cancelled, stage,
        progress 0…1, eta_s, result khi xong (job render_frames trả kèm ảnh), error khi lỗi. Đợi job: gọi với wait_s=50
        (tool tự chờ, trả ngay khi xong) thay vì gọi dồn; job dài thì gọi lại vài lần như vậy."""
        try:
            if job_id:
                job = jobs.get(job_id)
                deadline = time.monotonic() + wait_s
                while job["status"] in jobs.ACTIVE and time.monotonic() < deadline:
                    await asyncio.sleep(0.5)
                    job = jobs.get(job_id)
                if job["kind"] == "render_frames" and job["status"] == "done":
                    shots = [Path(f["path"]) for f in (job.get("result") or {}).get("frames", [])]
                    return [compact(job_view(job)), *[Image(path=shot) for shot in shots if shot.exists()]]
                return compact(job_view(job))
            return compact({"jobs": [job_view(j) for j in jobs.recent()]})
        except KeyError as e:
            raise ToolError(f"Không có job {job_id!r} (xem get_job không tham số).") from e

    @tool(PROJECT_DATA)
    async def cancel_job(job_id: Annotated[str, Field(min_length=1, description="job_id cần huỷ")]) -> str:
        """Huỷ job nền: job đang chờ thì huỷ ngay, đang chạy thì dừng ở mốc kế tiếp (phần đã xong vẫn giữ để chạy tiếp)."""
        try:
            return compact(job_view(jobs.cancel(job_id)))
        except KeyError as e:
            raise ToolError(f"Không có job {job_id!r}.") from e

    @tool(PROJECT_DATA)
    async def transcribe(
        recording: Annotated[str, Field(min_length=1, description="id bản ghi (list_recordings)")],
        tracks: Annotated[list[int] | None, Field(description="index stream audio cần phiên âm; bỏ trống = các track "
                                                              "transcribe=true của track_map (Mic, Discord)")] = None,
        language: Annotated[str, Field(min_length=2, max_length=8, description="mã ngôn ngữ, vd. vi, en")] = "vi",
        model: Annotated[str | None, Field(description="small | large-v3 | phowhisper-large | parakeet-ctc-vi; mặc định theo máy")] = None,
        device: Literal["auto", "cpu", "cuda"] = "auto",
        prompt: Annotated[str | None, Field(max_length=500, description="tên riêng/thuật ngữ để nghe đúng chính tả, "
                                                                        "vd. \"Minecraft, creeper, Sang\"")] = None,
        force: Annotated[bool, Field(description="phiên âm lại dù đã có transcript")] = False,
        allow_download: Annotated[bool, Field(description="cho tải model còn thiếu; chỉ đặt true khi người dùng đã đồng ý")] = False,
    ) -> str:
        """Phiên âm lời thoại của một bản ghi theo từng từ (track Mic = Nhan, Discord = bạn bè). Chạy nền: trả job_id,
        theo dõi bằng get_job (vài phút cho một buổi dài), xong thì đọc bằng get_transcript. Đã có transcript cùng model
        thì trả ngay (cached). Thiếu model/thư viện thì báo dung lượng: hỏi người dùng trước khi cho tải."""
        comp = await companion()
        rec = await find_recording(recording)
        store = trackmap.RecordingStore(comp)
        try:
            info = store.ensure(recording, rec["path"])
        except OSError as e:
            raise ToolError(f"Không đọc được file bản ghi {rec.get('path')}: {e}") from e
        track_map = info["track_map"]
        if tracks:
            by_index = {t["index"]: t for t in track_map}
            unknown = [i for i in tracks if i not in by_index]
            if unknown:
                raise ToolError(f"Bản ghi {recording} không có stream audio {unknown} (có: {list(by_index)}).")
            chosen = [by_index[i] for i in tracks]
        else:
            chosen = [t for t in track_map if t["transcribe"]]
        if not chosen:
            raise ToolError("Không có track nào được đánh dấu phiên âm: dùng set_track_map hoặc truyền tracks.")
        model = model or asr.default_model()
        if not language.isascii() or not language.isalpha():
            raise ToolError("Mã ngôn ngữ không hợp lệ.")
        if model not in asr.MODELS:
            raise ToolError(f"Model {model!r} không có; chọn một trong: {', '.join(asr.MODELS)}.")
        base = comp / "analysis" / info["file_hash"]
        transcript_file = base / "transcript.json"
        if transcript_file.exists() and not force:
            done = json.loads(transcript_file.read_text(encoding="utf-8"))
            have = {(t["index"], t.get("model"), t.get("language")) for t in done.get("tracks", [])}
            if all((t["index"], model, language) in have for t in chosen):
                wanted = {t["index"] for t in chosen}
                return compact({"cached": True, "transcript": transcript_file.as_posix(), "model": model,
                                "tracks": [t for t in done["tracks"] if t["index"] in wanted],
                                "segments": sum(1 for s in done["segments"] if s["track"] in wanted)})
        engine = asr.MODELS[model].engine
        needed = "faster_whisper" if engine == "ctranslate2" else "nemo"
        if importlib.util.find_spec(needed) is None or importlib.util.find_spec("huggingface_hub") is None:
            extra = "analysis" if engine == "ctranslate2" else "parakeet"
            raise ToolError(f"Chưa cài thư viện phân tích cho {model}: uv sync --directory contextcut-ai --extra {extra} "
                            "(tải vài GB thư viện; hỏi người dùng trước).")
        try:
            asr.MODELS[model].locate(allow_download=False)
        except asr.ModelMissing as e:
            if not allow_download or asr.MODELS[model].local:
                raise ToolError(f"{e} Hỏi người dùng có đồng ý tải không trước khi gọi lại.") from e
        for job in jobs.recent(50):
            p = job.get("params") or {}
            if (job["kind"] == "transcribe" and job["status"] in jobs.ACTIVE and p.get("model") == model
                    and (p.get("recording") or {}).get("file_hash") == info["file_hash"]):
                return compact({"job_id": job["id"], "status": job["status"], "already_running": True})
        if force:
            for t in chosen:
                shutil.rmtree(base / "asr" / f"{t['index']}-{model}-{language}", ignore_errors=True)
        params = {"recording": {"id": recording, "path": info["path"], "file_hash": info["file_hash"]},
                  "companion": Path(comp).as_posix(), "tracks": chosen, "language": language, "model": model,
                  "prompt": prompt, "allow_download": allow_download, "device": device}
        job = jobs.submit("transcribe", params)
        return compact({"job_id": job["id"], "status": job["status"], "model": model,
                        "tracks": [{"index": t["index"], "role": t["role"], "speaker": t["speaker"]} for t in chosen],
                        "next": "get_job(job_id) sau 30–60 s; xong thì get_transcript"})

    @read_tool
    async def get_transcript(
        recording: Annotated[str | None, Field(description="id bản ghi; bỏ trống = mọi bản ghi đã có transcript")] = None,
        start_f: Annotated[int | None, Field(ge=0, description="lấy câu giao [start_f, end_f)")] = None,
        end_f: Annotated[int | None, Field(ge=1, description="frame cuối (không tính)")] = None,
        track: Annotated[int | str | None, Field(description="index stream, role (mic, discord) hoặc tên người nói")] = None,
        on: Annotated[Literal["timeline", "source"], Field(description="timeline: frame trên timeline đang mở (chỉ "
                                                                         "phần bản ghi đang hiện); source: frame trên bản ghi gốc")] = "timeline",
        words: Annotated[bool, Field(description="kèm từng từ với frame (để đặt câu đắt chính xác)")] = False,
        limit: Annotated[int, Field(ge=1, le=500, description="số câu tối đa mỗi trang")] = 100,
        cursor: Annotated[str | None, Field(description="next_cursor của trang trước; giữ nguyên bộ lọc")] = None,
    ) -> str:
        """Lời thoại đã phiên âm theo câu: người nói (Nhan, bạn bè…), start_f/end_f, tc (mm:ss.ff), chữ; low_conf là
        từ máy nghe chưa chắc. Mặc định tính theo timeline đang mở: phần bị cắt khỏi timeline không có. Đọc theo
        khoảng (start_f/end_f) để không tràn context; words=true khi cần mốc từng từ."""
        segs, meta, store = await timed_segments(recording, on)
        if track is not None:
            segs = [s for s in segs if segment_matcher(store, track)(s)]
        if start_f is not None:
            segs = [s for s in segs if s["end_f"] > start_f]
        if end_f is not None:
            segs = [s for s in segs if s["start_f"] < end_f]
        offset = 0
        if cursor:
            rev, _, off = cursor.rpartition(":")
            if rev != str(meta["revision"]) or not off.isdigit():
                raise ToolError("Timeline đã đổi (hoặc cursor sai) từ trang trước: đọc lại từ trang đầu (bỏ cursor).")
            offset = int(off)
        page = segs[offset:offset + limit]
        out = []
        for s in page:
            item = {"recording": s["recording"], "track": s["track"], "speaker": s["speaker"], "start_f": s["start_f"],
                    "end_f": s["end_f"], "tc": transcript.timecode(s["start_f"], meta["fps_value"]), "text": s["text"]}
            if s["partial"]:
                item["partial"] = True
            if words:
                item["words"] = [{"w": w["w"], "start_f": w["start_f"], "end_f": w["end_f"], "p": w.get("p")}
                                 for w in s["words"]]
            else:
                low = [w["w"] for w in s["words"] if w.get("p") is not None and w["p"] < 0.4]
                if low:
                    item["low_conf"] = low
            out.append(item)
        more = offset + limit < len(segs)
        return compact({"on": on, "revision": meta["revision"], "fps": meta["fps"], "total": len(segs),
                        "segments": out, "next_cursor": f"{meta['revision']}:{offset + limit}" if more else None})

    @tool(PROJECT_DATA)
    async def analyze_moments(
        recording: Annotated[str, Field(min_length=1, description="id bản ghi (list_recordings)")],
        game: Annotated[str | None, Field(description="id preset game; bỏ trống = dùng preset đã lưu")] = None,
        force: Annotated[bool, Field(description="chạy lại cả các giai đoạn đã xong")] = False,
        allow_download: Annotated[bool, Field(description="cho tải model AudioSet (~350 MB) khi người dùng đồng ý")] = False,
    ) -> str:
        """Dò phản ứng, cười/la, khoảng im, cắt cảnh và sự kiện theo preset game. Trả job_id để theo dõi bằng get_job,
        rồi đọc ứng viên qua find_moments. Giai đoạn đã xong được dùng lại nếu tham số không đổi."""
        comp = await companion()
        rec = await find_recording(recording)
        if rec.get("ready") is False:
            raise ToolError(f"Bản ghi {recording} đang nạp trong app: đợi vài giây rồi gọi lại.")
        store = trackmap.RecordingStore(comp)
        try:
            info = store.ensure(recording, rec["path"])
        except (OSError, subprocess.CalledProcessError, paths.ToolMissing) as exc:
            raise ToolError(f"Không đọc được file bản ghi {rec.get('path')} ({exc}).") from exc
        selected = game if game is not None else info["game"]
        if selected is not None:
            try:
                selected = game_presets.load_preset(selected).id
            except game_presets.PresetError as exc:
                try:
                    options = ", ".join(f"{p.id} ({p.name})" for p in game_presets.list_presets()) or "chưa có"
                except game_presets.PresetError:
                    raise ToolError(str(exc)) from exc
                raise ToolError(f"Không có preset game {selected!r}. Preset hiện có gồm {options}.") from exc
        if any(importlib.util.find_spec(module) is None
               for module in ("librosa", "rapidocr_onnxruntime", "transformers", "torch")):
            raise ToolError("Chưa cài thư viện dò khoảnh khắc. Chạy uv sync --directory contextcut-ai --extra moments "
                            "và giữ các --extra đã cài trước đó.")
        params = {"path": info["path"], "hash": info["file_hash"], "companion": comp.as_posix(),
                  "track_map": info["track_map"], "game": selected, "allow_download": allow_download, "force": force}
        if game is not None:
            store.set_game(recording, selected)
        for job in jobs.recent(50):
            if job["kind"] == "analyze_moments" and job["status"] in jobs.ACTIVE and job.get("params") == params:
                return compact({"job_id": job["id"], "status": job["status"], "already_running": True})
        job = jobs.submit("analyze_moments", params)
        return compact({"job_id": job["id"], "status": job["status"], "game": selected,
                        "next": "Gọi get_job(job_id, wait_s=50) để theo dõi, rồi gọi find_moments."})

    @read_tool
    async def find_moments(
        recording: Annotated[str | None, Field(description="id bản ghi; bỏ trống = mọi bản ghi đã phân tích")] = None,
        kinds: Annotated[list[str] | None, Field(description="lọc loại, vd. reaction, laugh, death, scene_cut")] = None,
        start_f: Annotated[int | None, Field(ge=0, description="lấy sự kiện giao khoảng [start_f, end_f)")] = None,
        end_f: Annotated[int | None, Field(ge=1, description="frame cuối (không tính)")] = None,
        on: FramesOn = "source",
        min_score: Annotated[float, Field(ge=0, le=1, description="điểm tối thiểu của ứng viên")] = 0.3,
        limit: Annotated[int, Field(ge=1, le=500, description="số ứng viên tối đa mỗi trang")] = 50,
        cursor: Annotated[str | None, Field(description="next_cursor của trang trước; giữ nguyên bộ lọc")] = None,
    ) -> str:
        """Đọc khoảnh khắc từ analyze_moments, xếp điểm cao trước. f là frame đỉnh, said là lời thoại quanh mốc
        nếu đã phiên âm. Với on=timeline, chỉ hiện phần còn trên timeline."""
        if start_f is not None and end_f is not None and end_f <= start_f:
            raise ToolError("end_f phải lớn hơn start_f.")
        state = await bridge_call("get_editor_state")
        comp = await companion(state)
        records = trackmap.RecordingStore(comp).raw()
        recs = [await find_recording(recording)] if recording is not None else await all_recordings()
        loaded = {}
        for rec in recs:
            rec_id = rec["id"]
            info = trackmap.RecordingStore.probed(records.get(rec_id))
            if info and Path(info["path"]) == Path(rec.get("path") or ""):
                data = moments.load(comp, info["file_hash"])
                if data is not None:
                    loaded[rec_id] = (info, data)
        if not loaded:
            raise ToolError("Chưa có dữ liệu khoảnh khắc. Gọi analyze_moments(recording) rồi đợi job qua get_job.")

        revision, fps = "source", state["profile"]["fps"]
        timeline = None
        if on == "timeline":
            timeline = await whole_timeline()
            revision, fps = timeline["revision"], timeline["fps"]
        fps_value = fps["num"] / fps["den"]
        offset = 0
        if cursor:
            rev, _, off = cursor.rpartition(":")
            if rev != str(revision) or not off.isdigit():
                raise ToolError("Timeline đã đổi (hoặc cursor sai) từ trang trước. Đọc lại từ trang đầu (bỏ cursor).")
            offset = int(off)

        candidates, incomplete = [], []
        for rec_id, (info, data) in loaded.items():
            places = transcript.placements(timeline["items"], rec_id) if timeline is not None else None
            incomplete.extend(item | {"recording": rec_id} for item in moments.incomplete(data))
            for event in moments.query(data, kinds, None, None, min_score, None):
                for lo, hi, peak, place in moments.frame_ranges(event, fps_value, places):
                    if (start_f is not None and hi <= start_f) or (end_f is not None and lo >= end_f):
                        continue
                    item = {"kind": event["kind"], "f": peak, "start_f": lo, "end_f": hi,
                            "tc": transcript.timecode(peak, fps_value), "score": event["score"], "role": event.get("role")}
                    item.update({key: event["detail"][key] for key in ("label", "event") if key in event["detail"]})
                    if recording is None:
                        item["recording"] = rec_id
                    candidates.append((item, rec_id, place, event))
        candidates.sort(key=lambda candidate: (-candidate[0]["score"], candidate[0]["f"]))

        days = series.read_days(comp, recs, fps)
        words_by_placement = {}
        transcripts = {}
        page = []
        for item, rec_id, place, event in candidates[offset:offset + limit]:
            info, _ = loaded[rec_id]
            key = (rec_id, place)
            if key not in words_by_placement:
                if rec_id not in transcripts:
                    transcripts[rec_id] = transcript.load(comp, info["file_hash"])
                tr = transcripts[rec_id]
                segments = []
                if tr:
                    segments = (transcript.on_source(tr, fps_value, rec_id) if place is None
                                else transcript.on_timeline(tr, [place], fps_value, rec_id))
                speech = {t["index"] for t in info["track_map"] if t["role"] in ("mic", "discord", "mix")}
                words_by_placement[key] = sorted((word for seg in segments if seg["track"] in speech
                                                  for word in seg["words"]), key=lambda word: word["start"])
            said = moments.nearby_speech(words_by_placement[key], event, fps_value, place)
            if said:
                item["said"] = said
            source_f = item["f"] if place is None else item["f"] - place.start_f + place.src_in_f
            if (day := series.day_at(days[rec_id], source_f)) is not None:
                item["day"] = day
            page.append(item)

        more = offset + limit < len(candidates)
        out = {"on": on, "revision": revision, "fps": fps, "total": len(candidates), "items": page,
               "next_cursor": f"{revision}:{offset + limit}" if more else None,
               "hint": "Xem ảnh chỉ quanh ứng viên đáng chú ý: get_source_frames(recording, [f…])"}
        if recording is not None:
            out["recording"] = recording
        if incomplete:
            out["incomplete"] = incomplete
        return compact(out)

    @tool(DESTRUCTIVE)
    async def add_subtitles(
        start_f: Annotated[int | None, Field(ge=0, description="đầu khoảng trên timeline; mặc định 0")] = None,
        end_f: Annotated[int | None, Field(ge=1, description="cuối khoảng (không tính); mặc định hết timeline")] = None,
        recording: Annotated[str | None, Field(description="chỉ lời của bản ghi này; mặc định mọi bản ghi có transcript")] = None,
        speakers: Annotated[list[str | int] | None, Field(description="lọc theo tên, role mic|discord hoặc index stream audio")] = None,
        split_on_pause: Annotated[bool, Field(description="tách câu ở khoảng nghỉ ngắn")] = True,
        replace: Annotated[bool, Field(description="xoá phụ đề cũ bắt đầu trong khoảng trước khi thêm")] = True,
        preview: Annotated[bool, Field(description="chỉ trả các dòng sẽ thêm, không sửa timeline")] = False,
        max_chars: Annotated[int, Field(ge=20, le=80, description="ký tự tối đa mỗi dòng (design: 32–42)")] = 42,
        corrections: Annotated[list[SubtitleCorrection] | None, Field(
            description="Sửa chính tả đã xác nhận. Chép start_f, end_f, before (text gốc) từ preview, after là chữ mới.")] = None,
        label: Annotated[str | None, Field(min_length=1, max_length=200, description="nhãn bước undo")] = None,
    ) -> str:
        """Phụ đề đầy đủ: lấy lời thoại đã phiên âm trong khoảng (theo timeline đang mở), ngắt dòng ≤ max_chars ở
        chỗ nghỉ, mỗi dòng hiện từ đầu từ đầu tới cuối từ cuối, rồi đưa vào track phụ đề của Kdenlive trong MỘT bước undo
        (Ctrl+Z). preview=true để xem trước và rà review (index từ 0, low_conf hoặc fast_reading). corrections chỉ
        áp dụng cho lần gọi hiện tại. Cần transcript (transcribe). Câu đắt chọn lọc thì dùng op caption."""
        segs, meta, store = await timed_segments(recording, "timeline")
        fps = meta["fps_value"]
        lo = start_f or 0
        hi = end_f if end_f is not None else meta["duration_f"]
        if hi <= lo:
            raise ToolError("end_f phải lớn hơn start_f.")
        if speakers:
            matchers = [segment_matcher(store, s) for s in speakers]
            segs = [s for s in segs if any(m(s) for m in matchers)]
        clipped = []
        for s in segs:
            words = [w | {"end_f": min(w["end_f"], hi)} for w in s["words"] if lo <= w["start_f"] < hi]
            if words:
                clipped.append(s | {"words": words})
        lines = captions.build_lines(clipped, fps, max_chars=max_chars, min_chars=min(32, max_chars - 10),
                                     pause_s=0.5 if split_on_pause else 1.5, seg_gap_s=0.25 if split_on_pause else 1.5,
                                     keep_words=preview)
        for line in lines:
            line["end_f"] = max(line["start_f"] + 1, min(line["end_f"], hi))
        if corrections:
            correct_subtitles(lines, corrections, max_chars)
        tc = transcript.timecode
        if preview:
            review = captions.review_lines(lines, clipped, fps)
            for line in lines:
                del line["_words"]
            return compact({"preview": True, "count": len(lines), "range": [lo, hi],
                            "review": review,
                            "lines": [line | {"tc": tc(line["start_f"], fps)} for line in lines]})
        if not lines:
            raise ToolError(f"Không có lời thoại nào trong khoảng {tc(lo, fps)}–{tc(hi, fps)} (xem get_transcript).")
        ops: list[dict[str, Any]] = []
        if replace:
            ops.append({"type": "clear_subtitles", "start_f": lo, "end_f": hi, "reason": "thay phụ đề cũ trong khoảng"})
        items = [{k: v for k, v in line.items() if v is not None} for line in lines]
        for i in range(0, len(items), 5000):
            ops.append({"type": "add_subtitles", "items": items[i:i + 5000]})
        label = label or f"AI: phụ đề {tc(lo, fps)}–{tc(hi, fps)}"
        try:
            result = await bridge.call("apply_operations", {"base_revision": meta["revision"], "label": label, "ops": ops},
                                       resend=False)
        except (BridgeError, RpcError) as e:
            raise ToolError(agent_message(e)) from e
        return compact({"batch_id": result["batch_id"], "revision": result["revision"], "label": result.get("label", label),
                        "lines": len(lines), "range": [lo, hi],
                        "first": [line | {"tc": tc(line["start_f"], fps)} for line in lines[:3]],
                        "warnings": result.get("warnings", [])})

    @read_tool
    async def get_source_frames(
        recording: Annotated[str, Field(min_length=1, description="id bản ghi (list_recordings)")],
        frames: FrameList,
        on: FramesOn = "source",
        width: ImageWidth = 512,
    ) -> list[Any]:
        """Xem khung hình GỐC của bản ghi ở các frame (≤ 12 ảnh JPEG nhỏ): hiểu chuyện gì xảy ra trong game, chọn chỗ
        zoom. Không có hiệu ứng/chữ của timeline (cái đó: render_frames). Ảnh cũng lưu thành file, đường dẫn trong phần
        chữ (client không hiện ảnh thì mở file). Lướt đoạn dài thì dùng get_contact_sheet trước."""
        fps, source_fps, _, rows = await source_images(recording, frames, on, width)
        listed, images = [], []
        for f, src, image in rows:
            item: dict[str, Any] = {"f": f}
            if isinstance(src, int):
                item |= {"src_f": src, "tc": transcript.timecode(f, float(fps))}
            if isinstance(image, Path):
                item["path"] = image.as_posix()
                images.append(Image(path=image))
                if isinstance(src, int):
                    seen.setdefault(recording, set()).add(src)
            else:
                item["error"] = str(image)
            listed.append(item)
        info = {"recording": recording, "on": on, "fps": {"num": fps.numerator, "den": fps.denominator},
                "source_fps": str(source_fps), "frames": listed, "images": len(images)}
        return [compact(info), *images]

    @read_tool
    async def get_contact_sheet(
        recording: Annotated[str, Field(min_length=1, description="id bản ghi (list_recordings)")],
        start_f: Annotated[int, Field(ge=0, description="đầu đoạn")],
        end_f: Annotated[int, Field(ge=1, description="cuối đoạn (không tính)")],
        on: FramesOn = "source",
        cols: Annotated[int, Field(ge=2, le=6, description="số cột")] = 4,
        rows: Annotated[int, Field(ge=1, le=4, description="số hàng")] = 3,
    ) -> list[Any]:
        """Lướt nhanh một đoạn dài của bản ghi gốc: MỘT ảnh lưới (mặc định 4×3 ô, ~600 token), các ô rải đều trong
        [start_f, end_f), mỗi ô có nhãn thời gian; phần chữ liệt kê ô → frame. Xem kỹ một mốc thì get_source_frames."""
        if end_f <= start_f:
            raise ToolError("end_f phải lớn hơn start_f.")
        frames = vision.even_frames(start_f, end_f, cols * rows)
        fps, source_fps, comp, found = await source_images(recording, frames, on, TILE_W)
        cells, tiles = [], []
        for i, (f, src, image) in enumerate(found):
            tc = transcript.timecode(f, float(fps))
            cell: dict[str, Any] = {"cell": i + 1, "row": i // cols + 1, "col": i % cols + 1, "f": f, "tc": tc}
            if isinstance(src, int):
                cell["src_f"] = src
            if not isinstance(image, Path):
                cell["error"] = str(image)
            cells.append(cell)
            tiles.append((image if isinstance(image, Path) else None, tc))
        sheets = vision.frames_root(comp) / "sheets"
        out = sheets / f"{recording}-{on}-{start_f}-{end_f}-{cols}x{rows}.jpg"
        try:
            await asyncio.to_thread(vision.contact_sheet, tiles, cols, TILE_W, out)
        except (OSError, subprocess.CalledProcessError, paths.ToolMissing) as e:
            raise ToolError(f"Không ghép được contact sheet: {e}") from e
        vision.prune(sheets, keep=30)
        used_rows = -(-len(tiles) // cols)
        info = {"recording": recording, "on": on, "range": [start_f, end_f], "source_fps": str(source_fps),
                "size": [cols * TILE_W, used_rows * (TILE_W * 9 // 16)], "path": out.as_posix(), "cells": cells}
        return [compact(info), Image(path=out)]

    @read_tool
    async def render_frames(
        frames: FrameList,
        width: ImageWidth = 512,
        originals: Annotated[bool, Field(description="file gốc thay proxy (đúng như xuất); false = proxy, nhanh hơn")] = True,
    ) -> list[Any]:
        """Xem timeline ĐÃ DỰNG ở các frame timeline (≤ 12 ảnh): cùng engine và hiệu ứng với file xuất (cắt, zoom, chữ,
        phụ đề). Dùng để tự kiểm sau khi sửa. melt chạy nền, thường vài giây; quá 45 s thì trả job_id, get_job trả ảnh
        khi xong. Ảnh lưu thành file, đường dẫn trong phần chữ."""
        scene = await bridge_call("get_scene", {"originals": originals})
        late = sorted({f for f in frames if f >= scene["duration_f"]})
        if late:
            raise ToolError(f"Frame {late} nằm sau cuối timeline ({scene['duration_f']} frame).")
        _, comp = await vision_context()
        renders = vision.frames_root(comp) / "render"
        # Cùng XML (cùng timeline, cùng lựa chọn proxy) thì dùng lại ảnh đã dựng
        folder = renders / hashlib.sha1(scene["xml"].encode("utf-8")).hexdigest()[:16]
        folder.mkdir(parents=True, exist_ok=True)
        scene_file = folder / "scene.mlt"
        if not scene_file.exists():
            scene_file.write_text(scene["xml"], encoding="utf-8")
        os.utime(folder)  # prune giữ các scene dùng gần đây
        profile = scene["profile"]
        height = max(2, round(width * profile["height"] / profile["width"] / 2) * 2)
        missing = sorted({f for f in frames if not (folder / f"{f}-{width}.jpg").exists()})
        job_id = None
        if missing:
            job = jobs.submit("render_frames", {"scene": scene_file.as_posix(), "frames": missing, "width": width,
                                                "height": height, "out_dir": folder.as_posix()})
            job_id = job["id"]
            deadline = time.monotonic() + RENDER_WAIT_S
            while job["status"] in jobs.ACTIVE and time.monotonic() < deadline:
                await asyncio.sleep(0.3)
                job = jobs.get(job_id)
            if job["status"] != "done":
                if job["status"] in jobs.ACTIVE:
                    return [compact({"job_id": job_id, "status": job["status"], "stage": job.get("stage"),
                                     "next": "get_job(job_id, wait_s=50): xong thì trả ảnh"})]
                raise ToolError(f"Dựng khung hình lỗi: {job.get('error')} (log: {job.get('log')}).")
        vision.prune(renders, keep=20)
        fps = profile["fps"]["num"] / profile["fps"]["den"]
        listed = [{"f": f, "tc": transcript.timecode(f, fps), "path": (folder / f"{f}-{width}.jpg").as_posix()}
                  for f in frames]
        info = {"revision": scene["revision"], "originals": originals, "cached": not missing, "job_id": job_id,
                "frames": listed}
        return [compact(info), *[Image(path=Path(item["path"])) for item in listed]]

    @read_tool
    async def get_viewer_frame(
        monitor: Annotated[Literal["active", "project", "clip"], Field(
            description="active: monitor người dùng đang dùng; project: timeline; clip: monitor clip")] = "active",
        at_f: Annotated[int | None, Field(ge=0, description="dời playhead monitor project tới frame này trước "
                                                            "(người dùng thấy playhead nhảy tới đó)")] = None,
        width: ImageWidth = 512,
    ) -> list[Any]:
        """Khung hình người dùng đang xem trong monitor ở playhead, đúng như app hiện (proxy, chất lượng preview): để bàn
        về "chỗ này" với người dùng. at_f dời playhead tới đó trước. Cần ảnh như file xuất thì dùng render_frames."""
        fps, comp = await vision_context()
        shot = await bridge_call("get_viewer_frame", present(monitor=monitor, at_f=at_f, width=width))
        folder = vision.frames_root(comp) / "viewer"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{shot['position_f']}.jpg"
        path.write_bytes(base64.b64decode(shot["data"]))
        vision.prune(folder, keep=30)
        info = {k: shot.get(k) for k in ("monitor", "position_f", "playing", "clip", "width", "height")}
        info |= {"tc": transcript.timecode(shot["position_f"], float(fps)), "path": path.as_posix()}
        return [compact(info), Image(path=path)]

    @tool(ADDITIVE)
    async def export(
        output: Annotated[str, Field(min_length=1, description="Đường dẫn tuyệt đối file .mp4 người dùng chọn, "
                                                                "vd. D:/Videos/Tập 1.mp4 (không trùng file nguồn)")],
        start_f: Annotated[int | None, Field(ge=0, description="đầu đoạn xuất; mặc định 0")] = None,
        end_f: Annotated[int | None, Field(ge=1, description="cuối đoạn (không tính); mặc định hết timeline")] = None,
        preset: Annotated[Literal["youtube-1080p60", "project"], Field(
            description="youtube-1080p60: project phải là 1920×1080 60 fps; project: giữ cỡ/fps của project")] = "youtube-1080p60",
        encoder: Annotated[Literal["auto", "nvenc", "x264"], Field(
            description="để auto (NVENC trên GPU, lỗi thì tự chuyển x264); nvenc/x264 chỉ khi người dùng muốn")] = "auto",
        overwrite: Annotated[bool, Field(description="ghi đè file đã có ở output; chỉ khi người dùng đã đồng ý")] = False,
        originals: Annotated[bool, Field(description="dùng file gốc thay proxy (đúng chất lượng); false chỉ để thử nhanh")] = True,
    ) -> str:
        """Xuất timeline (hoặc đoạn [start_f, end_f)) ra MP4 H.264 + AAC. Chỉ gọi khi người dùng bảo xuất và đã chọn
        chỗ lưu. ContextCut hiện hộp hỏi người dùng; file chỉ được ghi khi họ bấm "Xuất" trong app (agent không bấm thay,
        không lách). Đồng ý thì job nền dựng bằng melt (như preview), NVENC, lỗi thì x264, rồi kiểm bằng ffprobe (số
        frame, thời lượng, lệch hình/tiếng < 1 frame). Trả job_id: get_job(job_id, wait_s=50) tới khi done, đọc
        result.ok/checks và báo người dùng."""
        state = await bridge_call("get_editor_state")
        duration = state["sequence"]["duration_f"]
        lo = start_f or 0
        hi = end_f if end_f is not None else duration
        if not 0 <= lo < hi <= duration:
            raise ToolError(f"Khoảng xuất phải nằm trong timeline: 0 ≤ start_f < end_f ≤ {duration}.")
        sources = await source_paths()
        try:
            exporter.check_preset(preset, state["profile"])
            out = exporter.check_output(output, sources=sources, project=state["project"].get("path"), overwrite=overwrite)
        except ValueError as e:
            raise ToolError(str(e)) from e
        for job in jobs.recent(50):
            if (job["kind"] == "export" and job["status"] in jobs.ACTIVE
                    and os.path.normcase((job.get("params") or {}).get("output", "")) == os.path.normcase(out.as_posix())):
                return compact({"job_id": job["id"], "status": job["status"], "stage": job.get("stage"),
                                "already_running": True, "next": "get_job(job_id, wait_s=50)"})
        # Chỉ ghép chương cho bản xuất trọn timeline. Việc tính chương không được chặn xuất video.
        extra = {}
        if lo == 0 and hi == duration and state["project"].get("companion_dir"):
            try:
                stored = trackmap.RecordingStore(await companion(state)).raw()
                if any(r.get("days") or r.get("day_start") for r in stored.values() if isinstance(r, dict)):
                    snapshot = await chapter_snapshot("V1")
                    if snapshot["revision"] == state["revision"]:
                        extra["chapters"] = snapshot
            except (ValueError, OSError, ToolError):
                extra["chapter_warning"] = "Không tính được chương, kiểm lại bằng export_chapters."
        confirm = await bridge_call("request_confirmation", {
            "kind": "export", "output": out.as_posix(), "start_f": lo, "end_f": hi, "preset": preset,
            "encoder": encoder, "overwrite": overwrite})
        job = jobs.submit("export", {**extra,
            "confirm_id": confirm["confirm_id"], "output": out.as_posix(), "start_f": lo, "end_f": hi, "preset": preset,
            "encoder": encoder, "overwrite": overwrite, "originals": originals, "profile": state["profile"],
            "sources": sources, "project": state["project"].get("path"), "sequence": state["sequence"]["uuid"]})
        waiting = (exporter.WAITING_STAGE, "bắt đầu", "đang khởi động worker")
        deadline = time.monotonic() + EXPORT_WAIT_S
        while job["status"] in jobs.ACTIVE and job.get("stage") in waiting and time.monotonic() < deadline:
            await asyncio.sleep(0.5)
            job = jobs.get(job["id"])
        if job["status"] in jobs.ACTIVE and job.get("stage") in waiting:
            hint = ('Người dùng chưa trả lời: nói họ bấm "Xuất" (hoặc "Không xuất") trong hộp của ContextCut, rồi gọi '
                    "ngay get_job(job_id, wait_s=50), lặp tới khi job xong; đừng kết thúc lượt khi job còn chạy.")
        elif job["status"] in jobs.ACTIVE:
            hint = ("Người dùng đã đồng ý, đang xuất: gọi get_job(job_id, wait_s=50) lặp tới khi done rồi báo result.checks; "
                    "đừng kết thúc lượt khi job còn chạy.")
        elif job["status"] == "cancelled":
            hint = "Không xuất (người dùng từ chối hoặc đã huỷ): không gọi lại trừ khi người dùng bảo."
        else:
            hint = "Xem error/result."
        fps = state["profile"]["fps"]["num"] / state["profile"]["fps"]["den"]
        view = {"job_id": job["id"], "status": job["status"], "stage": job.get("stage"), "output": out.as_posix(),
                "range": [lo, hi], "tc": [transcript.timecode(lo, fps), transcript.timecode(hi, fps)], "preset": preset,
                "encoder": encoder, "confirm_id": confirm["confirm_id"], "next": hint}
        if job["status"] == "failed":
            view["error"] = job.get("error")
        return compact(view)

    open_requests: dict[str, str] = {}  # đường dẫn (normcase) → request_id của lần mở đang chờ

    @tool(ADDITIVE)
    async def open_project(
        path: Annotated[str, Field(min_length=1, description="Đường dẫn tuyệt đối file .kdenlive, vd. D:/Videos/Tập 2.kdenlive")],
        wait_s: Annotated[int, Field(ge=0, le=OPEN_WAIT_MAX_S, description="chờ tối đa bấy nhiêu giây cho tới khi mở xong")] = 50,
    ) -> str:
        """Mở project .kdenlive khác trong ContextCut (như File › Open). Project đang mở có thay đổi chưa lưu thì app hỏi
        người dùng Save / Don't Save / Cancel: người dùng chọn, agent không chọn thay. Trả state: opened (kèm tóm tắt
        project mới), pending (app đang hỏi gì đó: dialog; nhờ người dùng trả lời rồi gọi lại open_project cùng path
        để chờ tiếp), cancelled (người dùng bấm Cancel, project cũ còn nguyên), failed. Mọi id clip/track/batch cũ hết
        giá trị sau khi mở."""
        key = os.path.normcase(path)
        out: dict[str, Any] = {"path": path}
        try:
            started = await bridge.call("open_project", {"path": path}, resend=False)
            request_id = started.get("request_id")
            out |= {"path": started["path"], "previous_project_modified": started.get("modified")}
            if started.get("already_open"):
                out["already_open"] = True
            if request_id:
                open_requests[key] = request_id
        except RpcError as e:
            if e.kind == "busy" and key in open_requests and "opening" in e.message:
                request_id = open_requests[key]  # lần gọi trước còn đang chờ: chờ tiếp
            else:
                raise ToolError(agent_message(e)) from e
        except BridgeError as e:
            raise ToolError(agent_message(e)) from e
        deadline = time.monotonic() + wait_s
        status: dict[str, Any] = {"state": "opened"}
        if request_id:
            while True:
                status = await bridge_call("get_open_status", {"request_id": request_id})
                if status["state"] != "pending" or time.monotonic() >= deadline:
                    break
                await asyncio.sleep(0.5)
            if status["state"] != "pending":
                open_requests.pop(key, None)
            out["path"] = status.get("path") or out["path"]
        out["state"] = status["state"]
        if status["state"] == "pending":
            dialog = status.get("dialog")
            out["dialog"] = dialog
            out["next"] = ((f'ContextCut đang hỏi người dùng: "{dialog["title"]}": {dialog["text"]} Nhờ họ trả lời trong '
                            "app (agent không chọn thay), rồi gọi lại open_project cùng path.") if dialog else
                           "ContextCut đang mở/nạp project: gọi lại open_project cùng path để chờ tiếp.")
            return compact(out)
        if status["state"] != "opened":
            out["message"] = status.get("message")
            return compact(out)
        while True:  # mở xong; Kdenlive còn nạp thì get_editor_state báo busy một lúc
            try:
                state = await bridge.call("get_editor_state")
                break
            except RpcError as e:
                if e.kind != "busy" or time.monotonic() >= deadline:
                    out["next"] = "Project đã mở nhưng còn đang nạp: gọi get_editor_state sau vài giây."
                    return compact(out)
                await asyncio.sleep(0.5)
            except BridgeError as e:
                raise ToolError(agent_message(e)) from e
        out |= {"project": state["project"], "profile": state["profile"], "sequence": state["sequence"],
                "counts": state["counts"], "revision": state["revision"]}
        return compact(out)

    def get_guide(
        topic: Annotated[str | None, Field(description="Ví dụ workflow, styles/gaming; bỏ trống để xem mục lục")] = None,
    ) -> str:
        if not topic:
            return guide.index_text()
        found = guide.find_topic(topic)
        if found is None:
            raise ToolError(f"Không có topic {topic!r}.\n{guide.index_text()}")
        return found.body

    server.add_tool(
        get_guide, structured_output=False, annotations=READ_ONLY,
        description="Hướng dẫn dựng video trong ContextCut (tiếng Việt). Bỏ trống topic để xem mục lục. Topic: "
                    + ", ".join(t.name for t in topics) + ".")

    for t in topics:
        server.add_resource(TextResource(uri=f"contextcut://guide/{t.name}", name=f"guide/{t.name}", title=t.title,
                                         description=t.summary, text=t.body, mime_type="text/markdown"))
    server.add_resource(TextResource(uri="contextcut://guide/index", name="guide/index", title="Mục lục guide",
                                     description="Danh sách topic hướng dẫn", text=guide.index_text(),
                                     mime_type="text/markdown"))

    styles = [t.name.removeprefix("styles/") for t in topics if t.name.startswith("styles/")]

    @server.prompt(name="mo-phien-dung", title="Mở phiên dựng ContextCut",
                   description="Đọc project đang mở và guide, tóm tắt, rồi đề xuất dàn ý để duyệt. "
                               f"style: {', '.join(styles)}; goal: video muốn làm.")
    def open_session(style: str = "gaming", goal: str = "") -> str:
        style_line = (f'get_guide("styles/{style}")' if style in styles
                      else f"(chưa có hướng dẫn phong cách {style!r}; dùng get_guide(\"styles/gaming\") và nói rõ)")
        return (
            f"Mở phiên dựng ContextCut, phong cách {style}.\n"
            "1. Gọi get_editor_state và list_recordings; cần thì get_timeline theo khoảng.\n"
            f'2. Đọc get_guide("workflow"), get_guide("editing-rules"), {style_line}.\n'
            "3. Tóm tắt project cho tôi: bản ghi, độ dài, track, marker, chỗ playhead/vùng chọn.\n"
            "4. Đề xuất dàn ý theo workflow: mỗi đoạn có vai trò, khoảng thời gian (frame + timecode), "
            "lý do một câu, kiểu dựng. Chỗ nào là đoán (chưa nghe, chưa xem) thì nói rõ.\n"
            "5. Dừng ở dàn ý, chờ tôi duyệt. Chỉ dựng (apply_operations, nhãn AI: …) phần tôi đã duyệt.\n"
            f"Video tôi muốn: {goal or '(chưa nói: hỏi tôi muốn video thế nào)'}"
        )

    return server


def main() -> None:
    build_server().run("stdio")


if __name__ == "__main__":
    main()

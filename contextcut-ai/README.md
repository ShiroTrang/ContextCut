# contextcut-ai — dịch vụ Python (MCP server)

Tiến trình riêng, nói chuyện với app ContextCut đang mở qua WebSocket (`docs/protocol.md`). AI client (Claude Code, Claude Desktop, Codex, Antigravity) kết nối vào đây qua MCP (stdio).

Project uv, Python 3.11, `mcp==2.3.0`. Tài liệu thiết kế: `docs/specs/2026-10-21-contextcut-design.md` §9–10; kế hoạch: `docs/plans/P1.md`.

## Mô hình phụ đề trên máy

Trong chế độ Dễ chọn **Phụ đề tự động**, rồi **Chọn mô hình** hoặc **Đổi mô hình**. Có thể xem máy và tải trước khi lưu dự án. Lưu bằng Ctrl+S trước khi tạo phụ đề. Bảng so sánh cho biết tình trạng thư viện, GPU, VRAM và dung lượng trống tại thư mục tải. Mức phù hợp là ước tính. Chọn CPU khi CUDA không khả dụng.

Chỉ bấm **Tải** khi đồng ý tải từ Hugging Face. Whisper Small khoảng 486 MB, large-v3 3,1 GB. PhoWhisper Large cần bản gốc 6,2 GB và khoảng 3,1 GB cho bản chuyển đổi tại máy. Parakeet CTC Việt 2,6 GB cần NeMo và PyTorch. Thư viện bổ sung không tự cài. **Đặt mặc định** lưu lựa chọn tại `asr_models.json` trong thư mục dữ liệu của ContextCut. Đổi thư mục chỉ áp dụng cho các lượt tải sau.

`model_manager` trả JSON theo dòng, hỗ trợ `status`, `directory <đường dẫn tuyệt đối>`, `download <id>` và `select <id|auto>`. `subtitle_session` xác nhận PID, phiên, sequence, revision và vùng chọn trước khi ghi. Việc tạo phụ đề dùng lại `transcribe` và `add_subtitles`, không tải thêm model. Một lần Ctrl+Z hoàn tác cả đợt.

## Thành phần

| Đường dẫn | Việc |
| --- | --- |
| `src/contextcut_ai/mcp_server.py` | MCP server `contextcut` (entry point `contextcut-ai`): tool đọc `get_editor_state`, `get_timeline`, `list_recordings`, `list_sources`, `list_operations`, `validate_operations`, `get_guide`; tool sửa `apply_operations`, `add_markers`, `undo_batch`, `import_media` (P1c); prompt `mo-phien-dung`; resource `contextcut://guide/<topic>`; `instructions` |
| `src/contextcut_ai/bridge_client.py` | Client WebSocket tới app: đọc `bridge.json`, một kết nối, tự nối lại khi app khởi động lại; lệnh sửa không gửi lại khi kết nối rớt sau lúc gửi |
| `src/contextcut_ai/errors.py` | Lỗi cầu nối → câu tiếng Việt cho agent ("Mở ContextCut trước (…)") |
| `src/contextcut_ai/{paths,media,trackmap}.py` | Thư mục dữ liệu, ffprobe/ffmpeg, hash file nhanh, `track_map` theo bản ghi trong `<project>.contextcut/recordings.json` (P2a) |
| `src/contextcut_ai/vision.py` | Ảnh bản ghi gốc bằng ffmpeg (đúng frame MLT hiện, cả khi fps khác project), contact sheet, cache ảnh (P2b): tool `get_source_frames`, `get_contact_sheet` |
| `src/contextcut_ai/render.py` | Khung timeline đã dựng bằng melt trên XML scene của app (`get_scene`), mọi frame trong một tiến trình; job `render_frames` (P2b) |
| `src/contextcut_ai/exporter.py` | Job `export` (P2c): chờ người dùng bấm Xuất trong app, melt + consumer avformat trong XML scene, NVENC → x264, kiểm ffprobe, đổi tên `.part.mp4` → file đích; tool `export`, `open_project` ở `mcp_server.py` |
| `src/contextcut_ai/jobs.py`, `analysis/worker.py` | Job nền: file JSON trong `%LOCALAPPDATA%\contextcut\jobs`, worker tách rời, khoá GPU toàn máy (`gpu.lock`) (P2a) |
| `src/contextcut_ai/analysis/` | Phiên âm (chỉ trong worker, cần extra): backend ASR (`asr.py`), VAD + chunk (`vad.py`), tinh chỉnh ranh giới (`refine.py`), pipeline `transcribe.py`, đo VRAM (`gpu.py`) |
| `src/contextcut_ai/{transcript,captions}.py` | Đọc transcript, đổi sang frame timeline/nguồn; ghép dòng phụ đề, style câu đắt theo người nói |
| `src/contextcut_ai/{moments,game_presets}.py`, `analysis/moments_job.py` | `analyze_moments` và `find_moments` dò khoảnh khắc nền, đọc kết quả và lời thoại quanh mốc. Preset trong `presets/games/` |
| `src/contextcut_ai/{assets,montage}.py`, `analysis/beats.py` | `list_assets`, `detect_beats`, `beat_montage` chọn nhạc, dò phách, xem trước và dựng montage trong một bước undo |
| `src/contextcut_ai/outline.py` | `get_outline`, `save_outline` lưu dàn ý có `rev`, dùng chung với tab Dàn ý của dock Hoạt động AI |
| `src/contextcut_ai/cutcheck.py` | Kiểm mép chèn bản ghi trong `validate_operations`, `apply_operations` và `beat_montage` |
| `src/contextcut_ai/pov.py`, `analysis/pov_job.py`, `analysis/pov_sync.py` | `register_pov`, `list_povs`, `sync_pov` lưu góc quay, đo lệch âm thanh trên CPU (NumPy và SciPy trong extra `moments`) hoặc nhận cặp mốc tay |
| `tools/p4_fixture.py` | Tạo hai video thử từ hai luồng âm thanh OBS với độ lệch biết trước, xem `docs/handoff/P4a.md` |
| `src/contextcut_ai/pov_edit.py` | Chuyển mốc timeline sang frame nguồn bạn đã đồng bộ. Hai op `pov_placeholder` và `pov_switch` cần bản app P4b. Xem `docs/handoff/P4b.md` |
| `guide/` | Hướng dẫn cho agent, **nguồn duy nhất** (tiếng Việt, front matter `title`/`summary`/`order`) |
| `skills/contextcut-editor/SKILL.md`, `skills/AGENTS-snippet.md` | Sinh từ `guide/` (đừng sửa tay) |
| `scripts/gen_agent_docs.py` | Sinh lại hai file trên (`--check` để kiểm) |
| `scripts/register_clients.py` | Đăng ký server cho các client có trên máy; in thay đổi, hỏi y/N từng cái, sao lưu file cũ |
| `tools/bridge_probe.py` | Client thử cầu nối (P1a) |
| `tools/p1_fixture.py` | Dựng project thử `p1-gate` cho test sống của op (P1c), phụ đề (P2a), xem hình (P2b), mở project và hộp xác nhận (P2c, `test_live_open.py`) |
| `tools/p2_fixture.py` | Bản ghi OBS giả 5 stream audio có tên (P2a); video mã số frame + `read_frame_code` để test ảnh đúng mốc (P2b) |
| `tools/mcp_call.py`, `tools/agent_run.sh`, `tools/ui/*.ps1` | Kiểm cổng: gọi một tool MCP trong tiến trình; chạy `claude -p` phiên mới chỉ với server này; mở/lưu/đóng app và bấm hộp thoại của app bằng PostMessage (P2c) |
| `tools/convert_phowhisper.py` | Chuyển PhoWhisper-large trong cache HF sang CTranslate2 (một lần) |
| `tools/asr_eval.py`, `tools/make_calibration.py` | Đo WER/lệch thời gian so với mốc gõ tay (Lyric Calibrator); chuẩn bị đoạn để gõ mốc (`docs/measurements/P2a-asr.md`) |
| `tests/` | pytest: cầu nối giả (`fake_bridge.py`) + test sống `-m live` (tự bỏ qua khi app không chạy); `test_live_ops.py` chỉ chạy khi project đang mở tên `p1-gate` vì nó sửa timeline (rồi hoàn tác) |

## Thư viện phân tích

Các extra cung cấp thư viện cho `transcribe`, `analyze_moments` và `detect_beats`. `moments` có librosa, RapidOCR, Transformers và PyTorch CUDA. Hỏi người dùng trước khi tải model phiên âm hoặc AudioSet (~350 MB). Sau khi đồng ý, gọi lại `transcribe` hoặc `analyze_moments` với `allow_download=true`.

```powershell
uv sync --directory contextcut-ai --extra analysis                    # faster-whisper + cuBLAS/cuDNN (~1,5 GB)
uv sync --directory contextcut-ai --extra analysis --extra parakeet   # + NeMo/PyTorch CUDA cho parakeet-ctc-vi (~4,4 GB)
uv sync --directory contextcut-ai --extra analysis --extra parakeet --extra moments  # + dò khoảnh khắc và phách (P3)
```

`uv sync` cài lại project, nên **đóng mọi AI client** đang chạy server này trước (Windows khoá `contextcut-ai.exe`); không đóng được thì `--no-install-project --inexact`. Giữ đúng các `--extra` đang dùng: `uv sync` thiếu extra nào thì gỡ thư viện của extra đó.

## Lệnh

```powershell
uv run --directory contextcut-ai pytest                      # mọi test (test sống tự bỏ qua nếu app không chạy)
uv run --directory contextcut-ai pytest -m live              # chỉ test sống, cần ContextCut đang mở project
uv run contextcut-ai/tools/p1_fixture.py --out <thư mục trống>  # project p1-gate cho test op, in lệnh mở app
uv run --directory contextcut-ai python scripts/gen_agent_docs.py           # sau khi sửa guide/
uv run --directory contextcut-ai python scripts/register_clients.py --dry-run   # xem sẽ ghi gì
uv run --directory contextcut-ai python scripts/register_clients.py             # ghi (hỏi y/N từng thay đổi)
```

Lệnh server mà client chạy: `<uv.exe> --directory <repo>\contextcut-ai run --no-sync contextcut-ai`. `--no-sync` vì `uv run` (kể cả `--frozen`) tự cài lại project khi `pyproject.toml` đổi; nếu một client khác đang chạy server thì Windows khoá `contextcut-ai.exe`, server mới thoát ngay và client báo "Connection closed". Hệ quả: server không tự cài gì, nên sau khi kéo code có `pyproject.toml`/`uv.lock` đổi thì đóng các client, chạy `uv sync` như mục trên, rồi mở lại. Client đã đăng ký bằng lệnh cũ (`--frozen`): chạy lại `register_clients.py` (với Claude Code, script đề nghị `claude mcp remove` rồi `add` lại).

## Sửa guide

Sửa file trong `guide/`, chạy `gen_agent_docs.py`, chạy test. Tool mới phải có tên trong `guide/software.md` (test kiểm). `guide/instructions.md` giữ dưới 1500 ký tự: nó đi vào context của agent ở mọi phiên.

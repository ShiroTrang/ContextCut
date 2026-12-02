# Bàn giao P3a — Lớp máy dò khoảnh khắc (`analyze_moments`, `find_moments`)

03/12/2026 · kế hoạch: `docs/plans/P3.md` (P3a = Task 1–7) · session P3 (Claude Opus 5.5 điều phối, worker GPT-6.2 Sol qua Codex CLI). **Code xong, chạy thật một lần trên `Gaming.mkv`; độ chính xác và tốc độ quét hình để P3b chỉnh.**

## Đã xong

| Việc | Ở đâu |
| --- | --- |
| Preset game là dữ liệu (`content-warning`, `minecraft-create`, `too-deep-too-quit`): vùng OCR + từ khoá, màu, mẫu âm thanh trên track vai trò `game`; file người dùng (`%LOCALAPPDATA%\contextcut\presets\games`) thắng file repo | `contextcut-ai/presets/games/`, `game_presets.py` |
| Lớp 1 (tín hiệu rẻ): phản ứng to (mic/discord/mix), khoảng im, cắt cảnh (histogram HSV), màu, OCR, mẫu âm thanh (log-mel NCC) | `analysis/{audio_events,video_scan,audio_match}.py` |
| Lớp 2: tiếng cười / la bằng AudioSet (`MIT/ast-finetuned-audioset-10-10-0.4593`, fp16 trên CUDA) | `analysis/audio_tags.py` |
| Job nền `analyze_moments` (4 giai đoạn, cache `<project>.contextcut/moments/<hash>.json` sau từng giai đoạn, chạy tiếp phần thiếu, tham số đổi thì làm lại giai đoạn đó) + `find_moments` (lọc loại/điểm/khoảng, phân trang, `on=timeline`, lời thoại quanh mốc) | `analysis/moments_job.py`, `moments.py`, `mcp_server.py` |
| `tools/preset_scan.py`: OCR theo lưới + màu để chọn vùng dò khi làm preset | `contextcut-ai/tools/` |
| Phụ thuộc: extra `moments` (librosa, rapidocr-onnxruntime, transformers, torch cu126, nvidia-ml-py) | `pyproject.toml`, `uv.lock` |

Cài: `uv sync --directory contextcut-ai --extra analysis --extra parakeet --extra moments` (giữ đủ các extra). Model AudioSet (346 MB) chỉ tải khi gọi `analyze_moments(allow_download=true)` sau khi người dùng đồng ý.

## Đo trên `Gaming.mkv` (Minecraft Create, 20:33, 1080p60 HEVC, 5 track)

| Giai đoạn | Thời gian | Ghi chú |
| --- | --- | --- |
| Phản ứng + im lặng (3 track lời) | 33 s | |
| Cười/la (AudioSet, 3 track lời, GPU) | 271 s (0,22×) | **0 sự kiện** ở ngưỡng 0,35 (xem dưới) |
| Mẫu âm thanh game | 0 s | preset Minecraft chưa có mẫu |
| Quét hình (2 fps, rộng 640, OCR mỗi 1 s) | 2.902 s (2,35× thời gian thật) | máy đang bận build/test; đo riêng lúc rảnh: giải mã 0,12×, histogram 0,05×, **OCR 0,98×** (≈ 1 s/lần trên CPU) |
| VRAM (đỉnh, trên nền 1,4 GB) | +2,3 GB | ffmpeg NVDEC lúc quét hình; AudioSet +0,7 GB |

Kết quả: 328 phản ứng (16/phút — quá nhiều), 31 khoảng im, 210 cắt cảnh (10/phút), 9 "chết". Xem tay 8 mốc chết: **2 đúng** (01:27, 07:56 màn "You Died!"), 6 sai (rồng đỏ, cát, màn F3) → độ chính xác ~22 %; mốc 07:56 chỉ bộ dò màu bắt, OCR trượt.

AudioSet trên 10 phút đầu: "Speech" trung bình 0,39 (mic) — model chạy đúng — nhưng xác suất cười cao nhất chỉ 0,04 (mic) / 0,21 (discord, 01:03), la 0,10 (mic, 01:54): ngưỡng 0,35 quá cao cho tiếng gaming.

OCR nhanh hơn 3× khi giới hạn ảnh dò chữ (`RapidOCR(det_limit_type="max", det_limit_side_len=480)`, `use_cls=False`): 1.047 → 341 ms/lần, đọc tương đương (`scratchpad` session P3: `prof_ocr.py`). Ước tính quét Content Warning 45 phút còn ~23 phút.

## Lệch kế hoạch

- Nạp gói `contextcut_ai` đặt `SetErrorMode(SEM_NOGPFAULTERRORBOX | …)`: tiến trình con crash (melt khi NVENC hỏng) thoát ngay, không bật hộp "Application Error" (máy Nhan có JIT debugger Visual Studio; trong sandbox worker Codex hộp này hiện và melt treo tới khi bấm OK).
- `analyze_moments` lưu game đã chọn vào `recordings.json` (`game`), lần sau bỏ trống `game` thì dùng lại.

## Bẫy mới

- Mạng tải model/wheel hay đứt giữa chừng (Hugging Face reset, uv đứng ở "Downloading opencv"): tải model bằng `curl -C -` có `--speed-limit` rồi kiểm sha256 (tên blob trong cache HF = sha256 của file LFS), đặt vào `snapshots/<rev>/model.safetensors`.
- RapidOCR mặc định phóng ảnh lên cạnh ngắn 736 px trước khi dò chữ: crop nhỏ thành ảnh lớn, ~1 s/lần.

## Việc dở (P3b)

1. OCR: giới hạn kích thước dò chữ như trên; khớp từ khoá theo chuỗi con/một phần (đang so cả dòng); Minecraft thêm từ khoá "Respawn", "Score".
2. Bộ dò màu chết cần OCR xác nhận trong vài giây (đứng một mình nhầm rồng đỏ, cát, màn F3), hoặc bỏ cho Minecraft.
3. Phản ứng: mọi câu nói sau khoảng lặng đang thành "phản ứng" (nền trung vị cuộn) — chỉnh `jump_db`/`floor_db` hoặc so với nền dài hơn.
4. Cắt cảnh 10/phút: kiểm trên contact sheet (mở túi đồ, F3) và nâng ngưỡng.
5. Ngưỡng AudioSet: hạ (khoảng 0,1) hoặc theo phân vị của từng bản ghi; Nhan nghe thử top mốc cười/la để chốt.
6. Chạy trên Content Warning, viết `docs/measurements/P3-moments.md`.

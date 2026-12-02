# Đo P3 — dò khoảnh khắc (`analyze_moments`)

03/12/2026 · máy Nhan: RTX 3060 Laptop 6 GB, i7-11370H (8 luồng) · chạy trực tiếp `moments_job.run` (như job nền), VRAM đo bằng NVML trên toàn GPU (đỉnh trừ nền lúc bắt đầu). Script đo: scratchpad session P3 (`run_moments.py`, `prof_scan.py`, `prof_ocr.py`, `strip.py`).

## Content Warning — `2026-10-29 22-45-21.mkv` (44:46, 1080p60 HEVC, 5 track), preset v4

| Giai đoạn | Thời gian | × thời gian thật |
| --- | --- | --- |
| Phản ứng + im lặng (3 track) | 28 s | 0,01 |
| Cười/la AudioSet (3 track, GPU fp16) | 514 s | 0,19 |
| Quét hình (2 fps, rộng 960, 5 bộ dò) | 692 s | 0,26 |
| **Tổng** | **≈ 20,6 phút** | **0,46** |

VRAM đỉnh +2,35 GB (trước khi giải phóng model AudioSet sau giai đoạn của nó: +4,06 GB). Ở rộng 640 quét hình 463 s nhưng chữ HUD không đọc được (dưới).

| Loại | Số | Kiểm bằng ảnh |
| --- | --- | --- |
| `death` (HUD "INVENTORY" mất ≥ 60 s) | 1 | **đúng**: 34:06–37:44 Nhan chết, xem đồng đội (khung 34:40–37:12 không HUD). Bỏ sót: chết của đồng đội không thấy trên màn người ghi |
| `custom` màn đen chuông lặn | 21 | đúng ở 03:43, 22:24 (chuông lên mặt đất sau "RETURN TO THE SURFACE") |
| `custom` SpookTube | 2 | đúng (12:05, 39:10: cả nhóm xem video trên TV) |
| `custom` menu chính | 2 | đúng 28:20 (host rời phòng) |
| `custom` quay về chuông lặn | 2 | đúng (chữ nhiệm vụ) |
| `scream` | 12 | 17:57 (0,76) **đúng**: quái hiện trước mặt; còn lại chưa nghe |
| `laugh` | 40 | chưa nghe (để Nhan ở cổng) |
| `reaction` | 87 (86 trên `mix`) | `mix` = cú âm thanh game to (ứng viên pha hù); mic nén dải động (tiếng có lời p50 −20,6 dB, p99 −11,4, max −8) nên phản ứng theo âm lượng trên mic gần như không bật (1 ở ngưỡng 9 dB) |
| `silence` / `scene_cut` | 124 / 80 | — |

`preset_scan` (0,2 fps, rộng 1280, một lượt OCR/khung): 708 s cho 44:46. Không có chữ báo chết/xem người khác trên màn người ghi. OCR "INVENTORY" (góc dưới phải) theo độ rộng quét: 640 → 0/8 khung, 960 → 7/8, 1280 → 8/8.

## Minecraft Create — `Gaming.mkv` (20:33)

| Lượt | Quét hình | Cười/la | `death` | Ghi chú |
| --- | --- | --- | --- | --- |
| P3a (code ban đầu) | 2.902 s (2,35×, máy bận) | 271 s, 0 sự kiện (ngưỡng 0,35) | 9, đúng 2 (01:27, 07:56) | màu đỏ nhầm rồng, cát, F3; OCR trượt 07:56 |
| P3b (OCR nhanh, khớp một phần, màu cần chữ xác nhận, ngưỡng 0,12) | 588 s (0,48×) | 254 s, 3 `laugh` / 0 `scream` | 4 = đúng 2 lần chết (01:27, 07:56), mỗi lần bắt cả chữ lẫn màu | hết 7 báo nhầm; `reaction` 19 (trước 328), `scene_cut` 89 (trước 210); tổng 871 s, VRAM +642 MB |

## OCR

RapidOCR mặc định phóng ảnh lên cạnh ngắn 736 px trước khi dò chữ: crop 384×152 mất ~1.047 ms. `det_limit_type="max", det_limit_side_len=480` + `use_cls=False`: 341 ms, đọc tương đương. CPU (onnxruntime không có CUDA EP).

## Quyết định

- Content Warning: pha hù/chết của đồng đội lấy từ lớp âm thanh (la/cười trên mic, cú to trên `mix`), hình chỉ cho mốc cấu trúc + chết của người ghi.
- Ngưỡng AudioSet 0,12 là điểm khởi đầu; chốt sau khi Nhan nghe top mốc ở cổng P3.
- Phản ứng theo âm lượng giữ (so với mức nói thường 60 s), nhưng mic có nén thì gần như im: không dựa vào nó để tìm pha hù.

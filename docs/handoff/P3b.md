# Bàn giao P3b — Chỉnh bộ dò khoảnh khắc trên bản ghi thật

03/12/2026 · kế hoạch `docs/plans/P3.md` · commit `c010dd5906` (P3b-1), `732d47ccf2` (P3b-2), preset Content Warning v4 trong `11aafce89a` · số đo đầy đủ: `docs/measurements/P3-moments.md`. Worker GPT-6.2 Sol viết code theo brief; Claude (điều phối) đo, xem khung hình, chọn vùng/từ khoá và review.

## Đã xong

| Việc | Ở đâu |
| --- | --- |
| OCR nhanh 3×: `det_limit_type="max"`, cạnh dài 480, `use_cls=False` (1.047 → 341 ms/crop); khớp từ khoá mờ theo cửa sổ trong dòng (không so cả dòng) | `analysis/video_scan.py` |
| `confirm {event, within_s}`: mốc chỉ giữ khi có mốc xác nhận gần đó (Minecraft: màu đỏ cần chữ "You Died!/Respawn/…") | `game_presets.py`, `analysis/events.py`, `moments_job.py` |
| OCR "vắng chữ" (`absent: true`, `min_duration_s`): mốc khi chữ biến mất đủ lâu, đỉnh ở đầu khoảng vắng | `analysis/video_scan.py` |
| Phản ứng: so với p70 các khung có tiếng (≥ −35 dB) trong cửa sổ 60 s quanh đó; nhảy 9 dB, dài ≥ 0,15 s, điểm `over/18` | `analysis/audio_events.py` |
| Cắt cảnh: ngưỡng + khoảng cách tối thiểu theo preset (`scan.scene_cut_min`, `scene_cut_min_gap_s`) | `video_scan.py`, `game_presets.py` |
| AudioSet ngưỡng 0,12; giải phóng model + `torch.cuda.empty_cache()` sau giai đoạn cười/la (VRAM đỉnh CW 4,06 → 2,35 GB) | `analysis/audio_tags.py`, `moments_job.py` |
| `STAGE_VERSION` mỗi giai đoạn: code đổi thì cache cũ chạy lại đúng giai đoạn đó | `moments_job.py` |
| Preset `content-warning` v4 (rộng quét 960; mất HUD "INVENTORY" ≥ 60 s = chết; màn đen chuông lặn; SpookTube; lệnh quay về chuông; menu chính), `minecraft-create` v2 | `presets/games/` |
| `preset_scan` một lượt OCR/khung | `tools/preset_scan.py` |

## Kết quả

- **Minecraft** (`Gaming.mkv`, 20:33): `death` 4 = đúng 2 lần chết (01:27, 07:56), mỗi lần bắt cả chữ lẫn màu, hết 7 báo nhầm (trước: 9 mốc, đúng 2). `reaction` 328 → 19, `scene_cut` 210 → 89, cười 3, la 0. Tổng 871 s (quét hình 0,48×), VRAM +642 MB.
- **Content Warning** (44:46): tổng ≈ 20,6 phút (0,46×). Chết của Nhan 34:06–37:44 đúng; các mốc cấu trúc đúng khi xem ảnh; la 17:57 (0,76) đúng (quái hiện trước mặt). 40 `laugh`, 12 `scream` chưa nghe hết.

## Lệch kế hoạch

- Content Warning không có chữ báo chết trên màn người ghi: chết của người ghi = HUD mất ≥ 60 s; **chết của đồng đội không thấy được**, pha hù lấy từ âm thanh (la/cười trên mic, cú to trên `mix`).
- Mic của Nhan nén dải động (tiếng nói p50 −20,6 dB, max −8 dB): `reaction` theo âm lượng trên mic gần như không bật. `reaction` trên `mix` = tiếng game to, dùng làm ứng viên pha hù.
- Content Warning quét ở rộng 960 (640 đọc "INVENTORY" 0/8 khung, 960 đọc 7/8): quét hình chậm hơn ~50 %.

## Việc dở

1. Chốt ngưỡng AudioSet (0,12) sau khi Nhan nghe top mốc cười/la ở cổng P3.
2. Preset `too-deep-too-quit` vẫn là đoán ban đầu, chưa chạy trên `2026-10-27 23-55-04.mkv`.
3. Content Warning chưa có mẫu âm thanh (`audio_template`) cho quái/cú hù; nếu cổng thiếu pha hù thì cắt mẫu từ `mix` quanh 17:57.

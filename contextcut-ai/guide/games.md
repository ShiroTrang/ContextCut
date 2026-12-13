---
title: Preset game
summary: Tín hiệu của ba game có sẵn và cách thêm preset từ bản ghi.
order: 4
---
# Preset game

Chọn preset bằng `analyze_moments(recording, game=...)`. Bỏ `game` để dùng lại preset đã lưu cho bản ghi.

| ID (bí danh) | Dò gì |
| --- | --- |
| `content-warning` (`cw`) | Dò người quay chết khi chữ `INVENTORY` trên HUD mất ít nhất 60 giây. Góc nhìn này không cho biết lúc đồng đội chết. `custom` đánh dấu màn đen khi chuông lặn di chuyển, xem SpookTube, lệnh về chuông và menu chính. Bạn bè nói qua voice trong game (track `game`, Discord gần như im): trước `transcribe`, `set_track_map` cho track game `transcribe: true`, speaker "bạn bè (voice trong game)". Pha hù/chết nhìn thấy được: đỉnh `scream` và `reaction` trên `mix`, xem 2–3 khung quanh mốc (quái hiện khi đèn pin chiếu tới); khung gần đen thì bỏ. Mốc `death` là lúc HUD mất: cảnh chết nằm ngay trước `start_s`. |
| `minecraft-create` (`minecraft`) | Dò chữ `You Died!`, `Respawn`, `Title Screen` hoặc `Slain By`. Cảnh màn hình đỏ cần sự kiện OCR xác nhận trong 3 giây. Giao diện mod có thể đổi vùng chữ. |
| `too-deep-too-quit` (`jungle`, `tdtq`) | Tìm chữ `SPECTATOR MODE` và cảnh mất màu. Vùng và ngưỡng mới là ước đoán, cần xem khung hình để xác nhận. |

## Phân biệt đồng đội và quái trong Content Warning

Người chơi mặc đồ đen, mặt tròn phát sáng có màu và ký tự tự chọn. Mặt vàng, đỏ hoặc xanh sát camera có thể chỉ là đồng đội đang quay lại. So vài khung trước và sau để tìm hành động cụ thể như quái lao tới, bám vào người, màn đỏ khi trúng đòn hoặc camera đổ kèm thanh máu cạn. Mốc âm thanh và màu mặt riêng lẻ chưa đủ để gọi là quái. Nếu chỉ thấy người chơi, hành lang tối hoặc cảnh sau khi đã chết, bỏ khỏi montage hù doạ.

## Thêm game

1. Trong `contextcut-ai`, chạy `python tools/preset_scan.py --recording <file> --start <giây> --end <giây> --out <thư mục>`. Đọc `text_summary.txt` để chọn vùng chữ và từ khoá.
2. Viết `presets/games/<id>.json` với `id`, `name` và `events`. Mỗi sự kiện có `id`, `kind`, `label`, `detector`, và có thể đặt `score`, `min_gap_s`, `confirm: {event, within_s}`. `confirm.event` là ID sự kiện xác nhận trong cùng preset.
3. Chọn `detector.type`. `ocr` dùng `rect: [x,y,w,h]` theo tỉ lệ 0…1, `keywords`, `every_s`, `fuzzy`, `absent`, `min_duration_s`. `color` dùng vùng `rect` với ngưỡng độ sáng, độ bão hoà hoặc sắc độ. `audio_template` dùng file mẫu tương đối với thư mục preset (`template`), `role: "game"` và `threshold`.
4. Chỉnh `scan.fps`, `scan.width`, `scan.scene_cut_min`. Dò lại và kiểm mốc bằng `find_moments` và ảnh quanh ứng viên. File JSON trong `%LOCALAPPDATA%\contextcut\presets\games` ghi đè preset cùng `id` của repo.

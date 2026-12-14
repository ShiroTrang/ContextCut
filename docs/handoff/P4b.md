# P4b — Chuyển góc sang Quân trên montage P3 v2

Ngày 14/12/2026. Xem [kế hoạch P4](../plans/P4.md), [đồng bộ P4a](P4a.md), [P3 v2](P3e.md) và [giao thức](../protocol.md). P4 vẫn mở.

## Bản xem trong ContextCut

- Project riêng `D:\ContextCut\gate\P4b\P4b - POV Quan.kdenlive` dài 813 frame, 1080p60, tức 13,55 giây. Ảnh đối chiếu `P4b-Quan.jpg` cùng thư mục. Không xuất MP4. Hai checkpoint cũ đã kiểm SHA-256 trước và sau, đều giữ nguyên.
- Khôi phục 13 clip v2 vào project mới. Giữ nguyên V1, lời dẫn, nhạc Can Can, năm clip phản ứng, stream và gain. Thêm V2 chỉ hình và V3 cho viền vàng cam `#FFAB12` cùng nhãn “POV Quân”. Màu lấy theo bản thử P4a.
- Ở cảnh thứ hai, Nhan thấy quái gai áp sát rồi đổi sang Quân tại phách frame 400. Quân trúng đòn, màn hình lóe đỏ tại frame 431. Cắt giữa tiếng hét sang cảnh mới tại 455. Đoạn `[400,455)` dài 55 frame có `allow_cut` ghi rõ chủ đích hài theo hai phách. Không cắt tiếng gốc theo góc quay.
- Dựng riêng vì cửa sổ P3 còn thay đổi chưa lưu. Bản chạy thử nằm ở `D:\ContextCut\gate\P4b\stage\bin\contextcut.exe`. Bản `stage` trong repo vẫn là bản cũ trong phiên này. Khi không còn app giữ khóa tệp, build theo AGENTS.md để cài bản mới vào stage mặc định. Khi mở nhiều cửa sổ, luôn kiểm `get_editor_state.project.path` trước khi sửa.

## Độ lệch thật

Hai bản Content Warning quay độc lập ngày 29/10/2026. File của Nhan `2026-10-29 22-45-21.mkv` ở Videos và của Quân `2026-10-29 22-42-22.mkv` ở `D:\ContextCut-assets`. Các vùng tiếng ở 3↔3 và 1↔1 cho độ trễ khác nhau nên job tự động đã từ chối lưu. Đã dùng cặp mốc hình trong chế độ manual. Không suy ra độ lệch từ tên file.

| Mốc | Nhan | Quân |
| --- | ---: | ---: |
| Frame bắt đầu đen cùng lúc | 13419 | 24188 |
| Vào góc Quân | 66480 | 77249 |
| Trúng đòn | 66511 | 77280 |
| Mép phải loại trừ | 66535 | 77304 |

Độ lệch nguồn là +10.769 frame ở 60 fps. Năm lần khác cả đội dùng chuông lặn đều khớp trong một frame khi đo từ frame đầu tiên trong ít nhất 15 frame liên tiếp có Y trung bình ≤ 17. Ngưỡng 16,25 cho một mốc lệch hai frame. Đo chi tiết trên máy Nhan ở `D:\ContextCut\gate\P4\quan\measurements.md`. Đây là kiểm chứng bằng hình, chưa qua cổng tự đồng bộ bằng âm thanh.

## Hợp đồng và kiểm thử

- Agent dùng `register_pov`, `pov_placeholder`, sau đó `import_media`, `sync_pov` và `pov_switch` qua `validate_operations` / `apply_operations`. Mặc định V1 là góc Nhan, V2 là POV, V3 là nhãn. Cần sẵn track hình và khoảng trống. Tên, màu, hai file, hash, clip chính, fps, tốc độ và khoảng nguồn được kiểm trước khi sửa.
- `pov_edit.py` tính frame từ clip đã cắt. Ở ví dụ này `66424 + (400 − 344) + 10769 = 77249`. Mỗi khoảng nằm trong một clip 1×. Tránh Time Remapping thủ công vì cầu nối có thể vẫn báo tốc độ 1×.
- App dùng title Kdenlive có thuộc tính nhận diện trong XML. Chỉ thay đúng khung chờ còn nguyên, cùng tên, track, khoảng, không nhóm, không hiệu ứng. Chặn sai khoảng và shot ngắn thiếu lý do đã thử trực tiếp. Một bước undo khôi phục nguyên 14 clip kể cả khung chờ. Áp dụng lại được 15 clip, mọi clip khác giữ nguyên.
- MCP lưu quyết định theo sequence vào `pov.json` sau batch POV và undo của batch trong cùng phiên MCP. `list_povs` đọc mốc thực trên timeline cho sequence hiện hành. Sửa tay hay hoàn tác từ UI có thể làm bản lưu trên đĩa chậm hơn timeline. Nếu sửa lại title bằng Titler gốc làm mất marker, app sẽ không tự thay.
- Kiểm trực tiếp `render_frames` trên 12 frame. Đọc lại project đã lưu bằng MLT, 5 khung 399, 400, 431, 454, 455 khớp từng byte với ảnh của timeline đang mở. Đã so nguồn, mốc, stream và gain trong XML với v2. Chưa chấm trải nghiệm phát thời gian thực hoặc thử redo trên GUI.
- Hồi quy Python `pytest -m "not live" tests` qua 426 bài trước khi bổ sung hai ca MCP và ca live. Nhóm kiểm tra POV, thao tác MCP, điểm cắt và guide sau đó qua 101 bài. Ca mới trong `tests/test_live_ops.py` chỉ chạy trên fixture `p1-gate`. Không chạy ca đó trên project của Nhan.

## Cập nhật 15/12/2026 — khung ngoài POV

Nhan đã xác nhận xuất checkpoint v3 (13,55 giây, 1080p60, H.264/AAC), sau đó nhận xét viền 7 px khó nhận ra. Tham chiếu [7:37](https://youtu.be/-Jy2fhve3ag?t=457) và ảnh Nhan gửi. Giữ cả ba MP4. Dựng bản thử mới trong `D:\ContextCut\gate\P4frame\P4b - POV Quan - Vien vang.kdenlive`, chưa xuất thêm MP4.

- `pov_switch` dùng Transform của Kdenlive để đặt trọn hình vào trong khung. Mỗi cạnh chiếm 1,5% chiều tương ứng, làm tròn đến pixel. Ở 1080p, hình nằm tại (29, 16), cỡ 1862×1048. Viền title dùng cùng hình chữ nhật. Nhãn trắng viền màu POV nằm dưới HUD bên trái. Bản thử dùng vàng `#E5B337` cho Quân. Các POV khác dùng màu đã đăng ký.
- Thiết lập chỉ áp dụng khi tạo POV mới. Project cũ giữ title cũ. Dùng bản chạy trong `gate\P4frame\stage` cho tới khi build lại stage mặc định. Giữ nguyên cửa sổ P3 có thay đổi chưa lưu.
- Kiểm tra apply, undo, áp lại. Đối chiếu 15 item với v3, nguồn âm thanh và gain giữ nguyên. Xem file `POV-Quan.jpg` cạnh project mới. Sáu frame 399, 400, 420, 431, 454, 455 từ project lưu khớp byte với timeline đang mở. Đã kiểm SHA-256 ba checkpoint.

## Tiếp theo

P4c cần kiểm cảm nhận của Nhan, độ trễ âm thanh khi quay độc lập, chuyển cảnh kể song song và kiểm ở hai đầu POV. Giữ cả ba checkpoint. Nếu Nhan yêu cầu xuất thêm, chọn tên mới và để Nhan xác nhận Xuất trong app.

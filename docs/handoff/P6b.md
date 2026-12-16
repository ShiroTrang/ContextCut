# P6b · Phụ đề AI và preset hình

Ngày 16/12/2026. Nhan duyệt [Figma](https://www.figma.com/design/R11IZp4gU38PedbRxCq3NF/ContextCut---User-Interface?node-id=43-2). Claude Opus 5.5 thực hiện hai hộp thoại, phần quản lý model và preset. Phiên chính nối với Qt, cầu nối và MCP, sửa lỗi và kiểm thử.

## Phụ đề

- Từ thanh công cụ Dễ, bấm **Phụ đề tự động**. Xem máy và chọn thư mục trước khi lưu dự án cũng được. Cần môi trường Python của Thiết lập lần đầu. Hộp thoại cũ của Kdenlive vẫn ở menu.
- `model_manager` đọc cache theo yêu cầu. Bốn lựa chọn, cài đặt, dung lượng gốc và chuyển đổi, CUDA, VRAM và thư viện được đánh giá riêng. Xem [README Python](../../contextcut-ai/README.md). Không nạp model để hiển thị danh sách. API chọn `auto` trả về thứ tự ưu tiên cũ, thêm Small cuối danh sách. Không tự cài NeMo hay bộ chuyển đổi.
- `subtitle_session` gọi lại tool MCP trong tiến trình phụ. Yêu cầu gắn với PID cửa sổ, phiên, sequence, revision và vùng khi bắt đầu. Chỉ dùng kênh đã chọn. Ctrl+S trước khi chạy. Không xoá phụ đề cũ theo mặc định của hộp thoại. Kiểm tra lại trước khi ghi. Có thể huỷ job do chính hộp thoại tạo.
- Thử máy RTX 3060 Laptop 6 GB với 4 giây đầu của checkpoint tiếng hét, thu nhỏ thành bản thử 640×360, 25 fps. Whisper large-v3 từ cache, CUDA 12,4 giây gồm nạp model, 15 từ, 2 dòng thực trên timeline. VRAM toàn máy 1.941 MiB lúc đầu, đỉnh 4.243 MiB. Không suy rộng cho tốc độ clip dài. Đã thử UI không có cache và có cache, chọn mặc định, kiểm tra tải giả lập, tệp thiếu, đổi ổ và lỗi 1314. Chưa tải từ mạng hoặc chạy chuyển đổi PhoWhisper thật. Tách giọng và căn mốc CTC bổ sung là dự kiến.

## Preset

`visual_preset` trong [giao thức](../protocol.md) hỗ trợ đóng băng đỏ hoặc đen trắng, xung sáng, glitch và rung. Chỉ sửa đoạn hình trên clip đã chỉ định, giữ âm thanh và thời lượng. Cặp âm thanh liên kết có thể bị chia tại mép. Lần thử đầu cho khung đen do cả hai màu tint thiếu mốc keyframe. Đã sửa bằng mốc in của producer. Test kiểm màu đã ghi và mã số khung trước, trong và sau đoạn giữ.

## Tái kiểm

- Từ gốc repo chạy `powershell -NoProfile -ExecutionPolicy Bypass -File packaging/build.ps1 -SkipDeps`. Chỉ dùng MSYS2 ở thư mục env của dự án.
- Từ `contextcut-ai` chạy `.venv\Scripts\python.exe -B -m pytest -m "not live and not slow"`, đặt `HF_HUB_OFFLINE=1`. Xem [bàn giao P6c](P6c.md) cho số cuối.
- Chỉ trên bản sao `p1-gate`, chạy `pytest -m live tests/test_live_preset.py tests/test_live_ops.py tests/test_live_zoom.py`. 53 bài đạt. Các tệp kiểm thử Windows nằm ở `D:\ContextCut\gate\P6b`, ngoài Git.

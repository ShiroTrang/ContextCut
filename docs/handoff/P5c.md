# P5c · Thiết lập lần đầu

Ngày 15/12/2026. Theo [kế hoạch P5](../plans/P5.md) và [màn hình 08 đã duyệt](https://www.figma.com/design/R11IZp4gU38PedbRxCq3NF/ContextCut---User-Interface?node-id=10-2). Claude Opus 5.5 qua Claude Code viết wizard Qt. Codex tích hợp với Core, dịch vụ Python và bộ đóng gói.

## Luồng sử dụng

- Bản portable có uv cạnh exe tự mở thiết lập khi khởi động tương tác nếu chưa thiết lập ở vị trí này, hoặc mất Python của dự án. Chạy lại bằng `bin\contextcut.exe --setup`. Bản dev có thể dùng `packaging\run.ps1 --setup` khi uv nằm trên PATH. Khi mở thẳng một file, chạy headless hoặc dùng `--no-welcome`, app bỏ qua bước tự động.
- Chọn Dễ hoặc Pro và preset cho dự án mới, mặc định 1080p60 khi chưa có lựa chọn. Hai dòng ngôn ngữ và phím tắt chỉ hiển thị. Không đổi profile của project đã có. Thoát trình thiết lập khi chưa xong vẫn mở trình dựng, chưa ghi dấu hoàn tất.
- Bấm Tiếp tục để QProcess chạy uv sync với lock, Python 3.11, không cài nhóm dev. Bước đầu bỏ qua thư viện CUDA nặng. Nếu CTranslate2 báo dùng được int8_float16 trên CUDA mới cài thêm thư viện NVIDIA. Thử mã hóa một frame đen bằng NVENC, dự phòng libx264. ASR chọn CPU int8 khi không có GPU phù hợp. Phần trăm trong wizard ứng với từng bước, không phải tỷ lệ byte tải. Có Dừng, báo lỗi và Thử lại.
- Không cài PyTorch, NeMo, nhóm moments hay tải trọng số ASR trong wizard. Khi được đồng ý tải large-v3, job phiên âm báo số tệp snapshot qua trạng thái job. Nút Phụ đề tự động trên thanh Dễ vẫn gọi bộ nhận dạng gốc. Dịch vụ tiếng Việt dùng qua MCP.
- Wizard dò Claude Desktop, Claude Code, Codex và Antigravity theo register.py. Từng đích mặc định tắt. Bật để xem trước, bấm Kết nối riêng mới ghi. Loại nội dung các server khác khỏi bản xem trước, kiểm lại dấu vân tay của thay đổi, sao lưu cấu hình file trước khi ghi. Không cài skill qua wizard. Có thể bỏ qua tất cả. Kiểm tra lại khi di chuyển bản ZIP. Với CLI Claude Code đang thay server, lệnh gỡ và thêm do chính CLI thực hiện, cần kiểm lại nếu bị ngắt giữa hai lệnh.
- Đặt thư mục làm việc của Python vào contextcut-ai/src vì .pth của Python 3.11 trên Windows có thể đọc sai đường dẫn tiếng Việt. MCP chạy qua uv --no-sync, các công cụ đọc bản FFmpeg đi kèm.

## Kiểm tra

Build Windows bằng `powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -SkipDeps`. Chạy `pytest -m "not live" tests -q` trong contextcut-ai, 453 qua, 63 bỏ theo marker, 4 cảnh báo. Các bài mới bao gồm thay đổi file sau khi duyệt, tách quyền cho từng đích, không có client, JSON lỗi, đường dẫn có dấu, thử encoder, CPU và tiến độ tải giả.

Dùng config và hồ sơ Windows tạm. Pilot mở từ thư mục có dấu, dùng cache uv, Python 3.11.9, CUDA, NVENC, hiển thị đúng bản xem trước Codex giả. Bỏ qua không sinh config. Đã kiểm trường hợp cache trống khi chặn mạng uv, Thử lại, Quay lại, Thoát và mở được dự án mới 1080p60. Không kiểm việc ghi vào client thật, không tải model thật, chưa thử trên phần cứng không có NVIDIA. Ảnh ở `D:\ContextCut\gate\P5c`. Bước tiếp theo xem P5d.

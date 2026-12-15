# P5b · Bố cục Dễ/Pro và hiệu năng xem trước

Ngày 15/12/2026. Nhan duyệt [Dễ 28](https://www.figma.com/design/R11IZp4gU38PedbRxCq3NF/ContextCut---User-Interface?node-id=20-2), các trạng thái và [Pro](https://www.figma.com/design/R11IZp4gU38PedbRxCq3NF/ContextCut---User-Interface?node-id=7-2). Claude Opus 5.5 thực hiện thanh công cụ, khu Tư liệu và bảng duyệt. Codex tích hợp với Kdenlive, kiểm thử và sửa quản lý tài nguyên.

## Đã triển khai

- Khi chưa có lựa chọn, mở ở Dễ. Thanh công cụ tiếng Việt, nút viên thuốc, SVG, đường dẫn dự án, Dễ/Pro, hoàn tác, làm lại, nhập, phụ đề và xuất. Thanh bên gọi các lệnh có sẵn. Trạng thái kết nối cập nhật theo client đã xác thực.
- Dễ dùng Bin gốc, tìm tư liệu, lưới, tạo thư mục, màn hình dự án, timeline, bảng duyệt, Dàn ý và tab Thuộc tính. Bảng duyệt có lý do, mốc, lịch sử và thao tác Giữ/Hoàn tác. Lịch sử phiên trước chỉ đọc. Chỉ người dựng bấm Giữ trên dự án thật.
- Pro khôi phục bố cục cá nhân. Lưu bố cục Pro khi đóng hoặc ghi project ở Dễ. Ghi lựa chọn chế độ trong `ContextCutWorkspace/Easy`. Khi chưa cấu hình và MLT có preset, ưu tiên `atsc_1080p_60`. Không chuyển fps hay sửa số track của project đã có.
- Logo từ Figma dùng trong tệp chạy, cửa sổ và About. Giữ ghi công Kdenlive. Có giấy phép kèm [Be Vietnam Pro](https://github.com/google/fonts/tree/main/ofl/bevietnampro), [JetBrains Mono](https://github.com/google/fonts/tree/main/ofl/jetbrainsmono) và [Lucide](https://lucide.dev/license). Phông chỉ nạp trong app.
- Hai chế độ dùng chung timeline và monitor. Bộ nhớ đệm cho icon và tối đa 100 mục lịch sử. Dừng đồng hồ làm mới khi dock ẩn. Không tải model AI khi đổi giao diện.

## Kiểm chứng trên Windows

Build bằng `powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -SkipDeps`. Chỉ dùng MSYS2 của repo. Cấu hình thử qua `--no-welcome --config D:\ContextCut\gate\P5b\p5b-test.rc`. Dùng bản sao fixture P1 và một dự án 1080p60 tạo riêng. Không ghi thay đổi vào dự án hay checkpoint thật.

- Python 446 bài qua với `pytest -m "not live" tests -q` (4 cảnh báo). 37 bài qua với `pytest tests/test_live_ops.py -m live -q` khi mở fixture P1 đúng tên. So sánh nội dung toàn bộ timeline trước và sau.
- Thử tạo một đợt AI gồm hai thẻ ở V2, chuyển Dễ/Pro, Tới mốc ở frame 146, Giữ, Hoàn tác. Timeline từ 141 lên 246 rồi về 141 frame, không còn thay đổi chưa lưu. Mở lại kiểm tra trạng thái lịch sử. Đã kiểm cửa sổ 1600 × 1000, 1280 × 800, tỉ lệ Qt 125%, chữ Việt và lưới/danh sách.
- Trước sửa, Qt khởi tạo lại scene graph làm rò ba luồng FrameRenderer mỗi vòng Dễ / Pro / Dễ. Sau sáu vòng trên bản cũ còn 23 luồng. Đã giữ luồng theo vòng đời widget, dùng lại đối tượng D3D11 cùng thiết bị và giải phóng đối tượng cũ khi đổi thiết bị. Chi tiết ở `patches.md`.
- Trên bản đã vá, chạy hai lần lệnh dưới đây trước và sau phát, mỗi lần sáu vòng. Tất cả 24 lượt chuyển giữ đúng hai luồng (một mỗi monitor). Phần đổi bố cục đồng bộ trung bình 92,9 ms, thấp nhất 77,5 ms, cao nhất 122,7 ms, chưa tính lần vẽ kế tiếp. Chỉ chạy trên p1-gate thử, mở ở Dễ, không bật màn hình phụ.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File contextcut-ai\tools\ui\workspace.ps1 -AppPid <PID> -Cycles 6
```

## Đo tài nguyên

Đặt `$env:CONTEXTCUT_PERF='1'` và `$env:QT_FORCE_STDERR_LOGGING='1'` trong tiến trình thử trước khi mở. Đọc dòng `ContextCut layout` và `ContextCut preview` từ stderr. Chế độ bình thường không gắn bộ đếm khung hình. Đếm các vị trí phân biệt ở tín hiệu frameDisplayed của bộ xem dự án khi phát liên tục, không dùng số đo này lúc tua. Đây là số khung đến bộ xem, chưa đo tín hiệu ra màn hình vật lý.

- Clip tổng hợp H.264 1920 × 1080, 60 fps, 20 giây, một lớp hình kèm AAC im lặng, sau sáu vòng đổi chế độ. 19 cửa sổ đo, 19,196 giây, nhận 1.153 trên 1.155 vị trí. Thiếu hai ở giây đầu. CPU tiến trình 15,81% toàn máy (8 bộ xử lý logic) trong đoạn lấy mẫu giữa clip. Tại lần lấy mẫu, working set 908,1 MiB, private bytes 928,7 MiB, GPU dedicated 46,0 MiB. Sau khi phát và đổi thêm sáu vòng, working set đạt 1.011,4 rồi về 991,5 MiB. Cần thêm thử dài hạn.
- Tạm dừng trên bản sao P1 720p25, lấy 10 mẫu cách một giây ở 1600 × 1000. Sau chuyển chế độ, Dễ 522,0 MiB và Pro 521,3 MiB working set, CPU toàn máy 0,23% và 0,31%. Khi Dễ nghỉ lâu hơn, 515,2 MiB và 0,12%. Mốc tham khảo P5a 464,5 MiB và 0,04% khi mở ở kích thước ban đầu. P5b cao hơn khoảng 51–58 MiB. Kích thước cửa sổ lúc mở, cache, số mục lịch sử và thời gian từ lúc mở khác nhau, chưa thể quy hết phần chênh cho giao diện.
- Dữ liệu đo và ảnh cục bộ ở `D:\ContextCut\gate\P5b` gồm `perf-final.log`, `perf_fixture.py`, `test.ps1`, `state.py`, `play.py`. Không đưa chúng vào Git. Chưa đo tải OBS HEVC nhiều góc quay, ASR, xuất, đỉnh VRAM hoặc máy không có NVIDIA. Bài này chưa kết luận đạt ngân sách VRAM 6 GB cho toàn pipeline.

## Phạm vi còn lại

- Đây là phần bố cục chính. Timeline, monitor, các hộp thoại và menu Pro giữ nhiều chi tiết và nhãn gốc Kdenlive. Chưa chuyển toàn bộ các màn hình Figma thành UI riêng. Phụ đề tự động mở Speech Recognition của Kdenlive. Góc quay gọi chế độ multitrack. Chưa có luồng riêng từ các nút này vào ASR tiếng Việt hoặc tự đồng bộ POV của ContextCut. Nút xuất chỉ mở hộp thoại.
- Tiếp theo theo [kế hoạch](../plans/P5.md) là P5c thiết lập lần đầu và P5d ZIP cùng kiểm chứng trên máy khác. Chưa cài hoặc sửa cấu hình MCP. Chưa push.

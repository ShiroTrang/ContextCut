# Bàn giao P4a — Đăng ký và đồng bộ góc quay (14/12/2026)

Đã làm phần Python theo [kế hoạch P4](../plans/P4.md). P4 vẫn mở. Chưa sửa cầu nối, bin, timeline hoặc hai checkpoint P3. Chưa có video từ máy bạn bè để đối chiếu độc lập.

## Cách dùng

Mặc định chỉ dựng POV Nhan. Sau khi Nhan yêu cầu thêm một người và đã lưu project, gọi qua MCP như sau.

1. `register_pov(name="An", color="#267ACC")` tạo mục chờ. Khi có file, gọi lại cùng tên và màu với `folder` là thư mục tuyệt đối. Đổi màu giữ lần đồng bộ thành công. Đổi thư mục xóa liên kết cũ.
2. `sync_pov(name="An")` trả job CPU. Dùng `recording` là id nguồn Nhan khi bin có nhiều bản ghi, `friend_file` là tên file ngay trong thư mục đăng ký khi có nhiều video. Chọn `main_stream`, `friend_stream` theo chỉ số tuyệt đối nếu cần. Tự động ưu tiên Discord rồi thử Mix. Có thể chỉ định Game khi giọng bạn bè đi qua game.
3. `get_job(job_id, wait_s=50)` trả kết quả ở `result.sync`. Nếu không khớp, hỏi Nhan một mốc chung. Ví dụ `sync_pov(name="An", main_f=2400, friend_f=2100)` cho −5 s ở 60 fps. Hai frame đều tính từ đầu file theo fps project. Có thể chọn mốc tay cả khi file không có tiếng.
4. `list_povs()` trả dữ liệu đã lưu. Thất bại hoặc hủy vẫn giữ lần thành công trước, cần kiểm đúng cặp nguồn trước khi dùng. Hướng dẫn cho agent nằm ở `guide/software.md` và `guide/patterns/meanwhile.md`.

## Hợp đồng dùng tiếp

- `<project>.contextcut/pov.json` có `schema=1`, `povs[]`, `decisions[]`. Mỗi POV có `name, color, folder, rev, sync`. Kho `pov.py` giữ nguyên quyết định, khóa liên tiến trình trên `pov.lock`, thay file nguyên tử. Hai job chạy cùng phiên bản thì kết quả ghi trước thắng. Một người đổi thông tin không làm hỏng job người khác.
- `sync` có `recording`, đường dẫn và hash nhanh của hai file, fps, phương pháp, độ lệch giây và frame. P4a lưu một cặp nguồn gần nhất cho mỗi người. **Giây nguồn bạn = giây nguồn Nhan + offset_s**. Tính frame ở fps hiện hành từ giây khi đổi profile. Không cộng thẳng offset lên timeline đã cắt. Khi dùng phải kiểm tra lại file, hash và giới hạn đoạn.
- `analysis/pov_sync.py` dùng FFmpeg giữ mốc container, mono 4 kHz, tương quan chuẩn hóa bằng FFT theo khối 8 giây với tối đa 36 cửa sổ 2 giây. Không ghi WAV tạm. Cần NumPy và SciPy (extra `moments`). Điểm `confidence` là trung vị hệ số tương quan tuyệt đối, không phải xác suất.
- Cần ít nhất ba vùng riêng có đỉnh rõ và độ lệch trải rộng tối đa 7 ms. Một điểm xa trung vị ít nhất 1 giây và yếu hơn 80% điểm trung vị có thể bị loại khi còn ít nhất chín vùng đồng thuận. Không tự kéo giãn nguồn. Độ trễ Discord và trôi đồng hồ giữa hai máy có thể làm mốc tiếng lệch hình. Kiểm hình ở đầu và cuối đoạn trước khi chuyển góc.

## Kết quả đo

Chạy MCP với cầu nối giả và worker thật. Dùng Mix (stream 1) và Game (4) của **cùng** bản OBS Content Warning. Mã hóa lại thành FLAC và Opus với hình màu, không cung cấp mốc cho thuật toán. Mẫu dài dùng nguyên bản OBS làm nguồn Nhan và đoạn Game 112 giây làm nguồn bạn. Sai số frame tính bằng `abs(offset_f - offset_thật_s × 60)`.

| Mẫu | Mốc thật (s) | Đo (s) | Vùng | Frame trả về | Sai số frame |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 s | +17,375 | +17,374999 | 18 | +1042 | 0,50 |
| 145 s | −31,173 | −31,173002 | 17 | −1870 | 0,38 |
| OBS đầy đủ và 112 s | −1882,289 | −1882,289180 | 18 | −112937 | 0,34 |

Mẫu dài ban đầu bị từ chối vì một đỉnh cách cụm chính gần 234 giây. Đã thêm xử lý điểm đơn lẻ và test chặn bỏ nhầm trôi đồng hồ. **Chưa qua cổng P4** vì còn thiếu bản ghi độc lập và bước thay placeholder.

## Tái hiện

Từ `contextcut-ai`, dùng thư mục đích mới cho mỗi lần tạo mẫu.

```powershell
$obs = 'C:\Users\VuNhan\Videos\2026-10-29 22-45-21.mkv'
.\.venv\Scripts\python.exe -B tools/p4_fixture.py --input $obs --out ..\..\gate\P4\replay1 --start 600 --offset 17.375 --duration 100
.\.venv\Scripts\python.exe -B tools/p4_fixture.py --input $obs --out ..\..\gate\P4\replay2 --start 1360 --offset -31.173 --duration 145
.\.venv\Scripts\python.exe -B tools/p4_fixture.py --input $obs --out ..\..\gate\P4\replay3 --start 1960 --offset 77.711 --duration 112
.\.venv\Scripts\python.exe -B -m pytest -q -m "not live" tests
.\.venv\Scripts\python.exe -B scripts/gen_agent_docs.py --check
```

File `manifest.json` ghi mốc đã tạo. Với mẫu thứ ba, dùng OBS gốc và `main_stream=1`, mốc cần so là âm của `friend.source_start_s`. Máy Nhan có script thử riêng ở `D:\ContextCut\gate\P4\check.py` nhận ba tham số `positive negative longtest` để chạy lại trên các mẫu đã tạo. Không đưa dữ liệu cá nhân vào Git.

Bộ hồi quy đạt 384 test, bỏ qua 60 test live, có bốn cảnh báo từ audioread và transformers. Sau khi bổ sung ca điểm khớp lẻ, kiểm tra MCP bằng âm thanh tổng hợp và điều chỉnh báo lỗi thiếu thư mục, chạy lại nhóm POV cùng kiểm tra danh sách tool đạt 35/35. Guide đã sinh lại và kiểm bằng `--check`.

## Tiếp tục P4b

Thêm op placeholder trước. Dùng project thử biệt lập và kiểm undo, redo, mở lại, bảo toàn vị trí mọi clip khác. Sau đó triển khai chuyển góc có lý do, viền và nhãn. Lưu quyết định theo timeline Nhan. P4c kiểm nhịp dựng, thẻ “Trong lúc đó:” và đo trên cặp video độc lập. Xem chi tiết ở kế hoạch P4.

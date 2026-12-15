# P5d · Bản Windows portable RC1

Ngày 15/12/2026. [Kế hoạch và cổng P5](../plans/P5.md), [wizard P5c](P5c.md). Đã kiểm trên máy phát triển bằng môi trường thử riêng. Vẫn cần thử trên máy khác trước khi kết luận đạt P5.

## Tạo lại từ repo

Dùng Windows x64, Git, Python 3.11+, uv.exe trên PATH và MSYS2 riêng của dự án. Cần icoutils, qt6-imageformats và mediainfo trong UCRT64. Dùng thư mục đích mới cho mỗi lần đóng gói. Chạy sau khi đã đưa đủ file nguồn dịch vụ vào Git. Tránh mở bản lắp ghép trước khi nén vì sẽ sinh .venv và cache.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1
$dest = 'D:\ContextCut\gate\P5d\ContextCut-P5d-rc1-win64'
python packaging\portable.py --out $dest
if ($LASTEXITCODE) { throw "Kiểm tra phụ thuộc thất bại" }
python packaging\portable.py --zip-only $dest
if ($LASTEXITCODE) { throw "Tạo ZIP thất bại" }
$hash = (Get-FileHash "$dest.zip").Hash.ToLowerInvariant()
"$hash  $(Split-Path "$dest.zip" -Leaf)" | Set-Content -Encoding ascii "$dest.zip.sha256"
python packaging\check_portable.py "$dest.zip" 'D:\ContextCut\gate\P5d\Thử bản cuối'
```

- Claude Opus 5.5 viết công cụ lắp ghép ban đầu, Codex sửa đường dẫn MSYS2 Windows, xử lý Unicode, lọc plugin, bổ sung công cụ, giấy phép và kiểm ZIP. `portable.py` duyệt bảng import PE và delay import. MediaInfo còn nạp libmediainfo-0.dll lúc chạy. Dữ liệu KDE ở ucrt64/bin/data. Qt lấy đường dẫn plugin và QML từ bin/qt.conf. Manifest yêu cầu UTF-8 cho bản sao contextcut.exe, kdenlive_render.exe và melt.exe để MLT nạp module từ thư mục có dấu trên Windows 10 1903 trở lên. Giữ nguyên manifest quyền chạy. Không thay file gốc trong MSYS2. Dịch vụ tự đặt đường dẫn profile và dữ liệu cho melt khi chạy riêng.
- Đóng gói bin, Qt/KF, MLT, frei0r, FFmpeg, MediaInfo, uv, nguồn contextcut-ai, lock, guide, presets, skills và README.txt tiếng Việt. Nguồn AI lấy theo danh sách Git trong phạm vi cho phép. Loại môi trường, cache, model, dữ liệu dự án. `check_portable.py` kiểm SHA-256, danh sách bắt buộc, đường dẫn và CRC khi giải nén vào thư mục mới.
- Máy build thiếu OpenCV, gavl và một số backend kiểm lỗi chính tả. Bỏ các module tùy chọn facebl0r, facedetect, rgbparade, scale0tilt, vectorscope, sonnet_aspell, sonnet_hunspell, sonnet_voikko. Không để DLL thiếu phụ thuộc trong ZIP. Có giấy phép ứng dụng, icon, phông, uv và tài liệu do gói MSYS2 cung cấp. Với gói không có văn bản riêng chỉ liệt kê tên, phiên bản, định danh giấy phép và trang nguồn trong licenses/PACKAGES.txt. Cần rà soát lại nguồn tương ứng và giấy phép trước khi phát hành rộng.
- Portable ở đây là giải nén rồi chạy. Dữ liệu người dùng, cache và cấu hình vẫn dùng hồ sơ Windows. Python và thư viện cài ở lần chuẩn bị đầu, cần Internet khi máy chưa có cache. Nếu người dùng di chuyển ứng dụng, giải nén bản sạch rồi chạy lại `--setup` để cập nhật đường dẫn. Không chuyển .venv giữa hai máy.

## Kết quả kiểm tra

- RC1 ở `D:\ContextCut\gate\P5d\ContextCut-P5d-rc1-win64.zip`, 225.797.571 byte, SHA-256 `7275fe46ef99ff7dfaf6f0820e6acf57f6159d7546580c65d78bab231e676820`. 4.360 file, 586 MiB giải nén, 653 PE đã quét. Kiểm SHA và CRC thành công. Không đưa ZIP vào Git.
- Dùng `--config` riêng, hồ sơ Windows mô phỏng, PATH chỉ có các thư mục hệ thống. Giải nén vào thư mục tiếng Việt có dấu cách. Trên bản thử trước RC1, chặn mạng với UV_OFFLINE=1 và cache trống, Thử lại báo lỗi bình thường, thoát wizard vào trình dựng được. Khi dùng cache uv, thử cả không tìm thấy client và xem trước Codex giả. Không tạo config khi bỏ qua.
- RC1 chạy thiết lập bằng cache uv, dự án mới 1920 × 1080 ở 60/1. Không có module nạp từ MSYS2 trên tiến trình chính. Chạy MCP từ uv đi kèm thấy 34 tool, đọc được get_editor_state. MediaInfo 26.05, ffprobe đọc đúng clip thử 1080p60. render.run_frames gọi melt và FFmpeg từ ZIP, tự tìm dữ liệu, tạo đúng hai ảnh khác nhau cho frame 12 và 90 trong thư mục có dấu.
- 454 bài Python qua (63 deselected, 4 cảnh báo). Mở lại chính bản RC1 trên fixture p1-gate, 37 live ops qua, snapshot timeline trước và sau giống nhau, không còn thay đổi chưa lưu. Đóng các tiến trình thử. Hash cấu hình người dùng ban đầu không đổi. Nhật ký, ảnh thử nằm ngoài repo tại gate/P5c và gate/P5d. Không chạy thử trên dự án thật.

## Việc còn lại

Chỉ chuyển bản thử cho bạn của Nhan sau khi được phép. Cần người chưa được hướng dẫn dùng trên máy khác, tự tạo video có phụ đề trong dưới 15 phút, ghi cấu hình, thời gian và vướng mắc. Chưa xác minh lượt tải mạng hoàn toàn mới, driver và tốc độ ASR trên máy CPU khác. Giữ riêng liên kết tải và cấu hình MCP thật. Chưa push hoặc tạo GitHub Release.

# P6c · Phong cách, bản so sánh và Windows RC3

Ngày 16/12/2026. Xem [P6a](P6a.md) và [P6b](P6b.md). Đã triển khai các phần mềm trong kế hoạch P6, đã qua cổng so sánh với Nhan.

## Phong cách dựng

- `styles/vlog` ưu tiên mạch kể và câu trọn vẹn. `styles/montage` ưu tiên phách và phản ứng thật. Dùng prompt `mo-phien-dung`, resource `contextcut://guide/styles/montage` hoặc `get_guide`. Đã sinh lại tài liệu agent, kiểm cả ba cách truy cập.
- Thử trên ContextCut Windows x64 và `contextcut-ai` 0.1.0 qua cầu nối cục bộ. A là checkpoint P3 v2, 13,55 giây ở 60 fps, Nhan chấm 4,5/5. B là `D:\ContextCut\gate\P6c\P6-B.kdenlive`, lấy từ bản sao P3 v2. Không dùng bản xen POV của Quân làm đối chứng.
- B giữ cả 813 frame thời lượng, điểm chuyển cảnh, vị trí tiếng hét và nhạc Can Can. Bản thu Musopen trong manifest có khai báo public domain. Không thêm nhạc, meme hoặc SFX. Chưa xác minh độc lập quyền bản thu. Chỉ hai điểm nhấn trong một bước Undo.

| Frame trên timeline | Preset | Ý đồ |
| --- | --- | --- |
| [422, 436) | `shake` | Rung khi quái gai chạm người, hạ về khung gốc trước khi cắt tiếng hét |
| [637, 651) | `freeze_red` | Khựng lúc quái áp sát, tiếng Nhan vẫn tiếp tục |

## Kiểm chứng

- Đối chiếu timeline A/B, lưu bản B, mở lại và kiểm 10 ảnh ở hai mép và bên trong các đoạn. Tất cả trùng SHA-256 với ảnh render trước khi lưu. Tệp đo và script cục bộ ở `D:\ContextCut\gate\P6c`. Đã đối chiếu âm thanh sau xuất ở bước nghiệm thu bên dưới.
- Một lượt đo cục bộ bằng `melt` với consumer null, `real_time=-1`, đầu vào 1080p60, frame 400–670. Cùng timeline, bỏ ba filter để đo nền. Không hiệu ứng 10,29 giây, CPU tích luỹ 24,55 giây, RAM đỉnh 214 MiB. Có hiệu ứng 9,49 giây, CPU tích luỹ 27,52 giây, RAM đỉnh 292 MiB. Bản có hiệu ứng chạy sau nên có thể được lợi từ cache. Chưa đo rớt frame và VRAM khi phát trực tiếp trong editor. Chưa kiểm trên proxy.
- 537 bài Python đạt với `-m "not live and not slow"`, 75 bỏ qua theo bộ lọc, 3 cảnh báo thư viện audioread. Đã có kiểm tra x264, NVENC và khi NVENC lỗi trên dữ liệu thử. Thêm 53 bài live cho thao tác, zoom và preset trên bản sao p1-gate.

## Bản thử

ZIP nội bộ `D:\ContextCut\gate\P6b\ContextCut-P6b-rc3-win64.zip`, 225.892.069 byte. SHA-256 `2b2bf13249679c8e99eb4d84441692c6c8cd04572edf8209ca1164fca455929f`. CRC 4.364 tệp đạt. Đã chạy bản giải nén trong thư mục có dấu với thiết lập riêng, thử trạng thái chưa lưu, bốn model, đăng ký op, nhập dọc và Undo. Dùng Python môi trường dev đọc đúng mã trong ZIP. Chưa thử tạo môi trường Python từ đầu trên máy sạch. Không đóng gói model hay dữ liệu cá nhân. Đây là bản thử cục bộ, chưa phát hành. Kiểm tra giấy phép phụ thuộc trước khi phân phối.

## Nghiệm thu ngày 16/12/2026

Nhan đã xác nhận Xuất checkpoint v5 riêng, 813 frame 1080p60, 13,55 giây, NVENC. Cả 6 kiểm tra đạt, lệch A/V 0 ms. Âm thanh giải mã trùng bản v2, hash v1–v4 giữ nguyên. Nhan chấm B khoảng 4,6/5, vượt mốc 4,5/5 của v2. Phản hồi dùng thử RC3 được theo dõi riêng.

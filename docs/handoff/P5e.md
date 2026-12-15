# P5e · Phản hồi của Minh và bản thử Windows RC2

Ngày 16/12/2026. [Kế hoạch](../plans/P5e.md) · [Cách đóng gói](P5d.md) · [Tiêu chí P5](../specs/2026-10-21-contextcut-design.md).

## Kết quả do Nhan chuyển từ agent của Minh

Minh dùng Core i5-12450HX, RTX 2050 4 GB và Intel UHD, RAM 20 GB. Google Antigravity chạy Gemini 4 Neon Medium qua MCP ContextCut. Bản thử trên máy Minh có trước RC2. Chưa đối chiếu mã băm bản Minh dùng.

| Hạng mục | Báo cáo từ máy Minh |
| --- | --- |
| Lượt đầu | Khoảng 13 phút, tính cả tải faster-whisper large-v3 3,1 GB và xử lý lỗi symlink. Ước tính các lượt sau 4–5 phút. |
| Phiên âm | CUDA 26,3 giây, đỉnh VRAM khoảng 3,6 GB. Clip có thoại khoảng 70 giây, 35 dòng phụ đề. |
| Xuất | NVENC 124,3 giây, MP4 75,9 MB, 1918 × 1070 ở 30 fps. Clip dọc nằm trong dự án ngang, có viền đen hai bên. |
| Kiểm tra | 6/6, đủ 2104 frame, lệch A/V 0 ms. Minh thấy phụ đề sát giọng, ước lượng đúng chữ 90–95%. Còn nhầm FOMO/promo, siêng/xiêng, sang năm/sáng năm. |
| Trải nghiệm | 4/5. Dựng mượt, thích Undo theo đợt và nút xác nhận Xuất. Đã thử thêm clip game 12 giây không thoại có nhạc và phụ đề tự chèn. |

Thời gian báo cáo dưới 15 phút. Còn xác nhận Minh tự làm từ ZIP mà không cần hỏi người khác cách dùng. Quân là lượt thử riêng. Không suy ra sai số từng từ từ độ lệch A/V của file. Ước lượng chính tả chưa có bản chép tay để tính WER. Cổng đo timing P2a vẫn độc lập.

## Thay đổi

- Trên Windows, khi được phép tải snapshot, dùng một luồng tải tệp và thử lại đúng một lần nếu gặp WinError 1314. Phiên bản Hub trong môi trường thử có thể báo tạm là tạo được symlink trước khi kiểm tra xong. Giữ cache, quy trình ngoại tuyến và tiến độ. Không yêu cầu bật Developer Mode.
- `get_editor_state` trả `save_hint` cho dự án chưa lưu. Agent nhắc Ctrl+S khi cần phân tích. Dự án chỉ nhập clip vẫn dùng được.
- `import_media` bật kiểm tra clip đầu như nhập tay. Kdenlive chỉ đề nghị đổi nếu đủ điều kiện như cấu hình kiểm tra được bật và bin chưa có tư liệu. Người dựng chọn Switch. Với dự án ngang và nguồn video, MCP đọc thêm metadata ngoài luồng, giới hạn 4 giây. `profile_advice` tính góc xoay và tỉ lệ pixel. Không nhập lại khi kiểm tra gặp lỗi. Nếu không có Switch, chọn khung trong Project > Project Settings, đọc lại trạng thái, dùng preset xuất `project`.
- Đã đọc `D:\BrewKara\brewkara\docs\AUTO_SUBTITLE_PIPELINE_ARCHITECTURE.md`, nhất là mục 7.1, 7.2 và phần áp dụng cho video mục 4–5. Ưu tiên khoảng nghỉ và dấu câu, hạn chế tách hư từ, tiểu từ và số trong cụm tiếng Việt. Giữ mặc định 42 ký tự của phụ đề thoại. Tính độ dài bằng tổng tích lũy khi chấm điểm vị trí ngắt.
- `add_subtitles(preview=true)` trả `review` theo chỉ mục từ 0. Đánh dấu trên 20 ký tự/giây hoặc từ có xác suất dưới 0,4, tối đa 5 từ nghi vấn mỗi dòng. Giữ liên kết với từ gốc qua gộp người nói, cắt khoảng và sửa chữ. Với transcript cũ thiếu điểm từng từ, dùng cờ câu nếu có.
- `corrections` thay chữ đã xác nhận trên dòng khớp cả hai mốc và nguyên văn. Kiểm cả danh sách trước khi gửi thao tác. Mỗi lần chèn là một bước Undo. Khi tạo lại từ transcript cần truyền lại sửa đổi. [Ví dụ](../../contextcut-ai/guide/patterns/subtitles.md). Đây là sửa lớp chữ hiển thị, chưa triển khai LCS để biên tập từ trong transcript. Không tự thay từ đồng âm, không đổi model ASR hoặc thêm tách giọng và CTC. Muốn đánh giá PhoWhisper hay căn mốc lại cần bộ lời chuẩn và đo VRAM, thời gian riêng trên máy 4 GB.

## Kiểm chứng tại máy phát triển

1. Từ repo chạy `powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -SkipDeps`. Từ `contextcut-ai` dùng Python trong `.venv` chạy `scripts/gen_agent_docs.py` và `-m pytest -m "not live" tests -q` với HF_HUB_OFFLINE=1. 500 qua, 63 bỏ chọn, 4 cảnh báo thư viện âm thanh. Lỗi 1314 được mô phỏng. Chưa thử tải thật trên Windows sạch.
2. Theo P5d, dùng Python trong môi trường dự án với đích mới `D:\ContextCut\gate\P5e\ContextCut-P5e-rc2-win64`. ZIP 225.802.402 byte, SHA-256 `d2598ece202196175ca96a7759d11b200cf1be7fac2c11af6cf8ff70bee6fd98`. Kiểm SHA, CRC và giải nén thành công 4.360 tệp vào thư mục có dấu. Giữ RC1 riêng.
3. Chạy exe đã giải nén với `--no-welcome --config` riêng, dự án trống, dùng mã MCP từ ZIP với Python máy phát triển. Clip dọc tổng hợp 1080 × 1920, 30 fps. Lượt một kiểm nhắc Ctrl+S, cảnh báo 9:16 và Undo nhập, số bản ghi trở về 0. Lượt hai xác minh Switch hiện đúng clip và chuyển từ 1920 × 1080 ở 60 fps sang 1080 × 1920 ở 30 fps. Đã đóng tiến trình thử. Script thử cục bộ ở `gate/P5e/check_import.ps1` và `switch.ps1`. Chưa kiểm xuất lại clip gốc của Minh, chưa chạy lại toàn bộ bộ live.

## Tiếp theo

Giữ RC2 tại máy, chưa gửi hoặc push. Khi đổi thư mục cài cần chạy thiết lập cho đường dẫn mới và xác nhận cập nhật đúng client. Thử tải lần đầu trên Windows thường, dựng clip dọc, rà chữ, xuất và đọc kích thước thật của MP4. Chưa mở P6. Phiên chính điều phối và ưu tiên phiên con theo từng giai đoạn tiếp theo.

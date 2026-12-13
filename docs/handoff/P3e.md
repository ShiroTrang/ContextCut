# Bàn giao P3e — Kiểm điểm cắt và dựng thử trên Content Warning

14/12/2026 · [Kế hoạch P3](../plans/P3.md) · [Số đo máy dò](../measurements/P3-moments.md)

**P3 đã qua cổng.** Nhan chấm 4,2/5 cho đoạn mở và montage Can Can dài 13,55 giây. Sai số lớn nhất trên timeline là 0,92 frame. Giai đoạn tiếp theo là P4 trong phiên mới.

## Những gì đã chạy được

- [P3a](P3a.md) và [P3b](P3b.md) cung cấp preset game, job `analyze_moments` và truy vấn `find_moments`. Với Content Warning, HUD mất lâu là tín hiệu người quay đã chết. Mặt tròn phát sáng có thể là đồng đội. Kiểm bằng khung hình trước và sau khi có phản ứng.
- [P3c](P3c.md) cung cấp thư viện nhạc, `detect_beats`, `beat_montage` và `insert_clip.gain_db`. Dùng thời điểm phách thực so với vị trí nhạc trên timeline để đo sai số.
- [P3d](P3d.md) đưa dàn ý vào dock **Dàn ý AI**. Thay đổi trong app tăng `rev`. Khi ghi từ MCP, dùng `base_rev` mới nhất và `patch` cho các đoạn cần đổi để giữ quyết định của người duyệt.
- P3e kiểm điểm cắt bằng `cutcheck.py` trên mọi track đã phiên âm. Clip có tiếng bị chặn nếu cắt giữa từ hoặc tràng cười, tiếng la. Shot dưới 1,5 giây cần lý do, trừ montage. Khi tắt tiếng nguồn trong montage, không kiểm lời nguồn ở mép cắt.
- Các commit chính gồm `11aafce89a`, `36931c39b0`, `c284d8fca8`, `7c70ef9c74`, `4deb35a675`, `99e212db36`. Sau lần 5, `aaa126a76e` hướng dẫn tách câu dẫn và cảnh phản bác thành hai khoảng, phân biệt người chơi với quái. `4dee175eae` ghi quyền dùng SFX Myinstants Nhan đã cho phép, giữ nguồn và báo tình trạng giấy phép.

## Dữ liệu và cách chạy

Project thử `D:\ContextCut\gate\P3\P3 gate.kdenlive` dùng video Content Warning 44 phút 46 giây, 1080p60, bin id 8. Lời Nhan ở Mic, bạn bè ở Game, Discord gần như im. Nhạc Can Can bản Musopen có 218 phách, khoảng 127,6 bpm. Phách đầu ô nhịp đầu tại 2,424 giây.

Dùng Git Bash chạy `contextcut-ai/tools/agent_run.sh` từ repo với đường dẫn tuyệt đối tới prompt, file JSONL đầu ra và tên model. Tạo thư mục trống riêng cho từng phiên, đặt prompt bên ngoài. Script chuyển sang thư mục chứa log. Để các tệp cũ ở đó có thể làm agent đọc nhầm dữ liệu của lần trước.

Claude Desktop có thể lưu nhạc trong thư mục ảo MSIX. Khi CLI trả thư viện rỗng, kiểm `assets.find` và `beats.load` theo đường dẫn file thật. Ngày 14/12 đã khôi phục bản Musopen từ LocalCache của Claude Desktop vào `%LOCALAPPDATA%\contextcut\assets`, kèm manifest và cache phách. Chưa cần tải lại. Chạy cầu nối ở shell nhìn thấy AppData của app.

## Các lần thử

| Phiên | Lượt | Phút | USD ước tính từ CLI | Kết quả |
| --- | ---: | ---: | ---: | --- |
| s1 | 17 | 7,5 | 0,82 | Nhan duyệt 14 đoạn |
| s2 | 45 | 21 | 2,03 | 3/5. Chữ sớm, thiếu cú nhảy thời gian, thân dài, montage tối, mất trạng thái duyệt của 4 đoạn |
| s2b | 27 | 9,8 | 0,93 | 3 shot lệch ≤0,94 frame nhưng chưa thấy rõ hành động |
| s1b | 20 | — | 0,67 | Phiên đọc tệp cũ |
| run3 | 22 | — | 0,64 | Prompt thiếu yêu cầu montage |
| run4 | 17 | 4 | 0,50 | Chỉ 2/5 cảnh thấy rõ. Sau đó MCP kiểm mỗi khoảng montage mới đã có ảnh từ `get_source_frames` trong cùng phiên |
| run5 | 28 | 6,34 | 0,72 | Đã xem ảnh nhưng nhầm đồng đội thành quái, cú cắt mỉa gộp 411 giây trong một khoảng |
| run6 | 35 | 4,77 | 1,61 | Opus 4.7 hỏi nguồn nhạc và chỉ đề xuất trong chat |
| run7 | 37 | 4,77 | 1,38 | Opus 5.5 lưu hai đoạn, năm pha hù có ảnh. Điều phối kiểm lại bản mix, giữ trọn câu dẫn, sửa ghi chú và mã nhạc. Nhan duyệt cả hai ở rev 3 |
| build1 | 29 | 1,81 | 1,03 | Opus 5.5 dựng hai đoạn. Timeline dài 13,55 giây. Nhan chấm 4,2/5 |

## Đối chiếu bản dựng build1

Project 60 fps dài 813 frame. Đoạn dẫn lấy tiếng mix và hình từ [62271,62502), kết thúc sau câu “không đủ content rồi vậy sao?”. Cảnh kế tiếp bắt đầu ở frame nguồn 64752, nhảy 37,5 giây đến quái gai. Cảnh này cũng mở montage nên chỉ phát một lần. Bản xem trước có tiếng nguồn vướng điểm cắt ngang lời và tiếng la. Bản áp dụng chỉ dùng Can Can trong montage, không có phụ đề hay SFX. Có ba bước undo riêng cho câu dẫn, nhập nhạc và montage.

| Cảnh | Khoảng trên timeline | Frame chính | Hình đã xem |
| --- | --- | ---: | --- |
| 1 | [231,344) | 279 | Quái gai trong đèn pin |
| 2 | [344,455) | 400 | Quái gai sát chân, mất máu |
| 3 | [455,579) | 486 | Hai bóng quái trước mặt |
| 4 | [579,702) | 609 | Quái hình người bên cửa |
| 5 | [702,813) | 786 | Camera nghiêng, quái trên mép vách, tối hơn các cảnh trước |

Đã xem 9 ảnh từ `render_frames`. Đo trên `get_timeline` với clip nhạc bắt đầu ở frame 231, điểm vào nhạc 145. Mỗi phách ở giây t rơi vào frame thực 231 − 145 + 60 × t. Sáu mép kể cả đầu và cuối lệch lần lượt 0,44 / 0,60 / 0,90 / 0,86 / 0,14 / 0,92 frame. Tất cả nằm trong ngưỡng một frame. Sai số lớn nhất của năm khung chính là 0,86 frame.

Nhan đã xác nhận xuất bản checkpoint trong app. Tệp `ContextCut - Content Warning - P3 Checkpoint.mp4` nằm trong thư mục Videos trên máy Nhan, ngoài repo. Xuất bằng NVENC từ bản gốc, H.264 1080p60 và AAC stereo 48 kHz, 41,4 MB. Sáu kiểm tra sau xuất đều đạt, đủ 813 frame và độ lệch đầu hình/tiếng bằng 0 ms.

## Bản v2 có tiếng hét — 4,5/5

Ngày 14/12/2026, Nhan chấm **4,5/5** cho v2 sau khi chấm **4,2/5** cho bản qua cổng. Hai tệp có cùng luồng hình và cùng đoạn Can Can. V2 thêm ba clip Mic của Nhan và hai clip Game có giọng bạn bè trong một đợt riêng trên A1. Tiếng của từng pha được dịch để ngắt giữa tiếng hét ở các frame 344, 455, 579, 702 và 813. Bản xuất v2 giữ đủ 813 frame và qua cả sáu kiểm tra. Quy tắc cho các lần sau nằm trong [mẫu montage](../../contextcut-ai/guide/patterns/beat-montage.md).

## Mốc từ

`c284d8fca8` bù 0,28 giây cho Parakeet, bỏ tiếng ngắn hơn 80 ms khi tinh chỉnh biên lời. `3a518225fc` xử lý từ kéo qua khoảng lặng khi vùng tiếng nói và năng lượng đều xác nhận. Trường hợp mơ hồ giữ nguyên. Lưu mốc gốc ở `raw_start` hoặc `raw_end`.

Trên bản sao cache của ba track, chạy `transcribe.run` giữ nguyên nội dung 2.406 từ và chỉnh mốc 76 từ. Từ “chưa” bắt đầu ở 1.038,120 giây thay cho 1.020,256 giây. Nghe lại bản mix xác nhận câu dẫn bắt đầu sau khoảng im dài. Vẫn còn 44 từ dài hơn 10 giây và một số từ dài 0 giây đã có trong dữ liệu gốc. Kiểm bằng tai trước khi dùng lời đắt. Bản đã xử lý được dùng từ run7. Transcript đã cache cần chạy lại để nhận bản sửa. Gọi MCP với `force=true` sẽ xoá cache chunk của track được chọn.

## Kiểm thử và việc còn mở

- `pytest -m "not live"` đạt 351 test, loại 60 test, 4 cảnh báo thư viện. `scripts/gen_agent_docs.py --check` khớp. Test live fixture `p1-gate` được ghi trong bàn giao P3c.
- Mười lượt worker Sol trước ngày 14/12 dùng khoảng 1,2 triệu token và 7.718 giây cộng dồn, gồm cả lượt lỗi. Ngày 14/12 thêm một worker Sol kiểm tra và sửa timing. Phiên điều phối 14/12 từ 05:39 đến lúc tự kiểm xong lúc 06:08 mất khoảng 29 phút, gồm cả thời gian chờ. Không có số token riêng của điều phối và worker mới.
- Còn phép đo P2a bằng mốc tay độc lập của Nhan, nghe mẫu cười/la để chốt ngưỡng 0,12, thử preset Too Deep Too Quit trên bản ghi thật và cân nhắc mẫu âm thanh quái của Content Warning.

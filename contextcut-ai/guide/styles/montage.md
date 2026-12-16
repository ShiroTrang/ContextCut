---
title: Phong cách montage
summary: Montage theo phách với cú cắt có động cơ, tiếng hét và phản ứng thật, preset hình nhấn đúng phách và tiết chế.
order: 12
---
# Montage theo phách

Montage ưu tiên phách nhạc, cú cắt có động cơ và phản ứng thật của người chơi. Dùng `detect_beats` rồi `beat_montage` (`patterns/beat-montage`) để dựng khung, sau đó mới thêm điểm nhấn. Mốc so sánh là bản Content Warning v2 có tiếng hét mà Nhan chấm 4,5/5.

## Chọn pha

- Lấy pha từ `find_moments` và transcript, xác nhận bằng hình (`get_source_frames`) trước khi đưa vào.
- Chuỗi cùng loại như bị hù, chết liên tiếp hay trúng đòn hợp montage nhất.
- Ưu tiên tiếng hét thật của Nhan và bạn bè trong chính pha đó. Có thể ngắt giữa tiếng hét đúng phách đổi cảnh, vẫn giữ trọn câu dẫn, lời thoại có nghĩa và tràng cười (`editing-rules`).

## Nhịp

- Mỗi cú cắt rơi đúng phách và có lý do trong `reason`.
- Không ép mọi cảnh phải hét hay phải có hiệu ứng. Để vài phách trống giúp điểm nhấn nổi hơn.
- Nhạc nhỏ hơn tiếng hét và lời thoại, đặt tiếng riêng theo `track_map`.

## Điểm nhấn hình

- `visual_preset` với `clip_id`, `start_f`, `end_f` và `preset` (`freeze_red`, `freeze_bw`, `flash`, `glitch`, `shake`). Khoảng là `[start_f, end_f)`, `end_f` không tính, nằm gọn trong một clip tốc độ thường. Đặt `start_f` đúng phách.
- Chỉ dùng ở phản ứng thật đã nghe hoặc xem. `freeze_red` hợp khoảnh khắc trúng đòn, `shake` hợp cú hù (ít nhất 3 frame), `glitch` hợp lúc mất kiểm soát.
- Không lặp `flash` liền nhau, không đặt hai preset trên cùng một phách. Clip đã có `zoom` thì không thêm `shake` được.
- Preset tính vào hạn mức chống lố (`editing-rules`). Sau mỗi đợt, xem lại vài frame quanh hai mép bằng `render_frames`.

## Quyền và nguồn

- SFX Myinstants theo ngoại lệ trong `workflow`, ghi URL và báo giấy phép chưa rõ. Nhạc, ảnh và clip meme phải hỏi trước.
- Can Can đã hết bản quyền sáng tác nhưng bản thu cụ thể chưa chắc. Ưu tiên bản thu public domain và nhắc người dùng chuyện Content ID.

## Mặc định

- Chế độ Duyệt. Mỗi đợt dựng là một bước Undo có nhãn.
- Dựng bản thử trên bản sao, giữ nguyên dự án thật và các checkpoint.

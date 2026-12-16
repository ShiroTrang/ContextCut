---
title: Phong cách vlog
summary: Vlog kể chuyện theo lời thoại, giữ mạch và câu trọn vẹn, hiệu ứng hình và SFX rất tiết chế.
order: 11
---
# Vlog kể chuyện

Vlog ưu tiên mạch kể và lời thoại. Người xem theo dõi câu chuyện của người nói nên mỗi cú cắt phải giúp câu chuyện rõ hơn. Chọn phong cách này khi người dùng yêu cầu vlog hoặc khi nguồn chủ yếu là một người nói với máy.

## Bố cục

1. **Mở** bằng một câu gây tò mò lấy nguyên văn từ transcript, rồi giới thiệu bối cảnh.
2. **Thân** theo thứ tự thời gian hoặc theo ý, mỗi ý một đoạn. Cắt câu lặp, ậm ừ và khoảng chờ dài nhưng giữ trọn câu có nghĩa.
3. **Kết** bằng câu chốt hoặc phản ứng thật, không thêm lời người nói chưa nói.

## Nhịp

- Đọc transcript trước (`get_transcript`), xem hình sau ở chỗ cần xác nhận.
- Cắt theo câu, không cắt giữa từ hay giữa tràng cười (`editing-rules`).
- Jump cut chỉ khi bỏ một đoạn thừa trong cùng ý. Đổi ý thì có thể dùng thẻ chữ hoặc B-roll.
- Phụ đề toàn bộ lời thoại (`patterns/subtitles`) hợp với vlog hơn câu đắt rời.

## Hiệu ứng

- Dùng ít hơn gaming. Zoom nhẹ (`zoom`, `scale` khoảng 1.1) ở câu nhấn mạnh của người nói.
- `visual_preset` chỉ ở phản ứng thật đã nghe hoặc xem, ví dụ `freeze_bw` khi người nói tự nhận mình sai. Đặt `[start_f, end_f)` với `end_f` không tính, gọn trong một clip và ghi `reason`.
- Không lặp `flash` liền nhau. Một vlog thường chỉ cần vài preset cho cả video.
- SFX và meme theo hạn mức trong `editing-rules`, không đè câu thoại.

## Quyền và nguồn

- Hỏi trước khi dùng nhạc nền, ảnh hoặc clip ngoài. SFX Myinstants theo ngoại lệ trong `workflow`, ghi URL và báo giấy phép chưa rõ.
- Nhắc người dùng chuyện Content ID khi dùng nhạc.

## Mặc định

- Chế độ Duyệt.
- Lời người nói luôn rõ hơn nhạc và SFX.

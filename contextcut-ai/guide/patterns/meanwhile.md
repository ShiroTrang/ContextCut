---
title: Hai mạch song song ("Trong lúc đó:")
summary: Kể trọn một mạch rồi chuyển sang mạch song song tương phản của người khác, mở bằng thẻ chữ "Trong lúc đó:".
order: 21
---
# Hai mạch song song ("Trong lúc đó:")

Đọc mục “Góc quay của bạn bè” trong `software`. Xác nhận sự kiện trên cả hai góc trước khi chuyển. Khi thiếu file, dùng `pov_placeholder` cho khoảng đã được duyệt.

## Khi dùng

Hai người chơi làm hai việc khác nhau cùng lúc và hai mạch tương phản nhau: một bên căng thẳng, một bên thong thả.

## Các bước

1. Kể trọn mạch A, ví dụ người quay và bạn A sống chết giữ nhà ban đêm, kèm meme hợp cảnh nếu có.
2. Thẻ chữ "Trong lúc đó:" ngắn (khoảng 1–2 giây).
3. Mạch B: POV bạn B đang thong thả đào tài nguyên dưới hang, cùng khoảng thời gian thật với mạch A.
4. Tuỳ: quay lại mạch A khi mạch B xong một nhịp.

## Lưu ý

- Chỉ chuyển khi mạch A đã xong một nhịp trọn vẹn (`editing-rules`).
- Chỉ thêm POV bạn bè khi người dùng yêu cầu. Chưa có source thì đăng ký tên và màu, ghi mốc chờ theo timeline của người quay. Có source thì kiểm xem thời gian đã khớp ở cả hai đầu đoạn.
- Mạch B phải thật sự diễn ra cùng lúc với mạch A; không dùng "Trong lúc đó:" cho chuyện xảy ra lúc khác.

## Tool cần

`title_card` (P1c), `register_pov`, `list_povs`, `sync_pov` (P4a) và hai op `pov_placeholder`, `pov_switch` (P4b).

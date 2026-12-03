---
title: Cú cắt mỉa (irony cut)
summary: Giữ trọn câu tự tin rồi cắt thẳng sang cảnh chứng minh điều ngược lại.
order: 20
---
# Cú cắt mỉa

Cắt từ câu “không sao đâu” hoặc “an toàn mà” sang cảnh xảy ra sau đó, khi người nói la, bị hù hoặc chết.

1. Tìm cảnh trái ngược bằng `find_moments(kinds=["scream","death"])`, đọc `said` để tìm câu dẫn. Dùng `get_transcript(on="source", words=true)` theo khoảng để lấy đúng **nguyên câu**. Nếu thêm `caption`, sau khi chèn clip dẫn thì lấy `start_f` của từ đầu tiên bằng `get_transcript(on="timeline", words=true)` để đặt đầu phụ đề.
2. Kết thúc clip dẫn ngay khi câu tự tin nói xong. Clip sau lấy từ mốc muộn hơn trên bản ghi gốc, thường cách ít nhất 5 giây, và bắt đầu ngay trước pha xảy ra trái với lời vừa nói. Hai clip nguồn chỉ cách nhau vài frame thì thiếu cú nhảy thời gian của cú cắt mỉa. Giữ trọn tiếng la hoặc pha chết. MCP kiểm và chặn `insert_clip` cắt giữa từ.
3. Hai clip gameplay là đủ cho cú cắt. Ghi lý do chọn cặp cảnh vào đợt sửa. Có thể vào montage ngay sau câu dẫn (xem `patterns/beat-montage`).

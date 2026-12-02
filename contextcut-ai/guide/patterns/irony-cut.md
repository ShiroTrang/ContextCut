---
title: Cú cắt mỉa (irony cut)
summary: Giữ trọn câu tự tin rồi cắt thẳng sang cảnh chứng minh điều ngược lại.
order: 20
---
# Cú cắt mỉa

Ai đó nói “không sao đâu” hoặc “an toàn mà”, rồi lập tức la, bị hù hoặc chết.

1. Tìm cảnh trái ngược bằng `find_moments(kinds=["scream","death"])`, đọc `said` để tìm câu dẫn. Dùng `get_transcript(on="source", words=true)` theo khoảng để lấy đúng **nguyên câu**. Có thể thêm op `caption` cho câu đó.
2. Cắt thẳng ở cuối câu, sang clip bắt đầu ngay trước khoảnh khắc chính. Giữ trọn tiếng la hoặc pha chết. MCP kiểm và chặn `insert_clip` cắt giữa từ.
3. Hai clip gameplay là đủ cho cú cắt. Ghi lý do chọn cặp cảnh vào đợt sửa. Có thể vào montage ngay sau câu dẫn (xem `patterns/beat-montage`).

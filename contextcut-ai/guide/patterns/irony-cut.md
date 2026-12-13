---
title: Cú cắt mỉa (irony cut)
summary: Giữ trọn câu tự tin rồi cắt thẳng sang cảnh chứng minh điều ngược lại.
order: 20
---
# Cú cắt mỉa

Cắt từ câu “không sao đâu” hoặc “an toàn mà” sang cảnh xảy ra sau đó, khi người nói la, bị hù hoặc chết.

Khi viết dàn ý, ghi hai khoảng nguồn ngắn riêng trong `ranges` để Nhan thấy được cú nhảy thời gian. Ghi câu dẫn và hành động phản bác vào từng `note`. Kiểm mốc từng từ nếu câu kéo dài bất thường. Tránh ghép lời hai câu qua khoảng lặng. Nếu cắt thẳng vào montage, ghi rõ cảnh phản bác là shot đầu montage để khi dựng chỉ phát một lần.

1. Tìm cảnh trái ngược bằng `find_moments(kinds=["scream","death"])`, đọc `said` để tìm câu dẫn. Dùng `get_transcript(on="source", words=true)` theo khoảng để lấy đúng **nguyên câu**. Nếu thêm `caption`, sau khi chèn clip dẫn thì lấy `start_f` của từ đầu tiên bằng `get_transcript(on="timeline", words=true)` để đặt đầu phụ đề.
2. Kết thúc clip dẫn ngay khi câu tự tin nói xong. Clip sau lấy từ mốc muộn hơn trên bản ghi gốc, thường cách ít nhất 5 giây, và bắt đầu ngay trước pha xảy ra trái với lời vừa nói. Hai clip nguồn chỉ cách nhau vài frame thì thiếu cú nhảy thời gian của cú cắt mỉa. Giữ trọn pha phản bác. Nếu cảnh này mở montage hài, có thể ngắt tiếng hét ở phách sang cảnh kế theo `patterns/beat-montage`. Giữ nguyên câu dẫn.
3. Hai clip gameplay là đủ cho cú cắt. Ghi lý do chọn cặp cảnh vào đợt sửa. Có thể vào montage ngay sau câu dẫn (xem `patterns/beat-montage`).

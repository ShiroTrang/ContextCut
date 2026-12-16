---
title: Series 100 ngày
summary: Xác nhận ngày theo bản ghi, dựng DAY N, đánh dấu sự kiện và chuẩn bị chương YouTube.
order: 13
---
# Series 100 ngày

Lưu project trước. Dùng `list_recordings` để phân biệt các buổi. Ghi mốc theo frame nguồn ở fps project, không lấy số frame theo fps camera. `get_days(planned_hours=30)` báo dung lượng các file hiện có, chỗ trống ổ project và ước lượng cho 30 giờ quay thêm. Cộng riêng proxy, cache, tệp xuất và chỗ trống dự phòng. Nhan quyết định chất lượng ghi và lưu trữ. Giữ nguyên bản gốc.

## Xác nhận ngày

- Dò nhanh những đoạn có HUD bằng `get_contact_sheet`. Với F3 Minecraft, gọi `scan_day_hud(recording="4", frames=[600,900])` rồi `get_job`. Mỗi đợt tối đa 120 frame. Đặt `rect=[x,y,w,h]` theo tỉ lệ 0..1 nếu chữ ở vị trí khác. Xem lại bằng `get_source_frames`.
- Một ảnh chỉ chứng minh ngày tại thời điểm đó. Kiểm hai phía của mốc chuyển, hỏi Nhan nếu chưa rõ. Không mặc định mỗi file là ngày mới, không tự cộng một vào Day 0. Không tiết lộ toạ độ hoặc thông tin máy trên F3 trong bản chia sẻ.
- Ví dụ khi đã xác nhận, gọi `set_recording_day(recording="4", day_start=2, changes=[{"start_f":18000,"day":3}])`. Lệnh thay toàn bộ lịch của file. Đọc lại lịch cũ trước khi sửa. Dùng `day_start=null` để xoá khai báo. Kiểm `day_warning` khi đổi fps hoặc thay media.
- Xem `find_moments` kèm ngày. Lấy `get_days(outline_from="source")` trước khi dựng hoặc `outline_from="timeline"` sau cắt. Dùng bản nháp làm khung, chọn ý chính, rút gọn ngày ít chuyện. Gom khoảnh khắc từ nhiều buổi vào một chương sự kiện. Đọc `get_outline`, giữ phần Nhan đã sửa, rồi `save_outline` với rev hiện tại. Để Nhan duyệt.

## Hình và chương

Chốt track chính rồi xem `get_days`. Dùng `validate_operations` trước `apply_operations`. Ví dụ một đợt riêng trên hai track trống, khi V2 và V3 đều tồn tại.

```json
[
  {"type":"day_counter","main_track":"V1","track":"V2"},
  {"type":"callout","kind":"arrow","point":"down_left","rect":[0.54,0.35,0.19,0.23],"text":"Cối xay","start_f":300,"end_f":360,"track":"V3"}
]
```

Bộ đếm chọn góc tránh HUD theo preset. Có thể đặt `style` là `top_left`, `top_right`, `bottom_left` hoặc `bottom_right`. Với `kind="frame"`, đặt khung quanh vật thể cần nhấn. Kiểm HUD thực tế, phụ đề và góc quay bằng `render_frames`. Bỏ qua khoảng trống, chia nhỏ bằng `start_f` và `end_f` nếu có đoạn chưa xác định, đổi tốc độ hoặc vượt 200 op sau khi tách ngày. Các chỉ số op trả về tính sau khi tách. Title đã dựng là clip tĩnh. Nếu đổi lịch hoặc sửa thứ tự, hoàn tác đợt chữ khi còn phù hợp, kiểm lại và tạo lại title.

Gọi `export_chapters` để xem văn bản theo timeline. Guide có tiền tố `Chương:` ưu tiên hơn tiêu đề sự kiện đã duyệt và ngày. Kiểm cảnh thật ở từng mốc và chỉ dùng khi `ready=true`. Khi người dùng yêu cầu xuất trọn video và xác nhận trong app, xem `result.chapters` hoặc `chapter_warning` của job. Không tự đăng.

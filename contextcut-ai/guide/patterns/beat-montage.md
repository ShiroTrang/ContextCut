---
title: Montage theo phách
summary: Cắt hình theo phách và đặt tiếng hét thật của nhóm để ngắt đúng lúc chuyển cảnh hài.
order: 22
---
# Montage theo phách

Dùng cho chuỗi cảnh chết, pha hù hoặc sự kiện cùng loại, có thể nối ngay sau một cú cắt mỉa.

1. `list_assets(kind="music")` để chọn nhạc có nguồn và giấy phép. Dò bằng `detect_beats(asset=id)` cho nhạc thư viện, `source=id` cho nguồn trong bin hoặc `path=...` cho file nhạc. Có `job_id` thì đợi bằng `get_job`.
2. Ưu tiên mốc `death` và đỉnh `scream` từ `find_moments(kinds=["death","scream"])`. Dùng `get_source_frames` xem 2–3 khung quanh từng mốc, tối đa 12 ảnh/lần. Chọn `key_f` tại khung thấy rõ cảnh chết hoặc pha hù trên màn hình. Bỏ khoảnh khắc không thấy được. Montage toàn hành lang tối là hỏng.
   `save_outline` từ chối khoảng mới của đoạn `beat_montage` nếu chưa xem ít nhất một frame trong khoảng bằng `get_source_frames` trong phiên này.
3. Xem trước bằng `beat_montage(moments=[{source, key_f, src_start_f?, src_end_f?, note?}], music, at_f, unit="beat"|"downbeat"|N, lead_units, tail_units, audio="none"|"original"|"game", preview=true)`. `music` là ID thư viện hoặc bin, `at_f` là frame timeline và `N` lấy mỗi N phách. `lead_units` và `tail_units` đếm số ô phách trước và sau `key_f`.
4. Khoảnh khắc chính rơi đúng phách. Nguồn hụt thì tool dồn ô phách hoặc bỏ cảnh, kèm cảnh báo. Xem `validation`, sửa những chỗ vô tình cắt ngang lời hoặc phản ứng. Với pha hù, ghi cả phản ứng muốn giữ vào dàn ý. Nếu mép hình cắt dở lời, có thể dựng tiếng riêng theo cách dưới đây.
5. Áp dụng với `preview=false`, `base_revision` từ lần xem trước và `label` của đoạn. Báo nhãn đợt và `max_cut_error_f` đo so với phách thật (mục tiêu ≤ 1 frame). Dựng hình và nhạc bằng `beat_montage` là một bước undo. Nhập nhạc và thêm tiếng riêng, nếu có, mỗi việc có bước undo riêng.

## Ngắt tiếng hét đúng phách

Nhan chấm bản Content Warning chỉ có nhạc trong montage **4,2/5**, bản giữ tiếng hét **4,5/5**. Cả hai dùng cùng hình và nhạc. Dùng cách này cho pha hù hoặc trúng đòn có phản ứng thật.

1. **Nghe trước khi chọn.** Xem `track_map` và nghe quanh cú đánh, kể cả vài giây ngoài khung hình đã chọn. Tìm giọng Nhan ở Mic, bạn bè ở Discord hoặc Game nếu dùng voice trong game. Kiểm tra Mix nếu cần. Chọn đúng người, đúng pha. Nếu chưa nghe được, báo rõ phần cần nghe lại. Mốc `scream` và transcript chỉ giúp khoanh vùng.
2. **Đặt tiếng theo hình.** Nếu đã có montage, giữ nguyên hình và nhạc. Khi dựng mới và cần chọn tiếng riêng từng cảnh, dùng `beat_montage(audio="none")` cho hình và nhạc rồi thêm phản ứng. Tránh phát trùng tiếng đã có trong Mix. Đọc `get_timeline` để lấy `end_f` thật của từng cảnh và tìm chỗ trống trên track audio.
3. **Cắt khi tiếng hét đang lên.** Chọn `out_f` giữa tiếng hét sau khi đã nghe rõ phản ứng. Dùng `insert_clip` trên track audio với `audio_stream` của người hét. Đặt `at_f = end_f - (out_f - in_f)` để tiếng dừng đúng mép hình. Có thể dịch tiếng trong cùng pha, vẫn phải thấy nguyên nhân trước phản ứng. Nếu lấn câu dẫn hoặc cảnh trước, chọn lại khoảng tiếng. Để một nhịp nhạc thoáng giữa các tiếng hét khi hợp cảnh.
4. **Kiểm điểm cắt.** Chỉ thêm `allow_cut` cho từng `insert_clip` cần ngoại lệ, ghi cụ thể như “Ngắt tiếng Á của bạn sau cú va đập đúng phách sang cảnh kế”. `beat_montage` không nhận cờ này. Cờ hạ mọi lỗi kiểm mép của op thành cảnh báo, nên vẫn đọc từng cảnh báo và nghe cả hai đầu để tránh cụt lời thoại hay tràng cười.
5. **Nghe cả đoạn.** Chỉnh `gain_db` từng clip để tiếng hét nổi rõ, nhạc vẫn nghe được và tiếng không vỡ. Gom các clip phản ứng vào một đợt `validate_operations` rồi `apply_operations` có nhãn riêng. Kiểm lại `end_f` trên timeline và nghe qua từng lần đổi cảnh. `render_frames` chỉ kiểm được hình.

Ví dụ ở bản v2, clip tiếng bạn bè dài 70 frame từ nguồn `[66503,66573)` đặt tại frame 385, ngắt ở frame 455 đúng lúc chuyển cảnh. Lấy mốc, track và stream theo bản ghi đang dựng.

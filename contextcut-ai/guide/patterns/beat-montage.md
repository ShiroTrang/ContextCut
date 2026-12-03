---
title: Montage theo phách
summary: Xếp khoảnh khắc cùng loại theo phách nhạc, xem trước rồi áp dụng trong một bước undo.
order: 22
---
# Montage theo phách

Dùng cho chuỗi cảnh chết, pha hù hoặc sự kiện cùng loại, có thể nối ngay sau một cú cắt mỉa.

1. `list_assets(kind="music")` để chọn nhạc có nguồn và giấy phép. Dò bằng `detect_beats(asset=id)` cho nhạc thư viện, `source=id` cho nguồn trong bin hoặc `path=...` cho file nhạc. Có `job_id` thì đợi bằng `get_job`.
2. Ưu tiên mốc `death` và đỉnh `scream` từ `find_moments(kinds=["death","scream"])`. Dùng `get_source_frames` xem 2–3 khung quanh từng mốc, tối đa 12 ảnh/lần. Chọn `key_f` tại khung thấy rõ cảnh chết hoặc pha hù trên màn hình. Bỏ khoảnh khắc không thấy được. Montage toàn hành lang tối là hỏng.
   `save_outline` từ chối khoảng mới của đoạn `beat_montage` nếu chưa xem ít nhất một frame trong khoảng bằng `get_source_frames` trong phiên này.
3. Xem trước bằng `beat_montage(moments=[{source, key_f, src_start_f?, src_end_f?, note?}], music, at_f, unit="beat"|"downbeat"|N, lead_units, tail_units, audio="none"|"original"|"game", preview=true)`. `music` là ID thư viện hoặc bin, `at_f` là frame timeline và `N` lấy mỗi N phách. `lead_units` và `tail_units` đếm số ô phách trước và sau `key_f`.
4. Khoảnh khắc chính rơi đúng phách. Nguồn hụt thì tool dồn ô phách hoặc bỏ cảnh, kèm cảnh báo. Xem `validation`, sửa mép đang cắt ngang lời hay phản ứng rồi cho Nhan xem kế hoạch.
5. Áp dụng với `preview=false`, `base_revision` từ lần xem trước và `label` của đoạn. Báo nhãn đợt và `max_cut_error_f` đo so với phách thật (mục tiêu ≤ 1 frame). Ctrl+Z một lần hoàn tác cả montage. Nếu cần nhập nhạc thư viện, bước nhập có undo riêng.

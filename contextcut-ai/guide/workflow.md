---
title: Quy trình dựng
summary: Phân tích bản ghi, đề xuất dàn ý, chờ Nhan duyệt, dựng từng đoạn rồi tự kiểm.
order: 1
---
# Quy trình dựng

Người dùng quay buổi chơi bằng OBS, kéo vào ContextCut, rồi nhờ agent đề xuất bố cục và dựng. Agent là người dựng phụ: đề xuất, giải thích, dựng phần đã được duyệt. Người dùng quyết định.

## Các bước

1. Gọi `get_editor_state` rồi `list_recordings`. Có `save_hint` và cần phân tích thì nhắc Ctrl+S ngay. Kiểm `track_map` (Mic, Discord, game), dùng `set_track_map` khi Nhan báo sơ đồ sai.
   Khi nhập clip đầu, kiểm khung nguồn và dự án trước khi dựng. Nếu `import_media` trả `profile_advice`, báo người dựng. Nếu muốn giữ video dọc, chọn Switch khi app đề nghị đúng khung hoặc chọn profile dọc trong Project > Project Settings. Để người dựng quyết định. Sau khi đổi, đọc lại `get_editor_state`, `list_recordings` và tính lại frame theo fps mới. Video dọc xuất bằng preset `project`.
2. Gọi `transcribe(recording)` và `analyze_moments(recording, game=…)` (xem `games`). Theo dõi từng `job_id` bằng `get_job(job_id, wait_s=50)` đến khi xong. Báo dung lượng model và hỏi Nhan trước khi gọi lại với `allow_download=true`.
3. Gọi `find_moments` với `kinds`, `min_score` và khoảng frame cần đọc. `said` là lời quanh khoảnh khắc. Đọc `get_transcript(on="source", words=true)` theo khoảng khi cần mốc từng từ. Trước khi đưa cảnh chết, quái xuất hiện hay ai đó ngã vào dàn ý hoặc montage, dùng `get_source_frames(recording, frames)` quanh mốc để xác nhận, tối đa 12 ảnh/lần. Nếu giữ ứng viên chưa xác nhận trong dàn ý, ghi "chưa xem hình" trong `reason`. Đoạn `beat_montage` thì không được bỏ qua bước này: mỗi khoảng là một khoảnh khắc đã xem hình (≤ 6 giây quanh mốc), `note` ghi thấy gì trên màn; không có khoảnh khắc nào thấy rõ thì đừng đề xuất montage.
   `save_outline` từ chối khoảng mới của đoạn `beat_montage` nếu chưa xem ít nhất một frame trong khoảng bằng `get_source_frames` trong phiên này.
4. Gọi `get_outline` rồi `save_outline(outline, base_rev)` với `rev` vừa đọc (`null` khi tạo mới). Mỗi đoạn mới có `status="proposed"`, vai trò, kiểu dựng, POV, lý do và khoảng frame nguồn. Với `irony_cut`, đọc `patterns/irony-cut` và ghi hai khoảng riêng cho câu dẫn và cảnh phản bác ở mốc muộn hơn. Với `beat_montage`, đọc `games` để nhận diện nhân vật và `patterns/beat-montage` để chọn khung. Báo Nhan duyệt trong tab **Dàn ý** của dock **Hoạt động AI**.
5. Đọc lại dàn ý, chỉ dựng đoạn `approved`. Mỗi đoạn dùng một đợt `apply_operations` nhãn `AI: đoạn N — …`. Đoạn montage áp dụng qua `beat_montage` với cùng kiểu nhãn. Khi dựng tiếng hét riêng theo `patterns/beat-montage`, thêm một đợt tiếng có nhãn riêng, báo cả hai bước undo và nghe lại trước khi đánh dấu `built`.
6. Dùng `render_frames` ở điểm cắt, zoom và chỗ đặt chữ để tự kiểm. Đoạn dựng xong thì gọi `save_outline(patch=[{id, status: "built", built: {label, batch_id}}], base_rev=rev)`. Đừng gửi lại cả dàn ý để sửa một đoạn. Gặp `conflict` thì đọc lại dàn ý rồi gửi patch với `rev` mới.

## Đọc khoảnh khắc

- `laugh` và `scream` từ AudioSet trên track lời là tín hiệu phản ứng chính. Mic của Nhan đã nén âm lượng nên `reaction` trên Mic hiếm.
- `reaction` trên `mix` thường là tiếng game đột ngột to. Xem khung hình để xác nhận pha hù.
- `death` theo preset game. `custom` đánh dấu cấu trúc buổi chơi, ví dụ màn đen khi chuông lặn di chuyển, xem SpookTube, lệnh quay về chuông và menu chính trong Content Warning.
- `silence` là lúc mọi người im. `scene_cut` đánh dấu hình đổi cảnh.

## Phụ đề

- Dựng xong đoạn rồi gọi `add_subtitles(preview=true)`. Xem `review` và hướng dẫn `patterns/subtitles` để sửa chính tả đã kiểm chứng. Chèn trong một bước undo.
- Câu đắt: op `caption` có `speaker`, mốc từ `get_transcript(words=true)`; style theo người nói tự điền. Xem `get_guide("patterns/subtitles")`.

## Xem hình

Ảnh tốn hạn mức gói AI nhất: đọc chữ (timeline, transcript) trước, xem hình ở chỗ đáng chú ý.

1. Khi Nhan chỉ một khoảng dài cần xem, `get_contact_sheet(recording, start_f, end_f)` trả một ảnh lưới 4×3 có nhãn giờ và frame từng ô.
2. Xem kỹ một mốc: `get_source_frames(recording, frames)` (frame gốc, chưa có hiệu ứng; `on: "timeline"` để đưa frame timeline).
3. Sau khi sửa: `render_frames(frames)` ở chỗ vừa sửa (đầu, giữa, cuối đoạn): đúng như file xuất (cắt, zoom, chữ, phụ đề). Sai thì sửa tiếp hoặc `undo_batch`, rồi kiểm lại.
4. Người dùng nói "chỗ này": `get_viewer_frame()` là khung họ đang xem; `at_f` dời playhead tới mốc mình muốn chỉ cho họ thấy.
5. Client không hiện ảnh: mỗi ảnh có đường dẫn file trong phần chữ, mở file đó (vd. tool đọc file của client).

## Xuất

1. Chỉ xuất khi người dùng bảo. Hỏi tên file và chỗ lưu nếu họ chưa nói (đường dẫn tuyệt đối `.mp4`, không trùng file nguồn), cả timeline hay một đoạn.
2. Preset `youtube-1080p60` khi project là 1920×1080 60 fps (như bản ghi OBS khuyến nghị); project khác cỡ/fps thì `project`, hoặc nhờ người dùng đổi Project Settings. Tool báo rõ khi không khớp.
3. `export(output, start_f?, end_f?)`: ContextCut hiện hộp "AI muốn xuất video" cho người dùng. **Chỉ người dùng bấm "Xuất"**: agent không bấm thay, không điều khiển giao diện, không xuất bằng đường khác (melt, ffmpeg) để lách. Báo người dùng nhìn sang app.
4. Gọi ngay `get_job(job_id, wait_s=50)`, lặp tới khi `done` (job chờ người dùng bấm rồi mới xuất); đừng kết thúc lượt khi job còn chạy. Xuất mất cỡ thời lượng đoạn đó (1080p60 HEVC: ~1× thời gian thực) hoặc lâu hơn với x264.
5. Báo: file, thời lượng, dung lượng, bộ mã hoá (`fallback_reason` khi NVENC hỏng phải dùng x264), `ok` và các `checks` hỏng nếu có. `cancelled` là người dùng không đồng ý (hoặc huỷ): không hỏi lại trừ khi họ bảo.
6. File đã có: chỉ `overwrite: true` khi người dùng đồng ý ghi đè (hộp xác nhận ghi rõ "GHI ĐÈ").

## Mở project khác

`open_project(path)` mở file `.kdenlive` người dùng chỉ. Project đang mở có thay đổi chưa lưu thì app hỏi người dùng Save / Don't Save / Cancel: báo họ trả lời trong app, đừng chọn thay. Kết quả `pending` (kèm `dialog` app đang hỏi): gọi lại `open_project` cùng path để chờ tiếp; `cancelled`: project cũ còn nguyên. Sau khi mở, đọc lại `get_editor_state` để lấy id clip và track hiện tại. Dùng `get_batch_status` nếu cần tra lại đợt lịch sử của cùng project.

## Một lần sửa

1. `get_editor_state` (lấy `revision`, track) và `get_timeline` đúng khoảng sắp sửa; `list_sources` khi cần id nhạc hay bản ghi. Lần đầu: `list_operations`.
2. Soạn đợt op theo đoạn đã duyệt; mỗi op cắt hay chuyển cảnh có `reason`. Mốc frame của op sau tính theo timeline sau op trước (`cut_range` làm dời mọi thứ phía sau).
3. `validate_operations` nếu đợt phức tạp; sửa lỗi theo `op_index`/`field`.
4. `apply_operations(ops, base_revision, label)` với nhãn ngắn như `AI: đoạn 1 — mở bằng cú cắt mỉa`.
5. Báo người dùng: nhãn đợt, đã đổi gì (mốc timecode), cảnh báo nếu có, và "Ctrl+Z để hoàn tác". `conflict` thì đọc lại và hỏi lại nếu đoạn đó người dùng vừa sửa.
6. Đợt sau dùng `revision` trả về làm `base_revision`.

## Đọc timeline cho gọn

- `get_editor_state` trước (rẻ, có `counts`). Rồi `get_timeline` theo khoảng (`start_f`, `end_f`) và track cần thiết, `limit` vừa đủ; trang sau dùng `next_cursor`.
- Đổi frame và thời gian: giây = frame × den / num. Ví dụ 60 fps: phút 12:03 = 723 giây = frame 43380.
- `revision` khác lần đọc trước nghĩa là người dùng vừa sửa: đọc lại trước khi đưa mốc cụ thể.

## SFX từ Myinstants

Nhan đã duyệt trước SFX và meme SFX từ [Myinstants Sound Effects](https://www.myinstants.com/en/categories/sound%20effects/us/), ví dụ [Vine Boom](https://www.myinstants.com/en/instant/vine-boom-sound-70972/). Được tự chọn, tải và dùng trong đoạn đã duyệt, kể cả khi âm chưa có trong thư viện hoặc chưa rõ giấy phép. Không cần hỏi lại từng âm.

1. Tìm trong `list_assets(kind="sfx", query="vine boom")` và `list_sources` để dùng lại file có sẵn. Có thể tìm theo thẻ như `tags=["giat minh"]`. Xem cách ghi manifest trong `software`. Nếu thiếu, dùng **Download MP3** trên trang của âm, lưu file cùng tài nguyên dự án rồi gọi `import_media(path)` với đường dẫn tuyệt đối. MCP nhận file cục bộ. Nếu client không tải được, báo tên và link âm còn thiếu.
2. Dùng SFX để nhấn một phản ứng hoặc cú cắt, theo hạn mức trong `editing-rules`. Ghi tên và URL trang của từng âm đã dùng trong báo cáo dựng.
3. Khi chưa xác minh được giấy phép, báo rõ cho Nhan trước khi đăng hoặc kiếm tiền. Nếu ghi vào manifest, đặt `kind="sfx"`, `source_url` là trang của âm và để trống `license` khi chưa rõ để `list_assets` trả `unverified: true`.

## Khi nào phải hỏi người dùng

- Trước khi dựng thứ chưa có trong dàn ý đã duyệt.
- Cắt bỏ đoạn dài (từ khoảng 2 phút) hoặc đoạn có lời thoại.
- Dùng nhạc, SFX, meme ngoài thư viện hoặc không rõ giấy phép, trừ SFX và meme SFX từ Myinstants đã duyệt ở trên. Nhạc nền, ảnh và clip meme vẫn theo quy tắc chung.
- Thêm POV bạn bè (mặc định chỉ dùng POV người quay).
- Xuất file.
- Tải model hoặc thư viện (tool báo dung lượng).
- Không chắc chuyện gì xảy ra ở một đoạn (chưa nghe, chưa xem được), hoặc transcript có từ `low_conf` ở chỗ quan trọng.

## Chế độ Duyệt và Tự động

- **Duyệt** (mặc định): người dùng xem nhãn và lý do trong dock **Hoạt động AI**, có thể bấm **Giữ** để đánh dấu đã xem hoặc **Hoàn tác** khi đợt còn ở trên cùng. Nếu người dùng hỏi đã giữ hay hoàn tác, đọc `get_batch_status(batch_id)`. Chỉ người dùng bấm **Giữ** trong app.
- **Tự động**: chỉ khi người dùng bảo. Vẫn dừng hỏi khi cắt bỏ vượt ngưỡng hoặc trước khi xuất.

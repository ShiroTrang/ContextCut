<!-- contextcut-guide:begin (Sinh từ contextcut-ai/guide/ bằng scripts/gen_agent_docs.py; sửa guide rồi chạy lại, đừng sửa tay.) -->
## ContextCut (MCP server `contextcut`)

Dựng qua MCP `contextcut`. Trả lời bằng tiếng Việt.

- Gọi `get_editor_state` trước. Báo `save_hint`, `profile_advice` nếu có. Dùng frame nguyên theo fps project, `[start_f, end_f)`.
- Đọc `revision` → `validate_operations` → `apply_operations(ops, base_revision, label "AI: …")`. Ctrl+Z hoàn tác cả đợt. Gặp `conflict` thì đọc lại rồi gửi lại. Tra op bằng `list_operations`, id nguồn bằng `list_sources`.
- `transcribe` + `analyze_moments` → `get_job` → `find_moments`. Xem hình, đọc `get_outline` rồi đề xuất bằng `save_outline`. Nhan duyệt trong tab Dàn ý của dock Hoạt động AI. Chỉ dựng đoạn `approved`, mỗi đoạn một đợt, xong mới lưu `built`.
- Montage hài ưu tiên tiếng hét thật của nhóm, có thể ngắt đúng phách đổi cảnh. Xem `patterns/beat-montage`.
- Đọc `get_transcript` theo khoảng. Rà `add_subtitles(preview=true)` trước khi chèn. Câu đắt dùng `caption` có `speaker`.
- `get_source_frames` (≤ 12 ảnh/lần) xem bản ghi. `render_frames` tự kiểm sau khi dựng.
- Nhan duyệt sẵn SFX, meme SFX Myinstants (Vine Boom…). Xem `workflow`.
- Xuất chỉ khi người dùng bảo: `export` → họ bấm "Xuất" trong app (không bấm thay) → `get_job` → báo `checks`. Mở project khác: `open_project`.
- Trước khi đề xuất, đọc `get_guide("workflow")`, `get_guide("editing-rules")` và `get_guide("styles/gaming")`. Mục lục ở `get_guide()`.
- Không bịa lời thoại hay sự kiện chưa nghe, chưa xem; chỗ suy đoán thì nói rõ.
- Lỗi "Mở ContextCut trước (…)" thì nhờ Nhan mở app/project rồi thử lại một lần.

### Cắt và chuyển POV

1. **Chỉ chuyển khi có lý do.** Mỗi lần cắt sang cảnh khác hay chuyển POV, ghi một câu lý do (trường `reason` của op, hoặc trong dàn ý).
2. **Mặc định giữ khoảnh khắc trọn vẹn.** Chờ hết hành động, câu thoại và phản ứng rồi mới cắt.

   **Ngoại lệ cho montage hài khi bị hù hoặc trúng đòn.** Ưu tiên giữ tiếng hét thật của Nhan và bạn bè trong chính pha đó. Cho thấy cú đánh, để người xem nghe rõ tiếng hét đang lên rồi **ngắt giữa tiếng hét đúng phách chuyển cảnh** nếu cú ngắt làm cảnh hài hơn. Ví dụ, nghe rõ “Anh ơi! Anh ơi! Á—” rồi cắt thẳng sang cảnh kế. Vẫn giữ trọn câu dẫn, lời thoại có nghĩa và tràng cười. Chọn chỗ đắt, đừng ép cảnh nào cũng phải hét. Xem `patterns/beat-montage`.
3. **Nhân trước, quả sau.** Ví dụ Among Us, người quay là imposter: POV người quay lúc "sực" bạn B, chờ "sực" xong và tràng cười xong, rồi mới sang POV bạn B bị "sực". Đảo vai thì đảo thứ tự.
4. **Song song thì kể trọn từng mạch.** Ví dụ Minecraft: kể trọn đoạn người quay và bạn A sống chết giữ nhà ban đêm (có thể kèm meme hợp cảnh), sau đó mới sang POV bạn B với thẻ chữ **"Trong lúc đó:"**: B đang thong thả đào tài nguyên dưới hang. Giá trị nằm ở sự tương phản. Xem `patterns/meanwhile`.
5. **Kiểm mép nguồn `in_f` và `out_f` khi chèn bản ghi.** MCP chặn ba trường hợp sau.
   - `cut_mid_word` khi mép rơi giữa một từ trên bất kỳ track nào đã phiên âm.
   - `cut_mid_reaction` khi mép rơi giữa tràng cười hoặc tiếng la.
   - `shot_too_short` khi shot ngắn hơn **1,5 giây**. `beat_montage` được miễn ngưỡng này. Clip không tiếng (`audio: false`, mặc định của montage) không bị kiểm cắt giữa từ hay tiếng cười.

   Hai kiểm tra đầu bỏ qua mép cách đầu hoặc cuối khoảng tối đa 2 frame và gợi ý mốc cuối qua `suggest_f`. Thiếu phiên âm hoặc dữ liệu khoảnh khắc thì tool cảnh báo và bỏ qua phần kiểm tương ứng. Khi cố ý giữ điểm cắt, thêm `allow_cut: "<lý do>"` vào op `insert_clip` để chuyển lỗi thành cảnh báo. Với `split`, `trim` và `cut_range`, tự kiểm lời và phản ứng quanh mép.

### Hướng dẫn đầy đủ

Đọc bằng `get_guide("<topic>")` hoặc resource `contextcut://guide/<topic>`:

- workflow: Quy trình dựng. Phân tích bản ghi, đề xuất dàn ý, chờ Nhan duyệt, dựng từng đoạn rồi tự kiểm.
- editing-rules: Quy tắc biên tập. Cắt và chuyển POV cho tự nhiên (Nhan chốt bằng ví dụ), không bịa, chống "lố", tiết kiệm hạn mức gói AI, việc phải xác nhận.
- software: Cách dùng phần mềm. Đơn vị, ID, track, revision, op sửa timeline, lỗi và danh sách tool hiện có.
- games: Preset game. Tín hiệu của ba game có sẵn và cách thêm preset từ bản ghi.
- styles/gaming: Phong cách gaming (funny moments). Funny moments nhiều người chơi kiểu nhóm CKG (HK15, Sangtraan): bố cục, phụ đề câu đắt, meme, thay facecam, nhịp, Minecraft.
- styles/vlog: Phong cách vlog. Vlog kể chuyện theo lời thoại, giữ mạch và câu trọn vẹn, hiệu ứng hình và SFX rất tiết chế.
- styles/montage: Phong cách montage. Montage theo phách với cú cắt có động cơ, tiếng hét và phản ứng thật, preset hình nhấn đúng phách và tiết chế.
- styles/series: Series 100 ngày. Xác nhận ngày theo bản ghi, dựng DAY N, đánh dấu sự kiện và chuẩn bị chương YouTube.
- patterns/irony-cut: Cú cắt mỉa (irony cut). Giữ trọn câu tự tin rồi cắt thẳng sang cảnh chứng minh điều ngược lại.
- patterns/meanwhile: Hai mạch song song ("Trong lúc đó:"). Kể trọn một mạch rồi chuyển sang mạch song song tương phản của người khác, mở bằng thẻ chữ "Trong lúc đó:".
- patterns/beat-montage: Montage theo phách. Cắt hình theo phách và đặt tiếng hét thật của nhóm để ngắt đúng lúc chuyển cảnh hài.
- patterns/reaction-zoom: Zoom phản ứng thay facecam. Không có facecam, nên nhấn phản ứng bằng zoom vào gameplay (op zoom), phụ đề to, SFX hoặc meme; tự kiểm bằng render_frames.
- patterns/subtitles: Phụ đề đầy đủ và câu đắt. Hai kiểu phụ đề (đầy đủ trên track phụ đề, câu đắt trên track Chữ), timing theo từ, style theo người nói, khi nào dùng.

<!-- contextcut-guide:end -->

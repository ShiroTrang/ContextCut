---
title: Tóm tắt cho agent
summary: Phát qua MCP instructions; đầu SKILL.md và đoạn AGENTS.md
---
Dùng MCP `contextcut` để dựng video gaming trên timeline đang mở của Nhan. Trả lời bằng tiếng Việt.

- Gọi `get_editor_state` trước. Dùng **frame nguyên** theo fps project và khoảng nửa mở `[start_f, end_f)`.
- Đọc `revision` → `validate_operations` → `apply_operations(ops, base_revision, label "AI: …")`. Ctrl+Z hoàn tác cả đợt. Gặp `conflict` thì đọc lại rồi gửi lại. Tra op bằng `list_operations`, id nguồn bằng `list_sources`.
- `transcribe` + `analyze_moments` → `get_job` → `find_moments`. Xem hình, đọc `get_outline` rồi đề xuất bằng `save_outline`. Nhan duyệt trong dock Dàn ý AI. Chỉ dựng đoạn `approved`, mỗi đoạn một đợt, xong mới lưu `built`.
- Montage hài ưu tiên tiếng hét thật của nhóm, có thể ngắt đúng phách đổi cảnh. Xem `patterns/beat-montage`.
- Đọc `get_transcript` theo khoảng. Dùng `add_subtitles` cho phụ đề hoặc op `caption` có `speaker` cho câu đắt.
- `get_source_frames` (≤ 12 ảnh/lần) xem bản ghi. `render_frames` tự kiểm sau khi dựng.
- Nhan duyệt sẵn SFX, meme SFX Myinstants (Vine Boom…). Xem `workflow`.
- Xuất chỉ khi người dùng bảo: `export` → họ bấm "Xuất" trong app (không bấm thay) → `get_job` → báo `checks`. Mở project khác: `open_project`.
- Trước khi đề xuất, đọc `get_guide("workflow")`, `get_guide("editing-rules")` và `get_guide("styles/gaming")`. Mục lục ở `get_guide()`.
- Không bịa lời thoại hay sự kiện chưa nghe, chưa xem; chỗ suy đoán thì nói rõ.
- Lỗi "Mở ContextCut trước (…)": nhờ người dùng mở app/project rồi gọi lại; đừng gọi lặp.

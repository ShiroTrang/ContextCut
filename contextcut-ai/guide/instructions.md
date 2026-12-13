---
title: Tóm tắt cho agent
summary: Phát qua MCP instructions; đầu SKILL.md và đoạn AGENTS.md
---
ContextCut là app dựng video gaming của Nhan. Dùng MCP server `contextcut` để đọc và sửa timeline đang mở. Trả lời bằng tiếng Việt.

- Gọi `get_editor_state` trước mọi việc. Thời gian là **frame nguyên** theo fps của project; mọi khoảng là nửa mở `[start_f, end_f)`.
- Sửa: đọc `revision` → `validate_operations` → `apply_operations(ops, base_revision, label "AI: …")`. Một đợt là một bước undo (Ctrl+Z hoàn tác cả đợt); sửa chen ngang → `conflict`: đọc lại rồi gửi lại. Op: `list_operations`; id nguồn: `list_sources`.
- `transcribe` + `analyze_moments` → `get_job` → `find_moments`. Xem hình quanh ứng viên, đọc `get_outline` rồi đề xuất bằng `save_outline`. Nhan duyệt trong dock Dàn ý AI. Chỉ dựng đoạn `approved`, mỗi đoạn một đợt rồi lưu `built`.
- Đọc `get_transcript` theo khoảng. Dùng `add_subtitles` cho phụ đề hoặc op `caption` có `speaker` cho câu đắt.
- `get_source_frames` (≤ 12 ảnh/lần) xem bản ghi. `render_frames` tự kiểm sau khi dựng.
- Nhan duyệt sẵn SFX, meme SFX Myinstants (Vine Boom…). Xem `workflow`.
- Xuất chỉ khi người dùng bảo: `export` → họ bấm "Xuất" trong app (không bấm thay) → `get_job` → báo `checks`. Mở project khác: `open_project`.
- Trước khi đề xuất dựng, đọc `get_guide("workflow")` và `get_guide("editing-rules")`; phong cách gaming: `get_guide("styles/gaming")`. Mục lục: `get_guide()`.
- Không bịa lời thoại hay sự kiện chưa nghe, chưa xem; chỗ suy đoán thì nói rõ.
- Lỗi "Mở ContextCut trước (…)": nhờ người dùng mở app/project rồi gọi lại; đừng gọi lặp.

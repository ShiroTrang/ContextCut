# Bàn giao P3d — Dàn ý (`outline.json`, dock "Dàn ý AI")

02/12/2026 · kế hoạch: `docs/plans/P3.md` (P3d = Task 12–13) · giao thức: `docs/protocol.md` §8.14 · session P3 (Claude Opus 5.5 điều phối, worker GPT-6.2 Sol qua Codex CLI). **Code xong, kiểm trong app bằng UI Automation; Nhan chưa bấm tay.**

## Đã xong

| Việc | Ở đâu |
| --- | --- |
| `outline.json` trong `<project>.contextcut/`: `load`/`validate`/`save` (khoá `outline.lock`, so `rev`, ghi nguyên tử), `merge_ai_save` (giữ ghi chú + quyết định của Nhan; AI đổi nội dung đoạn đã duyệt → về Đề xuất) | `contextcut-ai/src/contextcut_ai/outline.py` |
| Tool `get_outline` (kèm `tc` mm:ss mỗi khoảng, đếm theo trạng thái), `save_outline(outline, base_rev)` (`conflict` khi Nhan vừa sửa) | `mcp_server.py` |
| Dock "Dàn ý AI" (`contextcut_outline`): theo project đang mở, `QFileSystemWatcher`, bảng 9 cột tiếng Việt, tô màu theo trạng thái, Duyệt / Bỏ / Duyệt tất cả đề xuất / Xem (mở bản ghi trong Clip Monitor ở đầu khoảng, kiểm clip có và đã nạp), sửa ô Ghi chú; ghi lại cùng luật khoá + `rev` | `src/contextcut/app/outlinedock.{h,cpp}`, tạo trong `AiBridgeServer::start` (không sửa mã gốc Kdenlive) |

Test: `uv run --directory contextcut-ai --no-sync pytest tests/test_outline.py tests/test_mcp_server.py` → 67 xanh (cả bộ không-live 222 xanh lúc commit).

## Bằng chứng (fixture `p1-gate`, build Release)

| Kiểm | Kết quả |
| --- | --- |
| AI ghi dàn ý 3 đoạn (`outline.save`, như `save_outline`) | dock hiện ngay: tiêu đề, `rev 1`, "AI sửa lúc …" |
| Bấm "Duyệt tất cả đề xuất" (UIA `InvokePattern`) | file `rev 2`, 3 đoạn `approved`, `updated_by: app` |
| AI ghi với `rev` cũ | `OutlineConflict` (rev hiện tại 2), file không đổi |
| AI ghi `rev` đúng: đoạn 3 `built` | `rev 3`; dock tự nạp lại, hàng 3 màu "Đã dựng" |
| Chọn hàng (UIA `SelectionItemPattern`) + "Xem" | bản ghi không có trong bin → dòng báo "Không tìm thấy bản ghi 8 trong bin."; bản ghi có (`blue.mpg`, id 4) → Clip Monitor mở clip đó |

## Lệch kế hoạch

1. Thêm khoá ghi `outline.lock` dùng chung app ↔ Python (worker đề xuất): so `rev` + ghi trong cùng một lần giữ khoá, không còn khe giữa hai bên.
2. AI đổi khoảng/kiểu/vai trò/POV/nhạc của đoạn đã duyệt → đoạn về `proposed` (review của điều phối: Nhan duyệt nội dung cụ thể, không duyệt id).
3. Dock tạo trước `MainWindow::init()` (qua `AiBridgeServer::start`) để menu View và khôi phục bố cục thấy nó; lần đầu hiện nổi.

## Bẫy mới

- Hộp "Manage Cache Data" của Kdenlive tự bật lúc mở app khi cache vượt `maxcachesize` (modal) — `CLAUDE.md`.
- Script thử dàn ý: copy nông dict rồi sửa `segments` là sửa luôn bản "hiện tại" → so nội dung không thấy khác. Dùng `copy.deepcopy`.

## Việc dở

- Nhan tự bấm thử dock một lần (Duyệt, Bỏ, sửa Ghi chú, Xem) — sẽ gộp vào cổng P3.
- Chưa có tab trong dock "Hoạt động AI" (P5 gộp vào).

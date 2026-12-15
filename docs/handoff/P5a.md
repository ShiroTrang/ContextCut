# P5a — Hoạt động AI · 15/12/2026

Xem [kế hoạch P5](../plans/P5.md), [giao thức §8.15](../protocol.md) và [bàn giao P4c](P4c.md). Cổng cả P5 còn chờ thử bản ZIP trên máy khác.

## Dùng trong app

Mở **View → Hoạt động AI**. Giữ định danh `contextcut_outline` để dùng lại vị trí dock đã lưu. Tab **Dàn ý** dùng lại chức năng duyệt của P3d. Tab **Lịch sử** hiện tối đa 100 đợt gần nhất, trạng thái kết nối, nhãn, thời điểm, lý do chung và lý do từng thao tác. Khi đang xem đợt mới nhất, danh sách tự theo đợt vừa đến. Khi chọn đợt cũ, bấm **Mới nhất** để quay lại.

- **Tới mốc** nhảy đến frame của đợt khi sequence đang mở trùng UUID, mốc còn trong timeline và đợt đang chờ duyệt hoặc đã giữ. Không tự đổi sequence. Mốc ghi tại thời điểm sửa có thể lệch nội dung nếu sau đó cắt thêm.
- **Giữ** ghi nhận quyết định của người dựng, không tạo bước undo hay lưu project. Agent chỉ tra `get_batch_status(batch_id)`. Không có API để agent bấm Giữ.
- **Hoàn tác** chỉ tác động đến lệnh trên cùng nếu đúng ID. Ctrl+Z và Làm lại cùng cập nhật lịch sử. Tạo nhánh sửa mới sau undo chuyển đợt mất khỏi nhánh redo sang `discarded`.

## Lưu trữ và giới hạn

`src/contextcut/ops/activitylog.cpp` gắn ID vào lệnh undo, nhận thay đổi từ stack. `batchapplier.cpp` tóm tắt `apply_operations`, `add_markers`, `import_media`. Dock trong `src/contextcut/app/activitydock.cpp` làm mới mỗi 750 ms khi hiển thị, phân biệt số client đã xác thực với trạng thái sẵn sàng kết nối.

`<tên dự án>.contextcut/ai_log.jsonl` ghi đợt và các thay đổi trạng thái. Có thể chứa tên tệp, ghi chú và lý do của agent. Không đưa thư mục này vào ZIP phân phối. Dự án chưa đặt tên dùng bộ nhớ đến lần lưu đầu. Lưu thành từ dự án đã có tên dùng lịch sử của đường dẫn mới. Bỏ qua dòng hỏng, lỗi ghi log không chặn dựng. Khi mở lại, chỉ xem đợt cũ. Nhật ký phản ánh thao tác, kể cả thay đổi có thể chưa lưu vào .kdenlive. Không dựng lại undo stack từ JSONL.

## Kiểm tra trên Windows

Chạy từ repo với MSYS2 riêng của ContextCut. Chỉ chạy nhóm live khi app đang mở riêng fixture P1 đã chuẩn bị theo `contextcut-ai/tests/test_live_ops.py`. Bộ này sửa timeline thật.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -SkipDeps
Set-Location contextcut-ai
$env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe -B scripts/gen_agent_docs.py --check
.\.venv\Scripts\python.exe -B -m pytest -m "not live" tests
.\.venv\Scripts\python.exe -B -m pytest tests/test_live_ops.py -m live
```

Đã build stage, hướng dẫn sinh khớp, 446 bài ngoài app và 37 bài live thao tác qua. Fixture riêng `D:\ContextCut\gate\P5a\fixture\p1-gate.kdenlive` 720p25. Thử trực tiếp hai thẻ chữ có lý do riêng. Tới mốc đúng frame 146. Giữ rồi hoàn tác đưa thời lượng từ 246 về 141 frame. Làm lại trả về 246 và trạng thái đã giữ. Ctrl+Z rồi đóng mở lại thấy `historical=true` và hai nút sửa bị khóa. Không dùng các project P3/P4 để thử.

## Tiếp theo

P5b làm bố cục Dễ/Pro, logo và nhận diện. Kiểm dock khi ghim, khôi phục bố cục cũ, DPI cao, màn hình nhỏ và thao tác tay chen vào giữa hai đợt. Nên kiểm thêm Lưu thành, đổi qua lại hai dự án và lịch sử lớn. P5c thiết lập lần đầu và P5d ZIP theo kế hoạch. Cổng timing P2a vẫn chờ mốc tay.

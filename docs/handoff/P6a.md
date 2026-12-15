# P6a · Tìm và kiểm tra thư viện meme/SFX

Ngày 16/12/2026. [Kế hoạch P6](../plans/P6.md). GitHub `origin/main` đã nhận P5a–e tới `efa60aae24`. Kết quả kiểm trên máy Minh và các mục còn chờ xác nhận nằm tại [P5e](P5e.md).

## Đã làm

- Phiên con GPT-6.2 Sol khảo sát và lập kế hoạch. Claude Opus 5.5 qua Claude Code triển khai tìm kiếm. Phiên chính tích hợp, bổ sung cảnh báo theo trường, hướng dẫn, kiểm thử và kiểm tra danh sách bộ lọc trong bản Windows.
- Giữ manifest P3, thứ tự, tag hiển thị và các trường trả về cũ. `list_assets(kind="sfx", query="vine", tags=["giat minh"])` tìm từng phần trong tên, ID, thẻ, người thể hiện hoặc ghi chú. Phải khớp đủ các thẻ nguyên vẹn. Bỏ qua dấu tiếng Việt, hoa thường và khoảng trắng thừa. Xem [ví dụ manifest](../../contextcut-ai/guide/software.md#thư-viện-nhạc-sfx-và-meme).
- `list_assets(issues_only=true)` trả mục thiếu file hoặc thiếu thông tin rõ ràng về nguồn và giấy phép. `unverified_fields` chỉ có ở chế độ này. Đối chiếu bin sau khi lọc, bỏ qua cầu nối nếu rỗng. Không đọc nội dung media, tải mạng hoặc tạo job phân tích.
- `unverified` dựa vào khai báo trong manifest. Vẫn cần kiểm chứng quyền sử dụng. SFX Myinstants được Nhan duyệt theo [workflow](../../contextcut-ai/guide/workflow.md#sfx-từ-myinstants). Ví dụ Vine Boom dùng file thử rỗng, không đóng gói âm thanh hay sửa kho thật.

## Kiểm tra và bước tiếp

Từ `contextcut-ai` dùng Python của `.venv` chạy `scripts/gen_agent_docs.py` rồi `scripts/gen_agent_docs.py --check`. Kiểm thư viện, guide, MCP và montage bằng lệnh sau.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -m "not live" tests/test_asset_search.py tests/test_assets.py tests/test_mcp_server.py tests/test_guide.py tests/test_agent_docs.py tests/test_montage.py -q
```

Cả 142 bài trong sáu tệp trên đều qua. Kiểm MCP bằng cầu nối giả. Chưa chạy toàn bộ bộ thử hoặc kiểm app thật ở P6a.

Trong bản RC2 giải nén, `melt.exe -query filters` liệt kê `freeze`, `frei0r.tint0r`, `brightness`, `frei0r.glitch0r` và `qtblend`. Log cục bộ tại `gate/P6a/rc2-filters.log`. RC2 vẫn là bản P5e. Chưa kiểm hình sau khi áp hiệu ứng. P6b bắt đầu bằng fixture riêng cho freeze màu, đối chiếu frame producer, âm thanh qua hai biên, Undo và lưu/mở lại. Giao diện mới nếu có cần Opus và bản Figma được Nhan duyệt trước. P6c còn hai phong cách dựng cùng phép so A/B. Giữ nguyên checkpoint P3 và P4.

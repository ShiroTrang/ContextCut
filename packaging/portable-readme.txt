ContextCut • Bản thử cho Windows 10 (1903 trở lên) và Windows 11, 64 bit

1. Giải nén toàn bộ vào một thư mục ngắn, có quyền ghi. Đừng chạy từ cửa sổ xem ZIP. Giữ nguyên các thư mục con.
2. Mở bin\contextcut.exe. Chọn Dễ hoặc Pro và khung hình dự án mới. Bấm Tiếp tục để uv chuẩn bị Python 3.11 cùng dịch vụ AI. Lần đầu cần Internet và vài GB trống. Có thể thoát phần thiết lập và dựng thủ công.
3. Xem kết quả kiểm tra máy. Nếu không có CUDA thì nhận dạng trên CPU int8. Nếu NVENC không hoạt động thì dùng x264.
4. Bật từng trợ lý muốn dùng để xem trước cấu hình MCP. Chỉ bấm Kết nối sau khi đã xem đường dẫn và lệnh. Bỏ qua nếu chưa cần. Mở lại trợ lý sau khi kết nối.
5. Lưu dự án, nhập clip có lời thoại, mở trợ lý đã kết nối và yêu cầu tạo phụ đề tiếng Việt. Khi chưa có mô hình, chỉ đồng ý tải nếu muốn dùng. Mô hình large-v3 cần khoảng 3,1 GB. Các gói nhận dạng khác và tính năng phân tích nâng cao có thể cần cài thêm. Kiểm tra lời và mốc, giữ hoặc hoàn tác trong Hoạt động AI. Trong ContextCut, mở Phụ đề tự động để chọn mô hình phù hợp với cấu hình máy.

Chạy lại thiết lập bằng cách mở PowerShell trong thư mục đã giải nén và gõ
.\bin\contextcut.exe --setup

Nếu chuyển thư mục, giải nén lại bản sạch rồi thiết lập lại kết nối. Không di chuyển thư mục .venv giữa các máy.
Ứng dụng dùng cấu hình, cache và dữ liệu AI trong hồ sơ Windows. Đừng đóng gói lại thư mục đã chạy để gửi người khác.

ContextCut dựa trên Kdenlive, phát hành theo GPL. Xem licenses\PACKAGES.txt và các giấy phép kèm theo. Bản thử nội bộ chưa được kiểm chứng trên máy thứ hai.

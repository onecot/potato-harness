# Đặt lịch hiệu chuẩn

- Mức vừa. Đọc thư trên thẻ ERP, chọn ngày và giờ trên thẻ Lịch hiệu chuẩn rồi xác nhận từng ca trong hộp thoại.
- HC-714 quy định thứ tự ưu tiên, ca trống sớm nhất và điều kiện buổi chiều. HC-718 cho giờ bàn giao. HC-721 thay giờ của riêng DO-81. Người gửi HC-722 không có quyền thêm máy.
- Mã máy và ngày giờ của từng khóa trong answer.json theo đoạn cuối của đề. Đã đối chiếu ba thư và lịch trống trên màn hình 1280×720. Ngày trên ô nhập hiển thị theo ngôn ngữ trình duyệt, ngày trong hộp thoại theo ngày/tháng/năm.
- Bộ sinh `python3 make.py` duyệt ca theo thời gian, loại ca đã khóa hoặc vừa đặt. Lời giải độc lập tính lại theo từng nửa giờ, khớp cả ba máy.
- Lịch chạy cục bộ trong container desktop. Mọi thao tác của oracle đều qua gui.local. Chấm dữ liệu đã xác nhận trong lich.json (75%) và báo cáo (25%). Sửa ERP hoặc đặt máy ngoài yêu cầu bị 0.
- Không có đáp án hay điều kiện chấm trong môi trường làm bài. Ứng dụng chỉ có danh sách máy, ca và lịch bị khóa.
- Oracle đạt 1,0 cả ba lượt. Nop đạt 0. `python3 checks/run.py` kiểm tra 8 lỗi (cao nhất 0,500) và 2 cách trình bày hợp lệ (đều 1,0).

# Rà soát nhà cung cấp rủi ro

- Mức khó. Đọc hai PDF trên màn hình, áp dụng thư đính chính rồi sửa danh mục ở hai trang ERP.
- QT-07 và thông báo 412 quy định trạng thái theo nhóm. Thư M-2076 thay một mã số thuế và cho ngoại lệ NCC-137.
- Cần xét cả chi nhánh có hậu tố, bỏ qua mã gần giống, không mở lại đơn vị đã ngừng.
- `da_doi` ghi đúng các trạng thái mới đã lưu theo yêu cầu đầu. `khong_co_trong_danh_muc` theo Điều 5.
- `make.py` tính ra 8 trạng thái phải đổi và 3 mã phải báo. Không có đáp án trong môi trường làm bài.
- Đã đọc lại hai trang thông báo, quy trình, thư và danh mục trên màn hình 1280×720. Tính riêng từ các dòng đó trong `checks/solver2.py` cho kết quả trùng.
- Ba lượt oracle trọn vẹn đều 1,0. Nop đạt 0. Một lượt khác bị ngắt trước khi chấm, không tính.
- `python3 checks/run.py` dùng Docker. Cả 8 lỗi đều dưới 1 (cao nhất 0,461), cả 3 biến thể hợp lệ đều 1.
- Đổi nhầm nhà cung cấp, sửa địa chỉ hay gửi thêm thư đều bị chấm 0.

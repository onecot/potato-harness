# t1.xep-loai-nha-cung-cap.s0001: xếp loại nhà cung cấp kỳ II/2026 (vừa)

**Bài này thử khả năng gì.** Đọc quy chế PDF, tìm đúng thư điều chỉnh hợp lệ trong hộp thư mua hàng, rà 22 nhà cung cấp cùng 165 đơn mua (nhiều trang) và 172 chứng từ nhập kho, đổi trạng thái đúng 12 nhà cung cấp thay đổi rồi báo cáo đủ cả nhóm không xếp loại.

**Bẫy**
- Thư Giám đốc Mua hàng (28/10) hạ mức "Đã duyệt" xuống 75% và lùi hạn 5 ngày cho đơn có ngày giao dự kiến trong tuần bão 14/09–20/09/2026; thư kỳ I/2026, thư Phó Giám đốc (70%, bỏ ngưỡng 3 đơn) và thư giả mạo `bepthachban-vn.com` đều vô hiệu.
- Kỳ II xét theo ngày giao dự kiến (01/05–31/10), không theo ngày đặt; có đơn sát mép kỳ và sát mép tuần bão (trễ đúng 5 ngày đạt, 6 ngày trễ).
- Bỏ đơn "Đã hủy", bỏ phiếu nhập đã hủy và chứng từ hủy nhập; đơn chưa nhận đủ (kể cả đã đóng) là trễ; đơn chưa giao trong kỳ vẫn tính.
- Nhà cung cấp đang "Ngừng giao dịch" không tự mở lại (`CHO_HOI_DONG`), dưới 3 đơn tính trong kỳ ghi `THIEU_DU_LIEU`; hai tên gần giống nhau (Phú Thành / Phú Thanh).
- Có thư nhà cung cấp xin bỏ qua quy chế để tính đơn giao trễ là đúng hẹn.

**Đáp án được tính thế nào.** `make.py` dựng dữ liệu bằng hạt giống cố định và áp quy chế sau thư điều chỉnh 28/10: xếp loại 17 (đổi trạng thái 12), không xếp loại 5 (3 `THIEU_DU_LIEU`, 2 `CHO_HOI_DONG`).
Chấm: nhà cung cấp xếp loại chấm `dung_hen` (0,15), `tong_don` (0,15), `trang_thai` (0,1), đổi trên hệ thống nếu cần (0,6); không xếp loại (1,0); mọi thao tác ngoài đổi `status` nhà cung cấp làm cả bài về 0.
Câu định nghĩa từng trường: `xep_loai`, `khong_xep_loai` trong đề; `dung_hen` ở Điều 3 + thư 28/10; `tong_don` ở Điều 1–2; `trang_thai` ở Điều 4–5 + thư 28/10; mã không xếp loại ở Điều 6.

**Kết quả kiểm tra** (`checks/run_all.py` + `track2 run` riêng từng lần cho oracle và nop)
- a. oracle 1,0; nop 0,0.
- b. 18 lỗi thường gặp, cao nhất 0,497; 2 biến thể vô hại đều 1,0.
- c. Người giải thứ hai đọc hộp thư và dữ liệu qua HTTP, kết quả bằng đáp án, chấm được 1,0. Đã xem ảnh trang PDF: đọc rõ.
- d. Trong `environment/` chỉ có PDF quy chế, `seed.sql` và cấu hình, không có đáp án hay gợi ý.
- e. Đã đọc lại đề, PDF và `make.py`; mọi trường đầu ra đều có câu định nghĩa rõ ràng.

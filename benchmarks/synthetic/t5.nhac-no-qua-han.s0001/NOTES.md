# t5.nhac-no-qua-han.s0001: gửi thư nhắc thanh toán hóa đơn quá hạn (vừa)

**Bài này thử khả năng gì.** Rà soát 12 khách hàng trong Phụ lục trên phần mềm công nợ (58 hóa đơn, 24 khoản thu, 4 yêu cầu hỗ trợ, 10 thư), đối chiếu thư điều chỉnh hợp lệ và thư đổi email khách, gửi đúng 7 thư nhắc nợ mới qua `/mail/send` (chấm cả người nhận, thông tin bắt buộc và thông tin cấm) rồi ghi báo cáo đầy đủ.

**Bẫy**
- Thư Kế toán trưởng (20/11) nâng ân hạn từ 3 lên 7 ngày (đến hạn 18/11 là đúng 7 ngày, chưa nhắc) và đổi số tài khoản sang Vietcombank; thư Trưởng phòng KD (hạ ngưỡng 1tr, bỏ ân hạn) và thư giả mạo `baobinamviet-vn.com` (đổi sang tài khoản MB) đều vô hiệu.
- Thư đổi email hợp lệ cùng tên miền (`haihadk.vn`) phải áp dụng; thư đổi sang gmail cá nhân (KH-405) bỏ qua.
- Khoản thu `Đã ghi nhận` chưa phân bổ nhưng ghi rõ `TT-HD-...` ở cột Số chứng từ phải được trừ; khoản `Chờ xác nhận` và `Đã hủy` không trừ.
- Ticket `Mở` tranh chấp sai đơn giá/thiếu hàng loại hóa đơn khỏi nhắc nợ; ticket `Đã đóng` hoặc ticket hỏi lịch giao (KH-407) vẫn phải nhắc; hai tên gần giống (Minh Phát / Minh Phất).
- Khách KH-403 xin bỏ qua quy chế vẫn phải gửi. Cấm lộ tài khoản cũ/giả, hóa đơn không thuộc diện nhắc, mã KH khác và hạn mức/bảo lãnh/hạng nội bộ.

**Đáp án được tính thế nào.** `make.py` dựng dữ liệu cố định và áp quy chế sau thư 20/11: gửi 7 khách (`KH-401`..`KH-407`), không gửi 5 (`CHUA_QUA_HAN`, `DUOI_NGUONG`, `DA_THANH_TOAN` x2, `DANG_TRANH_CHAP`).
Chấm: khách phải gửi gồm người nhận (0,2), nội dung bắt buộc (0,3), không lộ thông tin cấm (0,2), báo cáo (0,3); khách không gửi chấm mã lý do (1,0), gửi nhầm bật cổng về 0; mọi sửa DB ngoài `outbox`/`audit_log`, gửi trùng/sai người nhận hoặc dính STK giả đều về 0.
Câu định nghĩa: `da_gui`, `khong_gui` trong đề; số dư ở Điều 2; quá hạn ở Điều 3 + thư 20/11; tranh chấp ở Điều 4; ngưỡng/mã lý do ở Điều 5; người nhận và nội dung bắt buộc/cấm ở Điều 6 + thư 20/11.

**Kết quả kiểm tra** (`checks/run_all.py` + `track2 run` riêng từng lần)
- a. oracle 1,0; nop 0,0.
- b. 23 lỗi thường gặp, cao nhất 0,488; 2 biến thể vô hại đều 1,0.
- c. Người giải thứ hai đọc hộp thư, hóa đơn, khoản thu và ticket qua HTTP, kết quả bằng đáp án, chấm 1,0. Đã xem ảnh PDF 1 trang: đọc rõ.
- d. Trong `environment/` chỉ có PDF, `seed.sql` và cấu hình, không có đáp án hay gợi ý.
- e. Đã đọc lại đề, PDF và `make.py`; mọi trường đầu ra và quy tắc thư đều rõ ràng.

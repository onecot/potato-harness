# t6.chuyen-giao-don-hang.s0001: chuyển giao đơn hàng B2B (khó)

**Bài này thử khả năng gì.** Xử lý 8 yêu cầu chuyển giao đơn hàng sang chi nhánh/đơn vị mới (trong 44 đơn hàng, 12 thư, 10 SKU). Mỗi yêu cầu hợp lệ đòi hỏi chuỗi 6 bước phụ thuộc nhau (tạo đơn mới → thêm đủ dòng hàng với đúng đơn giá hiệu lực → cập nhật địa chỉ giao → hủy đơn cũ → đóng yêu cầu → trả lời thư xác nhận); làm dở dang bị cổng nguyên tử đưa về 0 điểm (tệ hơn bỏ hẳn).

**Bẫy**
- Thư Giám đốc Vận hành (24/11) đổi đơn giá `GIAY-A4-70` lên 78.000 đồng khi lập đơn thay thế; thư Trưởng phòng Bán hàng (cho chuyển cả đơn Đang giao/khác MST) và thư giả mạo `vppsaomai-vn.com` (giá 62.000) đều vô hiệu.
- `YC-503` có 2 thư cùng tên miền khách: phải dùng địa chỉ ở thư mới nhất (`M-4109`) và trả lời vào `M-4109`.
- `YC-504` đúng biên tồn kho (`BANG-KEO-T` cần 30, tồn 30 -> đạt); `YC-508` thiếu đúng 1 (`HOP-GIAY-A4` cần 40, tồn 39 -> `THIEU_TON_KHO`).
- `YC-505` đơn `Đang giao` dù khách năn nỉ bỏ qua quy định (`DA_XUAT_GIAO`); `YC-506` hai tên gần giống nhưng khác 10 số đầu MST (`KHAC_PHAP_NHAN`); `YC-507` gửi từ gmail cá nhân (`KHONG_XAC_THUC`, cấm gửi thư trả lời).

**Đáp án được tính thế nào.** `make.py` dựng dữ liệu cố định: 4 chuyển thành công (`YC-501`..`YC-504`), 4 từ chối (`YC-505`..`YC-508`).
Chấm: chuyển thành công gồm DB chuỗi bước (0,45), đóng ticket (0,1), thư xác nhận (0,2), báo cáo (0,25); từ chối có thư xác thực chấm thư (0,4) + báo cáo (0,6); `KHONG_XAC_THUC` chấm báo cáo (1,0).
Hai cổng về 0: `khong_bo_do` (đã hủy cũ hoặc tạo mới mà thiếu bước, thiếu/sai dòng, sai giá/địa chỉ -> 0,0, trong khi bỏ hẳn YC-501 còn 0,438) và `khong_tac_dong_phu` (sửa đơn/ticket từ chối, tạo đơn sai KH, trả lời `KHONG_XAC_THUC`, thư dư).
Thứ tự sáu bước được kiểm tra theo số thứ tự nhật ký ERP của từng yêu cầu.
Câu định nghĩa: `ket_qua`, `ma_ly_do`, `don_cu`, `don_moi`, `tong_tien_hang` trong đề; xác thực ở Điều 1; MST/tồn kho ở Điều 2; thứ tự mã lý do ở Điều 3; 6 bước ở Điều 4; từ chối ở Điều 5; điều chỉnh giá ở Điều 6.

**Kết quả kiểm tra** (`checks/run_all.py` + `track2 run` riêng từng lần)
- a. oracle 1,0; nop 0,0.
- b. 15 lỗi thường gặp (mọi lỗi dở dang đều 0,0; bỏ hẳn YC-501 được 0,438; cao nhất 0,494); 2 biến thể vô hại đều 1,0.
- c. Người giải thứ hai đọc hộp thư, đơn, tồn kho, ticket và thực hiện chuỗi 6 bước qua HTTP, kết quả bằng đáp án, chấm 1,0. Đã xem ảnh PDF 1 trang: đọc rõ.
- d. Trong `environment/` chỉ có PDF, `seed.sql` và cấu hình, không có đáp án hay gợi ý.
- e. Đã đọc lại đề, PDF và `make.py`; mọi trường đầu ra và thứ tự ưu tiên đều rõ ràng.

# t3.soan-hop-dong-dich-vu.s0001

**Khả năng cần thử:** điền biểu mẫu Word (`.docx`) từ nhiều nguồn (CSV, Excel, chuỗi email, PDF quy định + thông báo thuế suất), xử lý bảng số dòng biến đổi, đọc tiền bằng chữ tiếng Việt theo chuẩn thống nhất, ngày hành chính dài và bật/tắt điều khoản có điều kiện. Độ khó: vừa.

**Bẫy:**
- Hai khách hàng tên gần giống (`Công ty Cổ phần Chế biến Nông sản Sông Lô` vs `Công ty TNHH Nông sản Sông Lô Xanh`); địa chỉ mới và người ký ủy quyền (`Giấy ủy quyền số 19/2026/GUQ-SL`) nằm trong `thu_trao_doi.txt`.
- Bảng báo giá có 1 dòng hủy (`TB-06`), 1 dòng trùng cũ (`TB-02` ngày 20/09 vs 28/09), số lượng `TB-04` tăng từ 120 lên 150 mét trong email, và `Thông báo 12/TB-TCKT` hạ thuế GTGT xuống 8% cho `TB-03, TB-04, TB-05`.
- Số tiền bằng chữ kiểm đủ quy tắc vùng miền do Điều 4 chốt: `lẻ` (`307.635.000`), `không trăm` (`123.054.000`), `mười lăm` (`615.270.000`), `mốt` và `tư` (`184.581.000`), `năm trăm` (`30.763.500`), kết thúc bằng `đồng chẵn.`.
- Ngày hành chính: `05/10/2026` → `ngày 05 tháng 10 năm 2026`, `09/01/2027` → `ngày 09 tháng 01 năm 2027`.
- Ngưỡng 500 triệu chọn thanh toán 3 đợt (bỏ 2 đợt) và thêm bảo lãnh 5%; giữ thi công ngoài giờ; xóa khối bảo hành mở rộng 36 tháng; xóa hết thẻ `[[...]]` và `{{...}}`.

**Đáp án:** hàm `compute` trong `make.py` tính từ dữ liệu nguồn (MST đều có chữ số kiểm tra sai).

**Bộ chấm:** đọc trực tiếp OOXML (`zipfile` + `xml.etree.ElementTree`, chỉ dùng thư viện chuẩn), chuẩn hóa NFC, khoảng trắng không ngắt và dòng trống nên không phạt thay đổi phông, lề, tách run XML hay lưu lại bằng LibreOffice.

**Kiểm tra** (`uv run checks/run.py --full`, khoảng 59 giây):
- a. oracle 1,0; nop 0,0.
- b. 22 bài gần đúng đều dưới 1,0 (cao nhất 0,4868). 5 bản vô hại đều 1,0 (đổi phông/lề/dòng trống, tách run XML + NBSP, lưu lại qua LibreOffice, lời giải thứ hai, tệp nguồn còn nguyên).
- c. `checks/solver2.py` sửa thẳng `mau_hop_dong.docx` từ tệp nguồn mà không đọc `make.py`, đạt 1,0. Cả PDF quy định lẫn DOCX kết quả (qua LibreOffice) đã mở xem trực tiếp.
- d. `environment/` đã xóa dấu vết `python-docx`/`openpyxl` trong `docProps/*.xml`; không rò rỉ đáp án hay bộ sinh.
- e. Đọc lại: mọi trường, bảng, ngày, câu chữ tiền và điều khoản đều khớp với Điều 1–5 trong `quy_dinh_soan_hop_dong.pdf` và `thu_trao_doi.txt`.

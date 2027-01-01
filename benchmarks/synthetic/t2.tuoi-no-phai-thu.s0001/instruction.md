Bạn là kế toán công nợ phải thu của Công ty TNHH Vật liệu Điện Quang Hà.

Sổ công nợ `/app/files/so_cong_no.xlsx` đang ở trạng thái chốt ngày 31/08/2026.
Hãy cập nhật chính sổ này sang lần chốt ngày **30/09/2026** theo `/app/files/quy_che_cong_no.pdf` (gồm quy chế và phụ lục), rồi lưu vào `/app/output/so_cong_no.xlsx`.

Việc cần làm:

1. Sheet `Thông tin`: đổi ngày chốt ở ô B5 thành ngày 30/09/2026.
2. Sheet `Thu tiền`: tệp `/app/files/phieu_thu_bo_sung.csv` chứa các phiếu thu gửi sau. Phiếu nào chưa có trong sổ (xét theo số phiếu) thì ghi vào các dòng trống ngay dưới phiếu cuối cùng, theo thứ tự trong tệp, kể cả phiếu không được dùng để cấn trừ. Phiếu đã có trong sổ thì không ghi lại.
3. Sheet `Hóa đơn`: sửa cột `Hạn nợ (ngày)` của hóa đơn được gia hạn; ghi lại cột `Đã thu` cho **mọi** hóa đơn theo kết quả cấn trừ (hóa đơn chưa thu đồng nào thì ghi 0).
4. Sheet `Tuổi nợ`: ghi lại sáu cột E đến J (từ `Chưa đến hạn` đến `Trả trước`) cho **từng** khách hàng, không có tiền thì ghi 0.

Yêu cầu về tệp kết quả:

- Sửa trên bản sao của sổ, không lập sổ mới. Ngoài các ô nêu trên, mọi thứ giữ nguyên như sổ gốc: số liệu, công thức, ô gộp, các dòng, cột và sheet đang ẩn, định dạng số, danh sách chọn, thứ tự sheet. Không chèn hay xóa dòng, cột; không thêm sheet.
- Số tiền và số ngày ghi dạng số, ngày ghi dạng ngày của bảng tính, không ghi dạng chữ. Mã khách hàng và số hóa đơn ghi như các dòng có sẵn.
- Bộ chấm mở tệp bạn lưu bằng LibreOffice, tính lại mọi công thức rồi đọc giá trị: ở việc 3 và việc 4 bạn được ghi số hoặc ghi công thức.
- Không sửa tệp trong `/app/files/`.

Hôm nay là ngày 02/10/2026.

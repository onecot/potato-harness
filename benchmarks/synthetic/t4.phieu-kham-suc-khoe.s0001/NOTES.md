# t4.phieu-kham-suc-khoe.s0001

**Khả năng cần thử:** đọc ảnh chụp phiếu giấy viết tay (chữ ký, dấu đóng đè chữ, dấu gạch bỏ, ô đánh dấu nhiều trạng thái, ảnh nghiêng và ảnh lật ngược), kết hợp danh sách nhân viên và quy định có thông báo sửa lịch, xuất CSV. Độ khó: khó (thị giác + nhiều luật ưu tiên).

**Bẫy:**
- Ảnh `IMG_4416.jpg` bị lật ngược 180°, `IMG_4431.jpg` bị nghiêng mạnh.
- Ô có dấu `✗` khoanh tròn là bỏ chọn; ô khoanh tròn rồi tô kín lại là chọn lại (`IMG_4431.jpg`). Chấp nhận cả `✗` lẫn `✓`.
- Dấu tròn đỏ `ĐÃ TIẾP NHẬN` đóng đè lên chữ không làm mất hiệu lực; dấu chữ `HỦY` (`IMG_4427.jpg`) vô hiệu hóa toàn bộ phiếu.
- Phiếu trùng chọn theo ngày ký muộn nhất (`PK-0109` ký 01/10 mới hơn `PK-0124` ký 26/09 dù số phiếu nhỏ hơn).
- `NV1181` để trống mã NV, gạch bỏ `Xưởng Nung` viết lại `Xưởng Men` (trùng tên với `NV1118`). `PK-0109` tự ghi sai mã `NV1287` và chỉ có 9 chữ số điện thoại (`THIEU`).
- `PK-0120` chọn 2 gói khám (`THIEU`) và chọn chiều 21/10 → bị dời sang chiều 22/10 theo Thông báo 05/TB-PK.
- `PK-0126` chọn Soi dạ dày buổi chiều 21/10 → Điều 7 đổi sang `SANG` trước Điều 8 nên giữ nguyên ngày 21/10.

**Đáp án:** hàm `enter` trong `make.py` tính từ dữ liệu sinh ra (hạt giống cố định). Cả 10 ảnh đều đã mở xem trực tiếp ở độ phân giải cao, mọi chữ số, tên, dấu tick và ngày ký đều đọc rõ.

**Kiểm tra** (`uv run checks/run.py --full`, khoảng 59 giây):
- a. oracle 1,0; nop 0,0.
- b. 22 bài gần đúng đều dưới 1,0 (cao nhất 0,4907). 5 bản vô hại đều 1,0 (đảo dòng, đảo cột, BOM/CRLF/trích kép, lời giải thứ hai, tệp nguồn còn nguyên).
- c. `checks/solver2.py` dùng bản đọc trực tiếp từ 10 ảnh + CSV nhân viên + quy định PDF, khớp từng dòng với đáp án.
- d. `environment/` chỉ có 10 ảnh phiếu, CSV nhân viên, PDF quy định và Dockerfile; không rò rỉ đáp án hay bộ sinh.
- e. Đọc lại: 7 cột đều khớp rõ với Điều 1–9 và Phụ lục trong `quy_dinh_dang_ky_kham.pdf`; thứ tự áp dụng Điều 7 trước Điều 8 được ghi rõ.

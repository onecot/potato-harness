# t2.tuoi-no-phai-thu.s0001

**Khả năng cần thử:** sửa một sổ Excel đang dùng (công thức, ô gộp, dòng, cột và sheet ẩn, định dạng số, danh sách chọn) mà không làm hỏng phần còn lại. Bài công khai chưa có sổ nào có công thức hay dòng ẩn. Độ khó: vừa.

**Việc phải làm:** chuyển sổ công nợ từ lần chốt 31/08 sang 30/09/2026: đổi ngày chốt, ghi thêm phiếu thu, sửa một hạn nợ, cấn trừ lại toàn bộ, ghi lại bảng tuổi nợ.

**Bẫy:**
- Phụ lục 01 đổi thứ tự trừ nợ (theo ngày đến hạn, cùng hạn thì giá trị lớn trước) và chỉ gia hạn đúng một hóa đơn.
- Phiếu thu đúng ngày chốt được tính, sau ngày chốt và phiếu đã hủy thì không; tệp bổ sung có một phiếu đã nằm trong sổ.
- Phiếu chỉ định hóa đơn được trừ trước, phần vượt nhập vào tiền chung.
- Một hóa đơn và một khách hàng nằm ở dòng ẩn; mã khách ở cột ẩn; hai khách tên gần giống (Minh Quân, Minh Quang).
- Số ngày quá hạn rơi đúng 0, 30, 31, 60 và 90. Ghi chú "khách xin gia hạn" không có giá trị.
- Cột `Đã thu` và bảng tuổi nợ đang chứa số của lần chốt trước, phải ghi lại chứ không cộng thêm.

**Đáp án:** hàm `settle` trong `make.py` tính từ dữ liệu sinh ra (hạt giống cố định). Giá trị nhớ sẵn trong ô công thức do LibreOffice tính.

**Bộ chấm:** tính lại mọi công thức rồi so từng ô được giao. Sửa số liệu khác hoặc thêm sheet thì 0 điểm; mất công thức, ô gộp, dòng ẩn, định dạng thì mất phần điểm đó.

**Kiểm tra** (`uv run checks/run.py --full`, khoảng 1 phút):
- a. oracle 1,0; nop 0,0.
- b. 25 bài gần đúng, cao nhất 0,4942 (thêm đảo thứ tự phiếu thu, bỏ cách dòng phiếu thu, thiếu `/app/files`). 5 bản vô hại đều 1,0 (lưu bằng openpyxl, bằng LibreOffice, sửa thẳng XML, dùng công thức, đổi độ rộng cột).
- c. `checks/solver2.py` chỉ đọc đề và tệp nguồn, khớp từng ô với đáp án.
- d. `environment/` chỉ có ba tệp nguồn, không có dấu vết đáp án hay bộ sinh.
- e. Đọc lại: ngày chốt, phiếu bổ sung, hạn nợ (đề mục 1 đến 3, Điều 2, 3, PL khoản 2); `Đã thu` (Điều 4, PL khoản 1); sáu cột tuổi nợ (Điều 5, 6); dòng ẩn (Điều 7).

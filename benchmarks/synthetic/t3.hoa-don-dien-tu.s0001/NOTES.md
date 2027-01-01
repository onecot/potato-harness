# t3.hoa-don-dien-tu.s0001

**Khả năng cần thử:** đọc nhiều tệp XML hóa đơn điện tử theo cấu trúc thẻ thật, ghép với bảng kê Excel, ra mã lỗi cho từng dòng. Bài công khai chỉ có XML một dòng hàng, không có thay thế, điều chỉnh hay thuế suất. Độ khó: vừa.

**Bẫy:**
- Thuế suất hai nhóm hàng đổi từ 15/09/2026 (tính cả ngày đó); hóa đơn thay thế và điều chỉnh vẫn xét theo ngày của hóa đơn gốc; dòng khuyến mại không xét.
- Chuỗi thay thế 2051, 2077, 2103: bảng kê chỉ có bản ở giữa. Hóa đơn điều chỉnh giảm có số âm và không làm mất hiệu lực bản gốc.
- Hai người bán cùng ký hiệu C26TAA, cùng số 512; chỉ một trong hai bị thay thế.
- Mã số thuế: một nhà cung cấp đổi mã từ 11/09, một hóa đơn của chi nhánh (đuôi -002), hai công ty tên gần giống.
- Lệch đúng 10 đồng là khớp, 11 đồng là sai; thuế khấu trừ lấy theo XML, không theo bảng kê.
- Tên tệp không theo quy luật, một tệp chứa hai hóa đơn, hai hóa đơn tải về hai lần. Bảng kê có số hóa đơn khi là số, khi là chữ có số 0 ở đầu, ký hiệu viết thường, một số tiền dạng chữ.
- Dòng có nhiều lỗi chỉ ghi lỗi đứng trước trong bảng mã.

**Đáp án:** hàm `judge` trong `make.py` tính từ dữ liệu sinh ra. Mã số thuế đều có chữ số kiểm tra sai nên không trùng công ty thật.

**Kiểm tra** (`uv run checks/run.py --full`, khoảng nửa phút):
- a. oracle 1,0; nop 0,0.
- b. 27 bài gần đúng, cao nhất 0,4903 (thêm cột thừa không tiêu đề, thiếu `/app/files`). 4 bản vô hại đều 1,0 (đảo dòng, đảo cột, BOM và CRLF, tệp nguồn còn nguyên).
- c. `checks/solver2.py` chỉ đọc đề và tệp nguồn, khớp từng dòng với đáp án.
- d. `environment/` chỉ có tệp nguồn, không có dấu vết đáp án hay bộ sinh.
- e. Đọc lại: `ket_qua`, `ma_ly_do` (Điều 3 đến 9), `thue_khau_tru` (Điều 9), `chua_ghi_so` (Điều 10), khuôn ghi (đề).

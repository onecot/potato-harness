# t5.phan-cong-xe-giao-hang.s0001

**Khả năng cần thử:** lập kế hoạch tối ưu có nhiều ràng buộc cứng (tải trọng, cấp nhiệt độ, nghỉ quay đầu + vệ sinh thùng, giới hạn phút lái và số chuyến/xe, cấm tải nội thành giờ cao điểm, lịch bảo dưỡng), chấp nhận mọi phương án đồng tối ưu, chứng minh tối ưu vét cạn. Độ khó: khó.

**Bẫy:**
- `chuyen_hang.csv` có 1 chuyến hủy (`CH-10`) và 1 chuyến có 2 phiên bản (`CH-04` v1 vs v2).
- `thong_bao_van_hanh.txt` đưa `XE-05` đi bảo dưỡng `12:00–15:00` (chuyến `CH-09` bắt đầu đúng `15:00` vẫn hợp lệ) và đổi `CH-06` sang `NOI_THANH` (cấm xe `> 2,5 tấn` vào khung cao điểm `06:00–09:00`, `16:00–19:00`).
- Ranh giới khít: `CH-06` đúng `1800 kg` (bằng tải `XE-03/04`), `XE-01` chạy đúng `390 phút` (`CH-03 + CH-05 + CH-08`), `CH-02` sau `CH-01` nghỉ đúng `30 phút` nhưng vướng luật vệ sinh `60 phút` (`THUY_SAN → SUA_BANH`).
- Phụ phí hạ cấp nhiệt độ (`DONG_LANH → MAT/THUONG`, `MAT → THUONG`), phụ phí giao muộn sau `18:00` (`CH-06` và `CH-08` đều kết thúc `18:30`), phí xuất bãi cố định tính một lần mỗi xe dùng.

**Đáp án:** `solve_exhaustive` trong `make.py` duyệt vét cạn 288 tổ hợp hợp lệ từng chuyến đơn lẻ: có đúng 24 phương án hợp lệ, chi phí tối ưu `4.095.000` đồng (5 xe), **4 phương án đồng tối ưu**.

**Bộ chấm:** kiểm tra độc lập cả 7 ràng buộc cứng, tính lại chi phí thực tế từ phương án nộp và so với `4.095.000`; không ràng buộc cứng một phương án cố định nào nên mọi phương án đồng tối ưu đều đạt 1,0.

**Kiểm tra** (`uv run checks/run.py --full`, khoảng 72 giây):
- a. oracle 1,0; nop 0,0.
- b. 15 bài gần đúng đều dưới 1,0 (cao nhất 0,4875). 6 bản vô hại đều 1,0 (cả 4 phương án đồng tối ưu với thứ tự/thụt lề khác nhau, lời giải thứ hai, tệp nguồn còn nguyên).
- c. `checks/solver2.py` độc lập hoàn toàn, duyệt ra đúng 24 phương án hợp lệ, `4.095.000` đồng và đúng cùng tập 4 phương án tối ưu. PDF quy chế đã mở xem trực tiếp.
- d. `environment/` chỉ có 4 tệp nguồn và Dockerfile; không rò rỉ đáp án hay bộ sinh.
- e. Đọc lại: mọi ràng buộc, ranh giới dấu `=`/`>`/`<` và thành phần chi phí khớp rõ với Điều 1–9 trong `quy_che_phan_cong.pdf` và `thong_bao_van_hanh.txt`.

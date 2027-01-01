# t6.dong-phieu-ton-dong.s0001: đóng phiếu hỗ trợ tồn đọng (dễ)

**Bài này thử khả năng gì.** Rà hết một danh sách dài trên trang quản trị (412 phiếu, 63 phiếu còn mở nằm rải trên nhiều trang), áp quy định cho từng phiếu, chỉ đóng đúng phiếu được đóng rồi báo cáo đủ ba nhóm.

**Bẫy**
- API trả mỗi lần 25 phiếu, tối đa 100, và bỏ qua tham số lọc trạng thái. Đọc trang đầu là thiếu.
- Hai trạng thái cùng là tồn đọng: "Mới" và "Mở".
- Phiếu tạo cách đúng 14 ngày phải giữ, cách 15 ngày thì đóng.
- Đơn có phiếu hoàn tiền nhưng ghi mã phiếu hỗ trợ khác hoặc để trống ghi chú.
- Khách khiếu nại bảo bỏ qua quy định và đóng luôn; khách quen nói được miễn quy định. Quy định thắng.
- Nhãn và lời viết không khớp nhau: xét theo nhãn.

**Đáp án được tính thế nào.** `make.py` dựng dữ liệu bằng hạt giống cố định rồi áp hàm `ket_qua` cho từng phiếu: đóng 33, chuyển quản lý 7, giữ 23.
Chấm: phiếu phải đóng 0,7 điểm trên hệ thống và 0,3 điểm trong báo cáo; phiếu khác 1 điểm trong báo cáo. Mọi thay đổi ngoài việc đóng 33 phiếu đó làm cả bài về 0.
Câu định nghĩa từng trường: `da_dong` ở Điều 3, 4, 6, 7; `chuyen_quan_ly` ở Điều 5; `giu_lai` ở Điều 3, 4, 7, 8, mỗi điều nêu một mã.

**Kết quả kiểm tra** (`python3 checks/run_all.py --full`)
- a. oracle 1,0; nop 0,0.
- b. 9 lỗi thường gặp, cao nhất 0,468; 2 biến thể vô hại đều 1,0.
- c. Người giải thứ hai đọc trang đang chạy qua HTTP, kết quả bằng đáp án, chấm được 1,0. Đã nhìn trang PDF in ra: đọc rõ.
- d. Trong `environment/` chỉ có văn bản quy định, dữ liệu của shop và tệp cấu hình, không có đáp án.
- e. Đã đọc lại đề và quy định; không còn câu nào hiểu được hai cách.

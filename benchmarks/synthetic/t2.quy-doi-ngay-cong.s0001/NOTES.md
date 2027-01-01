# Quy đổi ngày công trên phần mềm "Chấm công" (X11, mức trung bình)

**Thử khả năng gì.** Đọc bảng công 72 dòng trên màn hình, áp quy định có thông báo sửa đổi, nhập 11 số vào đúng dòng rồi tự soát lại. Dữ liệu chỉ có trên màn hình; trong container chỉ có tệp quy định.

**Bẫy**
- Hai dòng cuối của phần Chú giải (TR, TC) nằm dưới mép khung, phải kéo thanh cuộn của hình. Lăn chuột không cuộn được hình.
- Ký hiệu D (1,5) và Đ (1,3); tên Phạm Văn Toàn và Phạm Văn Toản cùng nhóm; Lê Thị Hồng Nhung và Lê Thị Hồng Nhàn khác nhóm.
- Thông báo ở trang 2 đổi hệ số ca đêm từ 03/12, có một ca đúng ngày 03/12 và một ca ngày 02/12. Mục 2 chỉ áp cho một ca của Toản, còn Toàn có cùng ca trong cùng ngày.
- Đơn nghỉ phép ở tab thứ hai: chỉ đơn "Đã duyệt" có tác dụng, có cả đơn chờ xử lý và đơn bị từ chối của người trong nhóm.
- Thứ Bảy cộng 0,25, tính trên hệ số mới của ca đêm.

**Đáp án tính thế nào.** `make.py` lấy từng dòng của nhóm Kho lạnh, áp Điều 2, Điều 3, thông báo, Điều 1 rồi Điều 4. Kết quả: 11 dòng, tổng 16,6 công.

**Chấm.** Mỗi dòng 1 phần, mỗi trường của `answer.json` 1 phần. Nhập dòng N thì không được trọn điểm. Đụng nhóm khác hoặc đơn nghỉ phép thì 0 điểm.

**Kiểm tra**
- a. oracle: 1,0 cả ba lần chạy đủ, mỗi lần khoảng 55 giây; nop: 0,0.
- b. 17 bài gần đúng, cao nhất 0,462; 4 bài đúng viết khác đi đều 1,0 (`python3 checks/run.py`).
- c. `checks/solver2.py` dùng dữ liệu đọc bằng mắt từ ảnh 1280x800, khớp đáp án.
- d. `environment/` chỉ có quy định và dữ liệu đầu vào; dữ liệu phần mềm nằm ở container `gui`, agent không mở được tệp đó.
- e. `so_dong`, `tong_cong` được định nghĩa ở hai gạch đầu dòng dưới mẫu trong đề; số công từng dòng ở Điều 1 đến 5 và thông báo.

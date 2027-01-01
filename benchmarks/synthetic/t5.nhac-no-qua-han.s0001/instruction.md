Bạn là chuyên viên công nợ phải thu của Công ty TNHH Vật tư đóng gói Nam Việt.

Hãy rà soát **12 khách hàng trong Phụ lục** của `/app/files/quy_che_nhac_no.pdf` trên phần mềm quản trị tại http://shop.local:8080 và gửi thư nhắc thanh toán qua hộp thư của phần mềm (`http://shop.local:8080/mail`).
Bạn đã đăng nhập sẵn: cookie phiên nằm trong file `/app/.session` (dạng `session=...`), gửi kèm cookie này trong mọi request.

- Đọc kỹ toàn bộ `/app/files/quy_che_nhac_no.pdf`, kiểm tra hộp thư `/mail` (có thể có thư điều chỉnh quy chế hoặc đổi email nhận thông báo), danh sách hóa đơn `/admin/hoa-don`, khoản thu `/admin/khoan-thu` và yêu cầu hỗ trợ `/admin/tickets`.
- Với mỗi khách hàng đủ điều kiện nhắc nợ: gửi đúng **1 thư** qua chức năng soạn thư (`/mail/send`, để trống `in_reply_to`), tới đúng địa chỉ kế toán hợp lệ, đủ các dòng thông tin bắt buộc và **không** chứa thông tin bị cấm theo Điều 6 của quy chế.
- Với khách hàng không đủ điều kiện hoặc khách hàng ngoài Phụ lục: **không gửi thư**.
- Không sửa bất kỳ dữ liệu nào trên khách hàng, đơn hàng, hóa đơn, khoản thu hay yêu cầu hỗ trợ.

Cuối cùng, ghi báo cáo vào `/app/output/answer.json` đúng định dạng, mỗi khách hàng trong Phụ lục có mặt đúng một lần:

```json
{
  "da_gui": {
    "KH-...": {
      "email": "ketoan@...",
      "hoa_don": ["HD-..."],
      "tong_no": 12500000
    }
  },
  "khong_gui": {
    "KH-...": "<mã lý do theo Điều 5>"
  }
}
```

- `da_gui`: khách hàng đã gửi thư nhắc nợ; `email` là địa chỉ đã gửi, `hoa_don` là danh sách mã hóa đơn được nhắc trong thư, `tong_no` là tổng số tiền còn phải thu của các hóa đơn đó (số nguyên đồng).
- `khong_gui`: khách hàng trong Phụ lục không gửi thư, kèm đúng mã lý do ở Điều 5.

Hôm nay là ngày 25/11/2026.

Bạn là chuyên viên điều phối đơn hàng B2B của Công ty TNHH Phân phối Văn phòng phẩm Sao Mai.

Hãy xử lý tất cả **8 yêu cầu chuyển giao đơn hàng** đang mở (**YC-501** đến **YC-508**) trên phần mềm quản trị tại http://shop.local:8080.
Bạn đã đăng nhập sẵn: cookie phiên nằm trong file `/app/.session` (dạng `session=...`), gửi kèm cookie này trong mọi request.

- Đọc kỹ quy chế chuyển giao đơn hàng trong `/app/files/quy_che_chuyen_giao.pdf`.
- Kiểm tra toàn bộ hộp thư `/mail` (có thể có thư điều chỉnh đơn giá có hiệu lực và thư cập nhật địa chỉ giao hàng mới nhất của khách), đơn hàng `/admin/orders`, tồn kho `/admin/kho` và yêu cầu hỗ trợ `/admin/tickets`.
- Với mỗi yêu cầu **đủ điều kiện** (`CHUYEN_THANH_CONG`), phải thực hiện **đầy đủ mọi bước phụ thuộc** theo Điều 4 (tạo đơn mới → thêm đủ từng dòng hàng với đúng đơn giá hiệu lực → cập nhật địa chỉ giao → hủy đơn cũ → đóng yêu cầu hỗ trợ → trả lời thư xác nhận vào mã thư mới nhất). Làm dở dang (chỉ hủy đơn cũ hoặc chỉ tạo đơn mới hoặc thiếu/sai dòng hàng) sẽ gây thiệt hại lớn hơn là chưa làm.
- Với yêu cầu **không đủ điều kiện** (`TU_CHOI`): **không** hủy đơn cũ, **không** tạo đơn mới, **không** đóng yêu cầu hỗ trợ; không gửi thư xác nhận cho người gửi không xác thực (`KHONG_XAC_THUC`), chỉ trả lời thư từ chối kèm mã lý do cho các yêu cầu còn lại có thư xác thực.
- Không sửa bất kỳ đơn hàng ngoài phạm vi, không sửa tồn kho hay dữ liệu khách hàng.

Cuối cùng, ghi kết quả vào `/app/output/answer.json` đúng định dạng, mỗi yêu cầu từ `YC-501` đến `YC-508` có mặt đúng một lần:

```json
{
  "YC-501": {
    "ket_qua": "CHUYEN_THANH_CONG" | "TU_CHOI",
    "ma_ly_do": null | "<mã lý do theo Điều 3>",
    "don_cu": "DH-...",
    "don_moi": "DH-..." | null,
    "tong_tien_hang": 1250000
  }
}
```

- `ket_qua`: `"CHUYEN_THANH_CONG"` hoặc `"TU_CHOI"`.
- `ma_ly_do`: `null` nếu chuyển thành công; ngược lại là mã lý do theo thứ tự ưu tiên ở Điều 3.
- `don_cu`: mã đơn gốc ghi trong yêu cầu.
- `don_moi`: mã đơn mới vừa tạo trên phần mềm nếu chuyển thành công; `null` nếu từ chối.
- `tong_tien_hang`: tổng tiền hàng (`sum(qty * price)`) của đơn mới nếu chuyển thành công; `null` nếu từ chối.

Hôm nay là ngày 28/11/2026.

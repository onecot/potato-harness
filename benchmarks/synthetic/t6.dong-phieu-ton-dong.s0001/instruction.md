Bạn là nhân viên chăm sóc khách hàng của shop cây cảnh Vườn Nhỏ.

Hôm nay shop rà soát phiếu hỗ trợ tồn đọng, tức **mọi** phiếu đang ở trạng thái "Mới" hoặc "Mở" trên trang quản trị tại http://shop.local:8080/.
Bạn đã đăng nhập sẵn: cookie phiên nằm trong file `/app/.session` (dạng `session=...`), gửi kèm cookie này trong mọi request.

Xét từng phiếu theo quy định đóng phiếu của shop trong `/app/files/quy_dinh_dong_phieu.pdf`:

- Phiếu đủ điều kiện đóng: đóng phiếu trên trang quản trị.
- Phiếu phải chuyển quản lý hoặc phải giữ lại: để nguyên trên trang quản trị, chỉ ghi vào báo cáo.
- Không thực hiện thao tác nào khác: không lập phiếu hoàn tiền, không sửa hay hủy đơn hàng.

Cuối cùng, ghi báo cáo vào `/app/output/answer.json`. Mỗi phiếu tồn đọng có mặt đúng một lần, ở đúng một trong ba phần:

```json
{
  "da_dong": ["YC-...", "YC-..."],
  "chuyen_quan_ly": ["YC-..."],
  "giu_lai": {"YC-...": "<mã lý do theo quy định>"}
}
```

`da_dong`: các phiếu bạn vừa đóng. `chuyen_quan_ly`: các phiếu phải chuyển quản lý. `giu_lai`: các phiếu phải giữ lại, mỗi phiếu kèm mã lý do. Phiếu đã đóng từ trước không ghi vào báo cáo.

Hôm nay là ngày 20/11/2026.
